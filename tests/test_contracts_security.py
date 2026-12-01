import pytest
from aegis.config import Settings
from aegis.contracts import Plan, Task
from aegis.engine import merge
from aegis.providers import ClarificationRequired, MockPlanner
from aegis.sqlguard import UnsafeSQL, validate_sql
from pydantic import ValidationError


@pytest.mark.parametrize(
    "query",
    [
        "DELETE FROM business.orders",
        "SELECT * FROM business.orders; DROP TABLE business.orders",
        "SELECT * INTO stolen FROM business.orders",
        "SELECT * FROM app.runs",
        "SELECT * FROM pg_catalog.pg_authid",
        "SELECT pg_sleep(1)",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT * FROM business.orders FOR UPDATE",
        "WITH x AS (DELETE FROM business.orders RETURNING *) SELECT * FROM x",
        "SELECT * FROM unknown.orders",
    ],
)
def test_sql_rejects_prohibited_operations(query):
    with pytest.raises(UnsafeSQL):
        validate_sql(query)


def test_sql_accepts_bound_aggregate():
    validate_sql(
        "SELECT country_code,sum(net_sales_aed) FROM business.daily_sales WHERE dataset_version=%(version)s GROUP BY country_code"
    )


@pytest.mark.parametrize(
    "tasks",
    [
        [Task(task_id="a", capability="revenue", dependencies=["missing"])],
        [
            Task(task_id="a", capability="revenue", dependencies=["b"]),
            Task(task_id="b", capability="forecast", dependencies=["a"]),
        ],
        [Task(task_id="a", capability="revenue"), Task(task_id="a", capability="forecast")],
    ],
)
def test_rejects_invalid_dags(tasks):
    with pytest.raises(ValidationError):
        Plan(tasks=tasks)


def test_parallel_merges_reject_conflicting_accepted_results():
    assert merge({"a": 1}, {"b": 2}) == {"a": 1, "b": 2}
    with pytest.raises(ValueError):
        merge({"a": 1}, {"a": 2})


def test_mock_routes_paraphrase_and_refuses_unsupported_request():
    plan = MockPlanner().plan(
        "Forecast sales in Saudi Arabia for 60 days and identify inactive customers"
    )
    assert plan.horizon == 60 and plan.country == "SA"
    assert {t.capability for t in plan.tasks} == {"revenue", "forecast", "customers"}
    with pytest.raises(ClarificationRequired):
        MockPlanner().plan("Upload and delete customer records")


def test_real_mode_never_silently_uses_mock():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, execution_mode="real_provider")


def test_settings_redact_secrets():
    settings = Settings(_env_file=None, nvidia_api_key="secret-sentinel")
    assert "secret-sentinel" not in repr(settings)
