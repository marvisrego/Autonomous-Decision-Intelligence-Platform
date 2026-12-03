"""Independent, reproducible evaluation; never imported by analytical model tools.

Forecast fits require a separate explicit CLI flag. This module does not read the
hidden scenario oracle, alter the business dataset, or call NVIDIA.
"""

import hashlib
import importlib.metadata
import json
import math
import platform
import subprocess
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from aegis.analytics import daily_series
from aegis.config import Settings
from aegis.database import active_dataset
from aegis.predictive import FEATURES, customer_cohort, forecast_values


def manifest(dataset: dict) -> dict:
    root = Path(__file__).resolve().parents[3]
    revision = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.strip()
    # A working-tree run is identified by its actual bytes, never attributed to
    # HEAD alone. Restrict status to executable inputs so writing this report
    # does not itself invalidate the source snapshot.
    source_specs = ["backend/src/aegis", "requirements", "pyproject.toml"]
    # Include tracked-but-deleted inputs as well as new, nonignored files.
    # Enumerating only existing files could incorrectly attribute a deletion
    # run to the committed implementation.
    source_names = subprocess.run(
        [
            "git",
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
            "--",
            *source_specs,
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    relative_paths = sorted(set(source_names.rstrip("\0").split("\0")) - {""})
    changed = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all", "--", *source_specs],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return {
        "created_at": datetime.now(UTC).isoformat(),
        "source_commit": None if changed else revision,
        "git_head_commit": revision,
        "source_worktree_dirty": bool(changed),
        "source_worktree_changes": changed.splitlines(),
        "source_sha256": {
            name: hashlib.sha256((root / name).read_bytes()).hexdigest()
            if (root / name).is_file()
            else None
            for name in relative_paths
        },
        "dataset_version": str(dataset["dataset_version"]),
        "dataset_end": dataset["end_date"],
        "dataset_seed": dataset.get("manifest", {}).get("seed"),
        "dataset_profile": dataset.get("profile"),
        "evaluation_seed": 42,
        "execution_type": "local_statistical_models",
        "python": platform.python_version(),
        "platform": platform.system(),
        "packages": {
            name: importlib.metadata.version(name)
            for name in ["numpy", "pandas", "scikit-learn", "statsmodels"]
        },
        "implementation_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "lockfile_sha256": hashlib.sha256(
            (root / "requirements/local.lock").read_bytes()
        ).hexdigest(),
        "data": "synthetic",
        "nvidia_calls": 0,
    }


def customer_bucket(customer_id: str) -> str:
    value = (
        int.from_bytes(hashlib.sha256(("42/" + customer_id).encode()).digest()[:8], "big") / 2**64
    )
    return (
        "train"
        if value < 0.55
        else "selection"
        if value < 0.70
        else "calibration"
        if value < 0.85
        else "test"
    )


def split_cohorts(frames: list[pd.DataFrame], protocol: str) -> list[pd.DataFrame]:
    if protocol not in {"temporal", "customer_disjoint"} or len(frames) != 4:
        raise ValueError("EVALUATION_PROTOCOL_INVALID")
    for frame in frames:
        if (
            frame.customer_id.isna().any()
            or not frame.customer_id.map(lambda value: isinstance(value, str) and bool(value)).all()
        ):
            raise ValueError("EVALUATION_CUSTOMER_ID_INVALID")
        if frame.customer_id.duplicated().any():
            raise ValueError("EVALUATION_DUPLICATE_CUSTOMER")
        if not frame.inactive.isin([0, 1]).all():
            raise ValueError("EVALUATION_LABELS_INVALID")
    stages = ["train", "selection", "calibration", "test"]
    result = [
        f.copy()
        if protocol == "temporal"
        else f.loc[f.customer_id.map(customer_bucket) == stage].copy()
        for f, stage in zip(frames, stages, strict=True)
    ]
    # The bootstrap's unit is a customer at one cutoff. Duplicate IDs would
    # silently count repeated observations as independent samples.
    if any(f.customer_id.duplicated().any() for f in result):
        raise ValueError("EVALUATION_DUPLICATE_CUSTOMER")
    if any(len(f) < 30 or f.inactive.nunique() != 2 for f in result):
        raise ValueError("EVALUATION_CLASS_SUPPORT_INSUFFICIENT")
    if protocol == "customer_disjoint":
        ids = [set(f.customer_id) for f in result]
        if any(ids[i] & ids[j] for i in range(4) for j in range(i + 1, 4)):
            raise ValueError("EVALUATION_CUSTOMER_LEAKAGE")
    return result


