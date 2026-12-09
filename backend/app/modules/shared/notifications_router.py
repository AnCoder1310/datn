"""Notification endpoints available to every signed-in role (scoped to the caller)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from backend.app.models.auth import AuthenticatedUser
from backend.app.modules.shared.dependencies import get_authenticated_identity
from backend.app.modules.shared.schemas import NotificationPreference, NotificationType

router = APIRouter()


@router.get("/notifications")
async def list_sales_notifications(
    request: Request,
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    kind: str | None = Query(default=None, max_length=50),
    user: AuthenticatedUser = Depends(get_authenticated_identity),
):
    repo = request.app.state.sales_copilot_repository
    return await run_in_threadpool(repo.list_notifications, user.user_id, unread_only=unread_only,
                                   limit=limit, offset=offset, kind=kind)


@router.get("/notifications/unread-count")
async def notification_unread_count(request: Request, user=Depends(get_authenticated_identity)):
    count = await run_in_threadpool(request.app.state.sales_copilot_repository.notification_unread, user.user_id)
    return {"count": count}


@router.get("/notification-preferences")
async def read_notification_preferences(request: Request, user=Depends(get_authenticated_identity)):
    repo = request.app.state.sales_copilot_repository
    return {"muted": await run_in_threadpool(repo.muted_notification_types, user.user_id)}


@router.put("/notification-preferences/{kind}", status_code=204)
async def save_notification_preference(kind: NotificationType, payload: NotificationPreference,
                                       request: Request, user=Depends(get_authenticated_identity)):
    repo = request.app.state.sales_copilot_repository
    await run_in_threadpool(repo.set_notification_enabled, user.user_id, kind, payload.enabled)


@router.patch("/notifications/read-all", status_code=204)
async def mark_notifications_read(request: Request, user=Depends(get_authenticated_identity)):
    await run_in_threadpool(request.app.state.sales_copilot_repository.mark_notification_read, None, user.user_id)


@router.patch("/notifications/{notification_id}/read")
async def mark_sales_notification_read(
    notification_id: str, request: Request, user=Depends(get_authenticated_identity),
):
    repo = request.app.state.sales_copilot_repository
    updated = await run_in_threadpool(repo.mark_notification_read, notification_id, user.user_id)
    if not updated:
        raise HTTPException(status_code=404, detail="Không tìm thấy thông báo.")
    return {"status": "success", "notification_id": notification_id, "read": True}


@router.patch("/notifications/{notification_id}/unread", status_code=204)
async def mark_sales_notification_unread(
    notification_id: str, request: Request, user=Depends(get_authenticated_identity),
):
    repo = request.app.state.sales_copilot_repository
    if not await run_in_threadpool(repo.mark_notification_read, notification_id, user.user_id, read=False):
        raise HTTPException(status_code=404, detail="Không tìm thấy thông báo.")


@router.delete("/notifications/read", status_code=204)
async def dismiss_read_notifications(request: Request, user=Depends(get_authenticated_identity)):
    repo = request.app.state.sales_copilot_repository
    await run_in_threadpool(repo.dismiss_notifications, user.user_id)


@router.delete("/notifications/{notification_id}", status_code=204)
async def dismiss_sales_notification(notification_id: str, request: Request, user=Depends(get_authenticated_identity)):
    repo = request.app.state.sales_copilot_repository
    if not await run_in_threadpool(repo.dismiss_notifications, user.user_id, notification_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy thông báo.")
