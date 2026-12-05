import asyncio
import json
import secrets
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from aegis.config import Settings, get_settings
from aegis.contracts import Plan, RunRequest, Task
from aegis.database import active_dataset, connection
from aegis.engine import Engine
from aegis.examples import recorded_examples, recorded_run
from aegis.guest import COOKIE, OWNER_PREFIX, SESSION_SECONDS, guest_owner
from aegis.nvidia import NvidiaChat
from aegis.provider_usage import ProviderBudgetExceeded, ProviderError, ProviderUsage
from aegis.providers import ClarificationRequired, MockPlanner
from aegis.reports import csv_report, html_report
from aegis.store import AdmissionDenied, Store

GUIDE_CATALOG = (
    "NovaMart is a fictional retailer. Its synthetic database contains orders and line items, "
    "products and categories, customer purchase histories, payments, discounts, returns and refunds. "
    "Supported analysis includes net revenue diagnostics for the latest 90 days compared with the "
    "prior 90 days, with contributions by country and product category. Customer analysis ranks "
    "retention candidates based on inactivity risk at the dataset cutoff; it does not compare "
    "custom historical windows. Countries: UAE, Saudi Arabia, and UK."
)


class GuideRequest(BaseModel):
    mode: Literal["greeting", "guide"]
    question: str = Field(default="", max_length=2000)


class Identity(BaseModel):
    user_id: str
    tester: bool = False

    @property
    def guest(self) -> bool:
        return self.user_id.startswith(OWNER_PREFIX)


