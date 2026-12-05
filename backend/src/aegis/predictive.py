"""Actual bounded training with temporal splits; no LLM-generated numerical outputs."""

from datetime import date, timedelta
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    f1_score,
    mean_absolute_error,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from threadpoolctl import threadpool_limits

from aegis.analytics import daily_series
from aegis.config import Settings
from aegis.sqlguard import execute_sql
from aegis.tracking import track


def forecast_values(history: np.ndarray, horizon: int, method: str) -> np.ndarray:
    if method == "naive":
        return np.repeat(history[-1], horizon)
    if method == "seasonal_naive":
        return np.resize(history[-7:], horizon)
    if method == "exponential_smoothing":
        return np.asarray(
            ExponentialSmoothing(
                history,
                trend="add",
                seasonal="add",
                seasonal_periods=7,
                initialization_method="estimated",
            )
            .fit(optimized=True)
            .forecast(horizon)
        )
    model = RandomForestRegressor(
        n_estimators=40, max_depth=6, min_samples_leaf=5, n_jobs=1, random_state=42
    )
    lags = 14
    x = np.array([history[i - lags : i] for i in range(lags, len(history))])
    y = history[lags:]
    model.fit(x, y)
    values = list(history)
    for _ in range(horizon):
        values.append(float(model.predict(np.array(values[-lags:]).reshape(1, -1))[0]))
    return np.array(values[-horizon:])


def forecasting(
    settings: Settings, dataset: dict, horizon: int, country: str | None = None
) -> dict:
    series, lineage = daily_series(settings, dataset, country)
    values = series.to_numpy(dtype=float)
    if len(values) < 365 + 4 * horizon:
        raise ValueError("Insufficient temporal history for separated backtests and final test")
    methods = ["naive", "seasonal_naive", "exponential_smoothing", "random_forest"]
    scores = {}
    errors = {}
    failures = {}
    with threadpool_limits(limits=1):
        for method in methods:
            residuals = []
            fold_metrics = []
            try:
                # Three validation folds all finish before the final held-out horizon.
                for origin in [
                    len(values) - 4 * horizon,
                    len(values) - 3 * horizon,
                    len(values) - 2 * horizon,
                ]:
                    pred = forecast_values(values[:origin], horizon, method)
                    target = values[origin : origin + horizon]
                    if not np.isfinite(pred).all():
                        raise ValueError("Nonfinite forecast")
                    residuals.extend((target - pred).tolist())
                    fold_metrics.append(float(mean_absolute_error(target, pred)))
                scores[method] = float(np.mean(fold_metrics))
                errors[method] = np.asarray(residuals)
            except (ValueError, np.linalg.LinAlgError):
                failures[method] = "Candidate failed numerical validation"
        if not scores:
            raise ValueError("All forecast candidates failed")
        best = min(scores, key=scores.__getitem__)
        test_pred = forecast_values(values[:-horizon], horizon, best)
        test_y = values[-horizon:]
        future = forecast_values(values, horizon, best)
    lo80, hi80 = np.quantile(errors[best], [0.1, 0.9])
    lo95, hi95 = np.quantile(errors[best], [0.025, 0.975])
    denominator = float(np.abs(test_y).sum())
    scale = float(np.abs(values[:-horizon][7:] - values[:-horizon][:-7]).mean())
    mae = float(mean_absolute_error(test_y, test_pred))
    rows = [
        {
            "date": str((series.index[-1] + pd.Timedelta(days=i + 1)).date()),
            "prediction": float(p),
            "lower80": float(p + lo80),
            "upper80": float(p + hi80),
            "lower95": float(p + lo95),
            "upper95": float(p + hi95),
        }
        for i, p in enumerate(future)
    ]
    metrics = {
        "mae": mae,
        "rmse": float(np.sqrt(np.mean((test_y - test_pred) ** 2))),
        "wape": float(np.abs(test_y - test_pred).sum() / denominator) if denominator else None,
        "mase": mae / scale if scale else None,
        "coverage80": float(np.mean((test_y >= test_pred + lo80) & (test_y <= test_pred + hi80))),
        "coverage95": float(np.mean((test_y >= test_pred + lo95) & (test_y <= test_pred + hi95))),
    }
    tracking = track(
        "forecast",
        dataset["dataset_version"],
        {"selected_model": best, "horizon": horizon, "validation_folds": 3},
        metrics,
        {
            "validation_mae": scores,
            "test_period": [str(series.index[-horizon]), str(series.index[-1])],
            "lineage": lineage,
        },
        enabled=settings.execution_backend != "vercel_workflow",
    )
    return {
        "kind": "forecast",
        "currency": "AED",
        "horizon": horizon,
        "selected_model": best,
        "validation_mae": scores,
        "candidate_failures": failures,
        "test_metrics": metrics,
        "tracking": tracking,
        "forecast": rows,
        "history": [
            {"date": str(i.date()), "revenue": float(v)} for i, v in series.iloc[-90:].items()
        ],
        "validation_folds": 3,
        "test_period": [str(series.index[-horizon].date()), str(series.index[-1].date())],
        "checks": {
            "chronological_validation": True,
            "baseline_compared": True,
            "finite_predictions": bool(np.isfinite(future).all()),
        },
        "lineage": [lineage],
        "limitations": [
            "Synthetic data; predictive intervals use pooled earlier backtest residuals and may miss regime shifts.",
            "Negative net-sales forecasts/intervals are retained because refunds can exceed daily sales.",
            "Training is bounded local CPU work, not a verified Render Free workload.",
        ],
    }


