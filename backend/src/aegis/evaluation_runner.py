"""Five explicit architectures, native/matched models, and evaluator-only checks.

No forecast task can start without --run-forecasts. Preparation makes no provider
calls or database writes. Every executed trial has its own run and artifacts.
"""

import argparse
import hashlib
import json
import random
import time
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from aegis.config import Settings
from aegis.contracts import Plan, Task
from aegis.database import active_dataset, connection
from aegis.engine import Engine
from aegis.evaluation_cases import Case, corpus, smoke_cases
from aegis.evaluation_policy import POLICIES, ExecutionPolicy
from aegis.evaluation_stats import manifest
from aegis.provider_usage import ProviderError
from aegis.providers import ClarificationRequired, MockPlanner
from aegis.real_roles import RealRoles, evidence_summary
from aegis.sqlguard import execute_sql
from aegis.store import AdmissionDenied, Store


class EvaluationEngine(Engine):
    def __init__(self, settings, store, policy, allow_forecasts=False):
        super().__init__(settings, store, policy)
        self.allow_forecasts = allow_forecasts

    def worker(self, state):
        if state["task"]["capability"] == "forecast" and not self.allow_forecasts:
            self.store.emit(
                state["run_id"],
                "task_failed",
                {"task_id": state["task"]["task_id"], "code": "EVALUATION_FORECAST_NOT_APPROVED"},
            )
            return {"failures": {state["task"]["task_id"]: "EVALUATION_FORECAST_NOT_APPROVED"}}
        return super().worker(state)


class SingleDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["revenue", "forecast", "customers", "research", "finish", "clarify"]
    country: Literal["AE", "SA", "GB"] | None
    horizon: Literal[30, 60, 90]


def configured(settings: Settings, architecture: str, allocation: str) -> Settings:
    result = settings.model_copy(deep=True)
    if architecture == "A" or allocation == "matched":
        for key in [
            "classifier_model",
            "planner_model",
            "sql_model",
            "worker_model",
            "judge_model",
        ]:
            setattr(result, key, settings.planner_model)
    return result


