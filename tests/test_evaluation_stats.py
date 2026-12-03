from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from aegis import evaluation_stats as stats


def test_customer_assignment_is_stable_and_all_four_stages_are_disjoint():
    ids = [f"customer-{i}" for i in range(1000)]
    frame = pd.DataFrame({"customer_id": ids, "inactive": [i % 2 for i in range(1000)]})
    first = stats.split_cohorts([frame] * 4, "customer_disjoint")
    second = stats.split_cohorts([frame] * 4, "customer_disjoint")
    for a, b in zip(first, second, strict=True):
        assert a.equals(b)
    groups = [set(f.customer_id) for f in first]
    assert not any(groups[i] & groups[j] for i in range(4) for j in range(i + 1, 4))
    assert set.union(*groups) == set(ids)


def test_insufficient_disjoint_classes_are_disclosed_instead_of_fabricating_metrics():
    frame = pd.DataFrame(
        {"customer_id": [f"customer-{i}" for i in range(1000)], "inactive": [0] * 1000}
    )
    with pytest.raises(ValueError, match="CLASS_SUPPORT_INSUFFICIENT"):
        stats.split_cohorts([frame] * 4, "customer_disjoint")


def test_calibration_metrics_handle_empty_bins_and_probabilities_on_boundaries():
    y = np.array([0, 0, 1, 1])
    result = stats.classification_metrics(y, np.array([0.0, 0.1, 0.9, 1.0]))
    assert sum(b["count"] for b in result["calibration_bins"]) == 4
    assert result["roc_auc"] == 1
    assert result["ece_10_equal_width"] == pytest.approx(0.05)
    assert any(b["observed_rate"] is None for b in result["calibration_bins"])
    with pytest.raises(ValueError, match="PREDICTIONS_INVALID"):
        stats.classification_metrics(y, np.array([0.0, 0.1, 0.9, float("nan")]))


def test_forecast_training_requires_explicit_opt_in(monkeypatch):
    monkeypatch.setattr(stats, "active_dataset", lambda _: {})
    monkeypatch.setattr(stats, "manifest", lambda _: {})
    monkeypatch.setattr(stats, "customer_evaluation", lambda *_: {})
    monkeypatch.setattr(
        stats, "forecasting", lambda *_: pytest.fail("Forecast training was not approved")
    )
    result = stats.run(object())
    assert len(result["forecasts"]) == 12
    assert {r["status"] for r in result["forecasts"]} == {"awaiting_owner_start"}


@pytest.mark.parametrize("protocol", ["temporal", "customer_disjoint"])
def test_duplicate_customers_are_rejected_before_splitting(protocol):
    frame = pd.DataFrame({"customer_id": ["one"] * 40, "inactive": [0, 1] * 20})
    with pytest.raises(ValueError, match="DUPLICATE_CUSTOMER"):
        stats.split_cohorts([frame] * 4, protocol)


@pytest.mark.parametrize("bad_id", [None, 1, ""])
def test_invalid_customer_identity_cannot_silently_drop_out_of_assignment(bad_id):
    frame = pd.DataFrame({"customer_id": [bad_id], "inactive": [0]})
    with pytest.raises(ValueError, match="CUSTOMER_ID_INVALID"):
        stats.split_cohorts([frame] * 4, "customer_disjoint")


def test_top_k_precision_averages_boundary_ties_and_is_permutation_invariant():
    y = np.array([1, 1] + [0] * 18)
    probability = np.repeat(0.5, 20)
    result = stats.classification_metrics(y, probability)
    reordered = stats.classification_metrics(y[::-1], probability)
    assert result["top_10_percent_count"] == 2
    assert result["top_10_percent_precision"] == pytest.approx(0.1)
    assert result["top_10_percent_precision"] == reordered["top_10_percent_precision"]
    assert result["top_k_precision_tie_range"] == [0, 1]
    # One certain positive above a boundary containing one positive and two negatives.
    probability = np.array([0.9, 0.8, 0.8, 0.8] + [0.1] * 16)
    result = stats.classification_metrics(y, probability)
    assert result["top_10_percent_precision"] == pytest.approx(2 / 3)
    assert result["top_k_precision_tie_range"] == [0.5, 1]


def test_threshold_maximizes_selection_f1_with_predeclared_tie_break():
    assert stats.select_threshold(np.array([1, 0]), np.array([0.7, 0.2])) == 0.7
    assert stats.select_threshold(np.array([0, 0]), np.array([0.7, 0.2])) == 1.0
    with pytest.raises(ValueError, match="PREDICTIONS_INVALID"):
        stats.select_threshold(np.array([1, 0]), np.array([0.7, float("nan")]))


def test_bootstrap_is_paired_and_requires_unique_customer_units_when_supplied():
    y = np.array([0, 0, 1, 1])
    probability = np.array([0.1, 0.2, 0.8, 0.9])
    result = stats.bootstrap_metrics(
        y,
        probability,
        draws=40,
        baseline=probability.copy(),
        customer_ids=np.array(["a", "b", "c", "d"]),
    )
    assert result["customer_ids_verified_unique"] is True
    assert result["usable_draws_by_metric"]["roc_auc"] < 40
    assert all(
        v == [0, 0] for v in result["paired_improvement_over_calibrated_prevalence_95"].values()
    )
    with pytest.raises(ValueError, match="DUPLICATE_CUSTOMER"):
        stats.bootstrap_metrics(y, probability, draws=1, customer_ids=np.array(["a"] * 4))
    with pytest.raises(ValueError, match="CUSTOMER_ID_INVALID"):
        stats.bootstrap_metrics(y, probability, draws=1, customer_ids=np.array(["a"]))
    with pytest.raises(ValueError, match="BOOTSTRAP_DRAWS_INVALID"):
        stats.bootstrap_metrics(y, probability, draws=1.5)


