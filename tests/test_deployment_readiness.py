"""The source audit must expose blockers without executing app/model code."""

import importlib.util
from pathlib import Path


def checker():
    path = Path(__file__).resolve().parents[1] / "scripts/check_vercel_readiness.py"
    spec = importlib.util.spec_from_file_location("check_vercel_readiness", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_audit_flags_actual_runtime_lifecycle_and_storage():
    report = checker().assess(Path(__file__).resolve().parents[1])
    codes = {row["code"] for row in report["findings"]}
    assert {
        "REQUEST_DETACHED_EXECUTION",
        "LOCAL_ARTIFACT_STORAGE",
        "LOCAL_TRACKING_STORAGE",
    } <= codes
    assert report["status"] == "blocked"
    assert report["forecast_fits_started"] == report["provider_calls"] == 0
    assert not report["secrets_read"]


def test_empty_or_changed_sources_cannot_self_certify_hosted_readiness(tmp_path):
    api = tmp_path / "backend/src/aegis/api.py"
    api.parent.mkdir(parents=True)
    api.write_text("# revised runtime\n", encoding="utf-8")
    report = checker().assess(tmp_path)
    assert report["status"] == "unverified"
    assert report["backend_ready_for_vercel_functions"] is False
    assert "installed_footprint" not in report
    assert all(row["severity"] == "unverified" for row in report["findings"])


def test_missing_api_and_linux_only_dependency_remain_visible(tmp_path):
    lock = tmp_path / "requirements/core.lock"
    lock.parent.mkdir()
    lock.write_text("nvidia-nccl-cu13==2.32.7 ; sys_platform == 'linux'\n", encoding="utf-8")
    report = checker().assess(tmp_path)
    findings = {row["code"]: row for row in report["findings"]}
    assert "API_SOURCE_MISSING" in findings
    assert "nvidia-nccl-cu13" in findings["HEAVY_LOCKED_DEPENDENCIES"]["detail"]
