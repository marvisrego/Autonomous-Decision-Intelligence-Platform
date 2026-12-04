import hashlib
import json
from datetime import date, datetime
from pathlib import Path
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from aegis.config import Settings
from aegis.database import connection
from aegis.guest import DAILY_SESSION_LIMIT, DAILY_SITE_LIMIT, OWNER_PREFIX


class AdmissionDenied(ValueError):
    pass


def json_default(value: object) -> object:
    if isinstance(value, (UUID, date, datetime)):
        return str(value)
    raise TypeError(f"Unsupported artifact type: {type(value).__name__}")


class Store:
    def __init__(self, settings: Settings):
        self.settings = settings

    def create(self, user_id: str, question: str, dataset_version: str, fault: str) -> str:
        rid = str(uuid4())
        with connection(self.settings) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(824021)")
            if user_id.startswith(OWNER_PREFIX):
                quota = conn.execute(
                    """
                    SELECT count(*) AS site, count(*) FILTER (WHERE user_id=%s) AS browser
                    FROM app.runs
                    WHERE user_id LIKE %s AND created_at >= date_trunc('day', now(), 'UTC')
                    """,
                    (user_id, OWNER_PREFIX + "%"),
                ).fetchone()
                assert quota is not None
                if quota["browser"] >= DAILY_SESSION_LIMIT:
                    raise AdmissionDenied("This browser reached today's guest analysis limit")
                if quota["site"] >= DAILY_SITE_LIMIT:
                    raise AdmissionDenied(
                        "Today's public analysis slots are used. Try again tomorrow (UTC)"
                    )
            conn.execute(
                "UPDATE app.runs SET status='interrupted',error_code='LEASE_EXPIRED' WHERE status IN ('running','queued') AND lease_expires_at<now()"
            )
            count_row = conn.execute(
                "SELECT count(*) AS n FROM app.runs WHERE status IN ('running','queued')"
            ).fetchone()
            assert count_row is not None
            count = count_row["n"]
            if count >= self.settings.max_active_runs:
                raise AdmissionDenied(
                    "Another analysis is active. Wait for it to finish or cancel it"
                )
            conn.execute(
                "INSERT INTO app.runs(run_id,user_id,question,dataset_version,status,execution_type,fault,lease_expires_at) VALUES(%s,%s,%s,%s,'queued',%s,%s,now()+interval '10 minutes')",
                (rid, user_id, question, dataset_version, self.settings.execution_mode, fault),
            )
        return rid

    def get(self, rid: str, user_id: str | None = None) -> dict | None:
        with connection(self.settings) as conn:
            return conn.execute(
                "SELECT * FROM app.runs WHERE run_id=%s AND (%s::text IS NULL OR user_id=%s)",
                (rid, user_id, user_id),
            ).fetchone()

    def history(self, user_id: str) -> list[dict]:
        with connection(self.settings) as conn:
            return conn.execute(
                "SELECT run_id,question,status,execution_type,created_at,completed_at FROM app.runs WHERE user_id=%s ORDER BY created_at DESC LIMIT 30",
                (user_id,),
            ).fetchall()

    def claim_resume(self, rid: str, user_id: str) -> None:
        with connection(self.settings) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(824021)")
            conn.execute(
                "UPDATE app.runs SET status='interrupted' WHERE status IN ('running','queued') AND lease_expires_at<now()"
            )
            row = conn.execute(
                "SELECT status,cancel_requested FROM app.runs WHERE run_id=%s AND user_id=%s FOR UPDATE",
                (rid, user_id),
            ).fetchone()
            if not row or row["status"] not in {"interrupted", "failed"} or row["cancel_requested"]:
                raise AdmissionDenied("This run is not eligible for checkpoint resume")
            if conn.execute(
                "SELECT run_id FROM app.runs WHERE status IN ('running','queued') LIMIT 1"
            ).fetchone():
                raise AdmissionDenied("Another run is active")
            conn.execute(
                "UPDATE app.runs SET status='queued',error_code=NULL,lease_expires_at=now()+interval '10 minutes' WHERE run_id=%s",
                (rid,),
            )

    def status(
        self, rid: str, status: str, result: dict | None = None, error: str | None = None
    ) -> None:
        terminal = status in {"completed", "partial", "failed", "cancelled"}
        with connection(self.settings) as conn:
            conn.execute(
                "UPDATE app.runs SET status=%s,result=COALESCE(%s,result),error_code=%s,completed_at=CASE WHEN %s THEN now() ELSE completed_at END,lease_expires_at=now()+interval '10 minutes' WHERE run_id=%s",
                (status, Jsonb(result) if result is not None else None, error, terminal, rid),
            )

    def emit(self, rid: str, event_type: str, payload: dict) -> None:
        with connection(self.settings) as conn:
            conn.execute("SELECT run_id FROM app.runs WHERE run_id=%s FOR UPDATE", (rid,))
            conn.execute(
                "UPDATE app.runs SET lease_expires_at=now()+interval '10 minutes' WHERE run_id=%s",
                (rid,),
            )
            seq_row = conn.execute(
                "SELECT COALESCE(max(sequence),0)+1 AS n FROM app.events WHERE run_id=%s", (rid,)
            ).fetchone()
            assert seq_row is not None
            seq = seq_row["n"]
            conn.execute(
                "INSERT INTO app.events(run_id,sequence,event_type,payload) VALUES(%s,%s,%s,%s)",
                (rid, seq, event_type, Jsonb(payload)),
            )

    def events(self, rid: str, after: int = 0) -> list[dict]:
        with connection(self.settings) as conn:
            return conn.execute(
                "SELECT sequence,event_type,payload,emitted_at FROM app.events WHERE run_id=%s AND sequence>%s ORDER BY sequence LIMIT 500",
                (rid, after),
            ).fetchall()

    def cancel(self, rid: str, user_id: str) -> bool:
        with connection(self.settings) as conn:
            row = conn.execute(
                "UPDATE app.runs SET cancel_requested=true WHERE run_id=%s AND user_id=%s AND status IN ('queued','running') RETURNING run_id",
                (rid, user_id),
            ).fetchone()
            return bool(row)

    def cancelled(self, rid: str) -> bool:
        row = self.get(rid)
        return bool(row and row["cancel_requested"])

    def artifact(
        self, rid: str, task_id: str, value: dict, attempt: int = 1, *, validated: bool = True
    ) -> dict:
        content = json.dumps(value, default=json_default, sort_keys=True, allow_nan=False).encode()
        checksum = hashlib.sha256(content).hexdigest()
        aid = str(uuid4())
        destination = None
        if self.settings.artifact_backend == "local":
            root = self.settings.artifact_root.resolve()
            destination = root / rid / f"{aid}.json"
            destination.parent.mkdir(parents=True, exist_ok=True)
            # No arbitrary filenames or untrusted paths are accepted from clients or models.
            destination.write_bytes(content)
        elif len(content) > 4 * 1024 * 1024:
            raise ValueError("ARTIFACT_SIZE_LIMIT")
        with connection(self.settings) as conn:
            durable = self.settings.artifact_backend == "postgres"
            fields = ",content_json" if durable else ""
            placeholder = ",%s" if durable else ""
            values = (
                aid,
                rid,
                task_id,
                attempt,
                checksum,
                checksum,
                f"{rid}/{aid}.json",
            )
            row = conn.execute(
                "INSERT INTO app.artifacts(artifact_id,run_id,task_id,attempt_id,fingerprint,checksum,relative_path,media_type,metadata"
                + fields
                + ") VALUES(%s,%s,%s,%s,%s,%s,%s,'application/json',%s"
                + placeholder
                + ") ON CONFLICT(run_id,task_id,fingerprint) DO NOTHING RETURNING artifact_id",
                (
                    *values[:7],
                    Jsonb({"kind": value.get("kind"), "validated": validated}),
                    *((content.decode("utf-8"),) if durable else ()),
                ),
            ).fetchone()
            if not row:
                if destination is not None:
                    destination.unlink(missing_ok=True)
                existing = conn.execute(
                    "SELECT artifact_id FROM app.artifacts WHERE run_id=%s AND task_id=%s AND fingerprint=%s",
                    (rid, task_id, checksum),
                ).fetchone()
                if existing is None:
                    raise RuntimeError("Artifact publication conflict without an existing record")
                aid = str(existing["artifact_id"])
        return {"artifact_id": aid, "checksum": checksum}

    def accepted_task(self, rid: str, task_id: str) -> dict | None:
        with connection(self.settings) as conn:
            row = conn.execute(
                "SELECT a.artifact_id,a.checksum,r.user_id FROM app.artifacts a JOIN app.runs r USING(run_id) WHERE a.run_id=%s AND a.task_id=%s AND a.metadata->>'validated'='true' ORDER BY a.attempt_id DESC LIMIT 1",
                (rid, task_id),
            ).fetchone()
        if not row:
            return None
        record = self.read_artifact(str(row["artifact_id"]), row["user_id"])
        if not record:
            return None
        payload = record[0].read_bytes() if isinstance(record[0], Path) else record[0]
        value = json.loads(payload)
        value["artifact"] = {"artifact_id": str(row["artifact_id"]), "checksum": row["checksum"]}
        return value

    def read_artifact(self, aid: str, user_id: str) -> tuple[Path | bytes, str] | None:
        with connection(self.settings) as conn:
            fields = ",a.content_json" if self.settings.artifact_backend == "postgres" else ""
            row = conn.execute(
                "SELECT a.relative_path,a.media_type,a.checksum"
                + fields
                + " FROM app.artifacts a JOIN app.runs r USING(run_id) WHERE a.artifact_id=%s AND r.user_id=%s",
                (aid, user_id),
            ).fetchone()
        if not row:
            return None
        if row.get("content_json") is not None:
            body = row["content_json"].encode("utf-8")
            if hashlib.sha256(body).hexdigest() != row["checksum"]:
                raise ValueError("ARTIFACT_CHECKSUM_MISMATCH")
            return body, row["media_type"]
        root = self.settings.artifact_root.resolve()
        path = (root / row["relative_path"]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("ARTIFACT_UNAVAILABLE")
        if hashlib.sha256(path.read_bytes()).hexdigest() != row["checksum"]:
            raise ValueError("ARTIFACT_CHECKSUM_MISMATCH")
        return path, row["media_type"]

    def workflow_id(self, rid: str, workflow_id: str) -> None:
        with connection(self.settings) as conn:
            conn.execute(
                "UPDATE app.runs SET workflow_run_id=%s WHERE run_id=%s",
                (workflow_id, rid),
            )

    def fail_active(self, rid: str, code: str, *, cancel: bool = False) -> bool:
        with connection(self.settings) as conn:
            return (
                conn.execute(
                    "UPDATE app.runs SET status='failed',error_code=%s,completed_at=now(),cancel_requested=cancel_requested OR %s WHERE run_id=%s AND status IN ('queued','running','interrupted') RETURNING run_id",
                    (code, cancel, rid),
                ).fetchone()
                is not None
            )

    def ensure_hosted_schema(self) -> None:
        with connection(self.settings) as conn:
            conn.execute("SELECT content_json FROM app.artifacts LIMIT 0")
            conn.execute("SELECT workflow_run_id FROM app.runs LIMIT 0")

    def reconcile_lease(self, rid: str, user_id: str) -> None:
        with connection(self.settings) as conn:
            conn.execute(
                "UPDATE app.runs SET status='interrupted',error_code='LEASE_EXPIRED' WHERE run_id=%s AND user_id=%s AND status IN ('queued','running') AND lease_expires_at<clock_timestamp()",
                (rid, user_id),
            )
