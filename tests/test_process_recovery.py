"""A real OS process kill after accepted work, before final judging."""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from aegis.config import Settings
from aegis.database import connection
from aegis.engine import Engine
from aegis.store import Store


@pytest.mark.postgres
def test_killed_process_resumes_checkpoint_without_rerunning_accepted_sql(tmp_path):
    settings = Settings(artifact_root=tmp_path / "artifacts")
    if not settings.application_database_url.get_secret_value():
        pytest.skip("Local PostgreSQL is not configured")
    marker = tmp_path / "checkpoint-ready"
    run_file = tmp_path / "run-id"
    child = """
import sys, time
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from langgraph.checkpoint.postgres import PostgresSaver
from aegis.config import Settings
from aegis.database import active_dataset
from aegis.engine import Engine
from aegis.providers import MockPlanner
from aegis.store import Store

settings = Settings(artifact_root=Path(sys.argv[3]))
store = Store(settings)
data = active_dataset(settings)
plan = MockPlanner().plan('Diagnose revenue changes')
rid = store.create('process-kill-test', 'Diagnose revenue changes', data['dataset_version'], 'none')
Path(sys.argv[2]).write_text(rid, encoding='utf-8')
with psycopg.connect(settings.checkpoint_database_url.get_secret_value(), autocommit=True,
                     row_factory=dict_row, prepare_threshold=0) as conn:
    graph = Engine(settings, store).build(PostgresSaver(conn))
    graph.interrupt_before_nodes = ['judge']
    graph.invoke({'run_id': rid, 'plan': plan.model_dump(), 'dataset': data,
                  'results': {}, 'failures': {}},
                 {'configurable': {'thread_id': rid}, 'recursion_limit': 30})
Path(sys.argv[1]).touch()
while True:
    time.sleep(1)
"""
    process = subprocess.Popen(
        [sys.executable, "-c", child, str(marker), str(run_file), str(settings.artifact_root)],
        cwd=Path(__file__).resolve().parents[1],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    store = Store(settings)
    try:
        deadline = time.monotonic() + 45
        while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.1)
        assert marker.exists(), "Child did not persist its accepted-work checkpoint"
        rid = run_file.read_text(encoding="utf-8")
        accepted = store.accepted_task(rid, "revenue")
        assert accepted is not None
        assert process.poll() is None
        process.kill()
        assert process.wait(timeout=10) != 0
        # Emulate lease expiry without waiting ten minutes. No history is reset.
        with connection(settings) as conn:
            conn.execute(
                "UPDATE app.runs SET lease_expires_at=now()-interval '1 second' WHERE run_id=%s",
                (rid,),
            )
        fresh = Engine(settings, Store(settings))
        plan, data = fresh.resume_payload(rid)
        store.claim_resume(rid, "process-kill-test")
        fresh.execute(rid, plan, data, resume=True)
        assert store.get(rid)["status"] == "completed"
        assert store.accepted_task(rid, "revenue")["artifact"] == accepted["artifact"]
        assert sum(e["event_type"] == "task_started" for e in store.events(rid)) == 1
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)
        if run_file.exists():
            rid = run_file.read_text(encoding="utf-8")
            if store.get(rid)["status"] in {"queued", "running", "interrupted"}:
                store.status(rid, "failed", error="PROCESS_KILL_TEST_CLEANUP")
