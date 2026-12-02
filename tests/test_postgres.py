from collections import Counter
from decimal import Decimal

import psycopg
import pytest
from aegis.analytics import revenue
from aegis.config import Settings
from aegis.database import active_dataset, connection
from aegis.engine import Engine
from aegis.providers import MockPlanner
from aegis.store import AdmissionDenied, Store

pytestmark = pytest.mark.postgres


@pytest.fixture(scope="module")
def settings():
    settings = Settings()
    if not settings.application_database_url.get_secret_value():
        pytest.skip("Local PostgreSQL is not configured")
    return settings


@pytest.mark.parametrize(
    "query",
    [
        "DELETE FROM business.orders",
        "CREATE TABLE business.injected(id int)",
        "SELECT * FROM app.runs",
        "SELECT pg_sleep(0.1)",
        "CREATE TEMP TABLE injected(id int)",
    ],
)
def test_actual_reader_role_denies_mutation_and_private_schemas(settings, query):
    with connection(settings, reader=True) as conn:
        with pytest.raises(psycopg.Error):
            conn.execute(query)


def test_accounting_and_revenue_decomposition_reconcile(settings):
    dataset = active_dataset(settings)
    result = revenue(settings, dataset)
    assert abs(sum(r["delta"] for r in result["contributions"]) - result["delta"]) < 0.000001
    with connection(settings, reader=True) as conn:
        payments = conn.execute(
            "SELECT sum(amount) AS n FROM business.payments WHERE status='captured'"
        ).fetchone()["n"]
        sales = conn.execute(
            "SELECT sum(i.quantity*i.unit_price-i.discount_amount) AS n FROM business.order_items i JOIN business.orders o USING(dataset_version,order_id) WHERE o.status='completed'"
        ).fetchone()["n"]
    assert payments == sales and payments > Decimal(0)


def test_generated_revenue_sql_must_match_independent_period_country_category_contract(settings):
    dataset = active_dataset(settings)
    expected = revenue(settings, dataset)
    query = expected["lineage"][0]["query"]
    actual = revenue(settings, dataset, generated_query=query)
    assert actual["delta"] == expected["delta"]
    assert (
        actual["lineage"][0]["independent_contract_query_hash"]
        == expected["lineage"][0]["query_hash"]
    )
    incorrect = query.replace("d.date >= %(current)s", "d.date >= %(previous)s")
    with pytest.raises(ValueError, match="GENERATED_SQL_RECONCILIATION_FAILED"):
        revenue(settings, dataset, generated_query=incorrect)


def test_selective_recovery_preserves_successful_workers(settings):
    dataset = active_dataset(settings)
    store = Store(settings)
    plan = MockPlanner().plan("Revenue diagnostics and customer retention")
    rid = store.create(
        "test-recovery",
        "Revenue diagnostics and customer retention",
        dataset["dataset_version"],
        "analytics_once",
    )
    Engine(settings, store).execute(rid, plan, dataset)
    run = store.get(rid, "test-recovery")
    assert run["status"] == "completed"
    events = store.events(rid)
    starts = Counter(e["payload"]["task_id"] for e in events if e["event_type"] == "task_started")
    assert starts == {"revenue": 2, "customers": 1}
    assert len({e["sequence"] for e in events}) == len(events)
    assert store.events(rid, events[-2]["sequence"]) == events[-1:]
    assert store.get(rid, "another-user") is None
    aid = run["result"]["results"]["revenue"]["artifact"]["artifact_id"]
    assert store.read_artifact(aid, "another-user") is None
    assert store.read_artifact(aid, "test-recovery")[0].exists()


def test_optional_failure_returns_validated_partial_report(settings):
    dataset = active_dataset(settings)
    store = Store(settings)
    plan = MockPlanner().plan("Explain revenue and company policy")
    rid = store.create(
        "test-partial",
        "Explain revenue and company policy",
        dataset["dataset_version"],
        "optional_research",
    )
    Engine(settings, store).execute(rid, plan, dataset)
    run = store.get(rid)
    assert run["status"] == "partial"
    assert "revenue" in run["result"]["results"] and "research" in run["result"]["failures"]


def test_admission_and_ownership(settings):
    dataset = active_dataset(settings)
    store = Store(settings)
    rid = store.create("test-admission", "Revenue analysis", dataset["dataset_version"], "none")
    try:
        with pytest.raises(AdmissionDenied):
            store.create("other-user", "Revenue analysis", dataset["dataset_version"], "none")
        assert store.cancel(rid, "other-user") is False
        assert store.cancel(rid, "test-admission") is True
    finally:
        store.status(rid, "cancelled")


def test_rejected_reporting_artifacts_remain_auditable_without_becoming_accepted(settings):
    dataset = active_dataset(settings)
    store = Store(settings)
    rid = store.create(
        "rejected-report-test", "Revenue analysis", dataset["dataset_version"], "none"
    )
    try:
        artifact = store.artifact(
            rid,
            "reporting_rejected",
            {"kind": "rejected_report", "code": "REAL_REPORT_UNBOUND_NUMBER"},
            validated=False,
        )
        assert store.accepted_task(rid, "reporting_rejected") is None
        assert store.read_artifact(artifact["artifact_id"], "rejected-report-test") is not None
        assert store.read_artifact(artifact["artifact_id"], "another-owner") is None
    finally:
        store.status(rid, "failed", error="REJECTED_REPORT_TEST")