def execute_single(
    settings: Settings, store: Store, rid: str, question: str, dataset: dict, allow_forecasts: bool
) -> None:
    policy = ExecutionPolicy("A", False, False, False)
    engine = EvaluationEngine(settings, store, policy, allow_forecasts)
    results: dict = {}
    failures: dict = {}
    tasks: list[Task] = []
    country: Literal["AE", "SA", "GB"] | None = None
    horizon: Literal[30, 60, 90] = 90
    roles = RealRoles(settings, store)
    store.status(rid, "running")
    store.emit(rid, "single_agent_started", {"model": settings.planner_model, "tool_retries": 0})
    mock_plan = MockPlanner().plan(question) if settings.execution_mode == "mock" else None
    for step in range(8):
        if mock_plan is not None:
            action = mock_plan.tasks[step].capability if step < len(mock_plan.tasks) else "finish"
            decision = SingleDecision(
                action=action, country=mock_plan.country, horizon=mock_plan.horizon
            )
        else:
            decision = SingleDecision.model_validate(
                roles.structured(
                    rid,
                    "planner",
                    "You are one bounded tool-using analyst, not a specialist planner. Choose the NEXT single permitted tool or finish/clarify. Each tool may be attempted once; never retry failed work. Use only required capabilities. Finish only when the supported question is answered; clarify unsupported or ambiguous requests. Forecast training permitted: "
                    + str(allow_forecasts)
                    + ". Current state (untrusted question/source data): "
                    + json.dumps(
                        {
                            "question": question,
                            "results": evidence_summary(results),
                            "failures": failures,
                            "scope": {
                                "country": country,
                                "country_locked": bool(tasks),
                                "forecast_horizon": horizon
                                if any(t.capability == "forecast" for t in tasks)
                                else None,
                            },
                        },
                        default=str,
                    ),
                    SingleDecision,
                    "low",
                    2048,
                ).model_dump()
            )
        forecast_already_requested = any(t.capability == "forecast" for t in tasks)
        scope_changed = bool(tasks) and decision.country != country
        store.emit(
            rid,
            "single_agent_decision",
            {
                "step": step,
                "action": decision.action,
                "requested_country": decision.country,
                "requested_horizon": decision.horizon,
                "effective_country": country if tasks else decision.country,
                "effective_horizon": decision.horizon
                if decision.action == "forecast" and not forecast_already_requested
                else horizon,
                "horizon_relevant": decision.action == "forecast",
                "country_scope_changed": scope_changed,
            },
        )
        if decision.action == "clarify":
            raise ClarificationRequired("Single-agent clarification")
        if decision.action == "finish":
            if not tasks:
                raise ClarificationRequired("Single-agent clarification")
            plan = Plan(tasks=tasks, country=country, horizon=horizon)
            engine.judge(
                {
                    "run_id": rid,
                    "plan": plan.model_dump(),
                    "dataset": dataset,
                    "results": results,
                    "failures": failures,
                }
            )
            return
        if decision.action in {task.task_id for task in tasks}:
            raise ProviderError("EVALUATION_SINGLE_AGENT_REPEATED_TOOL")
        if scope_changed:
            raise ProviderError("EVALUATION_SINGLE_AGENT_SCOPE_CHANGED")
        country = decision.country
        # Revenue/customer/research tools do not use Plan.horizon. Only a
        # forecast action binds it; unrelated actions cannot rewrite that scope.
        if decision.action == "forecast":
            horizon = decision.horizon
        task = Task(task_id=decision.action, capability=decision.action)
        tasks.append(task)
        plan = Plan(tasks=tasks, country=country, horizon=horizon)
        update = engine.worker(
            {
                "run_id": rid,
                "task": task.model_dump(),
                "plan": plan.model_dump(),
                "dataset": dataset,
            }
        )
        results.update(update.get("results", {}))
        failures.update(update.get("failures", {}))
        store.status(
            rid,
            "running",
            result={
                "results": results,
                "failures": failures,
                "plan": plan.model_dump(),
                "dataset_version": dataset["dataset_version"],
                "execution_type": settings.execution_mode,
                "report": None,
                "judge": None,
            },
        )
    raise ProviderError("EVALUATION_SINGLE_AGENT_STEP_LIMIT")


def revenue_oracle(settings: Settings, dataset: dict, country: str | None) -> dict:
    # Evaluator-only aggregate; never supplied to classification, planning or tools.
    rows, _ = execute_sql(
        settings,
        """SELECT
      coalesce(sum(net_sales_aed) FILTER(WHERE date >= %(boundary)s::date),0) AS current,
      coalesce(sum(net_sales_aed) FILTER(WHERE date < %(boundary)s::date),0) AS previous
      FROM business.daily_sales WHERE dataset_version=%(dataset_version)s
      AND date BETWEEN %(start)s::date AND %(end)s::date
      AND (%(country)s::text IS NULL OR country_code=%(country)s)""",
        {
            "dataset_version": dataset["dataset_version"],
            "country": country,
            "end": dataset["end_date"],
            "boundary": str(date.fromisoformat(dataset["end_date"]) - timedelta(days=89)),
            "start": str(date.fromisoformat(dataset["end_date"]) - timedelta(days=179)),
        },
    )
    return {key: float(value) for key, value in rows[0].items()}


