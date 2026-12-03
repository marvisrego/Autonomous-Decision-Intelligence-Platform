"""Explicit ablation policy; application defaults retain all existing safeguards."""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class ExecutionPolicy:
    architecture: str = "E"
    parallel: bool = True
    semantic_judge: bool = True
    recovery: bool = True

    def metadata(self) -> dict:
        return asdict(self)


POLICIES = {
    "B": ExecutionPolicy("B", False, False, False),
    "C": ExecutionPolicy("C", True, False, False),
    "D": ExecutionPolicy("D", True, True, False),
    "E": ExecutionPolicy(),
}
