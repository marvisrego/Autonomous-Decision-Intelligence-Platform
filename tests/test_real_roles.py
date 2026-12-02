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


def test_report_draft_is_reused_after_a_later_stage_failure_and_bound_to_its_inputs():
    class DraftStore(Events):
        def __init__(self):
            self.draft = None

        def accepted_task(self, *args):
            return self.draft

        def artifact(self, rid, task_id, value):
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
            return SemanticJudge(
                decision="PASS",
                checked_task_ids=["research"],
                report_claims_valid=True,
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
    first = roles.report_and_judge("run", "Explain revenue", evidence)
    assert first == roles.report_and_judge("run", "Explain revenue", evidence)
    assert roles.calls.count("reporting") == 1 and roles.calls.count("judge") == 2
    with pytest.raises(ProviderError, match="CACHE_INPUT_MISMATCH"):
        roles.report_and_judge("run", "A different question", evidence)
