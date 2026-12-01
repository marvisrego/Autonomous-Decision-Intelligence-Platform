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
from aegis.predictive import customer_intelligence, forecasting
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
    def __init__(self, settings: Settings, store: Store):
        self.settings = settings
        self.store = store

    def build(self, saver: PostgresSaver):
        graph = StateGraph(State)
        graph.add_node("schedule", lambda state: {})
        graph.add_node("worker", self.worker)
        graph.add_node("judge", self.judge)
        graph.add_edge(START, "schedule")
        graph.add_conditional_edges("schedule", self.dispatch)
        graph.add_edge("worker", "schedule")
        graph.add_edge("judge", END)
        return graph.compile(checkpointer=saver)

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
        for attempt in range(1, 4):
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
                    result = revenue(self.settings, state["dataset"], plan.country)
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
                    raise ValueError("KNOWLEDGE_NOT_CONFIGURED")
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
                if attempt < 3:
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
                    if str(exc)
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
        return {"failures": {task.task_id: "RETRY_BUDGET_EXHAUSTED"}}

    def judge(self, state: State) -> dict:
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
        result = {
            "results": state["results"],
            "failures": state["failures"],
            "plan": state["plan"],
            "dataset_version": state["dataset"]["dataset_version"],
            "execution_type": "mock",
            "limitations": [
                "Deterministic mock planning and judging. SQL, statistics and model training are real local execution; NVIDIA/OpenRouter have not been called."
            ],
        }
        self.store.status(rid, status, result)
        self.store.emit(
            rid,
            "run_finished",
            {
                "status": status,
                "accepted_tasks": list(state["results"]),
                "failed_tasks": state["failures"],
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

    def execute(self, rid: str, plan: Plan, dataset: dict, resume: bool = False) -> None:
        try:
            self.store.status(rid, "running")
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
            self.store.status(rid, "failed", error="EXECUTION_ERROR")
            self.store.emit(
                rid,
                "run_finished",
                {
                    "status": "failed",
                    "code": "EXECUTION_ERROR",
                    "exception_type": type(exc).__name__,
                },
            )
