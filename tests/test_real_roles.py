from urllib.parse import urlunsplit

import httpx
import pytest
from aegis.cloud_admin import runtime_url, verify_target
from aegis.config import Settings
from aegis.contracts import Plan, Task
from aegis.engine import Engine
from aegis.nvidia import NvidiaChat, reasoning_parameters
from aegis.provider_usage import ProviderError
from aegis.providers import ClarificationRequired
from aegis.real_roles import (
    Classification,
    Narrative,
    RealRoles,
    SemanticJudge,
    evidence_summary,
    invalid_population_claim,
    render_fact_bound_report,
    research_claim_supported,
)


class Events:
    def emit(self, *args):
        pass


@pytest.mark.parametrize(
    "text",
    [
        "400 eligible customers identified as inactive (no purchase in 90 days).",
        "400 customers were classified as inactive.",
        "400 customers are inactive.",
        "All 400 customers are currently inactive.",
        "Inactive customers total 400.",
        "All scored customers were identified as inactive.",
    ],
)
def test_scoring_population_cannot_be_claimed_as_an_observed_inactive_count(text):
    report = Narrative(
        claims=[{"task_id": "customers", "text": text}], limitations=["Synthetic source."]
    )
    assert invalid_population_claim(report, {"customers": {"eligible_customers": 400}})


def test_customer_summary_explicitly_separates_scoring_population_from_unknown_inactive_count():
    result = {
        "customers": {
            "kind": "customers",
            "eligible_customers": 400,
            "validation": {"checks": {"finite_numbers": True}},
        }
    }
    summary = evidence_summary(result)["customers"]
    assert summary["current_scoring_population"] == 400
    assert summary["observed_current_inactive_count"] is None
    report = Narrative(
        claims=[
            {
                "task_id": "customers",
                "text": "400 customers were eligible for scoring; their risks are predictions, not observed inactivity labels.",
            }
        ],
        limitations=["Synthetic source."],
    )
    assert not invalid_population_claim(report, result)


def test_forecast_summary_exposes_computed_total_and_window_without_adding_daily_intervals():
    result = {
        "forecast": {
            "kind": "forecast",
            "currency": "AED",
            "horizon": 2,
            "forecast": [
                {"date": "2026-01-01", "prediction": 100.5, "lower95": -20, "upper95": 200},
                {"date": "2026-01-02", "prediction": -10.25, "lower95": -50, "upper95": 180},
            ],
            "validation": {"checks": {"finite_predictions": True}},
        }
    }
    summary = evidence_summary(result)["forecast"]
    assert summary["total_predicted_revenue"] == 90.25
    assert summary["forecast_window"] == ["2026-01-01", "2026-01-02"]
    assert summary["currency"] == "AED"
    assert "No calibrated interval for the horizon total" in summary["interval_scope"]
    assert "lower95" not in summary and "upper95" not in summary
    result["forecast"]["horizon"] = 30
    with pytest.raises(ProviderError, match="FORECAST_EVIDENCE_INCOMPLETE"):
        evidence_summary(result)


def test_population_guard_checks_other_tasks_and_limitations():
    report = Narrative(
        claims=[{"task_id": "revenue", "text": "Revenue declined."}],
        limitations=["400 customers are inactive."],
    )
    assert invalid_population_claim(report, {"customers": {"eligible_customers": 400}})
    report.claims[0].text = "All eligible customers are inactive."
    report.limitations = ["Synthetic data."]
    assert invalid_population_claim(report, {"customers": {"eligible_customers": 400}})


def test_fact_references_insert_exact_values_without_changing_the_draft():
    report = Narrative(
        claims=[
            {
                "task_id": "revenue",
                "text": "Net revenue was AED {{revenue.current}} from {{revenue.current_window.0}}.",
            },
            {
                "task_id": "customers",
                "text": "{{customers.current_scoring_population}} customers are eligible for scoring; held-out ROC AUC is {{customers.test_metrics.roc_auc}}.",
            },
        ],
        limitations=["The forecast horizon is not evaluated here; all data is synthetic."],
    )
    evidence = {
        "revenue": {"current": 1234.56, "current_window": ["2025-10-03", "2025-12-31"]},
        "customers": {"current_scoring_population": 400, "test_metrics": {"roc_auc": 0.51234}},
    }
    rendered = render_fact_bound_report(report, evidence)
    assert rendered.claims[0].text == "Net revenue was AED 1234.56 from 2025-10-03."
    assert "400 customers" in rendered.claims[1].text
    assert "0.51234" in rendered.claims[1].text
    assert "{{revenue.current}}" in report.claims[0].text