def calibration_bins(y: np.ndarray, probabilities: np.ndarray) -> tuple[list[dict], float]:
    bins, ece = [], 0.0
    for i in range(10):
        mask = (probabilities >= i / 10) & (
            (probabilities <= 1) if i == 9 else (probabilities < (i + 1) / 10)
        )
        n = int(mask.sum())
        predicted = float(probabilities[mask].mean()) if n else None
        observed = float(y[mask].mean()) if n else None
        if n:
            assert predicted is not None and observed is not None
            ece += n / len(y) * abs(predicted - observed)
        bins.append(
            {
                "lower": i / 10,
                "upper": (i + 1) / 10,
                "count": n,
                "mean_probability": predicted,
                "observed_rate": observed,
            }
        )
    return bins, float(ece)


def classification_metrics(
    y: np.ndarray, probabilities: np.ndarray, threshold: float = 0.5
) -> dict:
    if (
        len(y) != len(probabilities)
        or not len(y)
        or y.ndim != 1
        or probabilities.ndim != 1
        or not np.isin(y, [0, 1]).all()
        or not np.isfinite(threshold)
        or not 0 <= threshold <= 1
        or not np.isfinite(probabilities).all()
        or ((probabilities < 0) | (probabilities > 1)).any()
    ):
        raise ValueError("EVALUATION_PREDICTIONS_INVALID")
    prediction = probabilities >= threshold
    bins, ece = calibration_bins(y, probabilities)
    k = max(1, math.ceil(len(y) * 0.1))
    boundary = np.sort(probabilities)[-k]
    above = probabilities > boundary
    tied = probabilities == boundary
    remaining = k - int(above.sum())
    tied_positives = int(y[tied].sum())
    # Expected precision under a uniform random tie-break avoids an arbitrary
    # database/customer-ID order making constant-risk baselines appear useful.
    top_positive_expectation = float(y[above].sum()) + remaining * float(y[tied].mean())
    return {
        "samples": len(y),
        "positives": int(y.sum()),
        "prevalence": float(y.mean()),
        "pr_auc": float(average_precision_score(y, probabilities))
        if len(np.unique(y)) == 2
        else None,
        "roc_auc": float(roc_auc_score(y, probabilities)) if len(np.unique(y)) == 2 else None,
        "precision": float(precision_score(y, prediction, zero_division=0)),
        "recall": float(recall_score(y, prediction, zero_division=0)),
        "f1": float(f1_score(y, prediction, zero_division=0)),
        "threshold": threshold,
        "brier": float(brier_score_loss(y, probabilities)),
        "ece_10_equal_width": ece,
        "calibration_bins": bins,
        "top_10_percent_count": k,
        "top_10_percent_precision": top_positive_expectation / k,
        "top_k_tie_method": "expected precision under uniform random boundary tie-breaking",
        "top_k_boundary_ties": int(tied.sum()),
        "top_k_precision_tie_range": [
            (int(y[above].sum()) + max(0, remaining - int(tied.sum()) + tied_positives)) / k,
            (int(y[above].sum()) + min(remaining, tied_positives)) / k,
        ],
    }


def select_threshold(y: np.ndarray, probabilities: np.ndarray) -> float:
    """Maximize selection-cohort F1; prefer the higher threshold in a tie."""
    classification_metrics(y, probabilities)
    thresholds = np.unique(np.concatenate(([0.0, 0.5, 1.0], probabilities)))
    return float(
        max(thresholds, key=lambda t: (f1_score(y, probabilities >= t, zero_division=0), t))
    )