FEATURES = ["recency", "frequency", "monetary", "late_deliveries", "complaints"]


def customer_cohort(
    settings: Settings, dataset: dict, cutoff: date, country: str | None = None, label: bool = True
) -> tuple[pd.DataFrame, dict]:
    # Every source event is bounded by its own availability timestamp, not the dataset end.
    query = """SELECT c.customer_id,c.country_code,
      EXTRACT(DAY FROM (%(cutoff)s::timestamp-max(o.completed_at))) AS recency,
      count(DISTINCT o.order_id) AS frequency,
      coalesce(sum(i.amount*fx.aed_per_unit),0) AS monetary
      FROM business.customers c JOIN business.orders o USING(dataset_version,customer_id)
      JOIN (SELECT dataset_version,order_id,sum(quantity*unit_price-discount_amount) AS amount
            FROM business.order_items GROUP BY dataset_version,order_id) i USING(dataset_version,order_id)
      JOIN business.fx_rates fx ON fx.dataset_version=o.dataset_version AND fx.date=o.completed_at::date
        AND fx.currency_code=o.currency_code
      WHERE c.dataset_version=%(dataset_version)s AND o.status='completed'
        AND o.completed_at>=%(start)s AND o.completed_at<%(cutoff)s
        AND (%(country)s::text IS NULL OR c.country_code=%(country)s)
      GROUP BY c.customer_id,c.country_code"""
    params = {
        "dataset_version": dataset["dataset_version"],
        "cutoff": cutoff,
        "start": cutoff - timedelta(days=180),
        "country": country,
    }
    rows, lineage = execute_sql(settings, query, params)
    frame = pd.DataFrame(rows)
    if frame.empty:
        raise ValueError("No eligible customers in observation window")
    frame["customer_id"] = frame["customer_id"].astype(str)
    frame[FEATURES[:3]] = frame[FEATURES[:3]].astype(float)
    tickets, ticket_lineage = execute_sql(
        settings,
        """SELECT customer_id,count(*) AS n FROM business.support_tickets
        WHERE dataset_version=%(dataset_version)s AND opened_at>=%(start)s AND opened_at<%(cutoff)s GROUP BY customer_id""",
        params,
    )
    late, late_lineage = execute_sql(
        settings,
        """SELECT o.customer_id,count(*) AS n FROM business.shipments s
        JOIN business.orders o USING(dataset_version,order_id) WHERE o.dataset_version=%(dataset_version)s
        AND s.delivered_at>=%(start)s AND s.delivered_at<%(cutoff)s AND s.delivered_at>s.promised_at GROUP BY o.customer_id""",
        params,
    )
    frame["complaints"] = (
        frame["customer_id"].map({str(r["customer_id"]): r["n"] for r in tickets}).fillna(0)
    )
    frame["late_deliveries"] = (
        frame["customer_id"].map({str(r["customer_id"]): r["n"] for r in late}).fillna(0)
    )
    if label:
        if cutoff + timedelta(days=90) > date.fromisoformat(dataset["end_date"]):
            raise ValueError("Label has not matured")
        future, _ = execute_sql(
            settings,
            """SELECT DISTINCT customer_id FROM business.orders WHERE dataset_version=%(dataset_version)s
            AND status='completed' AND completed_at>=%(cutoff)s AND completed_at<%(label_end)s""",
            {**params, "label_end": cutoff + timedelta(days=90)},
        )
        bought = {str(r["customer_id"]) for r in future}
        frame["inactive"] = ~frame["customer_id"].isin(bought)
    return frame, {
        "cutoff": str(cutoff),
        "observation_days": 180,
        "label_days": 90,
        "queries": [lineage, ticket_lineage, late_lineage],
    }


