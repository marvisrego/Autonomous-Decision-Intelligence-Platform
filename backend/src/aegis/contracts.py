from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

Capability = Literal["revenue", "forecast", "customers", "research"]


class Task(BaseModel):
    task_id: str
    capability: Capability
    dependencies: list[str] = Field(default_factory=list)
    mandatory: bool = True
    acceptance: list[str] = Field(default_factory=lambda: ["finite_numbers", "source_lineage"])


class Plan(BaseModel):
    tasks: list[Task] = Field(min_length=1, max_length=12)
    horizon: Literal[30, 60, 90] = 90
    country: Literal["AE", "SA", "GB"] | None = None

    @model_validator(mode="after")
    def valid_dag(self) -> "Plan":
        tasks = {t.task_id: t for t in self.tasks}
        if len(tasks) != len(self.tasks):
            raise ValueError("Duplicate task IDs")
        done: set[str] = set()
        pending = set(tasks)
        while pending:
            ready = {tid for tid in pending if set(tasks[tid].dependencies) <= done}
            if not ready:
                raise ValueError("Cycle or nonexistent dependency in plan")
            done |= ready
            pending -= ready
        return self


class RunRequest(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=10, max_length=2000)
    ]
    fault: Literal["none", "analytics_once", "analytics_permanent", "optional_research"] = "none"


class ValidationResult(BaseModel):
    decision: Literal["PASS", "REVISE", "RETRY", "FALLBACK", "PARTIAL_ACCEPT", "FAIL"]
    checks: dict[str, bool]
    feedback: str