def bootstrap_metrics(
    y: np.ndarray,
    probabilities: np.ndarray,
    draws: int = 1000,
    baseline: np.ndarray | None = None,
    *,
    customer_ids: np.ndarray | None = None,
) -> dict:
    classification_metrics(y, probabilities)
    if not isinstance(draws, int) or isinstance(draws, bool) or draws < 1:
        raise ValueError("EVALUATION_BOOTSTRAP_DRAWS_INVALID")
    if customer_ids is not None:
        if customer_ids.ndim != 1 or len(customer_ids) != len(y) or pd.isna(customer_ids).any():
            raise ValueError("EVALUATION_CUSTOMER_ID_INVALID")
        if len(pd.unique(customer_ids)) != len(customer_ids):
            raise ValueError("EVALUATION_DUPLICATE_CUSTOMER")
    if baseline is not None:
        classification_metrics(y, baseline)
    rng = np.random.default_rng(42)
    values: dict[str, list[float]] = {name: [] for name in ["roc_auc", "pr_auc", "brier"]}
    differences: dict[str, list[float]] = {name: [] for name in values}
    for _ in range(draws):
        idx = rng.integers(0, len(y), len(y))
        metrics = {"brier": float(brier_score_loss(y[idx], probabilities[idx]))}
        if len(np.unique(y[idx])) == 2:
            metrics.update(
                roc_auc=float(roc_auc_score(y[idx], probabilities[idx])),
                pr_auc=float(average_precision_score(y[idx], probabilities[idx])),
            )
        for name, value in metrics.items():
            values[name].append(value)
            if baseline is not None:
                baseline_value = {
                    "brier": brier_score_loss,
                    "roc_auc": roc_auc_score,
                    "pr_auc": average_precision_score,
                }[name](y[idx], baseline[idx])
                # Positive differences consistently mean model improvement.
                differences[name].append(
                    float(baseline_value - value if name == "brier" else value - baseline_value)
                )
    return {
        "method": "percentile customer-row bootstrap at one held-out cutoff; conditional on fitted models and this synthetic dataset, assuming customers independent",
        "draws": draws,
        "sampling_unit": "one row per customer at one cutoff",
        "customer_ids_verified_unique": customer_ids is not None,
        "usable_draws": len(values["brier"]),
        "usable_draws_by_metric": {name: len(samples) for name, samples in values.items()},
        "intervals_95": {
            name: [float(v) for v in np.quantile(samples, [0.025, 0.975])] if samples else None
            for name, samples in values.items()
        },
        "paired_improvement_over_calibrated_prevalence_95": {
            name: [float(v) for v in np.quantile(samples, [0.025, 0.975])] if samples else None
            for name, samples in differences.items()
        }
        if baseline is not None
        else None,
    }


