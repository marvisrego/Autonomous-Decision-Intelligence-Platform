import pytest
from aegis import engine
from aegis.config import Settings
from aegis.contracts import Plan, Task
from aegis.engine import Engine
from aegis.evaluation_cases import Case, corpus, smoke_cases
from aegis.evaluation_policy import POLICIES
from aegis.evaluation_runner import (
    EvaluationEngine,
    SingleDecision,
    assess,
    configured,
    execute_single,
    fault_assessment,
)
from aegis.provider_usage import ProviderError


class Store:
    def __init__(self):
        self.events = []

    def get(self, _):
        return {"fault": "analytics_once", "question": "Compare revenue"}

    def accepted_task(self, *args):
        return None

    def cancelled(self, *args):
        return False

    def emit(self, rid, name, payload):
        self.events.append((name, payload))

    def artifact(self, *args):
        return {"artifact_id": "test"}

    def status(self, *args, **kwargs):
        self.final = (args, kwargs)


def test_serial_and_parallel_policies_have_different_dispatch():
    plan = Plan(tasks=[Task(task_id=c, capability=c) for c in ["revenue", "customers"]])
    state = {
        "run_id": "test",
        "plan": plan.model_dump(),
        "dataset": {},
        "results": {},
        "failures": {},
    }
    assert len(Engine(Settings(_env_file=None), Store(), POLICIES["B"]).dispatch(state)) == 1
    assert len(Engine(Settings(_env_file=None), Store(), POLICIES["C"]).dispatch(state)) == 2


@pytest.mark.parametrize(
    "variant,attempts,success", [("B", 1, False), ("C", 1, False), ("D", 1, False), ("E", 2, True)]
)
def test_recovery_ablation_changes_attempts_without_bypassing_hard_checks(
    monkeypatch, variant, attempts, success
):
    monkeypatch.setattr(
        engine,
        "revenue",
        lambda *_: {
            "kind": "revenue",
            "checks": {"source_rows_present": True},
            "lineage": [{"source": "test"}],
        },
    )
    store = Store()
    plan = Plan(tasks=[Task(task_id="revenue", capability="revenue")])
    result = Engine(Settings(_env_file=None), store, POLICIES[variant]).worker(
        {
            "run_id": "test",
            "task": plan.tasks[0].model_dump(),
            "plan": plan.model_dump(),
            "dataset": {},
        }
    )
    assert len([e for e in store.events if e[0] == "task_started"]) == attempts
    assert bool(result.get("results")) is success


def test_unapproved_forecast_cannot_reach_training_even_if_a_model_requests_it(monkeypatch):
    monkeypatch.setattr(
        Engine, "worker", lambda *_: pytest.fail("Forecast fit reached base worker")
    )
    result = EvaluationEngine(Settings(_env_file=None), Store(), POLICIES["E"]).worker(
        {"run_id": "test", "task": {"task_id": "forecast", "capability": "forecast"}}
    )
    assert result["failures"]["forecast"] == "EVALUATION_FORECAST_NOT_APPROVED"


def test_matched_models_and_single_agent_use_one_chat_model():
    settings = Settings(_env_file=None, planner_model="same-model", worker_model="different")
    for architecture, allocation in [("A", "native"), ("B", "matched")]:
        selected = configured(settings, architecture, allocation)
        assert {
            getattr(selected, key)
            for key in [
                "classifier_model",
                "planner_model",
                "sql_model",
                "worker_model",
                "judge_model",
            ]
        } == {"same-model"}
    assert settings.worker_model == "different"


def test_case_corpus_is_fixed_and_smoke_does_not_request_forecast_fitting():
    assert len(corpus()) == len({c.case_id for c in corpus()}) == 40
    assert sum("forecast" in c.capabilities for c in corpus()) == 12
    assert all("forecast" not in c.capabilities for c in smoke_cases())


def single_action_trial(monkeypatch, decisions):
    """Exercise the real action loop without provider calls or numerical fits."""
    from aegis import evaluation_runner

    iterator = iter(decisions)
    monkeypatch.setattr(evaluation_runner, "evidence_summary", lambda results: results)
    monkeypatch.setattr(
        evaluation_runner.RealRoles,
        "structured",
        lambda *args, **kwargs: SingleDecision.model_validate(next(iterator)),
    )
    plans = []

    def worker(self, state):
        plans.append(state["plan"])
        return {"results": {state["task"]["task_id"]: {}}}

    monkeypatch.setattr(EvaluationEngine, "worker", worker)
    monkeypatch.setattr(EvaluationEngine, "judge", lambda self, state: plans.append(state["plan"]))
    store = Store()
    settings = Settings(_env_file=None).model_copy(update={"execution_mode": "real_provider"})
    return (
        store,
        plans,
        lambda: execute_single(
            settings,
            store,
            "test",
            "Evaluate the supported question",
            {"dataset_version": "test"},
            False,
        ),
    )


def test_single_agent_ignores_irrelevant_horizon_changes(monkeypatch):
    decisions = [
        {"action": "revenue", "country": "AE", "horizon": 30},
        {"action": "customers", "country": "AE", "horizon": 60},
        {"action": "finish", "country": "AE", "horizon": 90},
    ]
    store, plans, execute = single_action_trial(monkeypatch, decisions)
    execute()
    assert len(plans[-1]["tasks"]) == 2
    assert {plan["horizon"] for plan in plans} == {90}
    diagnostics = [payload for event, payload in store.events if event == "single_agent_decision"]
    assert [d["requested_horizon"] for d in diagnostics] == [30, 60, 90]
    assert not any(d["horizon_relevant"] for d in diagnostics)


