import hashlib
from typing import Any

import sqlglot
from sqlglot import exp

from aegis.config import Settings
from aegis.database import connection
from aegis.schema import TABLES

ALLOWED_TABLES = set(TABLES) | {
    "daily_sales",
    "sales_ledger",
    "fx_rates",
    "country_calendar",
    "inventory",
    "shipment_items",
}
ALLOWED_FUNCTIONS = {
    "SUM",
    "COUNT",
    "AVG",
    "MIN",
    "MAX",
    "ROUND",
    "ABS",
    "COALESCE",
    "NULLIF",
    "CAST",
    "EXTRACT",
    "DATE_TRUNC",
    "TIMESTAMP_TRUNC",
    "GREATEST",
    "LEAST",
    "STDDEV_SAMP",
    "AND",
    "OR",
    "CASE",
    "IF",
}


class UnsafeSQL(ValueError):
    pass


def validate_sql(query: str) -> str:
    try:
        statements = sqlglot.parse(query, read="postgres")
    except sqlglot.errors.ParseError as exc:
        raise UnsafeSQL("SQL could not be parsed") from exc
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise UnsafeSQL("One read-only SELECT statement is required")
    tree = statements[0]
    forbidden = (
        exp.Insert,
        exp.Update,
        exp.Delete,
        exp.Create,
        exp.Drop,
        exp.Command,
        exp.Into,
        exp.Lock,
        exp.Copy,
        exp.Transaction,
    )
    if any(isinstance(node, forbidden) for node in tree.walk()):
        raise UnsafeSQL("SQL contains a prohibited operation")
    # CTE names can shadow real relations and hide data access; disabled in the initial tool.
    if tree.find(exp.With):
        raise UnsafeSQL("CTEs are not enabled in the initial query capability")
    for table in tree.find_all(exp.Table):
        if table.catalog or table.db != "business" or table.name not in ALLOWED_TABLES:
            raise UnsafeSQL("Only explicitly approved business relations may be queried")
    for function in tree.find_all(exp.Func):
        name = function.name.upper() if isinstance(function, exp.Anonymous) else function.sql_name()
        if name not in ALLOWED_FUNCTIONS:
            raise UnsafeSQL("SQL contains a function outside the allowlist")
    return query


def execute_sql(settings: Settings, query: str, params: dict[str, Any]) -> tuple[list[dict], dict]:
    validate_sql(query)
    with connection(settings, reader=True) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        conn.execute(
            "SELECT set_config('statement_timeout',%s,true)", (str(settings.query_timeout_ms),)
        )
        with conn.cursor(name="bounded_analysis") as cur:
            cur.execute(query, params)
            rows = cur.fetchmany(settings.max_query_rows + 1)
            if len(rows) > settings.max_query_rows:
                raise ValueError(
                    "QUERY_ROW_LIMIT: narrow the query; results were not silently truncated"
                )
            if sum(len(str(row)) for row in rows) > 8_000_000:
                raise ValueError("QUERY_BYTE_LIMIT")
    return rows, {
        "query": query,
        "parameters": {k: str(v) for k, v in params.items()},
        "query_hash": hashlib.sha256(query.encode()).hexdigest(),
        "row_count": len(rows),
    }