def customer_evaluation(settings: Settings, dataset: dict) -> dict:
    end = date.fromisoformat(dataset["end_date"])
    cutoffs = [end - timedelta(days=n) for n in [480, 360, 240, 120]]
    if (
        not all(a + timedelta(days=90) <= b for a, b in zip(cutoffs, cutoffs[1:], strict=False))
        or cutoffs[-1] + timedelta(days=90) > end
    ):
        raise ValueError("EVALUATION_LABEL_WINDOWS_INVALID")
    cohorts = [customer_cohort(settings, dataset, cutoff) for cutoff in cutoffs]
    frames = [c[0].sort_values("customer_id").reset_index(drop=True) for c in cohorts]
    output: dict[str, dict] = {}
    for protocol in ["temporal", "customer_disjoint"]:
        try:
            train, selection, calibration, test = split_cohorts(frames, protocol)
        except ValueError as exc:
            output[protocol] = {"status": "unavailable", "reason": str(exc)}
            continue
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
        scores, results, calibrated, thresholds = {}, {}, {}, {}
        y = test.inactive.to_numpy(dtype=int)
        for name, model in candidates.items():
            with threadpool_limits(limits=1):
                model.fit(train[FEATURES], train.inactive.astype(int))
                scores[name] = float(
                    average_precision_score(
                        selection.inactive, model.predict_proba(selection[FEATURES])[:, 1]
                    )
                )
                raw_cal = np.clip(model.predict_proba(calibration[FEATURES])[:, 1], 1e-6, 1 - 1e-6)
                sigmoid = LogisticRegression(random_state=42).fit(
                    np.log(raw_cal / (1 - raw_cal)).reshape(-1, 1), calibration.inactive.astype(int)
                )
                raw = np.clip(model.predict_proba(test[FEATURES])[:, 1], 1e-6, 1 - 1e-6)
                probabilities = sigmoid.predict_proba(np.log(raw / (1 - raw)).reshape(-1, 1))[:, 1]
                raw_selection = np.clip(
                    model.predict_proba(selection[FEATURES])[:, 1], 1e-6, 1 - 1e-6
                )
                selection_probabilities = sigmoid.predict_proba(
                    np.log(raw_selection / (1 - raw_selection)).reshape(-1, 1)
                )[:, 1]
                thresholds[name] = select_threshold(
                    selection.inactive.to_numpy(dtype=int), selection_probabilities
                )
            calibrated[name] = probabilities
            results[name] = {
                "raw": classification_metrics(y, raw),
                "calibrated": classification_metrics(y, probabilities, thresholds[name]),
                "calibration_method": "Platt sigmoid fit on separate calibration cohort only",
                "threshold_method": "maximum selection-cohort F1 after fixed calibration; higher threshold breaks ties",
            }
        selected = max(scores, key=scores.__getitem__)
        stages = [train, selection, calibration, test]
        ids = [set(f.customer_id) for f in stages]
        overlaps = {f"{i}_{j}": len(ids[i] & ids[j]) for i in range(4) for j in range(i + 1, 4)}
        slices = {}
        for country in sorted(test.country_code.unique()):
            mask = test.country_code.to_numpy() == country
            slices[country] = (
                classification_metrics(y[mask], calibrated[selected][mask], thresholds[selected])
                if mask.sum() >= 25 and len(np.unique(y[mask])) == 2
                else {"status": "insufficient_support", "samples": int(mask.sum())}
            )
        output[protocol] = {
            "status": "completed",
            "selected_model": selected,
            "selection_pr_auc": scores,
            "selection_metric": "raw model average precision before separate calibration",
            "decision_thresholds": thresholds,
            "majority_baseline": classification_metrics(
                y, np.repeat(float(train.inactive.mean() >= 0.5), len(y))
            ),
            "stages": dict(
                zip(
                    ["train", "selection", "calibration", "test"],
                    [len(f) for f in stages],
                    strict=True,
                )
            ),
            "cross_stage_customer_overlap": overlaps,
            "candidates": results,
            "country_slices": slices,
            "selected_model_uncertainty": bootstrap_metrics(
                y,
                calibrated[selected],
                baseline=calibrated["prevalence"],
                customer_ids=test.customer_id.to_numpy(),
            ),
            "checks": {
                "selection_before_calibration": True,
                "test_not_used_for_selection_or_calibration": True,
                "threshold_selected_without_test": True,
                "matured_labels": cutoffs[-1] + timedelta(days=90) <= end,
                "nonoverlapping_label_windows": True,
                "customer_disjoint": not any(overlaps.values()),
            },
        }
    return {
        "cutoffs": [str(c) for c in cutoffs],
        "observation_days": 180,
        "label_days": 90,
        "protocols": output,
        "lineage": [c[1] for c in cohorts],
        "limitations": [
            "One synthetic seed and one held-out cutoff; no business or causal uplift is established.",
            "Temporal and disjoint protocols have different training/test populations and sample sizes; their differences are not a controlled causal estimate of overlap effects.",
            "Customer-disjoint country slices may lack support. Decision thresholds use selection data; top-k precision averages uniformly over boundary ties.",
            "Bootstrap intervals condition on the fitted models and one test cutoff; they do not capture training, seed, model-selection or shared-country/time uncertainty.",
            "Calibration can change model ranking; model identity is selected by raw validation average precision, with calibrated test performance reported separately.",
            "XGBoost, multiple dataset seeds and repeated outer test cutoffs are not evaluated; these results do not complete the full planned customer benchmark.",
            "These are separate evaluation fits with a dedicated calibration cohort; existing application training is not silently replaced.",
        ],
    }