@pytest.mark.parametrize(
    "text,code",
    [
        ("Net revenue was 999 AED, {{revenue.current}}.", "UNBOUND_NUMBER"),
        ("Revenue fell 10% to {{revenue.current}}.", "UNBOUND_NUMBER"),
        ("Revenue fell by -1e3 AED to {{revenue.current}}.", "UNBOUND_NUMBER"),
        ("Revenue was {{customers.current_scoring_population}}.", "FACT_REFERENCE_INVALID"),
        ("Revenue was {{revenue.missing}}.", "FACT_REFERENCE_INVALID"),
        ("Revenue was {{revenue.null}}.", "FACT_REFERENCE_INVALID"),
        ("Revenue was {{revenue.check}}.", "FACT_REFERENCE_INVALID"),
        ("Revenue was {{revenue.values}}.", "FACT_REFERENCE_INVALID"),
        ("Revenue was {{revenue.values.9}}.", "FACT_REFERENCE_INVALID"),
        ("Revenue was {{revenue.infinite}}.", "FACT_REFERENCE_INVALID"),
        ("Revenue was {{revenue.current:,.2f}}.", "FACT_REFERENCE_INVALID"),
        ("Revenue declined.", "FACT_REFERENCE_REQUIRED"),
    ],
)
def test_unbound_numbers_and_invalid_or_cross_task_facts_fail_closed(text, code):
    report = Narrative(
        claims=[{"task_id": "revenue", "text": text}], limitations=["Synthetic data."]
    )
    evidence = {
        "revenue": {
            "current": 1234.56,
            "null": None,
            "check": True,
            "values": [1],
            "infinite": float("inf"),
        }
    }
    with pytest.raises(ProviderError, match=code):
        render_fact_bound_report(report, evidence)


def test_unbound_numbers_in_limitations_and_duplicate_coverage_are_rejected():
    report = Narrative(
        claims=[{"task_id": "revenue", "text": "Net revenue: {{revenue.current}} AED."}],
        limitations=["Measured uplift was 20%."],
    )
    with pytest.raises(ProviderError, match="UNBOUND_NUMBER"):
        render_fact_bound_report(report, {"revenue": {"current": 1}})
    report.limitations = ["Synthetic data."]
    report.claims.append(report.claims[0])
    with pytest.raises(ProviderError, match="TASK_COVERAGE_INVALID"):
        render_fact_bound_report(report, {"revenue": {"current": 1}})


def test_exact_numeric_source_sentences_are_allowed_but_changed_numbers_are_not():
    definition = (
        "The standard diagnostic compares the last 90 dataset days with the preceding 90 days."
    )
    report = Narrative(
        claims=[
            {
                "task_id": "revenue",
                "text": "Current revenue: {{revenue.current}} AED. " + definition,
                "citation_chunk_ids": ["source"],
            }
        ],
        limitations=["Inactivity means no completed purchase over 90 days."],
    )
    evidence = {
        "revenue": {
            "current": 1234.56,
            "citations": [{"chunk_id": "source", "text": "# Metric guide\n" + definition}],
            "limitations": ["Inactivity means no completed purchase over 90 days."],
        }
    }
    assert "1234.56 AED" in render_fact_bound_report(report, evidence).claims[0].text
    report.claims[0].text = report.claims[0].text.replace("90 dataset", "60 dataset")
    with pytest.raises(ProviderError, match="UNBOUND_NUMBER"):
        render_fact_bound_report(report, evidence)
    report.claims[0].text = "Current revenue: {{revenue.current}} AED. " + definition
    report.claims[0].citation_chunk_ids = ["unavailable"]
    with pytest.raises(ProviderError, match="UNBOUND_NUMBER"):
        render_fact_bound_report(report, evidence)


def test_research_claim_must_explain_source_content_instead_of_only_citing_guides():
    evidence = {
        "research": {
            "citations": [
                {"chunk_id": "source", "text": "# Metric\nTax and shipping are excluded."}
            ]
        }
    }
    report = Narrative(
        claims=[
            {
                "task_id": "research",
                "text": "The cited guides provide internal definitions.",
                "citation_chunk_ids": ["source"],
            }
        ],
        limitations=["Fictional source."],
    )
    assert not research_claim_supported(report, evidence)
    report.claims[0].text = "Tax and shipping are excluded."
    assert research_claim_supported(report, evidence)
    report.claims[0].citation_chunk_ids = ["missing"]
    assert not research_claim_supported(report, evidence)