def test_customer_calibration_and_thresholds_use_their_own_labels(monkeypatch):
    frames = []
    for stage in range(4):
        frame = pd.DataFrame(
            {
                "customer_id": [f"{stage}-{i:02d}" for i in range(40)],
                "country_code": ["AE"] * 40,
                "inactive": [int(i % (stage + 2) == 0) for i in range(40)],
                **{name: np.arange(40) + stage for name in stats.FEATURES},
            }
        )
        frames.append(frame)
    cohorts = iter((frame, {}) for frame in frames)
    monkeypatch.setattr(stats, "customer_cohort", lambda *_: next(cohorts))
    monkeypatch.setattr(stats, "split_cohorts", lambda *_: frames)
    calibration_labels, selection_labels, bootstrap_ids = [], [], []
    original_fit = stats.LogisticRegression.fit

    def record_fit(self, x, y, *args, **kwargs):
        if x.shape[1] == 1:
            calibration_labels.append(np.asarray(y))
        return original_fit(self, x, y, *args, **kwargs)

    def threshold(y, _):
        selection_labels.append(y.copy())
        return 0.63

    def bootstrap(*_, customer_ids, **kwargs):
        bootstrap_ids.append(customer_ids.copy())
        return {}

    monkeypatch.setattr(stats.LogisticRegression, "fit", record_fit)
    monkeypatch.setattr(stats, "select_threshold", threshold)
    monkeypatch.setattr(stats, "bootstrap_metrics", bootstrap)
    result = stats.customer_evaluation(object(), {"end_date": "2026-01-01"})
    assert len(calibration_labels) == len(selection_labels) == 6
    assert all(np.array_equal(y, frames[2].inactive) for y in calibration_labels)
    assert all(np.array_equal(y, frames[1].inactive) for y in selection_labels)
    assert all(np.array_equal(ids, frames[3].customer_id) for ids in bootstrap_ids)
    for protocol in result["protocols"].values():
        assert set(protocol["decision_thresholds"].values()) == {0.63}
        assert all(c["calibrated"]["threshold"] == 0.63 for c in protocol["candidates"].values())


@pytest.mark.parametrize(
    ("section", "run_forecasts", "message"),
    [
        ("forecasts", False, "OPT_IN_REQUIRED"),
        ("customers", True, "FLAG_CONFLICT"),
        ("invalid", False, "SECTION_INVALID"),
    ],
)
def test_invalid_forecast_flags_fail_before_even_reading_dataset(
    monkeypatch, section, run_forecasts, message
):
    monkeypatch.setattr(stats, "active_dataset", lambda _: pytest.fail("Unexpected dataset access"))
    with pytest.raises(ValueError, match=message):
        stats.run(object(), section=section, run_forecasts=run_forecasts)


def test_forecast_selection_is_frozen_before_final_test_availability(monkeypatch):
    # Entirely stubbed predictions: this check does not fit any forecast model.
    series = pd.Series(np.ones(500), index=pd.date_range("2024-01-01", periods=500))
    monkeypatch.setattr(stats, "daily_series", lambda *_: (series, {}))
    calls = []

    def fake_prediction(training, horizon, method):
        calls.append((len(training), method))
        if method == "naive" and len(training) == 470:
            raise ValueError("Deliberate selected-model final-test failure")
        return np.repeat(1 if method == "naive" else 2, horizon)

    monkeypatch.setattr(stats, "forecast_values", fake_prediction)
    result = stats.forecasting(object(), {}, 30, None)
    assert result["selected_model"] == "naive"
    assert result["test_status"] == "failed"
    assert result["test_metrics"] is None
    assert result["candidate_failures"]["naive"]["phase"] == "test"
    assert all(origin < 470 for origin, _ in calls[:12])
    assert all(origin == 470 for origin, _ in calls[12:])
    assert result["candidate_results"]["seasonal_naive"]["test_status"] == "completed"


@pytest.mark.parametrize("dirty", [False, True])
def test_manifest_attributes_actual_source_and_tracks_deleted_inputs(monkeypatch, tmp_path, dirty):
    module_path = tmp_path / "backend/src/aegis/evaluation_stats.py"
    module_path.parent.mkdir(parents=True)
    module_path.write_text("evaluation bytes", encoding="utf-8")
    lock = tmp_path / "requirements/local.lock"
    lock.parent.mkdir()
    lock.write_text("dependency pins", encoding="utf-8")
    monkeypatch.setattr(stats, "__file__", str(module_path))
    missing = "backend/src/aegis/deleted.py"

    def fake_git(command, **kwargs):
        if command[1] == "rev-parse":
            return SimpleNamespace(stdout="abc123\n")
        if command[1] == "ls-files":
            paths = ["backend/src/aegis/evaluation_stats.py", "requirements/local.lock"]
            return SimpleNamespace(stdout="\0".join(paths + ([missing] if dirty else [])) + "\0")
        assert command[1] == "status"
        assert "backend/src/aegis" in command
        return SimpleNamespace(stdout=f" D {missing}\n" if dirty else "")

    monkeypatch.setattr(stats.subprocess, "run", fake_git)
    monkeypatch.setattr(stats.importlib.metadata, "version", lambda _: "test")
    result = stats.manifest({"dataset_version": "synthetic", "end_date": "2026-01-01"})
    assert result["source_worktree_dirty"] is dirty
    assert result["git_head_commit"] == "abc123"
    assert result["source_commit"] == (None if dirty else "abc123")
    if dirty:
        assert result["source_sha256"][missing] is None
        assert "deleted.py" in result["source_worktree_changes"][0]