def forecast_metrics(
    target: np.ndarray,
    prediction: np.ndarray,
    training: np.ndarray,
    residuals: np.ndarray | None = None,
) -> dict:
    if (
        len(target) != len(prediction)
        or not len(target)
        or not all(np.isfinite(v).all() for v in [target, prediction, training])
    ):
        raise ValueError("EVALUATION_FORECAST_INVALID")
    errors = target - prediction
    mae = float(np.abs(errors).mean())
    denominator = float(np.abs(target).sum())
    scale = float(np.abs(training[7:] - training[:-7]).mean()) if len(training) > 7 else 0.0
    result = {
        "samples": len(target),
        "mae": mae,
        "rmse": float(np.sqrt(np.mean(errors**2))),
        "wape": float(np.abs(errors).sum() / denominator) if denominator else None,
        "mase": mae / scale if scale else None,
    }
    if residuals is not None:
        if not len(residuals) or not np.isfinite(residuals).all():
            raise ValueError("EVALUATION_INTERVAL_RESIDUALS_INVALID")
        for level, tail in [(80, 0.1), (95, 0.025)]:
            lower, upper = np.quantile(residuals, [tail, 1 - tail])
            result[f"coverage{level}"] = float(np.mean((errors >= lower) & (errors <= upper)))
            result[f"average_width{level}"] = float(upper - lower)
    return result


def forecasting(settings: Settings, dataset: dict, horizon: int, country: str | None) -> dict:
    """Prepared independent matrix case. Called only after explicit forecast opt-in."""
    series, lineage = daily_series(settings, dataset, country)
    values = series.to_numpy(dtype=float)
    if horizon not in [30, 60, 90] or len(values) < 365 + 4 * horizon:
        raise ValueError("EVALUATION_FORECAST_HISTORY_INSUFFICIENT")
    expected = pd.date_range(series.index.min(), series.index.max(), freq="D")
    if not series.index.equals(expected) or not np.isfinite(values).all():
        raise ValueError("EVALUATION_FORECAST_CALENDAR_INVALID")
    methods = ["naive", "seasonal_naive", "exponential_smoothing", "random_forest"]
    results: dict[str, dict[str, Any]] = {}
    failures: dict[str, dict[str, str]] = {}
    scores: dict[str, float] = {}
    for method in methods:
        residuals: list[float] = []
        folds: list[dict[str, Any]] = []
        try:
            with threadpool_limits(limits=1):
                for origin in [len(values) - i * horizon for i in [4, 3, 2]]:
                    training, target = values[:origin], values[origin : origin + horizon]
                    prediction = forecast_values(training, horizon, method)
                    metrics = forecast_metrics(target, prediction, training)
                    residuals.extend((target - prediction).tolist())
                    folds.append(
                        {
                            "training_end": str(series.index[origin - 1].date()),
                            "target_period": [
                                str(series.index[origin].date()),
                                str(series.index[origin + horizon - 1].date()),
                            ],
                            "metrics": metrics,
                        }
                    )
            scores[method] = float(np.mean([f["metrics"]["mae"] for f in folds]))
            results[method] = {"validation_folds": folds, "test_metrics": None}
            results[method]["interval_residuals"] = residuals
        except (ValueError, np.linalg.LinAlgError) as exc:
            failures[method] = {
                "status": "failed",
                "phase": "validation",
                "error_type": type(exc).__name__,
            }
    if not scores:
        raise ValueError("EVALUATION_FORECAST_ALL_CANDIDATES_FAILED")
    # Freeze selection before touching final-test predictions, including their
    # availability. A selected model's test failure must never select a runner-up.
    selected = min(scores, key=scores.__getitem__)
    for method, result in results.items():
        residuals_array = np.asarray(result.pop("interval_residuals"))
        try:
            with threadpool_limits(limits=1):
                prediction = forecast_values(values[:-horizon], horizon, method)
                result["test_metrics"] = forecast_metrics(
                    values[-horizon:], prediction, values[:-horizon], residuals_array
                )
            result["test_status"] = "completed"
        except (ValueError, np.linalg.LinAlgError) as exc:
            result["test_status"] = "failed"
            failures[method] = {
                "status": "failed",
                "phase": "test",
                "error_type": type(exc).__name__,
            }
    return {
        "selected_model": selected,
        "validation_mae": scores,
        "test_metrics": results[selected]["test_metrics"],
        "test_status": results[selected]["test_status"],
        "test_period": [str(series.index[-horizon].date()), str(series.index[-1].date())],
        "validation_folds": 3,
        "candidate_failures": failures,
        "candidate_results": results,
        "aggregation": "daily net sales in AED",
        "interval_method": "pooled signed residual quantiles from three earlier, nonoverlapping validation folds",
        "lineage": [lineage],
        "limitations": [
            "One synthetic dataset and one final held-out horizon; horizon/region cases overlap and are not independent trials.",
            "Interval calibration pools prior residuals without a stationarity guarantee; coverage and width are measured on final test only.",
            "Aggregate and country series only; category slices, SARIMA and XGBoost are not evaluated.",
            "The validated synthetic ledger treats absent calendar dates as zero transactions; missing extraction is not independently inferred.",
        ],
    }