def test_bound_scoring_count_still_cannot_be_interpreted_as_observed_inactivity():
    report = Narrative(
        claims=[
            {
                "task_id": "customers",
                "text": "{{customers.current_scoring_population}} customers are inactive.",
            }
        ],
        limitations=["Synthetic data."],
    )
    rendered = render_fact_bound_report(report, {"customers": {"current_scoring_population": 400}})
    assert invalid_population_claim(rendered, {"customers": {"eligible_customers": 400}})


@pytest.mark.parametrize("repair_passes", [True, False, None])
def test_semantic_rejection_gets_one_persisted_correction_and_keeps_prior_verdicts(repair_passes):
    class DraftStore(Events):
        draft = None

        def __init__(self):
            self.records = []
            self.budget = None

        def accepted_task(self, rid, tid):
            return self.budget if tid == "report_revision_budget" else self.draft

        def artifact(self, rid, tid, value, **kwargs):
            self.records.append((tid, value, kwargs))
            if tid == "reporting_draft":
                self.draft = value
            if tid == "report_revision_budget":
                self.budget = value

    class Roles(RealRoles):
        def __init__(self, store):
            super().__init__(Settings(_env_file=None), store)
            self.report_calls = 0
            self.judge_calls = 0

        def structured(self, rid, role, prompt, *args):
            if role == "reporting":
                self.report_calls += 1
                if self.report_calls == 2:
                    assert "Missing requested model limitations" in prompt
                    if repair_passes is None:
                        raise ProviderError("PROVIDER_STRUCTURED_OUTPUT_INVALID")
                return Narrative(
                    claims=[
                        {
                            "task_id": "customers",
                            "text": "{{customers.current_scoring_population}} customers are eligible for scoring.",
                        }
                    ],
                    limitations=["Synthetic data."],
                )
            self.judge_calls += 1
            passed = bool(repair_passes and self.judge_calls > 1)
            return SemanticJudge(
                decision="PASS" if passed else "FAIL",
                checked_task_ids=["customers"],
                report_claims_valid=True,
                question_addressed=passed,
                explanation="Supported." if passed else "Missing requested model limitations",
            )

    store = DraftStore()
    roles = Roles(store)
    results = {
        "customers": {
            "kind": "customers",
            "eligible_customers": 400,
            "validation": {"checks": {"finite_numbers": True}},
        }
    }
    if repair_passes is None:
        with pytest.raises(ProviderError, match="STRUCTURED_OUTPUT_INVALID"):
            roles.report_and_judge("run", "Review customers", results)
        assert store.budget["revision"] == 2 and store.draft["revision"] == 1
        _, judge = roles.report_and_judge("run", "Review customers", results)
        assert judge["decision"] == "FAIL" and roles.report_calls == roles.judge_calls == 2
        return
    _, judge = roles.report_and_judge("run", "Review customers", results)
    assert judge["decision"] == ("PASS" if repair_passes else "FAIL")
    assert roles.report_calls == roles.judge_calls == 2
    assert store.draft["revision"] == 2
    rejected = [record for record in store.records if record[0] == "semantic_review_rejected"]
    assert rejected and all(record[2]["validated"] is False for record in rejected)
    roles.report_and_judge("run", "Review customers", results)
    assert roles.report_calls == 2  # Resume cannot reset the correction allowance.


