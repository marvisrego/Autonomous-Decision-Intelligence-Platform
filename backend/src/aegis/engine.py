import re
import time
from typing import Annotated, TypedDict

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from psycopg.rows import dict_row

from aegis.analytics import finite_values, revenue
from aegis.config import Settings
from aegis.contracts import Plan, Task
from aegis.execution_policy import ExecutionPolicy
from aegis.knowledge import Knowledge
from aegis.predictive import customer_intelligence, forecasting
from aegis.provider_usage import ProviderError
from aegis.providers import ClarificationRequired
from aegis.real_roles import RealRoles
from aegis.store import Store


def merge(left: dict, right: dict) -> dict:
    for key in left.keys() & right.keys():
        if left[key] != right[key]:
            raise ValueError("Accepted task outputs cannot be replaced by conflicting writes")
    return {**left, **right}


class State(TypedDict):
    run_id: str
    plan: dict
    dataset: dict
    results: Annotated[dict, merge]
    failures: Annotated[dict, merge]


class WorkerState(TypedDict):
    run_id: str
    task: dict
    plan: dict
    dataset: dict


class Engine:
    def __init__(self, settings: Settings, store: Store, policy: ExecutionPolicy | None = None):
        self.settings = settings
        self.store = store
        self.policy = policy or ExecutionPolicy()

    def build(
        self,
        saver: PostgresSaver,
        *,
        stepped: bool = False,
        briefing: tuple[dict | None, dict] | None = None,
    ):
        graph = StateGraph(State)
        graph.add_node("schedule", lambda state: {})
        graph.add_node("worker", self.worker)
        graph.add_node(
            "judge", self.judge if briefing is None else lambda state: self.judge(state, briefing)
        )
        graph.add_edge(START, "schedule")
        graph.add_conditional_edges("schedule", self.dispatch)
        graph.add_edge("worker", "schedule")
        graph.add_edge("judge", END)
        return graph.compile(
            checkpointer=saver,
            interrupt_after=["worker"] if stepped else None,
            interrupt_before=["judge"] if stepped else None,
        )

    def dispatch(self, state: State):
        plan = Plan.model_validate(state["plan"])
        terminal = state["results"].keys() | state["failures"].keys()
        ready = [
            t
            for t in plan.tasks
            if t.task_id not in terminal and set(t.dependencies) <= state["results"].keys()
        ]
        if not ready:
            return "judge"
        if not self.policy.parallel:
            ready = ready[:1]
        return [
            Send(
                "worker",
                {
                    "run_id": state["run_id"],
                    "task": t.model_dump(),
                    "plan": state["plan"],
                    "dataset": state["dataset"],
                },
            )
            for t in ready
        ]

    def worker(self, state: WorkerState) -> dict:
        rid = state["run_id"]
        task = Task.model_validate(state["task"])
        plan = Plan.model_validate(state["plan"])
        run = self.store.get(rid)
        if not run:
            raise ValueError("RUN_NOT_FOUND")
        cached = self.store.accepted_task(rid, task.task_id)
        if cached is not None:
            self.store.emit(
                rid, "task_reused", {"task_id": task.task_id, "artifact": cached["artifact"]}
            )
            return {"results": {task.task_id: cached}}
        attempts = 3 if self.policy.recovery else 1
        for attempt in range(1, attempts + 1):
            if self.store.cancelled(rid):
                return {"failures": {task.task_id: "CANCELLED"}}
            self.store.emit(
                rid,
                "task_started",
                {"task_id": task.task_id, "attempt": attempt, "capability": task.capability},
            )
            try:
                if task.capability == "revenue" and (
                    (run["fault"] == "analytics_once" and attempt == 1)
                    or run["fault"] == "analytics_permanent"
                ):
                    raise TimeoutError("INJECTED_ANALYTICS_TIMEOUT")
                if task.capability == "revenue":
                    result = (
                        RealRoles(self.settings, self.store).revenue(
                            rid, state["dataset"], plan.country
                        )
                        if self.settings.execution_mode == "real_provider"
                        else revenue(self.settings, state["dataset"], plan.country)
                    )
                elif task.capability == "forecast":
                    result = forecasting(
                        self.settings, state["dataset"], plan.horizon, plan.country
                    )
                elif task.capability == "customers":
                    result = customer_intelligence(
                        self.settings,
                        state["dataset"],
                        plan.country,
                        self.settings.artifact_root / rid / "models",
                    )
                else:
                    if run["fault"] == "optional_research":
                        raise ValueError("INJECTED_OPTIONAL_RESEARCH")
                    if (
                        self.settings.execution_mode != "real_provider"
                        or not self.settings.qdrant_url
                    ):
                        raise ValueError("KNOWLEDGE_NOT_CONFIGURED")
                    result = Knowledge(self.settings).search(rid, run["question"])
                checks = {
                    **result["checks"],
                    "finite_numbers": finite_values(result),
                    "source_lineage": bool(result.get("lineage")),
                }
                if not all(checks.values()):
                    raise ValueError("DETERMINISTIC_VALIDATION_FAILED")
                if self.store.cancelled(rid):
                    return {"failures": {task.task_id: "CANCELLED"}}
                result["validation"] = {
                    "decision": "PASS",
                    "checks": checks,
                    "judge_type": "deterministic",
                    "llm_judge_executed": False,
                }
                result["artifact"] = self.store.artifact(rid, task.task_id, result, attempt)
                self.store.emit(
                    rid,
                    "task_succeeded",
                    {
                        "task_id": task.task_id,
                        "attempt": attempt,
                        "artifact": result["artifact"],
                        "validation": result["validation"],
                    },
                )
                return {"results": {task.task_id: result}}
            except TimeoutError:
                self.store.emit(
                    rid,
                    "task_failed",
                    {
                        "task_id": task.task_id,
                        "attempt": attempt,
                        "failure_class": "transient",
                        "injected": True,
                    },
                )
                if attempt < attempts:
                    delay = 0.15 * 2 ** (attempt - 1)
                    self.store.emit(
                        rid,
                        "retry_scheduled",
                        {
                            "task_id": task.task_id,
                            "next_attempt": attempt + 1,
                            "delay_seconds": delay,
                        },
                    )
                    time.sleep(delay)
            except (ValueError, RuntimeError) as exc:
                # Only stable internal codes are exposed. Database/HTTP exception text may contain secrets.
                code = (
                    str(exc)
                    if (isinstance(exc, ProviderError) and re.fullmatch(r"[A-Z_]{1,80}", str(exc)))
                    or str(exc)
                    in {
                        "KNOWLEDGE_NOT_CONFIGURED",
                        "INJECTED_OPTIONAL_RESEARCH",
                        "DETERMINISTIC_VALIDATION_FAILED",
                    }
                    else "WORKER_VALIDATION_FAILED"
                )
                self.store.emit(
                    rid,
                    "task_failed",
                    {
                        "task_id": task.task_id,
                        "attempt": attempt,
                        "failure_class": "permanent",
                        "code": code,
                    },
                )
                return {"failures": {task.task_id: code}}
            except Exception:
                # Optional service/database failures must not abort independent
                # workers or leak raw provider/connection exception messages.
                code = (
                    "KNOWLEDGE_RETRIEVAL_FAILED"
                    if task.capability == "research"
                    else "WORKER_EXECUTION_FAILED"
                )
                self.store.emit(
                    rid,
                    "task_failed",
                    {
                        "task_id": task.task_id,
                        "attempt": attempt,
                        "failure_class": "permanent",
                        "code": code,
                    },
                )
                return {"failures": {task.task_id: code}}
        return {"failures": {task.task_id: "RETRY_BUDGET_EXHAUSTED"}}

    def judge(self, state: State, briefing: tuple[dict | None, dict] | None = None) -> dict:
        rid = state["run_id"]
        if self.store.cancelled(rid):
            status = "cancelled"
        else:
            plan = Plan.model_validate(state["plan"])
            failed_mandatory = any(
                t.mandatory and t.task_id not in state["results"] for t in plan.tasks
            )
            status = (
                "failed" if failed_mandatory else ("partial" if state["failures"] else "completed")
            )
        narrative = None
        semantic_judge = None
        if self.settings.execution_mode == "real_provider" and status in {"completed", "partial"}:
            run = self.store.get(rid)
            assert run is not None
            roles = RealRoles(self.settings, self.store)
            if briefing is not None:
                narrative, semantic_judge = briefing
            elif self.policy.semantic_judge:
                narrative, semantic_judge = roles.report_and_judge(
                    rid,
                    run["question"],
                    state["results"],
                    allow_semantic_revision=self.policy.recovery,
                )
            else:
                rendered, _ = roles.validated_report_draft(rid, run["question"], state["results"])
                narrative = rendered.model_dump()
                semantic_judge = {
                    "decision": "PASS",
                    "report_claims_valid": True,
                    "question_addressed": None,
                    "judge_type": "hard_checks_only",
                    "llm_judge_executed": False,
                }
            if semantic_judge["decision"] == "EVIDENCE_ONLY":
                status = "partial"
                narrative = None
            elif semantic_judge["decision"] != "PASS":
                status = "failed"
                narrative = None
            self.store.emit(
                rid,
                "semantic_judgment",
                {
                    "decision": semantic_judge["decision"],
                    "report_claims_valid": semantic_judge["report_claims_valid"],
                    "question_addressed": semantic_judge["question_addressed"],
                },
            )
        result = {
            "results": state["results"],
            "failures": state["failures"],
            "plan": state["plan"],
            "dataset_version": state["dataset"]["dataset_version"],
            "execution_type": self.settings.execution_mode,
            "report": narrative,
            "judge": semantic_judge,
            "database_profile": self.settings.database_profile,
            "execution_policy": self.policy.metadata(),
            "limitations": [
                "Real NVIDIA classification/planning, bounded generated revenue SQL, deterministic numerical tools, hybrid retrieval, reporting and semantic judging. Hard checks cannot be overridden by the model. OpenRouter is disabled; this is not a published architecture benchmark."
                if self.settings.execution_mode == "real_provider"
                else "Deterministic mock planning and judging. SQL, statistics and model training execute against the configured PostgreSQL. Live model and retrieval roles require explicit real_provider mode."
            ],
        }
        error = (semantic_judge or {}).get("reason_code")
        if error:
            self.store.status(rid, status, result, error=error)
        else:
            self.store.status(rid, status, result)
        self.store.emit(
            rid,
            "run_finished",
            {
                "status": status,
                "accepted_tasks": list(state["results"]),
                "failed_tasks": state["failures"],
                **({"code": error} if error else {}),
            },
        )
        return {}

    def resume_payload(self, rid: str) -> tuple[Plan, dict]:
        with psycopg.connect(
            self.settings.checkpoint_database_url.get_secret_value(),
            autocommit=True,
            row_factory=dict_row,
            prepare_threshold=0,
        ) as conn:
            state = self.build(PostgresSaver(conn)).get_state({"configurable": {"thread_id": rid}})
            if not state.next or not state.values:
                raise ValueError("No unfinished checkpoint is available")
            return Plan.model_validate(state.values["plan"]), state.values["dataset"]

    def execute(self, rid: str, plan: Plan | None, dataset: dict, resume: bool = False) -> None:
        try:
            if resume and not self.policy.recovery:
                raise ProviderError("EVALUATION_RECOVERY_DISABLED")
            self.store.status(rid, "running")
            if plan is None:
                if self.settings.execution_mode != "real_provider" or resume:
                    raise ValueError("PLAN_REQUIRED")
                self.store.emit(rid, "planning_started", {"execution_type": "real_provider"})
                run = self.store.get(rid)
                assert run is not None
                plan = RealRoles(self.settings, self.store).plan(rid, run["question"])
                if run["fault"] == "optional_research" and not any(
                    t.capability == "research" for t in plan.tasks
                ):
                    plan = Plan.model_validate(
                        {
                            **plan.model_dump(),
                            "tasks": [
                                *plan.tasks,
                                Task(task_id="research", capability="research", mandatory=False),
                            ],
                        }
                    )
            self.store.emit(
                rid,
                "run_started",
                {
                    "execution_type": self.settings.execution_mode,
                    "resume": resume,
                    "plan": plan.model_dump(),
                },
            )
            with psycopg.connect(
                self.settings.checkpoint_database_url.get_secret_value(),
                autocommit=True,
                row_factory=dict_row,
                prepare_threshold=0,
            ) as conn:
                saver = PostgresSaver(conn)
                graph = self.build(saver)
                config = {
                    "configurable": {"thread_id": rid},
                    "recursion_limit": 30,
                    "max_concurrency": 3,
                }
                graph.invoke(
                    None
                    if resume
                    else {
                        "run_id": rid,
                        "plan": plan.model_dump(),
                        "dataset": dataset,
                        "results": {},
                        "failures": {},
                    },
                    config,
                )
        except Exception as exc:
            # Exception tracebacks can contain connection strings; preserve a safe public code only.
            code = (
                "CLARIFICATION_REQUIRED"
                if isinstance(exc, ClarificationRequired)
                else str(exc)
                if isinstance(exc, ProviderError) and re.fullmatch(r"[A-Z_]{1,80}", str(exc))
                else "EXECUTION_ERROR"
            )
            failure_result = None
            if plan is not None:
                try:
                    preserved = {
                        t.task_id: value
                        for t in plan.tasks
                        if (value := self.store.accepted_task(rid, t.task_id)) is not None
                    }
                    if preserved:
                        failure_result = {
                            "results": preserved,
                            "failures": {"workflow": code},
                            "plan": plan.model_dump(),
                            "dataset_version": dataset["dataset_version"],
                            "execution_type": self.settings.execution_mode,
                            "report": None,
                            "judge": None,
                            "limitations": [
                                "The workflow stopped before a validated final briefing. Accepted tool evidence is preserved; no dependent final recommendation is published."
                            ],
                        }
                except Exception:
                    pass
            self.store.status(rid, "failed", result=failure_result, error=code)
            self.store.emit(
                rid,
                "run_finished",
                {
                    "status": "failed",
                    "code": code,
                    "exception_type": type(exc).__name__,
                },
            )
