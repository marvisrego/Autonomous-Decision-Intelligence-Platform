"""Named-target, resumable knowledge ingestion command."""

import argparse
import json

from dotenv import dotenv_values

from aegis.cloud_admin import verify_target
from aegis.config import Settings
from aegis.database import active_dataset
from aegis.knowledge import Knowledge
from aegis.store import Store


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Index the fictional knowledge corpus in the configured Supabase/Qdrant targets"
    )
    parser.add_argument("--target", required=True)
    args = parser.parse_args()
    values = dotenv_values(".env")
    rid = None
    store = None
    try:
        admin = values.get("DATABASE_ADMIN_URL") or ""
        verify_target(admin, values.get("SUPABASE_URL") or "", args.target)
        settings = Settings.from_profile("cloud", execution_mode="real_provider")
        store = Store(settings)
        rid = store.create(
            "knowledge-index",
            "Index fictional NovaMart knowledge documents",
            active_dataset(settings)["dataset_version"],
            "none",
        )
        store.status(rid, "running")
        result = Knowledge(settings).ingest(rid, admin)
        store.status(rid, "completed", result={"scope": "knowledge_ingestion", **result})
    except Exception as exc:
        if rid and store:
            store.status(rid, "failed", error="KNOWLEDGE_INGESTION_FAILED")
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        raise SystemExit(1) from None
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