@pytest.mark.parametrize("repair_succeeds", [True, False])
def test_report_repairs_once_then_publishes_resolved_facts_or_withholds(repair_succeeds):
    class DraftStore(Events):
        draft = None

        def __init__(self):
            self.budgets = {}

        def accepted_task(self, rid, task_id):
            return self.draft if task_id == "reporting_draft" else self.budgets.get(task_id)

        def artifact(self, rid, task_id, value, **kwargs):
            if kwargs.get("validated", True):
                if task_id == "reporting_draft":
                    self.draft = value
                else:
                    self.budgets[task_id] = value

    class Roles(RealRoles):
        def __init__(self, store):
            super().__init__(Settings(_env_file=None), store)
            self.calls = []

        def structured(self, rid, role, prompt, *args):
            self.calls.append(role)
            if role == "reporting":
                text = (
                    "{{customers.current_scoring_population}} customers are eligible for scoring."
                    if repair_succeeds and self.calls.count("reporting") == 2
                    else "{{customers.current_scoring_population}} customers are inactive."
                )
                return Narrative(
                    claims=[{"task_id": "customers", "text": text}],
                    limitations=["Observed current inactivity is unknown."],
                )
            assert "400 customers are eligible for scoring." in prompt
            assert "{{customers.current_scoring_population}}" not in prompt
            return SemanticJudge(
                decision="PASS",
                checked_task_ids=["customers"],
                report_claims_valid=True,
                question_addressed=True,
                explanation="Scoring eligibility is distinguished from observed inactivity.",
            )

    store = DraftStore()
    roles = Roles(store)
    results = {
        "customers": {
            "kind": "customers",
            "eligible_customers": 400,
            "validation": {"checks": {"finite_numbers": True}},
        }
    }
    if repair_succeeds:
        report, judge = roles.report_and_judge("run", "Review customers", results)
        assert "400 customers" in report["claims"][0]["text"]
        assert judge["decision"] == "PASS"
        assert (
            "{{customers.current_scoring_population}}"
            in store.draft["narrative"]["claims"][0]["text"]
        )
        assert roles.report_and_judge("run", "Review customers", results)[0] == report
        assert roles.calls == ["reporting", "reporting", "judge", "judge"]
        # A cached draft is rechecked under current contracts before model judging.
        store.draft["narrative"]["claims"][0]["text"] = "400 customers are inactive."
        with pytest.raises(ProviderError, match="UNBOUND_NUMBER"):
            roles.report_and_judge("run", "Review customers", results)
        assert roles.calls.count("judge") == 2
    else:
        with pytest.raises(ProviderError, match="POPULATION_CLAIM_INVALID"):
            roles.report_and_judge("run", "Review customers", results)
        assert roles.calls == ["reporting", "reporting"]
        assert store.draft is None
        assert "report_contract_revision_budget" in store.budgets
        with pytest.raises(ProviderError, match="CONTRACT_REVISION_EXHAUSTED"):
            roles.report_and_judge("run", "Review customers", results)
        assert roles.calls == ["reporting", "reporting"]


@pytest.mark.parametrize("effort,expected", [("off", "none"), ("low", "low"), ("high", "high")])
def test_super_effort_uses_native_controls(effort, expected):
    assert reasoning_parameters("nvidia/nemotron-3.5-super-vl-120b-a12b", effort) == {
        "reasoning_effort": expected
    }
    with pytest.raises(ProviderError, match="UNVERIFIED"):
        reasoning_parameters("unverified-model", effort)


def test_off_does_not_silently_map_to_a_generic_reasoning_effort():
    assert reasoning_parameters("nvidia/nemotron-3.5-lightning-30b-a3b", "off") == {
        "chat_template_kwargs": {"enable_thinking": False}
    }
    with pytest.raises(ProviderError, match="UNVERIFIED"):
        reasoning_parameters("nvidia/nemotron-3.5-lightning-30b-a3b", "high")


def test_cloud_target_is_bound_to_project_reference_and_session_pooler():
    url = urlunsplit(
        (
            "postgresql",
            "postgres.projectref:" + "test-value" + "@aws-1.pooler.supabase.com:5432",
            "/postgres",
            "",
            "",
        )
    )
    verify_target(url, "https://projectref.supabase.co", "projectref")
    with pytest.raises(ValueError, match="TARGET_MISMATCH"):
        verify_target(url, "https://other.supabase.co", "projectref")
    with pytest.raises(ValueError, match="TARGET_MISMATCH"):
        verify_target(url.replace(":5432", ":6543"), "https://projectref.supabase.co", "projectref")
    generated = runtime_url(url, "aegis_cloud_reader", "safe-value", "projectref")
    assert "aegis_cloud_reader.projectref" in generated and "sslmode=require" in generated


@pytest.mark.parametrize(
    "task",
    [
        Task(task_id="unexpected", capability="revenue"),
        Task(task_id="revenue", capability="revenue", mandatory=False),
        Task(task_id="research", capability="research"),
    ],
)
def test_real_plan_cannot_change_ids_drop_capabilities_or_make_numerical_tasks_optional(task):
    class Roles(RealRoles):
        def structured(self, rid, role, *args):
            return (
                Classification(supported=True, capabilities=["revenue"])
                if role == "classifier"
                else Plan(tasks=[task])
            )

    with pytest.raises(ProviderError, match="PLAN_CAPABILITY_MISMATCH"):
        Roles(Settings(_env_file=None), Events()).plan("run", "Diagnose revenue")