def forecast_matrix() -> list[dict]:
    return [
        {
            "country": country,
            "horizon": horizon,
            "status": "awaiting_owner_start",
            "candidates": ["naive", "seasonal_naive", "exponential_smoothing", "random_forest"],
            "planned_metrics": [
                "mae",
                "rmse",
                "wape",
                "mase",
                "coverage80",
                "coverage95",
                "average_width80",
                "average_width95",
            ],
        }
        for country in [None, "AE", "SA", "GB"]
        for horizon in [30, 60, 90]
    ]


def run(settings: Settings, *, run_forecasts: bool = False, section: str = "all") -> dict:
    if section not in {"all", "customers", "forecasts"}:
        raise ValueError("EVALUATION_SECTION_INVALID")
    if section == "forecasts" and not run_forecasts:
        raise ValueError("EVALUATION_FORECAST_OPT_IN_REQUIRED")
    if section == "customers" and run_forecasts:
        raise ValueError("EVALUATION_SECTION_FLAG_CONFLICT")
    dataset = active_dataset(settings)
    started = time.perf_counter()
    report: dict[str, Any] = {
        "manifest": manifest(dataset),
        "customers": customer_evaluation(settings, dataset)
        if section != "forecasts"
        else {"status": "not_requested"},
        "forecasts": forecast_matrix(),
    }
    if run_forecasts:
        for case in report["forecasts"]:
            result = forecasting(settings, dataset, case["horizon"], case["country"])
            case.update(status="completed", **result)
    report["wall_seconds"] = time.perf_counter() - started
    return report


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--section", choices=["all", "customers", "forecasts"], default="all")
    parser.add_argument(
        "--run-forecasts",
        action="store_true",
        help="Start the owner-approved forecasting model matrix; omitted by default",
    )
    args = parser.parse_args()
    if args.section == "forecasts" and not args.run_forecasts:
        parser.error("--section forecasts requires --run-forecasts")
    if args.section == "customers" and args.run_forecasts:
        parser.error("--section customers conflicts with --run-forecasts")
    try:
        result = run(
            Settings.from_profile("local"), run_forecasts=args.run_forecasts, section=args.section
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, indent=2, default=str, allow_nan=False) + "\n", encoding="utf-8"
        )
    except Exception as exc:
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        raise SystemExit(1) from None
    print(
        json.dumps(
            {
                "status": "completed",
                "output": str(args.output),
                "forecast_fits_started": args.run_forecasts,
                "nvidia_calls": 0,
            }
        )
    )


if __name__ == "__main__":
    main()
