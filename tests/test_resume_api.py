import psycopg
import pytest
from aegis.api import Identity, create_app, identity
from aegis.config import Settings, get_settings
from aegis.database import active_dataset
from aegis.engine import Engine
from aegis.providers import MockPlanner
from aegis.store import Store
from fastapi.testclient import TestClient
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row


@pytest.mark.postgres
def test_checkpoint_resume_in_fresh_engine_preserves_accepted_results():
    settings = Settings()
    if not settings.application_database_url.get_secret_value():
        pytest.skip("Local database not configured")
    store = Store(settings)
    dataset = active_dataset(settings)
    plan = MockPlanner().plan("Diagnose revenue changes")
    rid = store.create(
        "test-resume", "Diagnose revenue changes", dataset["dataset_version"], "none"
    )
    engine = Engine(settings, store)
    with psycopg.connect(
        settings.checkpoint_database_url.get_secret_value(),
        autocommit=True,
        row_factory=dict_row,
        prepare_threshold=0,
    ) as conn:
        graph = engine.build(PostgresSaver(conn))
        # Compile an interruption before judging, after actual SQL outputs have been accepted.
        graph.interrupt_before_nodes = ["judge"]
        graph.invoke(
            {
                "run_id": rid,
                "plan": plan.model_dump(),
                "dataset": dataset,
                "results": {},
                "failures": {},
            },
            {"configurable": {"thread_id": rid}, "recursion_limit": 30},
        )
    store.status(rid, "interrupted")
    before = store.events(rid)
    fresh = Engine(settings, Store(settings))
    recovered_plan, recovered_data = fresh.resume_payload(rid)
    store.claim_resume(rid, "test-resume")
    fresh.execute(rid, recovered_plan, recovered_data, resume=True)
    assert store.get(rid)["status"] == "completed"
    after = store.events(rid)
    assert (
        sum(e["event_type"] == "task_started" for e in before)
        == sum(e["event_type"] == "task_started" for e in after)
        == 1
    )
    assert store.get(rid)["result"]["results"]["revenue"]["validation"]["decision"] == "PASS"


def test_api_health_and_anonymous_execution_denial():
    app = create_app()
    with TestClient(app, client=("198.51.100.2", 12345)) as client:
        assert client.get("/health/live").status_code == 200
        response = client.post("/api/runs", json={"question": "Diagnose revenue changes"})
        assert response.status_code == 401


@pytest.mark.postgres
def test_api_report_ownership_and_unsupported_request():
    settings = Settings()
    if not settings.application_database_url.get_secret_value():
        pytest.skip("Local database not configured")
    app = create_app()
    with TestClient(app) as client:
        bad = client.post("/api/runs", json={"question": "Delete every customer record"})
        assert bad.status_code == 422
        store = Store(settings)
        dataset = active_dataset(settings)
        rid = store.create("private-owner", "Revenue diagnosis", dataset["dataset_version"], "none")
        Engine(settings, store).execute(rid, MockPlanner().plan("Revenue diagnosis"), dataset)
        assert client.get(f"/api/runs/{rid}").status_code == 404
        app.dependency_overrides[identity] = lambda: Identity(user_id="private-owner")
        report = client.get(f"/api/runs/{rid}/report?format=html")
        assert report.status_code == 200 and "synthetic" in report.text.lower()
        assert "attachment" in report.headers["content-disposition"]
        assert client.get(f"/api/runs/{rid}/report?format=json").json()["status"] == "completed"
        assert client.get(f"/api/runs/{rid}/report?format=csv").text.startswith("country,category,")


@pytest.mark.postgres
def test_optional_fault_adds_explicit_task_and_requires_tester():
    settings = Settings(fault_injection_enabled=True)
    if not settings.application_database_url.get_secret_value():
        pytest.skip("Local database not configured")
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[identity] = lambda: Identity(user_id="fault-owner", tester=False)
    body = {"question": "Diagnose revenue changes", "fault": "optional_research"}
    with TestClient(app) as client:
        assert client.post("/api/runs", json=body).status_code == 403
        app.dependency_overrides[identity] = lambda: Identity(user_id="fault-owner", tester=True)
        response = client.post("/api/runs", json=body)
        assert response.status_code == 202
        assert any(
            t["capability"] == "research" and not t["mandatory"]
            for t in response.json()["plan"]["tasks"]
        )
    run = Store(settings).get(response.json()["run_id"])
    assert run["status"] == "partial"
    assert run["result"]["failures"]["research"] == "INJECTED_OPTIONAL_RESEARCH"


@pytest.mark.postgres
def test_live_resume_requires_current_tester_entitlement_and_original_mode():
    settings = Settings()
    if not settings.application_database_url.get_secret_value():
        pytest.skip("Local PostgreSQL is not configured")
    store = Store(settings)
    rid = store.create(
        "resume-entitlement-owner",
        "Diagnose revenue changes",
        active_dataset(settings)["dataset_version"],
        "none",
    )
    store.status(rid, "failed")
    with psycopg.connect(settings.application_database_url.get_secret_value()) as conn:
        conn.execute("UPDATE app.runs SET execution_type='real_provider' WHERE run_id=%s", (rid,))
    app = create_app()
    app.dependency_overrides[identity] = lambda: Identity(
        user_id="resume-entitlement-owner", tester=False
    )
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as client:
        assert client.post(f"/api/runs/{rid}/resume").status_code == 409
        live = settings.model_copy(update={"execution_mode": "real_provider"})
        app.dependency_overrides[get_settings] = lambda: live
        assert client.post(f"/api/runs/{rid}/resume").status_code == 403
        assert client.get(f"/api/runs/{rid}").status_code == 200
        assert client.get(f"/api/runs/{rid}/events").status_code == 200