def customer_intelligence(
    settings: Settings, dataset: dict, country: str | None = None, model_dir: Path | None = None
) -> dict:
    end = date.fromisoformat(dataset["end_date"])
    cutoffs = [end - timedelta(days=360), end - timedelta(days=240), end - timedelta(days=120)]
    cohorts = [customer_cohort(settings, dataset, c, country) for c in cutoffs]
    train, val, test = [c[0] for c in cohorts]
    if any(len(f) < 30 or f["inactive"].nunique() != 2 for f in [train, val, test]):
        raise ValueError("Insufficient class support for honest temporal model evaluation")
    candidates = {
        "prevalence": DummyClassifier(strategy="prior"),
        "logistic_regression": make_pipeline(
            StandardScaler(),
            LogisticRegression(max_iter=500, class_weight="balanced", random_state=42),
        ),
        "random_forest": RandomForestClassifier(
            n_estimators=60,
            max_depth=5,
            min_samples_leaf=8,
            class_weight="balanced",
            random_state=42,
            n_jobs=1,
        ),
    }
    scores = {}
    with threadpool_limits(limits=1):
        for name, model in candidates.items():
            model.fit(train[FEATURES], train["inactive"].astype(int))
            scores[name] = float(
                average_precision_score(val["inactive"], model.predict_proba(val[FEATURES])[:, 1])
            )
        best = max(scores, key=scores.__getitem__)
        model = candidates[best]
        # Fit calibration using validation only; final test remains untouched.
        calibrator = LogisticRegression(random_state=42).fit(
            model.predict_proba(val[FEATURES])[:, 1].reshape(-1, 1), val["inactive"].astype(int)
        )
        probabilities = calibrator.predict_proba(
            model.predict_proba(test[FEATURES])[:, 1].reshape(-1, 1)
        )[:, 1]
        current, current_lineage = customer_cohort(
            settings, dataset, end + timedelta(days=1), country, label=False
        )
        current["inactivity_probability"] = calibrator.predict_proba(
            model.predict_proba(current[FEATURES])[:, 1].reshape(-1, 1)
        )[:, 1]
    y = test["inactive"].astype(int)
    predicted = probabilities >= 0.5
    metrics = {
        "pr_auc": float(average_precision_score(y, probabilities)),
        "roc_auc": float(roc_auc_score(y, probabilities)),
        "precision": float(precision_score(y, predicted, zero_division=0)),
        "recall": float(recall_score(y, predicted, zero_division=0)),
        "f1": float(f1_score(y, predicted, zero_division=0)),
        "brier": float(brier_score_loss(y, probabilities)),
        "prevalence": float(y.mean()),
        "test_customers": len(test),
        "threshold": 0.5,
    }
    current["priority"] = current["inactivity_probability"] * current["monetary"]
    top = current.sort_values("priority", ascending=False).head(10)
    explanation = []
    if best == "random_forest":
        explanation = [
            {"feature": f, "importance": float(v), "method": "impurity_importance"}
            for f, v in zip(FEATURES, model.feature_importances_, strict=True)
        ]
    elif best == "logistic_regression":
        explanation = [
            {"feature": f, "importance": float(v), "method": "standardized_logistic_coefficient"}
            for f, v in zip(FEATURES, model[-1].coef_[0], strict=True)
        ]
    shap_summary: dict = {
        "status": "not_applicable",
        "reason": "Prevalence baseline has no feature effects",
    }
    if best in {"logistic_regression", "random_forest"}:
        try:
            import shap

            if best == "logistic_regression":
                background = model[0].transform(train[FEATURES].head(100))
                values = shap.LinearExplainer(model[-1], background)(
                    model[0].transform(test[FEATURES].head(64))
                ).values
            else:
                values = shap.TreeExplainer(model)(test[FEATURES].head(64)).values
                if values.ndim == 3:
                    values = values[:, :, 1]
            shap_summary = {
                "status": "executed",
                "sample_size": min(64, len(test)),
                "scope": "Uncalibrated base-model score; associations, not causal effects",
                "mean_absolute_shap": {
                    f: float(v) for f, v in zip(FEATURES, np.abs(values).mean(axis=0), strict=True)
                },
            }
        except ImportError:
            shap_summary = {
                "status": "not_executed",
                "reason": "Optional SHAP dependency is not installed",
            }
    if model_dir:
        model_dir.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {
                "model": model,
                "calibrator": calibrator,
                "features": FEATURES,
                "dataset_version": dataset["dataset_version"],
                "cutoffs": [str(c) for c in cutoffs],
            },
            model_dir / "inactivity.joblib",
        )
    tracking = track(
        "inactivity",
        dataset["dataset_version"],
        {"selected_model": best, "observation_days": 180, "label_days": 90},
        metrics,
        {
            "cutoffs": [str(c) for c in cutoffs],
            "validation_pr_auc": scores,
            "features": FEATURES,
            "shap": shap_summary,
        },
        model_dir / "inactivity.joblib" if model_dir else None,
        enabled=settings.execution_backend != "vercel_workflow",
    )
    return {
        "kind": "customers",
        "selected_model": best,
        "validation_pr_auc": scores,
        "test_metrics": metrics,
        "tracking": tracking,
        "shap": shap_summary,
        "eligible_customers": len(current),
        "top_customers": top[
            ["customer_id", "country_code", *FEATURES, "inactivity_probability", "priority"]
        ].to_dict("records"),
        "risk_leaders": current.sort_values(
            ["inactivity_probability", "customer_id"], ascending=[False, True]
        )
        .head(3)[["customer_id", "country_code", "inactivity_probability"]]
        .to_dict("records"),
        "feature_explanations": explanation,
        "cutoffs": [str(c) for c in cutoffs],
        "purge_days": 90,
        "checks": {
            "matured_labels": True,
            "purged_temporal_split": all(
                (b - a).days >= 90 for a, b in zip(cutoffs, cutoffs[1:], strict=False)
            ),
            "baseline_compared": True,
        },
        "lineage": [c[1] for c in cohorts] + [current_lineage],
        "limitations": [
            "Inactivity means no completed purchase over 90 days; this is not subscription churn.",
            "Priority is calibrated risk times historical AED-normalized purchase value; it is a heuristic.",
            "A customer-disjoint holdout is not implemented yet; temporal test cohorts can contain previously observed customers.",
            "Explanations are associations; no retention-treatment uplift has been measured.",
        ],
    }
