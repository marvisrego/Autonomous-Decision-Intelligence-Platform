from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from uuid import uuid4

import pytest
from aegis import provider_usage
from aegis.config import Settings
from aegis.database import connection
from aegis.provider_usage import ProviderBudgetExceeded, ProviderError, ProviderUsage

pytestmark = pytest.mark.postgres


def insert_run(conn):
    rid = str(uuid4())
    conn.execute(
        "INSERT INTO app.runs(run_id,user_id,question,status,execution_type,lease_expires_at) VALUES(%s,'provider-test','Transport budget test','running','real_provider',now()+interval '10 minutes')",
        (rid,),
    )
    return rid


@pytest.fixture
def ledger(monkeypatch):
    settings = Settings()
    if not settings.application_database_url.get_secret_value():
        pytest.skip("Local PostgreSQL is not configured")
    conn = connection(settings)
    # Roll back test-local usage and run rows. Existing production/test history is retained.
    conn.execute("SELECT 1")
    rid = insert_run(conn)

    @contextmanager
    def transaction(_):
        with conn.transaction():
            yield conn

    monkeypatch.setattr(provider_usage, "connection", transaction)
    try:
        yield settings, conn, rid
    finally:
        conn.rollback()
        conn.close()


def test_run_call_budget_survives_new_ledger_and_unknown_consumption(ledger):
    settings, conn, rid = ledger
    settings.max_provider_calls_per_run = 1
    usage = ProviderUsage(settings)
    reservation = usage.reserve(rid, "nvidia", "planner", "test-model", 128)
    with pytest.raises(ProviderBudgetExceeded, match="RUN_CALL_LIMIT"):
        ProviderUsage(settings).reserve(rid, "nvidia", "judge", "test-model", 128)
    row = conn.execute(
        "SELECT * FROM app.provider_usage WHERE reservation_id=%s", (reservation,)
    ).fetchone()
    assert row["status"] == "reserved" and row["tokens"] is None
    usage.finish(reservation, "uncertain")
    usage.finish(reservation, "completed", 10)
    assert (
        conn.execute(
            "SELECT status FROM app.provider_usage WHERE reservation_id=%s", (reservation,)
        ).fetchone()["status"]
        == "uncertain"
    )


def test_minute_budget_is_shared_across_roles_and_providers(ledger):
    settings, conn, rid = ledger
    baseline = conn.execute(
        "SELECT count(*) AS n FROM app.provider_usage WHERE created_at>clock_timestamp()-interval '1 minute'"
    ).fetchone()["n"]
    settings.max_provider_rpm = baseline + 1
    ProviderUsage(settings).reserve(rid, "nvidia", "planner", "test-model", 128)
    with pytest.raises(ProviderBudgetExceeded, match="RPM_LIMIT"):
        ProviderUsage(settings).reserve(rid, "openrouter", "judge", "test-model", 128)


def test_token_estimates_are_retained_and_higher_actuals_count(ledger):
    settings, conn, rid = ledger
    settings.max_provider_tokens_per_run = 1024
    usage = ProviderUsage(settings)
    reservation = usage.reserve(rid, "nvidia", "planner", "test-model", 512)
    usage.finish(reservation, "completed", 900)
    with pytest.raises(ProviderBudgetExceeded, match="RUN_TOKEN_LIMIT"):
        usage.reserve(rid, "nvidia", "judge", "test-model", 125)
    assert (
        conn.execute(
            "SELECT reserved_tokens FROM app.provider_usage WHERE reservation_id=%s", (reservation,)
        ).fetchone()["reserved_tokens"]
        == 512
    )


def test_fallback_daily_budget_is_global_and_failures_consume_it(ledger):
    settings, conn, rid = ledger
    baseline = conn.execute(
        "SELECT count(*) AS n FROM app.provider_usage WHERE provider='openrouter' AND created_at>=date_trunc('day',clock_timestamp())"
    ).fetchone()["n"]
    settings.max_openrouter_daily_calls = baseline + 1
    usage = ProviderUsage(settings)
    reservation = usage.reserve(rid, "openrouter", "planner", "test-model", 128)
    usage.finish(reservation, "rejected")
    with pytest.raises(ProviderBudgetExceeded, match="FALLBACK_DAILY_LIMIT"):
        ProviderUsage(settings).reserve(rid, "openrouter", "judge", "test-model", 128)


def test_daily_token_budget_includes_unknown_and_other_runs(ledger):
    settings, conn, rid = ledger
    other_run = insert_run(conn)
    ProviderUsage(settings).reserve(other_run, "nvidia", "planner", "test-model", 1024)
    baseline = conn.execute(
        "SELECT sum(GREATEST(reserved_tokens,COALESCE(tokens,0))) AS n FROM app.provider_usage WHERE created_at>=date_trunc('day',clock_timestamp())"
    ).fetchone()["n"]
    settings.max_provider_daily_tokens = int(baseline)
    with pytest.raises(ProviderBudgetExceeded, match="DAILY_TOKEN_LIMIT"):
        ProviderUsage(settings).reserve(rid, "nvidia", "planner", "test-model", 1)


@pytest.mark.parametrize(
    "change",
    ["status='completed'", "cancel_requested=true", "lease_expires_at=now()-interval '1 second'"],
)
def test_inactive_cancelled_and_expired_runs_cannot_dispatch(ledger, change):
    settings, conn, rid = ledger
    # The update fragments above are fixed test constants, never caller/model SQL.
    conn.execute(f"UPDATE app.runs SET {change} WHERE run_id=%s", (rid,))
    with pytest.raises(ProviderError, match="RUN_NOT_ACTIVE"):
        ProviderUsage(settings).reserve(rid, "nvidia", "planner", "test-model", 128)


def test_concurrent_reservations_allow_only_one_final_run_slot():
    settings = Settings(max_provider_calls_per_run=1, max_provider_rpm=40)
    if not settings.application_database_url.get_secret_value():
        pytest.skip("Local PostgreSQL is not configured")
    with connection(settings) as conn:
        rid = insert_run(conn)

    def reserve(_):
        try:
            return ProviderUsage(settings).reserve(rid, "nvidia", "planner", "test-model", 128)
        except ProviderBudgetExceeded:
            return None

    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            reservations = list(pool.map(reserve, range(6)))
        assert sum(reservation is not None for reservation in reservations) == 1
        with pytest.raises(ProviderBudgetExceeded, match="RUN_CALL_LIMIT"):
            ProviderUsage(settings).reserve(rid, "nvidia", "judge", "test-model", 128)
    finally:
        with connection(settings) as conn:
            conn.execute(
                "UPDATE app.runs SET status='completed',completed_at=now() WHERE run_id=%s", (rid,)
            )
