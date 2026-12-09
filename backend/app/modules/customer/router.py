"""Customer-facing endpoints: public showroom/test-drive intake and the signed-in Customer Portal."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from backend.app.core.permissions import role_value
from backend.app.integrations.sales_copilot_repository import AppointmentConflictError
from backend.app.knowledge.index_readiness import IndexNotReadyError, load_snapshot
from backend.app.models.auth import AuthenticatedUser
from backend.app.modules.customer.dependencies import _portal, require_customer
from backend.app.modules.customer.schemas import (
    PortalBookingRequest,
    PortalContact,
    PortalHold,
    PortalModel,
    PortalReschedule,
    PublicEnquiryRequest,
    PublicTestDriveRequest,
)
from backend.app.modules.customer.services import _portal_assignment_result, _record_test_drive
from backend.app.modules.shared.dependencies import get_authenticated_identity
from backend.app.modules.shared.http_errors import appointment_conflict
from backend.app.modules.shared.lead_assignment import assignment_context
from backend.app.services.customer_catalog import customer_vehicle_catalog
from backend.app.services.customer_portal import MAX_AVATAR_BYTES, public_appointment
from backend.app.services.public_lead_routing import intake_candidates

logger = logging.getLogger(__name__)
router = APIRouter()

@router.get("/public/showrooms")
async def public_showrooms(request: Request):
    """Return active showroom choices for the public booking form."""
    return await run_in_threadpool(request.app.state.sales_copilot_repository.list_active_showrooms)


@router.get("/customer/me")
async def customer_workspace_identity(
    request: Request, user: AuthenticatedUser = Depends(get_authenticated_identity),
):
    """Return only the customer record linked to the authenticated identity."""
    from backend.app.models.auth import UserRole
    if user.role is not UserRole.CUSTOMER:
        raise HTTPException(status_code=403, detail="Chức năng này chỉ dành cho tài khoản khách hàng.")
    customer = await run_in_threadpool(request.app.state.sales_copilot_repository.customer_for_auth_user, user.user_id)
    if not customer:
        raise HTTPException(status_code=404, detail="Tài khoản chưa được liên kết với hồ sơ khách hàng.")
    return {"customer": customer}


@router.get("/customer/me/appointments")
async def customer_appointments(
    request: Request, user: AuthenticatedUser = Depends(get_authenticated_identity),
):
    """Return only appointments belonging to the authenticated customer."""
    from backend.app.models.auth import UserRole
    if user.role is not UserRole.CUSTOMER:
        raise HTTPException(status_code=403, detail="Chức năng này chỉ dành cho tài khoản khách hàng.")
    repository = request.app.state.sales_copilot_repository
    customer = await run_in_threadpool(repository.customer_for_auth_user, user.user_id)
    if not customer:
        raise HTTPException(status_code=404, detail="Tài khoản chưa được liên kết với hồ sơ khách hàng.")
    tasks = await run_in_threadpool(repository.list_tasks_for_customer, customer["id"])
    public_fields = ("id", "title", "starts_at", "ends_at", "location", "status")
    return {"customer_id": customer["id"], "appointments": [
        {key: task.get(key) for key in public_fields} for task in tasks
        if task.get("item_type") == "appointment" and task.get("status") != "needs_review"
    ]}


@router.post("/public/test-drive", status_code=201)
async def submit_public_test_drive(payload: PublicTestDriveRequest, request: Request):
    """Record the public enquiry and its follow-up together."""
    try:
        repo = request.app.state.sales_copilot_repository
        auth_user_id = None
        current_user_dependency = getattr(request.app.state, "current_user", None)
        identity = None
        if current_user_dependency is not None:
            try:
                identity = await current_user_dependency(request)
                if role_value(identity) == "customer":
                    auth_user_id = identity.user_id
            except HTTPException:
                # Anonymous public booking is a supported workflow.
                pass
        routing, refresh = await assignment_context(request)
        if getattr(request.app.state, "auth_service", None) is None and getattr(
            request.app.state, "public_lead_allow_demo_fallback", True,
        ):
            routing = None
        result = await run_in_threadpool(
            _record_test_drive, repo, payload, auth_user_id=auth_user_id,
            routing=routing, refresh_routing=refresh,
        )
        if not auth_user_id:
            if identity and role_value(identity) in {"advisor", "manager"}:
                try:
                    await run_in_threadpool(request.app.state.sales_copilot_repository.owned_conversation,
                                            result["conversation_id"], identity.user_id)
                except LookupError:
                    result.update(customer_id=None, conversation_id=None)
            else:
                result.update(customer_id=None, conversation_id=None)
        return result
    except SQLAlchemyError as exc:
        logger.error("Public test-drive storage unavailable (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Chưa thể lưu đăng ký lái thử. Vui lòng thử lại.") from exc


@router.get("/customer/me/vehicles")
async def portal_vehicles(request: Request, _: AuthenticatedUser = Depends(require_customer)):
    def load():
        publication = getattr(request.app.state, "knowledge_publication", None)
        snapshot, _loader = publication.capture() if publication is not None else (None, None)
        return customer_vehicle_catalog((snapshot or load_snapshot()).documents)

    try:
        return await run_in_threadpool(load)
    except (IndexNotReadyError, OSError, ValueError, SQLAlchemyError) as exc:
        raise HTTPException(503, "Chưa tải được danh mục xe. Vui lòng thử lại.") from exc


@router.get("/customer/me/portal")
async def portal_summary(request: Request, user: AuthenticatedUser = Depends(require_customer)):
    result = await run_in_threadpool(_portal(request).overview, user.user_id)
    advisor_id = result.pop("advisor_id")
    auth = getattr(request.app.state, "auth_service", None)
    advisor = await auth.active_advisor(advisor_id) if advisor_id and auth else None
    result["advisor_name"] = advisor.display_name if advisor else None
    return result


@router.patch("/customer/me/contact", status_code=204)
async def portal_contact(payload: PortalContact, request: Request, user: AuthenticatedUser = Depends(require_customer)):
    changes = payload.model_dump(exclude_unset=True)
    if changes:
        await run_in_threadpool(_portal(request).save_preferences, user.user_id, changes)


@router.get("/customer/me/avatar")
async def portal_avatar(request: Request, user: AuthenticatedUser = Depends(require_customer)):
    image = await run_in_threadpool(_portal(request).avatar, user.user_id)
    if image is None:
        raise HTTPException(404, "Chưa có ảnh đại diện.")
    return Response(image, media_type="image/jpeg", headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.put("/customer/me/avatar", status_code=204)
async def portal_save_avatar(request: Request, user: AuthenticatedUser = Depends(require_customer)):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_AVATAR_BYTES:
            raise HTTPException(413, "Ảnh đại diện phải dưới 1 MB.")
        data.extend(chunk)
    try:
        await run_in_threadpool(_portal(request).save_avatar, user.user_id, bytes(data))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/customer/me/avatar", status_code=204)
async def portal_remove_avatar(request: Request, user: AuthenticatedUser = Depends(require_customer)):
    await run_in_threadpool(_portal(request).save_avatar, user.user_id)


@router.put("/customer/me/favorites/{model}", status_code=204)
async def portal_save_favorite(model: PortalModel, request: Request, user: AuthenticatedUser = Depends(require_customer)):
    await run_in_threadpool(_portal(request).save_preferences, user.user_id, favorite=model, saved=True)


@router.delete("/customer/me/favorites/{model}", status_code=204)
async def portal_remove_favorite(model: PortalModel, request: Request, user: AuthenticatedUser = Depends(require_customer)):
    await run_in_threadpool(_portal(request).save_preferences, user.user_id, favorite=model)


@router.get("/customer/me/slots")
async def portal_slots(request: Request, showroom_id: str, day: date, task_id: str | None = None,
                       advisor_id: str | None = Query(None, min_length=1, max_length=120),
                       user: AuthenticatedUser = Depends(require_customer)):
    _, eligible, _ = await intake_candidates(request)
    try:
        slots = await run_in_threadpool(_portal(request).availability, user.user_id, showroom_id, day,
                                       eligible, preferred=advisor_id, task_id=task_id)
        return {"slots": slots}
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy lịch hẹn.") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/customer/me/showrooms")
async def portal_showrooms(request: Request, kind: Literal["test_drive", "consultation"] = "consultation",
                           task_id: str | None = Query(None, min_length=1, max_length=64),
                           user: AuthenticatedUser = Depends(require_customer)):
    active, eligible, _ = await intake_candidates(request)
    try:
        return await run_in_threadpool(_portal(request).booking_showrooms, user.user_id, eligible, kind,
                                       active=active, task_id=task_id)
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy lịch hẹn.") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/customer/me/showrooms/{showroom_id}/advisors")
async def portal_advisors(showroom_id: str, request: Request, kind: Literal["test_drive", "consultation"] = "consultation",
                          user: AuthenticatedUser = Depends(require_customer)):
    _, eligible, _ = await intake_candidates(request)
    auth = getattr(request.app.state, "auth_service", None)
    advisors = await auth.active_advisors() if auth else []
    try:
        return await run_in_threadpool(_portal(request).advisor_choices, user.user_id, showroom_id, advisors, eligible, kind)
    except LookupError as exc:
        raise HTTPException(404, "Showroom đã ngừng tiếp nhận. Vui lòng chọn showroom khác.") from exc


@router.post("/customer/me/bookings", status_code=201)
async def portal_booking(payload: PortalBookingRequest, request: Request, user: AuthenticatedUser = Depends(require_customer)):
    portal = _portal(request)
    routing, refresh = await assignment_context(request)
    if payload.starts_at:
        try:
            booking = await run_in_threadpool(portal.book, user.user_id, eligible=routing[1], refresh=refresh,
                start=payload.starts_at, showroom=payload.showroom_id, preferred=payload.advisor_id, kind=payload.kind, model=payload.model,
                request_id=payload.request_id, hold_id=payload.hold_id, name=payload.name, phone=payload.phone, notes=payload.notes)
        except AppointmentConflictError as exc:
            raise appointment_conflict(exc) from exc
        except (ValueError, LookupError) as exc:
            raise HTTPException(409, str(exc)) from exc
        result = {"status": "confirmed", "assignment_status": "assigned",
                  "appointment": public_appointment(booking, datetime.now(UTC)), "conversation_id": booking["conversation_id"],
                  "advisor_id": booking["owner_sales_id"]}
        return await _portal_assignment_result(request, result)
    enquiry = PublicEnquiryRequest(name=payload.name, phone=payload.phone, model=payload.model,
                                   showroom_id=payload.showroom_id, notes=payload.notes,
                                   preferred_date=payload.preferred_day.isoformat() if payload.preferred_day else None)
    try:
        result = await run_in_threadpool(_record_test_drive, portal.repo, enquiry, auth_user_id=user.user_id,
                                         routing=routing, refresh_routing=refresh, kind=payload.kind,
                                         portal_selection=True, preferred_advisor_id=payload.advisor_id,
                                         customer_is_active=portal.customer_is_active, request_id=payload.request_id)
    except (AppointmentConflictError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return await _portal_assignment_result(request, {"status": "requested", **result})


@router.delete("/customer/me/requests/{request_id}", status_code=204)
async def portal_withdraw_request(request_id: str, request: Request, user: AuthenticatedUser = Depends(require_customer)):
    try:
        await run_in_threadpool(_portal(request).withdraw_request, user.user_id, request_id)
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy yêu cầu.") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.patch("/customer/me/bookings/{task_id}")
async def portal_reschedule(task_id: str, payload: PortalReschedule, request: Request,
                            user: AuthenticatedUser = Depends(require_customer)):
    routing, refresh = await assignment_context(request)
    try:
        updated = await run_in_threadpool(_portal(request).book, user.user_id, eligible=routing[1],
            refresh=refresh, task_id=task_id, start=payload.starts_at, showroom=payload.showroom_id, hold_id=payload.hold_id)
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy lịch hẹn.") from exc
    except AppointmentConflictError as exc:
        raise appointment_conflict(exc) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return public_appointment(updated, datetime.now(UTC))


@router.post("/customer/me/appointment-holds", status_code=201)
async def portal_reserve_slot(payload: PortalHold, request: Request, user: AuthenticatedUser = Depends(require_customer)):
    routing, refresh = await assignment_context(request)
    try:
        return await run_in_threadpool(_portal(request).reserve, user.user_id, eligible=routing[1],
            refresh=refresh, start=payload.starts_at, showroom=payload.showroom_id,
            preferred=payload.advisor_id, task_id=payload.task_id)
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy lịch hẹn.") from exc
    except AppointmentConflictError as exc:
        raise appointment_conflict(exc) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.delete("/customer/me/appointment-holds/{hold_id}", status_code=204)
async def portal_release_hold(hold_id: str, request: Request, user: AuthenticatedUser = Depends(require_customer)):
    await run_in_threadpool(_portal(request).release_hold, user.user_id, hold_id)


@router.delete("/customer/me/bookings/{task_id}", status_code=204)
async def portal_cancel(task_id: str, request: Request, user: AuthenticatedUser = Depends(require_customer)):
    try:
        await run_in_threadpool(_portal(request).book, user.user_id, eligible=(), refresh=None, task_id=task_id)
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy lịch hẹn.") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
