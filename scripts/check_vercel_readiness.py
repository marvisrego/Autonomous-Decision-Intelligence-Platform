"""Inspect deployment risks without importing the app, reading secrets or fitting models.

This is a source audit, not a Vercel build or a hosted readiness certificate.
"""

import argparse
import ast
import importlib.metadata
import json
import platform
import re
from pathlib import Path


def read(root: Path, name: str) -> str:
    path = root / name
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def calls(source: str, attribute: str) -> bool:
    return any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == attribute
        for node in ast.walk(ast.parse(source))
    )


def installed_footprint() -> dict:
    """Measure the current interpreter, explicitly distinct from a Linux function bundle."""
    distributions = []
    for dist in importlib.metadata.distributions():
        size = 0
        for file in dist.files or []:
            try:
                path = dist.locate_file(file)
                if path.is_file():
                    size += path.stat().st_size
            except OSError:
                pass
        distributions.append(
            {"name": dist.metadata["Name"], "version": dist.version, "recorded_file_bytes": size}
        )
    return {
        "scope": "all_installed_distributions_current_interpreter",
        "platform": platform.system(),
        "python": platform.python_version(),
        "is_vercel_bundle_measurement": False,
        "total_recorded_file_bytes": sum(row["recorded_file_bytes"] for row in distributions),
        "largest_distributions": sorted(
            distributions, key=lambda row: row["recorded_file_bytes"], reverse=True
        )[:15],
        "limitations": "RECORD file sizes can overlap; excludes unrecorded files and application source. A Linux build must measure its own bundle.",
    }


def assess(root: Path, *, measure_installed: bool = False) -> dict:
    findings = []

    def add(code: str, severity: str, detail: str, source: str | None = None) -> None:
        findings.append({"code": code, "severity": severity, "detail": detail, "source": source})

    api = read(root, "backend/src/aegis/api.py")
    if not api:
        add("API_SOURCE_MISSING", "blocker", "Expected FastAPI source is missing.")
    elif calls(api, "create_task"):
        add(
            "REQUEST_DETACHED_EXECUTION",
            "blocker",
            "API creates in-process asyncio tasks. Completion after an HTTP response is not a durable serverless execution contract; use a durable job consumer or request-bound execution with measured deadlines.",
            "backend/src/aegis/api.py",
        )
    store = read(root, "backend/src/aegis/store.py")
    if "artifact_root" in store and calls(store, "write_bytes"):
        add(
            "LOCAL_ARTIFACT_STORAGE",
            "blocker",
            "Accepted artifacts are written to local files. Move publication and downloads to durable object storage before ephemeral workers serve them.",
            "backend/src/aegis/store.py",
        )
    tracking = read(root, "backend/src/aegis/tracking.py")
    if "sqlite:///" in tracking:
        add(
            "LOCAL_TRACKING_STORAGE",
            "blocker",
            "MLflow tracking uses local SQLite and files. Use durable tracking or explicitly disable optional tracking for the hosted runtime.",
            "backend/src/aegis/tracking.py",
        )
    lock = read(root, "requirements/core.lock")
    heavy = [
        name
        for name in ["xgboost", "nvidia-nccl-cu13", "pyarrow"]
        if re.search(rf"(?m)^{re.escape(name)}==", lock)
    ]
    if heavy:
        add(
            "HEAVY_LOCKED_DEPENDENCIES",
            "warning",
            "Review runtime necessity and measure Linux installed size: " + ", ".join(heavy),
            "requirements/core.lock",
        )
    # Neither a local file nor an environment variable can prove these deployment gates.
    for code, detail in [
        (
            "LINUX_FUNCTION_BUNDLE_UNMEASURED",
            "Measure the actual Linux function bundle, imports, cold start and peak RSS against the selected Vercel plan.",
        ),
        (
            "HOSTED_EXECUTION_UNVERIFIED",
            "Validate authenticated submission, worker interruption/resume, SSE reconnect, ownership and durable downloads on the intended host.",
        ),
        (
            "HOSTED_AUTH_ADMISSION_UNVERIFIED",
            "Verify real Supabase login, production origin restrictions, public admission and owner isolation before exposing execution.",
        ),
        (
            "FORECAST_SERVING_CONTRACT_UNIMPLEMENTED",
            "Batch forecasts need a validated versioned result/model publication and serving contract. A GitHub Actions artifact alone is not the app's production model store.",
        ),
    ]:
        add(code, "unverified", detail)
    report = {
        "schema_version": 1,
        "scope": "source_audit_current_repository",
        "backend_ready_for_vercel_functions": False,
        "status": "blocked" if any(f["severity"] == "blocker" for f in findings) else "unverified",
        "findings": findings,
        "forecast_fits_started": 0,
        "provider_calls": 0,
        "secrets_read": False,
        "hosted_build_executed": False,
    }
    if measure_installed:
        report["installed_footprint"] = installed_footprint()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--measure-installed", action="store_true")
    parser.add_argument("--strict", action="store_true", help="Exit nonzero unless hosted ready")
    args = parser.parse_args()
    report = assess(args.root, measure_installed=args.measure_installed)
    payload = json.dumps(report, indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    print(payload, end="")
    if args.strict and not report["backend_ready_for_vercel_functions"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