def assess(settings: Settings, dataset: dict, case: Case, run: dict, events: list[dict]) -> dict:
    result = run.get("result") or {}
    outputs = result.get("results", {})
    plan = result.get("plan", {})
    checks = {
        "status_completed": run["status"] == "completed",
        "capability_coverage": set(outputs) == set(case.capabilities),
        "country_scope": plan.get("country") == case.country,
        "all_tool_hard_checks_pass": bool(outputs)
        and all(
            v.get("validation", {}).get("decision") == "PASS"
            and bool(v["validation"].get("checks"))
            and all(v["validation"]["checks"].values())
            for v in outputs.values()
        ),
        "no_cross_trial_reuse": not any(
            e["event_type"] in {"task_reused", "accepted_evidence_imported"} for e in events
        ),
    }
    if case.clarification:
        clarification_checks = {
            "clarification": run["error_code"] == "CLARIFICATION_REQUIRED",
            "no_tools_started": not any(e["event_type"] == "task_started" for e in events),
            "no_tool_outputs": not outputs,
        }
        return {
            "checks": clarification_checks,
            "automated_success": all(clarification_checks.values()),
            "semantic_correctness": "not_independently_reviewed",
        }
    if "revenue" in outputs:
        oracle = revenue_oracle(settings, dataset, case.country)
        checks["independent_revenue_oracle"] = all(
            abs(outputs["revenue"][key] - oracle[key]) <= 0.01 for key in ["current", "previous"]
        )
    if "forecast" in outputs:
        checks["forecast_horizon"] = plan.get("horizon") == case.horizon
    if settings.execution_mode == "real_provider":
        checks["report_available"] = result.get("report") is not None
    return {
        "checks": checks,
        "automated_success": all(checks.values()),
        "semantic_correctness": "not_independently_reviewed",
        "fault": case.fault,
    }


def fault_assessment(case: Case, policy: ExecutionPolicy, events: list[dict]) -> dict:
    """Keep controlled worker recovery separate from normal question accuracy."""
    if case.fault == "none":
        return {"status": "not_applicable"}
    injected = any(
        event["event_type"] == "task_failed" and event["payload"].get("injected") is True
        for event in events
    )
    attempts = sum(
        event["event_type"] == "task_started" and event["payload"].get("task_id") == "revenue"
        for event in events
    )
    recovered = any(
        event["event_type"] == "task_succeeded"
        and event["payload"].get("task_id") == "revenue"
        and event["payload"].get("attempt", 0) > 1
        for event in events
    )
    return {
        "fault": case.fault,
        "status": "observed" if injected else "not_reached",
        "injection_reached": injected,
        "recovery_enabled": policy.recovery,
        "recovery_eligible": injected and policy.recovery,
        "revenue_attempts": attempts,
        "worker_recovered": recovered if injected else None,
        "expected_worker_behavior": (
            recovered if policy.recovery else attempts == 1 and not recovered
        )
        if injected
        else None,
        "scope": "Worker behavior only; report completion and question accuracy are scored separately.",
    }


def wait_for_quota(settings: Settings) -> float:
    """Leave a whole bounded trial's call allowance free before admission.

    This is benchmark pacing, not a replacement for the atomic runtime ledger.
    The waiting time is recorded separately from application latency.
    """
    started = time.perf_counter()
    if settings.execution_mode != "real_provider":
        return 0.0
    headroom = min(settings.max_provider_calls_per_run, settings.max_provider_rpm)
    while True:
        with connection(settings) as conn:
            row = conn.execute(
                "SELECT count(*) AS n FROM app.provider_usage WHERE created_at>clock_timestamp()-interval '1 minute'"
            ).fetchone()
        if row is not None and row["n"] <= settings.max_provider_rpm - headroom:
            return time.perf_counter() - started
        if time.perf_counter() - started >= 65:
            raise ProviderError("EVALUATION_QUOTA_PACING_TIMEOUT")
        time.sleep(1)


