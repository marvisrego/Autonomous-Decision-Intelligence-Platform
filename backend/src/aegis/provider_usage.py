"""Atomic shared reservations. Unknown consumption is never refunded after a crash."""

from typing import Literal
from uuid import uuid4

from aegis.config import Settings
from aegis.database import connection

Provider = Literal["nvidia", "openrouter"]
Outcome = Literal["completed", "rejected", "uncertain", "invalid_response"]
# The ledger requires a run FK. This internal record owns standalone guide calls,
# never belongs to a browser, and never occupies an active analysis slot.
GUIDE_LEDGER_ID = "7d388220-e601-4647-92dc-f1659af6a949"


class ProviderError(RuntimeError):
    """Only fixed error codes belong in events/logs; never upstream exception text."""


class ProviderBudgetExceeded(ProviderError):
    pass


class ProviderStructuredOutputError(ProviderError):
    def __init__(self, errors: list[dict]):
        super().__init__("PROVIDER_STRUCTURED_OUTPUT_INVALID")
        self.validation_errors = [
            {"path": list(error["loc"]), "type": error["type"]} for error in errors
        ]


class ProviderUsage:
    def __init__(self, settings: Settings):
        self.settings = settings

    def reserve(
        self, rid: str | None, provider: Provider, role: str, model: str, tokens: int
    ) -> str:
        if (
            provider not in {"nvidia", "openrouter"}
            or type(tokens) is not int
            or not 1 <= tokens <= 2147483647
            or (rid is None) != (role == "guide")
        ):
            raise ProviderError("INVALID_PROVIDER_RESERVATION")
        reservation = str(uuid4())
        with connection(self.settings) as conn:
            # One transaction lock across every role, provider, retry and process.
            conn.execute("SELECT pg_advisory_xact_lock(824022)")
            if rid is not None:
                run = conn.execute(
                    "SELECT status,cancel_requested,lease_expires_at>clock_timestamp() AS leased FROM app.runs WHERE run_id=%s FOR UPDATE",
                    (rid,),
                ).fetchone()
                if (
                    not run
                    or run["status"] not in {"queued", "running"}
                    or run["cancel_requested"]
                    or not run["leased"]
                ):
                    raise ProviderError("PROVIDER_RUN_NOT_ACTIVE")
            counts = conn.execute(
                """SELECT
                  count(*) FILTER(WHERE created_at>clock_timestamp()-interval '1 minute') AS minute_calls,
                  count(*) FILTER(WHERE run_id=%s) AS run_calls,
                  count(*) FILTER(WHERE provider='openrouter' AND created_at>=date_trunc('day',clock_timestamp())) AS fallback_calls
                FROM app.provider_usage""",
                (rid,),
            ).fetchone()
            assert counts is not None
            limits = [
                (counts["minute_calls"] >= self.settings.max_provider_rpm, "PROVIDER_RPM_LIMIT"),
                (
                    counts["run_calls"] >= self.settings.max_provider_calls_per_run,
                    "PROVIDER_RUN_CALL_LIMIT",
                ),
                (
                    provider == "openrouter"
                    and counts["fallback_calls"] >= self.settings.max_openrouter_daily_calls,
                    "PROVIDER_FALLBACK_DAILY_LIMIT",
                ),
            ]
            for exceeded, code in limits:
                if exceeded:
                    raise ProviderBudgetExceeded(code)
            if rid is None:
                conn.execute(
                    """INSERT INTO app.runs(run_id,user_id,question,status,execution_type,completed_at)
                    VALUES(%s,'system:guide','Guide usage ledger','completed','real_provider',now())
                    ON CONFLICT (run_id) DO NOTHING""",
                    (GUIDE_LEDGER_ID,),
                )
            conn.execute(
                "INSERT INTO app.provider_usage(reservation_id,provider,run_id,role,model,reserved_tokens) VALUES(%s,%s,%s,%s,%s,%s)",
                (reservation, provider, rid or GUIDE_LEDGER_ID, role, model, tokens),
            )
        return reservation

    def finish(self, reservation: str, outcome: Outcome, tokens: int | None = None) -> None:
        if outcome not in {"completed", "rejected", "uncertain", "invalid_response"} or (
            tokens is not None and (type(tokens) is not int or not 0 <= tokens <= 2147483647)
        ):
            raise ProviderError("INVALID_PROVIDER_OUTCOME")
        with connection(self.settings) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(824022)")
            conn.execute(
                "UPDATE app.provider_usage SET status=%s,tokens=%s WHERE reservation_id=%s AND status='reserved'",
                (outcome, tokens, reservation),
            )
