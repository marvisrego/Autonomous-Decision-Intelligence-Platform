"""Explicitly published, immutable synthetic-data examples, not live execution."""

import json
from functools import lru_cache
from pathlib import Path


@lru_cache
def recorded_examples() -> dict:
    return json.loads(Path(__file__).with_name("demo_runs.json").read_text(encoding="utf-8"))


def recorded_run(rid: str) -> dict | None:
    return next((r for r in recorded_examples()["runs"] if r["run_id"] == rid), None)