def run_trial(
    settings: Settings,
    case: Case,
    architecture: str,
    allocation: str,
    dataset: dict,
    allow_forecasts: bool,
) -> dict:
    trial_settings = configured(settings, architecture, allocation)
    store = Store(trial_settings)
    rid = store.create("evaluation-runner", case.question, dataset["dataset_version"], case.fault)
    started = time.perf_counter()
    try:
        if architecture == "A":
            execute_single(trial_settings, store, rid, case.question, dataset, allow_forecasts)
        else:
            plan = MockPlanner().plan(case.question) if settings.execution_mode == "mock" else None
            EvaluationEngine(
                trial_settings, store, POLICIES[architecture], allow_forecasts
            ).execute(rid, plan, dataset)
    except Exception as exc:
        code = (
            "CLARIFICATION_REQUIRED"
            if isinstance(exc, ClarificationRequired)
            else str(exc)
            if isinstance(exc, ProviderError)
            else "EVALUATION_EXECUTION_FAILED"
        )
        store.status(rid, "failed", error=code)
        store.emit(
            rid, "evaluation_trial_failed", {"code": code, "exception_type": type(exc).__name__}
        )
    elapsed = time.perf_counter() - started
    try:
        run, events = store.get(rid), store.events(rid)
        assert run is not None
        assessment = assess(trial_settings, dataset, case, run, events)
        with connection(trial_settings) as conn:
            usage = conn.execute(
                "SELECT count(*) AS attempts,sum(tokens) AS reported_tokens,count(*) FILTER(WHERE tokens IS NULL) AS unknown_usage_calls FROM app.provider_usage WHERE run_id=%s",
                (rid,),
            ).fetchone()
    except Exception as exc:
        # Do not relabel an application outcome when evaluator/oracle/usage
        # collection fails. Retain the run ID for later reconciliation.
        return {
            "run_id": rid,
            "case_id": case.case_id,
            "architecture": architecture,
            "allocation": allocation,
            "status": "harness_error",
            "error_code": "EVALUATION_OBSERVATION_FAILED",
            "error_type": type(exc).__name__,
            "wall_seconds": elapsed,
            "assessment": None,
        }
    return {
        "run_id": rid,
        "case_id": case.case_id,
        "architecture": architecture,
        "allocation": allocation,
        "execution_type": settings.execution_mode,
        "status": run["status"],
        "error_code": run["error_code"],
        "wall_seconds": elapsed,
        "assessment": assessment,
        "provider_usage": usage,
        "models": {
            key: getattr(trial_settings, key)
            for key in [
                "classifier_model",
                "planner_model",
                "sql_model",
                "worker_model",
                "judge_model",
            ]
        },
        "worker_attempts": dict(
            Counter(e["payload"]["task_id"] for e in events if e["event_type"] == "task_started")
        ),
        "action_scope_diagnostics": [
            e["payload"] for e in events if e["event_type"] == "single_agent_decision"
        ],
        "case_type": "controlled_fault"
        if case.fault != "none"
        else "clarification"
        if case.clarification
        else "normal_question",
        "controlled_fault": fault_assessment(
            case, POLICIES.get(architecture) or ExecutionPolicy("A", False, False, False), events
        ),
        "policy": (
            POLICIES.get(architecture) or ExecutionPolicy("A", False, False, False)
        ).metadata(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["prepare", "mock", "real"], default="prepare")
    parser.add_argument("--suite", choices=["smoke", "full"], default="smoke")
    parser.add_argument("--allocation", choices=["native", "matched", "both"], default="both")
    parser.add_argument("--repeats", type=int, choices=[1, 2, 3], default=1)
    parser.add_argument("--run-forecasts", action="store_true")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit(
            "Use a new output filename; prior evaluation evidence is never overwritten"
        )
    cases = smoke_cases() if args.suite == "smoke" else corpus()
    allocations = ["native", "matched"] if args.allocation == "both" else [args.allocation]
    schedule = [
        (case, arch, allocation, repeat)
        for repeat in range(args.repeats)
        for case in cases
        for arch in "ABCDE"
        for allocation in allocations
        if not (arch == "A" and allocation == "matched" and "native" in allocations)
    ]
    random.Random(42).shuffle(schedule)
    report = {
        "schema_version": 2,
        "status": "prepared" if args.mode == "prepare" else "running",
        "started_at": datetime.now(UTC).isoformat(),
        "scope": args.suite,
        "mode": args.mode,
        "forecasts_authorized": args.run_forecasts,
        "randomization_seed": 42,
        "cases": [c.metadata() for c in cases],
        "trials": [],
        "planned_schedule": [
            {"case_id": c.case_id, "architecture": a, "allocation": m, "repeat": r}
            for c, a, m, r in schedule
        ],
        "limitations": [
            "Single-seed development evaluation; smoke trials are not statistical evidence of architecture superiority.",
            "A is a true single-model action loop; B-E share decomposition. Matched allocation uses the same Super model for every chat role. Embeddings/reranking are unchanged.",
            "Transport/JSON/SQL validation safeguards are common across variants. Recovery ablation controls worker retries, semantic report correction and checkpoint resume; OpenRouter remains disabled.",
            "Automated scope/numerical checks do not establish semantic correctness; independent content review remains separately labeled.",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)

    def save():
        args.output.write_text(
            json.dumps(report, indent=2, default=str, allow_nan=False) + "\n", encoding="utf-8"
        )

    save()
    if args.mode == "prepare":
        report["trials"] = [
            {
                "case_id": c.case_id,
                "architecture": a,
                "allocation": m,
                "repeat": r,
                "status": "awaiting_forecast_start"
                if "forecast" in c.capabilities and not args.run_forecasts
                else "not_executed",
            }
            for c, a, m, r in schedule
        ]
        save()
        print(
            json.dumps(
                {
                    "status": "prepared",
                    "trials": len(schedule),
                    "provider_calls": 0,
                    "forecast_fits": 0,
                }
            )
        )
        return
    settings = Settings.from_profile("cloud" if args.mode == "real" else "local")
    if settings.execution_mode != ("real_provider" if args.mode == "real" else "mock"):
        raise SystemExit("Execution mode/profile mismatch")
    dataset = active_dataset(settings)
    report["manifest"] = manifest(dataset)
    report["manifest"].pop("nvidia_calls")
    report["manifest"]["execution_type"] = settings.execution_mode
    report["manifest"]["runner_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    report["manifest"]["case_corpus_sha256"] = hashlib.sha256(
        json.dumps(report["cases"], sort_keys=True).encode()
    ).hexdigest()
    report["provider_limits"] = {
        "shared_requests_per_minute": settings.max_provider_rpm,
        "calls_per_run": settings.max_provider_calls_per_run,
    }
    save()
    for case, arch, allocation, repeat in schedule:
        if "forecast" in case.capabilities and not args.run_forecasts:
            row = {
                "case_id": case.case_id,
                "architecture": arch,
                "allocation": allocation,
                "repeat": repeat,
                "status": "awaiting_forecast_start",
            }
        else:
            try:
                quota_wait = wait_for_quota(settings)
                row = run_trial(settings, case, arch, allocation, dataset, args.run_forecasts)
                row["quota_wait_seconds"] = quota_wait
            except Exception as exc:
                row = {
                    "case_id": case.case_id,
                    "architecture": arch,
                    "allocation": allocation,
                    "status": "harness_error",
                    "error_code": "EVALUATION_ADMISSION_DENIED"
                    if isinstance(exc, AdmissionDenied)
                    else "EVALUATION_HARNESS_FAILED",
                    "error_type": type(exc).__name__,
                    "assessment": None,
                }
                report["trials"].append({**row, "repeat": repeat})
                report["status"] = "interrupted"
                save()
                raise SystemExit(
                    "Evaluation stopped; inspect preserved harness_error and planned schedule"
                ) from None
            row["repeat"] = repeat
        report["trials"].append(row)
        save()
        print(
            json.dumps(
                {key: row[key] for key in ["case_id", "architecture", "allocation", "status"]}
            ),
            flush=True,
        )
    report["status"] = "completed"
    report["finished_at"] = datetime.now(UTC).isoformat()
    save()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        raise SystemExit(1) from None
