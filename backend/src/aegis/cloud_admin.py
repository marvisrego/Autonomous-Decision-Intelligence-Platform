"""Explicit named-target Supabase upload; local administration remains local-only."""

import argparse
import json
import secrets
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

import psycopg
from dotenv import dotenv_values
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql
from psycopg.rows import dict_row

from aegis.database import seed_database
from aegis.schema import migrate


def verify_target(admin_url: str, supabase_url: str, target: str) -> None:
    web = urlsplit(supabase_url)
    db = urlsplit(admin_url)
    if web.scheme != "https" or web.hostname != target + ".supabase.co" or not target.isalnum():
        raise ValueError("CLOUD_TARGET_MISMATCH")
    direct = db.hostname == "db." + target + ".supabase.co"
    pooler = bool(
        db.hostname
        and db.hostname.endswith(".pooler.supabase.com")
        and unquote(db.username or "").endswith("." + target)
    )
    if (
        db.scheme not in {"postgres", "postgresql"}
        or not (direct or pooler)
        or not db.password
        or db.port != 5432
    ):
        raise ValueError("CLOUD_DATABASE_TARGET_MISMATCH_OR_NOT_SESSION_POOLER")


def runtime_url(admin_url: str, login: str, password: str, target: str) -> str:
    parts = urlsplit(admin_url)
    username = login + (
        "." + target if parts.hostname and parts.hostname.endswith(".pooler.supabase.com") else ""
    )
    return urlunsplit(
        (
            parts.scheme,
            f"{quote(username, safe='')}:{quote(password, safe='')}@{parts.hostname}:{parts.port}",
            parts.path,
            "sslmode=require",
            "",
        )
    )


def upload(
    admin_url: str, supabase_url: str, target: str, env_path: Path = Path(".env.cloud")
) -> dict:
    verify_target(admin_url, supabase_url, target)
    entries = dict(dotenv_values(env_path)) if env_path.exists() else {}
    with psycopg.connect(
        admin_url, connect_timeout=10, sslmode="require", prepare_threshold=None
    ) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(824019)")
        schemas = {
            r[0]
            for r in conn.execute(
                "SELECT nspname FROM pg_namespace WHERE nspname IN ('business','app','knowledge','checkpoints')"
            )
        }
        migration_table = conn.execute("SELECT to_regclass('app.schema_migrations')").fetchone()
        if schemas and (not migration_table or not migration_table[0]):
            raise ValueError("CLOUD_EXISTING_SCHEMA_NOT_OWNED_BY_AEGIS")
        if (
            not schemas
            and conn.execute(
                "SELECT 1 FROM pg_roles WHERE rolname IN ('aegis_reader','aegis_app','aegis_checkpoint','aegis_cloud_reader','aegis_cloud_app','aegis_cloud_checkpoint')"
            ).fetchone()
        ):
            raise ValueError("CLOUD_EXISTING_ROLE_COLLISION")
        migrate(conn, managed=True)
        for suffix, group, key in [
            ("reader", "aegis_reader", "BUSINESS_DATABASE_READONLY_URL"),
            ("app", "aegis_app", "APPLICATION_DATABASE_URL"),
            ("checkpoint", "aegis_checkpoint", "CHECKPOINT_DATABASE_URL"),
        ]:
            login = "aegis_cloud_" + suffix
            exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (login,)).fetchone()
            if exists:
                if not entries.get(key):
                    raise ValueError("CLOUD_EXISTING_LOGIN_WITHOUT_LOCAL_CREDENTIALS")
                continue
            password = secrets.token_urlsafe(32)
            conn.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} IN ROLE {}").format(
                    sql.Identifier(login), sql.Literal(password), sql.Identifier(group)
                )
            )
            conn.execute(
                sql.SQL("ALTER ROLE {} SET statement_timeout='15s'").format(sql.Identifier(login))
            )
            if suffix == "reader":
                conn.execute(
                    sql.SQL("ALTER ROLE {} SET default_transaction_read_only=on").format(
                        sql.Identifier(login)
                    )
                )
            if suffix == "checkpoint":
                conn.execute(
                    sql.SQL("ALTER ROLE {} SET search_path=checkpoints").format(
                        sql.Identifier(login)
                    )
                )
            entries[key] = runtime_url(admin_url, login, password, target)
    # Credentials are persisted immediately after role creation, before any
    # network-heavy seed/index work. Never rotate existing roles on a rerun.
    env_path.write_text("\n".join(f"{k}={v}" for k, v in entries.items()) + "\n", encoding="utf-8")
    with psycopg.connect(
        admin_url, autocommit=True, sslmode="require", prepare_threshold=0, row_factory=dict_row
    ) as conn:
        conn.execute("SET search_path=checkpoints")
        PostgresSaver(conn).setup()
        conn.execute(
            "GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA checkpoints TO aegis_checkpoint"
        )
        conn.execute("REVOKE CREATE ON SCHEMA checkpoints FROM aegis_checkpoint")
    manifest = seed_database(admin_url)
    return {
        "target": target,
        "schema_version": 4,
        "dataset_version": manifest["dataset_version"],
        "row_counts": manifest["row_counts"],
        "checksum": manifest["checksum"],
        "already_loaded": manifest["already_loaded"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Upload the approved small synthetic dataset to a named Supabase project"
    )
    parser.add_argument("--target", required=True)
    args = parser.parse_args()
    values = dotenv_values(".env")
    try:
        result = upload(
            values.get("DATABASE_ADMIN_URL") or "", values.get("SUPABASE_URL") or "", args.target
        )
    except Exception as exc:
        print(
            json.dumps(
                {
                    "status": "failed",
                    "error_type": type(exc).__name__,
                    "sqlstate": getattr(exc, "sqlstate", None),
                }
            )
        )
        raise SystemExit(1) from None
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
