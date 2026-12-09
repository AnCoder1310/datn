"""Advisor authorization and ownership dependencies."""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from backend.app.core.permissions import current_copilot_user, role_value
from backend.app.models.auth import AuthenticatedUser
from backend.app.modules.shared.dependencies import get_authenticated_identity
from backend.app.services.advisor_qualification import QUALIFICATION_REQUIRED


async def get_current_user(request: Request) -> AuthenticatedUser:
    """Use the same authenticated advisor identity for CRM and private lookup."""
    return await current_copilot_user(request)


async def require_qualified_advisor(
    request: Request, user: AuthenticatedUser = Depends(get_current_user),
) -> None:
    if role_value(user) == "advisor":
        checker = getattr(request.app.state, "advisor_qualification_checker", None)
        if checker is not None and not await checker(user.user_id):
            raise HTTPException(status_code=403, detail=QUALIFICATION_REQUIRED)


async def require_conversation_access(
    conversation_id: str,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    _: None = Depends(require_qualified_advisor),
) -> None:
    repository = request.app.state.sales_copilot_repository
    try:
        if role_value(user) == "customer":
            await run_in_threadpool(repository.customer_owned_conversation, conversation_id, user.user_id)
        else:
            await run_in_threadpool(repository.owned_conversation, conversation_id, user.user_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.") from exc


def intelligence_store(request, customer_id, user):
    from backend.app.integrations.customer_intelligence_store import IntelligenceStore
    store = IntelligenceStore(request.app.state.sales_copilot_repository)
    try:
        store.authorize(customer_id, user.user_id)
    except LookupError:
        raise HTTPException(404, "Không tìm thấy khách hàng.") from None
    return store


async def require_transfer_actor(user: AuthenticatedUser = Depends(get_authenticated_identity)) -> AuthenticatedUser:
    """Lead transfer is an advisor action that a manager may also perform; checked before validation.

    Ownership (the advisor must own the lead unless the caller is a manager) is checked in the handler.
    """
    if role_value(user) not in {"advisor", "manager"}:
        raise HTTPException(403, "Bạn không có quyền chuyển khách hàng này.")
    return user