async def identity(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> Identity:
    # Development bypass is restricted to actual loopback clients, never forwarded headers.
    if (
        settings.app_env in {"development", "test"}
        and request.client
        and request.client.host in {"127.0.0.1", "::1", "testclient"}
    ):
        return Identity(user_id="local-owner", tester=True)
    token = request.headers.get("authorization", "")
    if settings.guest_runs_available and not token:
        owner = getattr(request.state, "guest_owner", None) or guest_owner(
            request.cookies.get(COOKIE, "")
        )
        if owner:
            return Identity(user_id=owner)
    if (
        not token.startswith("Bearer ")
        or not settings.supabase_url
        or not settings.supabase_publishable_key
    ):
        raise HTTPException(401, "Sign in to run an analysis")
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            result = await client.get(
                settings.supabase_url.rstrip("/") + "/auth/v1/user",
                headers={"authorization": token, "apikey": settings.supabase_publishable_key},
            )
        if result.status_code != 200:
            raise HTTPException(401, "Invalid or expired session")
        user = result.json()
        return Identity(
            user_id=str(UUID(user["id"])),
            tester=user.get("app_metadata", {}).get("aegis_tester") is True,
        )
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise HTTPException(401, "Session verification unavailable") from exc


def check_guest_origin(request: Request) -> None:
    if request.headers.get("sec-fetch-site") not in {None, "none", "same-origin"}:
        raise HTTPException(403, "Submit guest questions from the AegisAI console")


async def guide_access(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> bool:
    if settings.guest_runs_available and "authorization" not in request.headers:
        check_guest_origin(request)
        return True
    user = await identity(request, settings)
    if settings.execution_mode == "real_provider" and not user.tester:
        raise HTTPException(403, "Use the guest console or an approved tester account")
    return False


def prepare_guest_session(
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    if not settings.guest_runs_available or "authorization" in request.headers:
        return
    check_guest_origin(request)
    if guest_owner(request.cookies.get(COOKIE, "")):
        return
    token = secrets.token_urlsafe(32)
    request.state.guest_owner = guest_owner(token)
    response.set_cookie(
        COOKIE, token, max_age=SESSION_SECONDS, secure=True, httponly=True, samesite="strict"
    )


def create_app() -> FastAPI:
    tasks: set[asyncio.Task] = set()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        if tasks:
            # Persisted checkpoints/leases handle ungraceful interruption separately.
            await asyncio.gather(*tasks, return_exceptions=True)

    app = FastAPI(title="AegisAI", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )

    def background(
        settings: Settings, rid: str, plan: Plan | None, dataset: dict, resume: bool = False
    ) -> None:
        task = asyncio.create_task(
            asyncio.to_thread(Engine(settings, Store(settings)).execute, rid, plan, dataset, resume)
        )
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    async def dispatch(
        settings: Settings, rid: str, plan: Plan | None, data: dict, resume: bool = False
    ) -> None:
        if settings.execution_backend == "local":
            background(settings, rid, plan, data, resume)
            return
        from vercel import workflow

        from aegis.workflows import analysis_workflow

        store = Store(settings)
        try:
            handle = await workflow.start(analysis_workflow, rid=rid)
            await asyncio.to_thread(store.workflow_id, rid, handle.run_id)
            await asyncio.to_thread(
                store.emit, rid, "workflow_enqueued", {"backend": "vercel_workflow"}
            )
        except Exception:
            # A failed acknowledgement can still have queued work. Cancel the
            # app run rather than blindly issuing a second platform workflow.
            await asyncio.to_thread(
                store.fail_active, rid, "WORKFLOW_DISPATCH_UNAVAILABLE", cancel=True
            )
            raise HTTPException(503, "Analysis dispatch is unavailable; try again later") from None

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> Response:
        return Response(
            json.dumps(
                {
                    "detail": "Service operation failed; check the deployment configuration or try again later"
                }
            ),
            status_code=503,
            media_type="application/json",
        )

    @app.get("/health/live")
    def live() -> dict:
        return {"status": "alive", "version": "0.1.0"}

    @app.get("/health/ready")
    def ready(settings: Annotated[Settings, Depends(get_settings)]) -> dict:
        try:
            with connection(settings) as conn:
                conn.execute("SELECT 1")
            with connection(settings, reader=True) as conn:
                conn.execute("SELECT 1")
            if settings.execution_backend == "vercel_workflow":
                Store(settings).ensure_hosted_schema()
        except Exception as exc:
            raise HTTPException(503, "Database configuration is not ready") from exc
        return {
            "status": "ready",
            "execution_type": settings.execution_mode,
            "database_profile": settings.database_profile,
            "execution_backend": settings.execution_backend,
            "artifact_backend": settings.artifact_backend,
        }

    @app.get("/api/config")
    def public_config(
        request: Request, response: Response, settings: Annotated[Settings, Depends(get_settings)]
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        return {
            "execution_type": settings.execution_mode,
            "environment": settings.app_env,
            "database_profile": settings.database_profile,
            "execution_backend": settings.execution_backend,
            "supabase_url": settings.supabase_url,
            "supabase_publishable_key": settings.supabase_publishable_key,
            "fault_injection_enabled": settings.fault_injection_enabled,
            "guest_runs_enabled": settings.guest_runs_available,
            "guest_session_active": settings.guest_runs_available
            and guest_owner(request.cookies.get(COOKIE, "")) is not None,
            "capabilities": ["revenue", "forecast", "customers"]
            + (
                ["research"]
                if settings.execution_mode == "real_provider" and settings.qdrant_url
                else []
            ),
            "limitations": [
                "Real NVIDIA roles use hard-validated tools; no architecture benchmark is published."
                if settings.execution_mode == "real_provider"
                else "Planning and judging use the explicit deterministic mock mode.",
                "All business data is synthetic; predictions do not establish causal business impact.",
            ],
        }

    @app.post("/api/guide")
    def guide(
        body: GuideRequest,
        guest: Annotated[bool, Depends(guide_access)],
        settings: Annotated[Settings, Depends(get_settings)],
    ) -> dict:
        greeting = body.mode == "greeting"
        scope = (
            "You are AegisAI. Reply with a warm, one-sentence greeting and invite the visitor "
            "to select Help me get started. Do not perform an analysis."
            if greeting
            else "You are the AegisAI onboarding guide. Assume the visitor has never used this app. "
            "Answer their question directly and briefly in plain text. For an introduction or "
            "how-to question, summarize the available data and generate two or three distinct, "
            "ready-to-paste, natural-language questions using only supported analyses. If the user "
            "names a specific interest, one relevant question is enough; do not pad with unrelated "
            "suggestions. Ask one clear task per question and only use supported time windows. "
            "Do not promise a result, assume a trend actually occurred, or invent filters. "
            "Explain that they can return to chat, paste a question, and choose Run analysis. "
            "Watch recorded demo opens a separate walkthrough with no live run. "
            "The app uses built-in synthetic data, so no uploads are needed. "
            "If asked for actual results, suggest running an analysis instead of guessing. "
            "Do not invent data, results, capabilities, or UI controls. "
            + GUIDE_CATALOG
            + (
                " The indexed NovaMart policy documents also support internal metric or policy questions."
                if settings.qdrant_url
                else ""
            )
            + (
                " Signed-in testers can also request 30-, 60-, or 90-day revenue forecasts."
                if not guest
                else ""
            )
            + (
                " Guests can run supported analyses without signing in. "
                "Live forecasts are not available to guests; use Watch recorded demo instead."
                if guest
                else ""
            )
        )
        if settings.execution_mode == "mock":
            return {
                "reply": "Hi! Select Help me get started to explore the data and find a question to try."
                if greeting
                else GUIDE_CATALOG
                + " Enter a question about one of these topics and select Run analysis, "
                "or select Watch recorded demo to explore an existing result."
            }
        try:
            reply = NvidiaChat(settings, ProviderUsage(settings)).complete(
                None,
                "guide",
                [
                    {"role": "system", "content": scope},
                    {
                        "role": "user",
                        "content": body.question.strip()
                        or ("Hello!" if greeting else "What data and example prompts can I try?"),
                    },
                ],
                reasoning="off",
                max_tokens=80 if greeting else 400,
            )
        except ProviderBudgetExceeded as exc:
            raise HTTPException(429, "The guide is busy. Try again in a minute.") from exc
        except ProviderError as exc:
            raise HTTPException(
                503, "The guide is unavailable right now. Try again shortly."
            ) from exc
        return {"reply": reply.content.strip()}

    def dataset_summary(settings: Settings) -> dict:
        data = active_dataset(settings)
        return {
            "dataset_version": data["dataset_version"],
            "profile": data["profile"],
            "end_date": data["end_date"],
            "synthetic": True,
            "row_counts": data["manifest"]["row_counts"],
        }

    @app.get("/api/dataset")
    async def dataset(
        request: Request,
        settings: Annotated[Settings, Depends(get_settings)],
    ) -> dict:
        if not settings.guest_runs_available or "authorization" in request.headers:
            await identity(request, settings)
        return await asyncio.to_thread(dataset_summary, settings)

    @app.get("/api/examples")
    def examples() -> dict:
        published = recorded_examples()
        return {
            "dataset": published["dataset"],
            "runs": [
                {
                    key: run[key]
                    for key in [
                        "run_id",
                        "title",
                        "question",
                        "status",
                        "execution_type",
                        "created_at",
                        "is_example",
                    ]
                }
                for run in published["runs"]
            ],
        }

    @app.get("/api/examples/{rid}")
    def example_detail(rid: UUID) -> dict:
        run = recorded_run(str(rid))
        if run is None:
            raise HTTPException(404, "Recorded example not found")
        return run

    @app.get("/api/examples/{rid}/report")
    def example_report(rid: UUID, format: str = "html") -> Response:
        run = recorded_run(str(rid))
        if run is None:
            raise HTTPException(404, "Recorded example not found")
        if format == "html":
            body, media = html_report(run), "text/html"
        elif format == "csv":
            body, media = csv_report(run), "text/csv"
        elif format == "json":
            body, media = json.dumps(run), "application/json"
        else:
            raise HTTPException(422, "Choose html, csv or json")
        return Response(
            body,
            media_type=media,
            headers={
                "Content-Disposition": f'attachment; filename="aegis-recorded-{rid}.{format}"',
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
                "X-Content-Type-Options": "nosniff",
            },
        )

    def create_run(
        body: RunRequest,
        user: Annotated[Identity, Depends(identity)],
        settings: Annotated[Settings, Depends(get_settings)],
    ) -> dict:
        if settings.execution_backend == "vercel_workflow":
            try:
                Store(settings).ensure_hosted_schema()
            except Exception:
                raise HTTPException(503, "Hosted database setup is not ready") from None
        if settings.execution_mode == "real_provider" and not (user.tester or user.guest):
            raise HTTPException(
                403,
                "Use the guest console or sign in with an approved tester account",
            )
        if body.fault != "none" and (not user.tester or not settings.fault_injection_enabled):
            raise HTTPException(
                403, "Fault injection requires tester authorization and explicit configuration"
            )
        try:
            plan = MockPlanner().plan(body.question) if settings.execution_mode == "mock" else None
            if (
                plan is not None
                and body.fault == "optional_research"
                and not any(t.capability == "research" for t in plan.tasks)
            ):
                plan = Plan.model_validate(
                    {
                        **plan.model_dump(),
                        "tasks": [
                            *plan.tasks,
                            Task(task_id="research", capability="research", mandatory=False),
                        ],
                    }
                )
            data = active_dataset(settings)
            store = Store(settings)
            rid = store.create(user.user_id, body.question, data["dataset_version"], body.fault)
        except ClarificationRequired as exc:
            raise HTTPException(422, str(exc)) from exc
        except AdmissionDenied as exc:
            raise HTTPException(429, str(exc)) from exc
        return {
            "run_id": rid,
            "status": "queued",
            "execution_type": settings.execution_mode,
            "plan": plan.model_dump() if plan else None,
            "_dataset": data,
        }

    @app.post("/api/runs", status_code=202, dependencies=[Depends(prepare_guest_session)])
    async def submit(
        body: RunRequest,
        user: Annotated[Identity, Depends(identity)],
        settings: Annotated[Settings, Depends(get_settings)],
    ) -> dict:
        result = await asyncio.to_thread(create_run, body, user, settings)
        data = result.pop("_dataset")
        await dispatch(
            settings,
            result["run_id"],
            Plan.model_validate(result["plan"]) if result["plan"] else None,
            data,
        )
        return result

    @app.get("/api/runs")
    def history(
        user: Annotated[Identity, Depends(identity)],
        settings: Annotated[Settings, Depends(get_settings)],
    ) -> list[dict]:
        return Store(settings).history(user.user_id)

    def owned(rid: UUID, user: Identity, settings: Settings) -> dict:
        if settings.execution_backend == "vercel_workflow":
            Store(settings).reconcile_lease(str(rid), user.user_id)
        run = Store(settings).get(str(rid), user.user_id)
        if not run:
            raise HTTPException(404, "Analysis not found")
        return run

    @app.get("/api/runs/{rid}")
    def run_detail(
        rid: UUID,
        user: Annotated[Identity, Depends(identity)],
        settings: Annotated[Settings, Depends(get_settings)],
    ) -> dict:
        return owned(rid, user, settings)

    @app.post("/api/runs/{rid}/cancel")
    def cancel(
        rid: UUID,
        user: Annotated[Identity, Depends(identity)],
        settings: Annotated[Settings, Depends(get_settings)],
    ) -> dict:
        owned(rid, user, settings)
        if not Store(settings).cancel(str(rid), user.user_id):
            raise HTTPException(409, "Only active analyses can be cancelled")
        return {
            "status": "cancellation_requested",
            "limitations": "In-flight numerical work completes before cooperative cancellation",
        }

    @app.get("/api/runs/{rid}/events")
    async def events(
        rid: UUID,
        request: Request,
        user: Annotated[Identity, Depends(identity)],
        settings: Annotated[Settings, Depends(get_settings)],
        after: int = Query(default=0, ge=0),
    ) -> StreamingResponse:
        await asyncio.to_thread(owned, rid, user, settings)
        store = Store(settings)

        async def stream() -> AsyncIterator[str]:
            cursor = after
            started = time.monotonic()
            for _ in range(1800):
                if await request.is_disconnected():
                    return
                if (
                    settings.execution_backend == "vercel_workflow"
                    and time.monotonic() - started >= 20
                ):
                    return
                rows = await asyncio.to_thread(store.events, str(rid), cursor)
                for row in rows:
                    cursor = row["sequence"]
                    yield (
                        "id: "
                        + str(cursor)
                        + "\ndata: "
                        + json.dumps(jsonable_encoder(row))
                        + "\n\n"
                    )
                run = await asyncio.to_thread(store.get, str(rid), user.user_id)
                if (
                    run
                    and run["status"]
                    in {"completed", "partial", "failed", "cancelled", "interrupted"}
                    and not rows
                ):
                    return
                yield ": heartbeat\n\n"
                await asyncio.sleep(1.0 if settings.database_profile == "cloud" else 0.25)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/runs/{rid}/resume", status_code=202)
    async def resume(
        rid: UUID,
        user: Annotated[Identity, Depends(identity)],
        settings: Annotated[Settings, Depends(get_settings)],
    ) -> dict:
        existing = await asyncio.to_thread(owned, rid, user, settings)
        if existing["execution_type"] != settings.execution_mode:
            raise HTTPException(409, "Resume requires the run's original execution mode")
        if settings.execution_mode == "real_provider" and not user.tester:
            raise HTTPException(403, "Live provider resume requires tester authorization")
        engine = Engine(settings, Store(settings))
        try:
            if settings.execution_backend == "vercel_workflow":
                cached = await asyncio.to_thread(
                    Store(settings).accepted_task, str(rid), "execution_plan"
                )
                if cached is None:
                    raise ValueError("This earlier run cannot resume here; start a new analysis")
                plan, data = Plan.model_validate(cached["plan"]), cached["dataset"]
            else:
                plan, data = await asyncio.to_thread(engine.resume_payload, str(rid))
            await asyncio.to_thread(Store(settings).claim_resume, str(rid), user.user_id)
        except (ValueError, AdmissionDenied) as exc:
            raise HTTPException(409, str(exc)) from exc
        await dispatch(settings, str(rid), plan, data, True)
        return {"run_id": str(rid), "status": "queued", "resumed": True}

    @app.get("/api/runs/{rid}/report")
    def report(
        rid: UUID,
        user: Annotated[Identity, Depends(identity)],
        settings: Annotated[Settings, Depends(get_settings)],
        format: str = "html",
    ) -> Response:
        run = owned(rid, user, settings)
        if run["status"] not in {"completed", "partial", "failed", "cancelled"}:
            raise HTTPException(409, "Report is not final yet")
        if format == "html":
            body = html_report(run)
            media = "text/html"
        elif format == "csv":
            body = csv_report(run)
            media = "text/csv"
        elif format == "json":
            body = json.dumps(jsonable_encoder(run))
            media = "application/json"
        else:
            raise HTTPException(422, "Choose html, csv or json")
        return Response(
            body,
            media_type=media,
            headers={
                "Content-Disposition": f'attachment; filename="aegis-{rid}.{format}"',
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
            },
        )

    @app.get("/api/artifacts/{aid}")
    def artifact(
        aid: UUID,
        user: Annotated[Identity, Depends(identity)],
        settings: Annotated[Settings, Depends(get_settings)],
    ) -> Response:
        record = Store(settings).read_artifact(str(aid), user.user_id)
        if not record:
            raise HTTPException(404, "Artifact not found")
        if isinstance(record[0], bytes):
            return Response(
                record[0],
                media_type=record[1],
                headers={
                    "Content-Disposition": f'attachment; filename="{aid}.json"',
                    "X-Content-Type-Options": "nosniff",
                },
            )
        return FileResponse(record[0], media_type=record[1], filename=f"{aid}.json")

    return app


app = create_app()