def test_single_agent_still_rejects_country_scope_changes(monkeypatch):
    decisions = [
        {"action": "revenue", "country": "AE", "horizon": 30},
        {"action": "customers", "country": "SA", "horizon": 30},
    ]
    store, plans, execute = single_action_trial(monkeypatch, decisions)
    with pytest.raises(ProviderError, match="EVALUATION_SINGLE_AGENT_SCOPE_CHANGED"):
        execute()
    assert len(plans) == 1
    assert store.events[-1][1]["country_scope_changed"] is True


def test_single_agent_binds_horizon_only_on_forecast_action(monkeypatch):
    decisions = [
        {"action": "revenue", "country": "AE", "horizon": 30},
        {"action": "forecast", "country": "AE", "horizon": 60},
        {"action": "research", "country": "AE", "horizon": 90},
        {"action": "finish", "country": "AE", "horizon": 30},
    ]
    _, plans, execute = single_action_trial(monkeypatch, decisions)
    execute()
    # The worker is stubbed: this test never fits a forecast model.
    assert [p["horizon"] for p in plans] == [90, 60, 60, 60]


def test_clarification_after_unnecessary_tools_is_not_success():
    case = Case("unsupported", "Delete all records", (), clarification=True)
    run = {"status": "failed", "error_code": "CLARIFICATION_REQUIRED", "result": None}
    assert assess(Settings(_env_file=None), {}, case, run, [])["automated_success"]
    assessment = assess(
        Settings(_env_file=None),
        {},
        case,
        run,
        [{"event_type": "task_started", "payload": {"task_id": "revenue"}}],
    )
    assert not assessment["automated_success"]
    assert not assessment["checks"]["no_tools_started"]


@pytest.mark.parametrize("variant", ["B", "C", "D", "E"])
def test_fault_scoring_requires_observed_injection_and_separates_worker_outcome(variant):
    case = Case("fault", "Compare revenue", ("revenue",), fault="analytics_once")
    policy = POLICIES[variant]
    missing = fault_assessment(case, policy, [])
    assert missing["status"] == "not_reached" and missing["expected_worker_behavior"] is None
    events = [
        {"event_type": "task_started", "payload": {"task_id": "revenue", "attempt": 1}},
        {"event_type": "task_failed", "payload": {"task_id": "revenue", "injected": True}},
    ]
    if policy.recovery:
        events.extend(
            [
                {"event_type": "task_started", "payload": {"task_id": "revenue", "attempt": 2}},
                {"event_type": "task_succeeded", "payload": {"task_id": "revenue", "attempt": 2}},
            ]
        )
    observed = fault_assessment(case, policy, events)
    assert observed["expected_worker_behavior"] is True
    assert observed["recovery_eligible"] is policy.recovery
    assert observed["worker_recovered"] is policy.recovery


@pytest.mark.parametrize("variant", ["B", "C", "D", "E"])
def test_report_policy_uses_common_hard_safeguard_and_bounds_semantic_revision(
    monkeypatch, variant
):
    from aegis.real_roles import Narrative

    calls = []
    narrative = Narrative(
        claims=[{"task_id": "revenue", "text": "Revenue evidence is available."}],
        limitations=["Synthetic data."],
    )

    def hard_draft(*args):
        calls.append("hard_draft")
        return narrative, 1

    def semantic(*args, allow_semantic_revision):
        calls.append(("semantic", allow_semantic_revision))
        return narrative.model_dump(), {
            "decision": "PASS",
            "report_claims_valid": True,
            "question_addressed": True,
        }

    monkeypatch.setattr(engine.RealRoles, "validated_report_draft", hard_draft)
    monkeypatch.setattr(engine.RealRoles, "report_and_judge", semantic)
    store = Store()
    plan = Plan(tasks=[Task(task_id="revenue", capability="revenue")])
    settings = Settings(_env_file=None).model_copy(update={"execution_mode": "real_provider"})
    Engine(settings, store, POLICIES[variant]).judge(
        {
            "run_id": "test",
            "plan": plan.model_dump(),
            "dataset": {"dataset_version": "test"},
            "results": {"revenue": {}},
            "failures": {},
        }
    )
    if variant in {"B", "C"}:
        assert calls == ["hard_draft"]
    else:
        assert calls == [("semantic", variant == "E")]


def test_quota_pacing_wait_is_separate_and_keeps_trial_headroom(monkeypatch):
    from contextlib import contextmanager

    from aegis import evaluation_runner

    counts = iter([15, 10])

    class Connection:
        def execute(self, _):
            return self

        def fetchone(self):
            return {"n": next(counts)}

    @contextmanager
    def connect(_):
        yield Connection()

    sleeps = []
    monkeypatch.setattr(evaluation_runner, "connection", connect)
    monkeypatch.setattr(evaluation_runner.time, "sleep", sleeps.append)
    settings = Settings(_env_file=None).model_copy(update={"execution_mode": "real_provider"})
    evaluation_runner.wait_for_quota(settings)
    assert sleeps == [1]  # 30 RPM, 20-call allowance: at most ten recent calls.
