import json
import secrets
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from aegis.config import Settings


def connection(settings: Settings, reader: bool = False) -> psycopg.Connection[dict[str, Any]]:
    secret = (
        settings.business_database_readonly_url if reader else settings.application_database_url
    )
    url = secret.get_secret_value()
    if not url:
        raise RuntimeError("DATABASE_NOT_CONFIGURED")
    return psycopg.connect(url, row_factory=dict_row, connect_timeout=5, options="-c timezone=UTC")


def require_local(url: str) -> None:
    if urlsplit(url).hostname not in {"127.0.0.1", "localhost", "::1", "db"}:
        raise ValueError(
            "Remote database operations require separate approval. This command is local-only"
        )


def setup_local(admin_url: str, env_path: Path) -> None:
    from aegis.schema import migrate

    require_local(admin_url)
    parts = urlsplit(admin_url)
    target_url = admin_url.rsplit("/", 1)[0] + "/aegis"
    with psycopg.connect(admin_url, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname='aegis'").fetchone():
            conn.execute("CREATE DATABASE aegis")
    with psycopg.connect(target_url) as conn:
        migrate(conn)
        entries = {"DATABASE_ADMIN_URL": target_url}
        for login, role, key in [
            ("aegis_local_reader", "aegis_reader", "BUSINESS_DATABASE_READONLY_URL"),
            ("aegis_local_app", "aegis_app", "APPLICATION_DATABASE_URL"),
            ("aegis_local_checkpoint", "aegis_checkpoint", "CHECKPOINT_DATABASE_URL"),
        ]:
            exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (login,)).fetchone()
            # Preserve previously configured credentials on rerun.
            if exists:
                continue
            password = secrets.token_urlsafe(32)
            conn.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} IN ROLE {}").format(
                    sql.Identifier(login), sql.Literal(password), sql.Identifier(role)
                )
            )
            if role == "aegis_reader":
                conn.execute(
                    sql.SQL("ALTER ROLE {} SET default_transaction_read_only=on").format(
                        sql.Identifier(login)
                    )
                )
                conn.execute(
                    sql.SQL("ALTER ROLE {} SET statement_timeout='10s'").format(
                        sql.Identifier(login)
                    )
                )
            if role == "aegis_checkpoint":
                conn.execute(
                    sql.SQL("ALTER ROLE {} SET search_path=checkpoints").format(
                        sql.Identifier(login)
                    )
                )
            entries[key] = (
                f"postgresql://{login}:{quote(password)}@{parts.hostname}:{parts.port}/aegis"
            )
    existing = env_path.read_text(encoding="utf-8") if env_path.exists() else ""
    lines = [line for line in existing.splitlines() if not line.startswith("DATABASE_ADMIN_URL=")]
    lines.append("DATABASE_ADMIN_URL=" + target_url)
    for key, value in entries.items():
        if key != "DATABASE_ADMIN_URL" and not any(line.startswith(key + "=") for line in lines):
            lines.append(f"{key}={value}")
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with psycopg.connect(
        target_url, autocommit=True, row_factory=dict_row, options="-c search_path=checkpoints"
    ) as conn:
        PostgresSaver(conn).setup()
        conn.execute(
            "GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA checkpoints TO aegis_checkpoint"
        )
        conn.execute("REVOKE CREATE ON SCHEMA checkpoints FROM aegis_checkpoint")


def seed_local(admin_url: str, seed: int = 42, profile: str = "small") -> dict:
    require_local(admin_url)
    return seed_database(admin_url, seed, profile)


