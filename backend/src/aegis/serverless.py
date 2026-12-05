"""Short, durable execution phases for Vercel; LangGraph still runs the tools.

Only a run ID and phase name cross the workflow boundary. Credentials and tool
evidence stay in restricted PostgreSQL/runtime configuration. Completed tool
artifacts and graph checkpoints survive separate function invocations.
"""

import hashlib
import json
import re

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row

from aegis.config import Settings
from aegis.contracts import Plan, Task
from aegis.database import connection, dataset_version
from aegis.engine import Engine, State
from aegis.guest import OWNER_PREFIX
from aegis.provider_usage import ProviderError
from aegis.providers import ClarificationRequired, MockPlanner
from aegis.real_roles import RealRoles, SemanticJudge, evidence_summary
from aegis.store import Store

TERMINAL = {"completed", "partial", "failed", "cancelled"}
REPORT_PHASES = {"draft", "review", "revise", "review_revision", "publish"}


class HostedEngine:
    def __init__(self, settings: Settings, store: Store):
        self.settings = settings
        self.store = store
        self.engine = Engine(settings, store)
        self.roles = RealRoles(settings, store)

    def advance(self, rid: str, phase: str) -> str:
        self.store.ensure_hosted_schema()
        with connection(self.settings) as lock:
            lock.autocommit = True
            acquired = lock.execute(
                "SELECT pg_try_advisory_lock(824025,hashtext(%s)) AS acquired", (rid,)
            ).fetchone()
            if not acquired or not acquired["acquired"]:
                return "busy"
            try:
                return self._advance(rid, phase)
            except psycopg.Error:
                # The workflow adapter retries infrastructure once, with a
                # fixed safe message; raw database errors never enter its log.
                raise
            except Exception as exc:
                code = (
                    "CLARIFICATION_REQUIRED"
                    if isinstance(exc, ClarificationRequired)
                    else str(exc)
                    if isinstance(exc, ProviderError) and re.fullmatch(r"[A-Z_]{1,80}", str(exc))
                    else "EXECUTION_ERROR"
                )
                if phase in REPORT_PHASES and (
                    code
                    in {
                        "PROVIDER_DEADLINE_EXCEEDED",
                        "PROVIDER_STRUCTURED_OUTPUT_INVALID",
                        "REAL_STRUCTURED_OUTPUT_FAILED",
                    }
                    or code.startswith(("REAL_REPORT_", "REAL_JUDGE_"))
                    and code != "REAL_REPORT_CACHE_INPUT_MISMATCH"
                ):
                    return self._publish_evidence(rid, code)
                self.store.status(rid, "failed", error=code)
                self.store.emit(rid, "run_finished", {"status": "failed", "code": code})
                return "done"
            finally:
                lock.execute("SELECT pg_advisory_unlock(824025,hashtext(%s))", (rid,))

    def _advance(self, rid: str, phase: str) -> str:
        run = self.store.get(rid)
        if not run or run["status"] in TERMINAL:
            return "done"
        if run["execution_type"] != self.settings.execution_mode:
            raise ProviderError("EXECUTION_MODE_MISMATCH")
        guest = run["user_id"].startswith(OWNER_PREFIX)
        if run["cancel_requested"]:
            self.store.status(rid, "cancelled")
            self.store.emit(rid, "run_finished", {"status": "cancelled"})
            return "done"
        self.store.emit(rid, "execution_phase", {"phase": phase, "backend": "vercel_workflow"})
        if phase == "plan":
            self.store.status(rid, "running")
            cached = self.store.accepted_task(rid, "execution_plan")
            if cached is None:
                data = dataset_version(self.settings, str(run["dataset_version"]))
                plan = (
                    self.roles.plan(rid, run["question"])
                    if self.settings.execution_mode == "real_provider"
                    else MockPlanner().plan(run["question"])
                )
                if guest and any(task.capability == "forecast" for task in plan.tasks):
                    raise ProviderError("GUEST_FORECAST_UNAVAILABLE")
                if run["fault"] == "optional_research" and not any(
                    t.capability == "research" for t in plan.tasks
                ):
                    plan.tasks.append(
                        Task(task_id="research", capability="research", mandatory=False)
                    )
                cached = {"kind": "execution_plan", "plan": plan.model_dump(), "dataset": data}
                self.store.artifact(rid, "execution_plan", cached)
                self.store.emit(
                    rid,
                    "run_started",
                    {
                        "plan": plan.model_dump(),
                        "execution_type": self.settings.execution_mode,
                        "resume": False,
                    },
                )
            return "tools"
        cached = self.store.accepted_task(rid, "execution_plan")
        if cached is None:
            raise ProviderError("HOSTED_PLAN_UNAVAILABLE")
        plan = Plan.model_validate(cached["plan"])
        if guest and any(task.capability == "forecast" for task in plan.tasks):
            raise ProviderError("GUEST_FORECAST_UNAVAILABLE")
        data = cached["dataset"]
        if phase == "tools":
            return self._tools(rid, plan, data)
        state = self._snapshot(rid)
        if phase == "draft":
            self.roles.validated_report_draft(rid, run["question"], state["results"])
            return "review"
        if phase in {"review", "review_revision"}:
            narrative, revision = self.roles.validated_report_draft(
                rid, run["question"], state["results"]
            )
            packed = json.dumps(evidence_summary(state["results"]), default=str)
            fingerprint = hashlib.sha256(
                (run["question"] + packed + narrative.model_dump_json()).encode()
            ).hexdigest()
            task_id = f"hosted_review_{revision}"
            previous = self.store.accepted_task(rid, task_id)
            if previous is not None:
                if previous["input_fingerprint"] != fingerprint:
                    raise ProviderError("REAL_REPORT_CACHE_INPUT_MISMATCH")
                judge = SemanticJudge.model_validate(previous["verdict"])
            else:
                judge = self.roles.semantic_review(
                    rid, run["question"], packed, narrative, state["results"]
                )
                self.store.artifact(
                    rid,
                    task_id,
                    {
                        "kind": "hosted_review",
                        "input_fingerprint": fingerprint,
                        "verdict": judge.model_dump(),
                    },
                )
                if judge.decision == "FAIL":
                    self.store.artifact(
                        rid,
                        "semantic_review_rejected",
                        {
                            "kind": "rejected_semantic_review",
                            "narrative": narrative.model_dump(),
                            "judge": judge.model_dump(),
                        },
                        attempt=revision,
                        validated=False,
                    )
            return "revise" if judge.decision == "FAIL" and revision < 2 else "publish"
        if phase == "revise":
            draft = self.store.accepted_task(rid, "reporting_draft")
            assert draft is not None
            if draft["revision"] < 2:
                if self.store.accepted_task(rid, "report_revision_budget"):
                    return self._publish_evidence(rid, "REAL_REPORT_REVISION_INTERRUPTED")
                prior = self.store.accepted_task(rid, "hosted_review_1")
                assert prior is not None
                self.store.artifact(
                    rid,
                    "report_revision_budget",
                    {"kind": "report_revision_budget", "revision": 2},
                    attempt=2,
                )
                packed = json.dumps(evidence_summary(state["results"]), default=str)
                self.store.emit(rid, "report_semantic_revision", {})
                revised = self.roles.make_report(
                    rid,
                    run["question"],
                    state["results"],
                    packed,
                    "Address the semantic review using only the supplied evidence: "
                    + prior["verdict"]["explanation"],
                )
                try:
                    self.roles.validate_report(
                        revised, evidence_summary(state["results"]), state["results"]
                    )
                except ProviderError as exc:
                    self.store.artifact(
                        rid,
                        "reporting_rejected",
                        {
                            "kind": "rejected_report",
                            "code": str(exc),
                            "narrative": revised.model_dump(),
                        },
                        attempt=3,
                        validated=False,
                    )
                    raise
                fingerprint = hashlib.sha256((run["question"] + packed).encode()).hexdigest()
                self.store.artifact(
                    rid,
                    "reporting_draft",
                    {
                        "kind": "report_draft",
                        "input_fingerprint": fingerprint,
                        "narrative": revised.model_dump(),
                        "revision": 2,
                    },
                    attempt=2,
                )
            return "review_revision"
        if phase == "publish":
            narrative, revision = self.roles.validated_report_draft(
                rid, run["question"], state["results"]
            )
            review = self.store.accepted_task(rid, f"hosted_review_{revision}")
            if review is None:
                raise ProviderError("HOSTED_REVIEW_UNAVAILABLE")
            packed = json.dumps(evidence_summary(state["results"]), default=str)
            fingerprint = hashlib.sha256(
                (run["question"] + packed + narrative.model_dump_json()).encode()
            ).hexdigest()
            if review.get("input_fingerprint") != fingerprint:
                raise ProviderError("REAL_REPORT_CACHE_INPUT_MISMATCH")
            judge = SemanticJudge.model_validate(review["verdict"])
            if judge.decision == "FAIL":
                return self._publish_evidence(rid, "REPORT_REVIEW_REJECTED")
            return self._publish(rid, narrative.model_dump(), judge.model_dump())
        raise ProviderError("HOSTED_PHASE_INVALID")

    def _publish_evidence(self, rid: str, code: str) -> str:
        return self._publish(
            rid,
            None,
            {
                "decision": "EVIDENCE_ONLY",
                "reason_code": code,
                "report_claims_valid": None,
                "question_addressed": None,
            },
        )

    def _publish(self, rid: str, narrative: dict | None, judge: dict) -> str:
        with psycopg.connect(
            self.settings.checkpoint_database_url.get_secret_value(),
            autocommit=True,
            row_factory=dict_row,
            prepare_threshold=0,
        ) as conn:
            graph = self.engine.build(PostgresSaver(conn), briefing=(narrative, judge))
            graph.invoke(None, {"configurable": {"thread_id": rid}, "recursion_limit": 30})
        return "done"

    def _tools(self, rid: str, plan: Plan, data: dict) -> str:
        with psycopg.connect(
            self.settings.checkpoint_database_url.get_secret_value(),
            autocommit=True,
            row_factory=dict_row,
            prepare_threshold=0,
        ) as conn:
            graph = self.engine.build(PostgresSaver(conn), stepped=True)
            config = {
                "configurable": {"thread_id": rid},
                "recursion_limit": 30,
                "max_concurrency": 3,
            }
            prior = graph.get_state(config)
            if prior.next == ("judge",):
                state = prior.values
            else:
                state = graph.invoke(
                    None
                    if prior.values
                    else {
                        "run_id": rid,
                        "plan": plan.model_dump(),
                        "dataset": data,
                        "results": {},
                        "failures": {},
                    },
                    config,
                )
            state["run_id"] = rid
            if self.store.cancelled(rid):
                self.engine.judge(state)
                return "done"
            self.store.status(
                rid,
                "running",
                result={
                    "plan": plan.model_dump(),
                    "results": state["results"],
                    "failures": state["failures"],
                    "dataset_version": data["dataset_version"],
                    "execution_type": self.settings.execution_mode,
                    "report": None,
                    "judge": None,
                    "limitations": [],
                },
            )
            if graph.get_state(config).next != ("judge",):
                return "tools"
            if self.settings.execution_mode == "mock" or any(
                t.mandatory and t.task_id not in state["results"] for t in plan.tasks
            ):
                graph.invoke(None, config)
                return "done"
            return "draft"

    def _snapshot(self, rid: str) -> State:
        run = self.store.get(rid)
        assert run is not None
        result = run["result"]
        planned = self.store.accepted_task(rid, "execution_plan")
        assert planned is not None
        return {
            "run_id": rid,
            "plan": result["plan"],
            "dataset": planned["dataset"],
            "results": result["results"],
            "failures": result["failures"],
        }