def test_unsupported_real_questions_require_clarification():
    class Roles(RealRoles):
        def structured(self, *args):
            return Classification(supported=False, capabilities=[])

    with pytest.raises(ClarificationRequired):
        Roles(Settings(_env_file=None), Events()).plan("run", "Delete records")


def test_a_semantic_judge_cannot_promote_missing_mandatory_evidence(monkeypatch):
    class Store:
        def __init__(self):
            self.final = None

        def cancelled(self, *args):
            return False

        def status(self, rid, status, result):
            self.final = (status, result)

        def emit(self, *args):
            pass

    monkeypatch.setattr(
        RealRoles,
        "report_and_judge",
        lambda *args: pytest.fail("Hard failure must stop before the LLM judge"),
    )
    config = Settings(_env_file=None)
    config.execution_mode = "real_provider"
    store = Store()
    Engine(config, store).judge(
        {
            "run_id": "run",
            "plan": Plan(tasks=[Task(task_id="revenue", capability="revenue")]).model_dump(),
            "dataset": {"dataset_version": "test"},
            "results": {},
            "failures": {"revenue": "VALIDATION_FAILED"},
        }
    )
    assert store.final[0] == "failed"
    assert store.final[1]["report"] is None


def test_structured_validation_errors_exclude_raw_model_content():
    class Usage:
        def reserve(self, *args):
            return "reservation"

        def finish(self, *args):
            pass

    config = Settings(
        _env_file=None,
        nvidia_api_key="test-key",
        nvidia_chat_url="https://integrate.api.nvidia.com/v1/chat/completions",
        planner_model="test-planner",
    )
    body = {
        "model": "test-planner",
        "choices": [
            {
                "message": {"content": '{"secret":"private-content-sentinel"}'},
                "finish_reason": "stop",
            }
        ],
    }
    with pytest.raises(ProviderError) as exc:
        NvidiaChat(
            config, Usage(), httpx.MockTransport(lambda _: httpx.Response(200, json=body))
        ).complete_json(
            "run", "planner", [{"role": "user", "content": "test"}], Classification, reasoning=None
        )
    assert "private-content-sentinel" not in str(exc.value)
    assert "private-content-sentinel" not in str(exc.value.validation_errors)


@pytest.mark.parametrize("question_addressed", [True, False])
def test_report_draft_is_reused_after_a_later_stage_failure_and_bound_to_its_inputs(
    question_addressed,
):
    class DraftStore(Events):
        def __init__(self):
            self.draft = None

        def accepted_task(self, *args):
            return self.draft

        def artifact(self, rid, task_id, value, **kwargs):
            if kwargs.get("validated", True):
                self.draft = value

    class Roles(RealRoles):
        def __init__(self, config, store):
            super().__init__(config, store)
            self.calls = []

        def structured(self, rid, role, *args):
            self.calls.append(role)
            if role == "reporting":
                return Narrative.model_validate(
                    {
                        "claims": [
                            {
                                "task_id": "research",
                                "text": "Refunds reduce revenue on refund date.",
                                "citation_chunk_ids": ["source"],
                            }
                        ],
                        "limitations": ["Fictional policy."],
                    }
                )
            assert 'Original question: "Explain revenue"' in args[0]
            return SemanticJudge(
                decision="PASS",
                checked_task_ids=["research"],
                report_claims_valid=True,
                question_addressed=question_addressed,
                explanation="The claim matches the canonical text.",
            )

    roles = Roles(Settings(_env_file=None), DraftStore())
    evidence = {
        "research": {
            "kind": "research",
            "citations": [{"chunk_id": "source", "text": "Refunds reduce revenue on refund date."}],
            "limitations": [],
            "validation": {"checks": {"canonical_checksums_match": True}},
        }
    }
    if not question_addressed:
        with pytest.raises(ProviderError, match="QUESTION_COVERAGE_INVALID"):
            roles.report_and_judge("run", "Explain revenue", evidence)
        return
    first = roles.report_and_judge("run", "Explain revenue", evidence)
    assert first == roles.report_and_judge("run", "Explain revenue", evidence)
    assert roles.calls.count("reporting") == 1 and roles.calls.count("judge") == 2
    with pytest.raises(ProviderError, match="CACHE_INPUT_MISMATCH"):
        roles.report_and_judge("run", "A different question", evidence)
