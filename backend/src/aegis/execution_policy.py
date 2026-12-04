"""Runtime execution controls. The app retains parallel judging and recovery."""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class ExecutionPolicy:
    architecture: str = "E"
    parallel: bool = True
    semantic_judge: bool = True
    recovery: bool = True

    def metadata(self) -> dict:
        return asdict(self)
