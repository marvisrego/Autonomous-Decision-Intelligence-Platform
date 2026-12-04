import math
from datetime import date, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd

from aegis.config import Settings
from aegis.sqlguard import execute_sql


def revenue(
    settings: Settings,
    dataset: dict,
    country: str | None = None,
    generated_query: str | None = None,
) -> dict:
    end = date.fromisoformat(dataset["end_date"])
    current = end - timedelta(days=89)
    previous = current - timedelta(days=90)
    params = {
        "dataset_version": dataset["dataset_version"],
        "current": current,
        "previous": previous,
        "end": end,
        "country": country,
    }
    query = """SELECT d.country_code,c.name AS category,
    sum(CASE WHEN d.date >= %(current)s THEN d.net_sales_aed ELSE 0 END) AS current_aed,
    sum(CASE WHEN d.date < %(current)s THEN d.net_sales_aed ELSE 0 END) AS previous_aed
    FROM business.daily_sales d JOIN business.categories c USING(dataset_version,category_id)
    WHERE d.dataset_version=%(dataset_version)s AND d.date BETWEEN %(previous)s AND %(end)s
    AND (%(country)s::text IS NULL OR d.country_code=%(country)s)
    GROUP BY d.country_code,c.name ORDER BY d.country_code,c.name"""
    rows, lineage = execute_sql(settings, generated_query or query, params)
    if generated_query:
        reference, reference_lineage = execute_sql(settings, query, params)
        # An LLM query cannot establish its own correctness. Compare every
        # country/category figure with the independent fixed metric contract.
        expected_fields = {"country_code", "category", "current_aed", "previous_aed"}
        if any(set(row) != expected_fields for row in rows) or sorted(
            rows, key=lambda r: (r["country_code"], r["category"])
        ) != sorted(reference, key=lambda r: (r["country_code"], r["category"])):
            raise ValueError("GENERATED_SQL_RECONCILIATION_FAILED")
        lineage["independent_contract_query_hash"] = reference_lineage["query_hash"]
    now = sum((r["current_aed"] for r in rows), Decimal(0))
    before = sum((r["previous_aed"] for r in rows), Decimal(0))
    contributions = [
        {
            "country": r["country_code"],
            "category": r["category"],
            "current": float(r["current_aed"]),
            "previous": float(r["previous_aed"]),
            "delta": float(r["current_aed"] - r["previous_aed"]),
        }
        for r in rows
    ]
    monthly, series_lineage = execute_sql(
        settings,
        """SELECT date_trunc('month',date)::date AS month,sum(net_sales_aed) AS revenue
        FROM business.daily_sales WHERE dataset_version=%(dataset_version)s
        AND (%(country)s::text IS NULL OR country_code=%(country)s) GROUP BY 1 ORDER BY 1""",
        params,
    )
    exact_delta = now - before
    assert sum((r["current_aed"] - r["previous_aed"] for r in rows), Decimal(0)) == exact_delta
    top = sorted(contributions, key=lambda r: r["delta"])[:3]
    category_changes = sorted(
        (
            (category, math.fsum(r["delta"] for r in contributions if r["category"] == category))
            for category in sorted({r["category"] for r in contributions})
        ),
        key=lambda row: -abs(row[1]),
    )
    return {
        "kind": "revenue",
        "currency": "AED",
        "current": float(now),
        "previous": float(before),
        "delta": float(exact_delta),
        "change_pct": float(exact_delta / before * 100) if before else None,
        "current_window": [str(current), str(end)],
        "previous_window": [str(previous), str(current - timedelta(days=1))],
        "contributions": contributions,
        "category_changes": [
            {"category": category, "delta": delta} for category, delta in category_changes
        ],
        "monthly": [{"date": str(r["month"]), "revenue": float(r["revenue"])} for r in monthly],
        "findings": [
            f"{r['country']} / {r['category']}: AED {r['delta']:,.2f} contribution to the period change."
            for r in top
        ]
        + [
            "Largest category changes across the selected markets: "
            + "; ".join(f"{category}: AED {delta:,.2f}" for category, delta in category_changes[:3])
            + "."
        ],
        "limitations": [
            "Accounting contributions show where the change occurred, not proven causes.",
            "Synthetic currency rates; merchandise sales exclude tax and shipping.",
            "LLM-generated SQL was reconciled against an independent metric-contract query."
            if generated_query
            else "Mock orchestration uses predefined SQL; autonomous LLM SQL generation is not active.",
        ],
        "checks": {"decomposition_reconciles": True, "source_rows_present": bool(rows)},
        "lineage": [lineage, series_lineage],
    }


def daily_series(
    settings: Settings, dataset: dict, country: str | None = None
) -> tuple[pd.Series, dict]:
    rows, lineage = execute_sql(
        settings,
        """SELECT date,sum(net_sales_aed) AS revenue FROM business.daily_sales
        WHERE dataset_version=%(dataset_version)s AND (%(country)s::text IS NULL OR country_code=%(country)s)
        GROUP BY date ORDER BY date""",
        {"dataset_version": dataset["dataset_version"], "country": country},
    )
    if not rows:
        raise ValueError("No observed sales available")
    s = pd.Series(
        [float(r["revenue"]) for r in rows], index=pd.to_datetime([r["date"] for r in rows])
    )
    # This synthetic source is a validated complete ledger; absent dates are zero transactions.
    return s.reindex(
        pd.date_range(s.index.min(), dataset["end_date"], freq="D"), fill_value=0.0
    ), lineage


def finite_values(value: object) -> bool:
    if isinstance(value, dict):
        return all(finite_values(v) for v in value.values())
    if isinstance(value, list):
        return all(finite_values(v) for v in value)
    if isinstance(value, float):
        return bool(np.isfinite(value))
    return True
