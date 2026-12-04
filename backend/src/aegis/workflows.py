"""Vercel's durable delivery only; analytical scheduling remains in LangGraph."""

import asyncio

from vercel import workflow

wf = workflow.Workflows()


@wf.step(max_retries=1)
async def execution_phase(*, rid: str, phase: str) -> str:
    from aegis.config import get_settings
    from aegis.serverless import HostedEngine
    from aegis.store import Store

    try:
        settings = get_settings()
        return await asyncio.to_thread(HostedEngine(settings, Store(settings)).advance, rid, phase)
    except Exception:
        # SDK event logs must never receive raw provider/database exceptions.
        raise workflow.RetryableError("Execution step unavailable", retry_after="10s") from None


@wf.workflow
async def analysis_workflow(*, rid: str) -> str:
    phase = "plan"
    for _ in range(30):
        next_phase = await execution_phase(rid=rid, phase=phase)
        if next_phase == "done":
            return "finished"
        if next_phase == "busy":
            await workflow.sleep("10 seconds")
        else:
            phase = next_phase
    await fail_exhausted(rid=rid)
    return "stopped"


@wf.step(max_retries=1)
async def fail_exhausted(*, rid: str) -> None:
    from aegis.config import get_settings
    from aegis.store import Store

    store = Store(get_settings())
    if await asyncio.to_thread(store.fail_active, rid, "HOSTED_PHASE_LIMIT"):
        await asyncio.to_thread(
            store.emit, rid, "run_finished", {"status": "failed", "code": "HOSTED_PHASE_LIMIT"}
        )