def seed_database(admin_url: str, seed: int = 42, profile: str = "small") -> dict:
    """Shared loader; remote callers must verify their explicitly approved target first."""
    from aegis.data import generate, validate

    version, data, oracle = generate(seed, profile)
    manifest = validate(data)
    manifest.update({"dataset_version": str(version), "profile": profile, "seed": seed})
    order = [
        "countries",
        "calendar",
        "fx_rates",
        "country_calendar",
        "categories",
        "suppliers",
        "products",
        "customers",
        "warehouses",
        "orders",
        "order_items",
        "payments",
        "returns",
        "shipments",
        "shipment_items",
        "inventory_movements",
        "inventory",
        "marketing_campaigns",
        "campaign_events",
        "customer_sessions",
        "support_tickets",
        "customer_reviews",
        "business_targets",
        "external_events",
    ]
    with psycopg.connect(admin_url) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(824020)")
        previous = conn.execute(
            "SELECT manifest FROM app.datasets WHERE dataset_version=%s", (version,)
        ).fetchone()
        if previous:
            if previous[0]["checksum"] != manifest["checksum"]:
                raise ValueError(
                    "Existing dataset version has a different checksum; refusing overwrite"
                )
            # Do not trust a manifest alone: verify actual readback counts on every rerun.
            for table, expected in manifest["row_counts"].items():
                count_row = conn.execute(
                    sql.SQL("SELECT count(*) FROM business.{} WHERE dataset_version=%s").format(
                        sql.Identifier(table)
                    ),
                    (version,),
                ).fetchone()
                if count_row is None or count_row[0] != expected:
                    raise ValueError("Existing dataset count mismatch; refusing silent reseeding")
            return {**manifest, "already_loaded": True}
        conn.execute(
            "INSERT INTO app.datasets(dataset_version,seed,profile,end_date,config_hash,manifest) VALUES(%s,%s,%s,%s,%s,%s)",
            (
                version,
                seed,
                profile,
                oracle["config"]["end"],
                manifest["checksum"],
                Jsonb(manifest),
            ),
        )
        for table in order:
            rows = data.get(table, [])
            if not rows:
                continue
            columns = list(rows[0])
            stmt = sql.SQL("COPY business.{} ({}) FROM STDIN").format(
                sql.Identifier(table), sql.SQL(",").join(map(sql.Identifier, columns))
            )
            with conn.cursor().copy(stmt) as copy:
                for row in rows:
                    copy.write_row(tuple(row[c] for c in columns))
        conn.execute("UPDATE app.datasets SET active=false WHERE active")
        conn.execute("UPDATE app.datasets SET active=true WHERE dataset_version=%s", (version,))
    oracle_root = Path(".local/evaluation")
    oracle_root.mkdir(parents=True, exist_ok=True)
    (oracle_root / f"{version}.json").write_text(json.dumps(oracle, indent=2), encoding="utf-8")
    return {**manifest, "already_loaded": False}


def active_dataset(settings: Settings) -> dict:
    with connection(settings) as conn:
        row = conn.execute(
            "SELECT dataset_version,profile,end_date,manifest FROM app.datasets WHERE active"
        ).fetchone()
    if not row:
        raise RuntimeError("NO_ACTIVE_DATASET")
    return {**row, "dataset_version": str(row["dataset_version"]), "end_date": str(row["end_date"])}


def dataset_version(settings: Settings, version: str) -> dict:
    """A running analysis stays pinned even if a different dataset becomes active."""
    with connection(settings) as conn:
        row = conn.execute(
            "SELECT dataset_version,profile,end_date,manifest FROM app.datasets WHERE dataset_version=%s",
            (version,),
        ).fetchone()
    if not row:
        raise RuntimeError("DATASET_UNAVAILABLE")
    return {**row, "dataset_version": str(row["dataset_version"]), "end_date": str(row["end_date"])}


def size_report(admin_url: str) -> dict:
    require_local(admin_url)
    with psycopg.connect(admin_url) as conn:
        return {
            "database_bytes": next(
                iter(conn.execute("SELECT pg_database_size(current_database())"))
            )[0],
            "tables": dict(
                conn.execute(
                    "SELECT schemaname||'.'||relname,pg_total_relation_size(relid) FROM pg_stat_user_tables ORDER BY 1"
                ).fetchall()
            ),
        }
