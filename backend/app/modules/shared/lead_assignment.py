"""Lead-routing context shared by admin intake and public customer intake."""

from __future__ import annotations

from starlette.concurrency import run_in_threadpool

from backend.app.services.public_lead_routing import intake_candidates


async def assignment_context(request):
    state = request.app.state
    refresh = getattr(state, "assignment_identities", None)
    prepare = getattr(state, "prepare_assignment", None)
    if prepare is not None:
        await run_in_threadpool(prepare)
    return (await intake_candidates(request) if refresh is None else ((), (), ())), refresh
