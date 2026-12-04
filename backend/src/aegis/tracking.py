"""Local MLflow tracking; this module never selects a remote tracking server."""

import json
import threading
from pathlib import Path

_setup_lock = threading.Lock()


def track(
    kind: str,
    dataset_version: str,
    parameters: dict,
    metrics: dict,
    manifest: dict,
    model_path: Path | None = None,
    *,
    enabled: bool = True,
) -> dict:
    if not enabled:
        return {
            "backend": "none",
            "status": "not_executed",
            "reason": "Optional experiment tracking is disabled in the hosted demo",
        }
    try:
        import mlflow
    except ImportError:
        return {
            "backend": "local_mlflow",
            "status": "not_executed",
            "reason": "Optional local tracking dependencies are not installed",
        }

    root = Path(".local/mlflow").resolve()
    root.mkdir(parents=True, exist_ok=True)
    with _setup_lock:
        mlflow.set_tracking_uri("sqlite:///" + (root / "tracking.db").as_posix())
        experiment = mlflow.get_experiment_by_name("AegisAI-local")
        experiment_id = (
            experiment.experiment_id
            if experiment
            else mlflow.create_experiment(
                "AegisAI-local", artifact_location=(root / "artifacts").as_uri()
            )
        )
    with mlflow.start_run(experiment_id=experiment_id, run_name=kind) as run:
        mlflow.log_params(
            {
                "dataset_version": dataset_version,
                "execution_environment": "local",
                "random_seed": 42,
                **parameters,
            }
        )
        mlflow.log_metrics(
            {key: float(value) for key, value in metrics.items() if value is not None}
        )
        mlflow.log_text(json.dumps(manifest, indent=2, default=str), "methodology.json")
        if model_path:
            mlflow.log_artifact(str(model_path))
        return {
            "backend": "local_mlflow",
            "experiment_id": experiment_id,
            "run_id": run.info.run_id,
        }
