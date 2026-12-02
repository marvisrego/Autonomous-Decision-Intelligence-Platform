"""Explicit, local-only compatibility probe. Never enables real analysis mode."""

import argparse
import json
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, ValidationError

from aegis.config import Settings
from aegis.database import active_dataset, require_local
from aegis.nvidia import ROLE_MODELS, NvidiaChat, Role
from aegis.provider_usage import ProviderError, ProviderUsage
from aegis.store import AdmissionDenied, Store


class ProbeReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ok: Literal[True]


def probe(settings: Settings, role: Role) -> dict:
    # This tool has no authority to connect to the owner's remote database.
    require_local(settings.application_database_url.get_secret_value())
    require_local(settings.business_database_readonly_url.get_secret_value())
    if settings.execution_mode != "real_provider":
        raise ProviderError("PROVIDER_PROBE_REQUIRES_EXPLICIT_REAL_MODE")
    dataset = active_dataset(settings)
    store = Store(settings)
    rid = store.create(
        "provider-probe", f"NVIDIA {role} compatibility probe", dataset["dataset_version"], "none"
    )
    store.status(rid, "running")
    try:
        client = NvidiaChat(settings, ProviderUsage(settings))
        completion = client.complete(
            rid,
            role,
            [{"role": "user", "content": 'Return only this JSON object: {"ok":true}'}],
            reasoning=None,
            max_tokens=256,
        )
        try:
            ProbeReply.model_validate_json(completion.content, strict=True)
        except ValidationError:
            raise ProviderError("PROVIDER_PROBE_JSON_INVALID") from None
        result = {
            "scope": "compatibility_probe",
            "run_id": rid,
            "role": role,
            "model": completion.model,
            "tokens": completion.tokens,
            "reasoning_applied": completion.reasoning_applied,
            "json_validated": True,
            "real_analysis_enabled": False,
        }
        store.status(rid, "completed", result=result)
        return result
    except ProviderError as exc:
        store.status(rid, "failed", error=str(exc))
        raise
    except Exception:
        store.status(rid, "failed", error="PROVIDER_PROBE_FAILED")
        raise ProviderError("PROVIDER_PROBE_FAILED") from None


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Bounded NVIDIA compatibility probe, local metadata only"
    )
    parser.add_argument("--role", choices=sorted(ROLE_MODELS), default="classifier")
    args = parser.parse_args()
    try:
        # This override is scoped to this command; it does not edit any environment file.
        settings = Settings(execution_mode="real_provider")
        result = probe(settings, cast(Role, args.role))
    except ProviderError as exc:
        raise SystemExit(str(exc)) from None
    except AdmissionDenied:
        raise SystemExit("PROVIDER_PROBE_RUN_LIMIT") from None
    except Exception:
        raise SystemExit("PROVIDER_PROBE_CONFIGURATION_OR_DATABASE_UNAVAILABLE") from None
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
