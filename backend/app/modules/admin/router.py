"""System-admin (``manager``) endpoints: customers, showrooms, lead assignment, advisor intake."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from backend.app.integrations.appointment_guards import ACTIVE_APPOINTMENTS
from backend.app.integrations.sales_copilot_repository import AppointmentConflictError, AssignmentQueueConflict
from backend.app.models.auth import AccountStatusChange, AuthenticatedUser
from backend.app.modules.admin.dependencies import require_manager, require_manager_identity
from backend.app.modules.admin.schemas import (
    AdvisorIntakeSettings,
    ManagerCustomerContact,
    ManagerCustomerCreate,
    QueueAssignmentRequest,
    QueueShowroomRequest,
    ShowroomSettings,
)
from backend.app.modules.admin.services import showroom_audit
from backend.app.modules.shared.dependencies import get_authenticated_identity
from backend.app.modules.shared.http_errors import appointment_conflict
from backend.app.modules.shared.lead_assignment import assignment_context
from backend.app.services.public_lead_routing import LeadAssignment, intake_candidates
from backend.app.services.sales_agenda_service import SalesAgendaService

router = APIRouter(dependencies=[Depends(require_manager_identity)])


@router.get("/manager/customers")
async def manager_customers(request: Request, page: int = Query(1, ge=1),
                            page_size: int = Query(25, ge=1, le=100), q: str = Query("", max_length=120),
                            showroom_id: str | None = Query(None, max_length=64),
                            advisor_id: str | None = Query(None, max_length=120),
                            profile_source: Literal["operational", "demo"] = Query("operational"),
                            user: AuthenticatedUser = Depends(get_authenticated_identity)):
    require_manager(user)
    state = request.app.state
    advisors = await state.auth_service.active_advisors()
    result = await run_in_threadpool(LeadAssignment(state.sales_copilot_repository).manager_customers,
                                     advisors, page=page, page_size=page_size, search=q,
                                     showroom_id=showroom_id, advisor_id=advisor_id, demo_only=profile_source == "demo")
    account_ids = {row["auth_user_id"] for row in result["items"] if row["auth_user_id"]}
    statuses = await state.auth_service.customer_statuses(account_ids)
    for row in result["items"]:
        account_id = row.pop("auth_user_id")
        row["account_linked"] = bool(account_id)
        row["account_active"] = statuses.get(account_id)
    return result


@router.patch("/manager/customers/{customer_id}/account-status", status_code=204)
async def change_customer_account_status(customer_id: str, payload: AccountStatusChange, request: Request,
                                         user: AuthenticatedUser = Depends(get_authenticated_identity)):
    require_manager(user)
    state = request.app.state
    repo = state.sales_copilot_repository
    audit = state.audit_repository
    await run_in_threadpool(repo.ensure_schema)
    await run_in_threadpool(audit.ensure_schema)

    def resolve(conn, target):
        customers = repo.customers.c
        return conn.scalar(select(customers.auth_user_id).where(customers.id == target))

    def guard(conn, target, auth_id):
        tasks = repo.tasks.c
        holds = repo.appointment_holds.c
        now = datetime.now(UTC)
        upcoming = conn.scalar(select(tasks.id).where(
            tasks.customer_id == target, tasks.item_type == "appointment",
            tasks.status.in_(ACTIVE_APPOINTMENTS), tasks.ends_at > now,
        ).limit(1))
        reservation = conn.scalar(select(holds.id).where(holds.auth_user_id == auth_id, holds.expires_at > now).limit(1))
        if upcoming or reservation:
            raise AssignmentQueueConflict("Cần xử lý lịch hẹn và lượt giữ chỗ còn hiệu lực trước khi vô hiệu hóa tài khoản.")

    def record(conn, target, active):
        audit.record("CUSTOMER_ACCOUNT_STATUS_CHANGED", user.user_id, "manager", "customer", target,
                     "Quản lý cập nhật trạng thái tài khoản khách hàng.",
                     {"before": {"active": not active}, "after": {"active": active}}, connection=conn)

    try:
        await state.auth_service.set_customer_active(customer_id, payload.active,
                                                     lock=repo.lock_assignments, guard=guard, record=record, resolve=resolve)
    except LookupError as exc:
        raise HTTPException(404, "Hồ sơ khách hàng chưa có tài khoản liên kết.") from exc
    except AssignmentQueueConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/manager/customers", status_code=201)
async def create_manager_customer(payload: ManagerCustomerCreate, request: Request,
                                  user: AuthenticatedUser = Depends(get_authenticated_identity)):
    require_manager(user)
    identities, refresh = await assignment_context(request)
    service = LeadAssignment(request.app.state.sales_copilot_repository)
    try:
        return await run_in_threadpool(service.create_managed_customer, payload.model_dump(), user.user_id,
                                       identities[1], refresh=refresh)
    except AssignmentQueueConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.patch("/manager/customers/{customer_id}", status_code=204)
async def update_manager_customer(customer_id: str, payload: ManagerCustomerContact, request: Request,
                                  user: AuthenticatedUser = Depends(get_authenticated_identity)):
    require_manager(user)
    service = LeadAssignment(request.app.state.sales_copilot_repository)
    try:
        await run_in_threadpool(service.update_customer_contact, customer_id, payload.model_dump(exclude_unset=True))
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy khách hàng.") from exc
    except AssignmentQueueConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/manager/customers/{customer_id}/transfer-options")
async def manager_transfer_options(customer_id: str, request: Request,
                                   user: AuthenticatedUser = Depends(get_authenticated_identity)):
    require_manager(user)
    _, eligible, _ = await intake_candidates(request)
    advisors = await request.app.state.auth_service.active_advisors()
    service = LeadAssignment(request.app.state.sales_copilot_repository)
    try:
        return await run_in_threadpool(service.transfer_options, customer_id, advisors, eligible)
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy khách hàng.") from exc
    except AssignmentQueueConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/manager/showrooms")
async def manager_showrooms(request: Request, user: AuthenticatedUser = Depends(get_authenticated_identity)):
    require_manager(user)
    service = LeadAssignment(request.app.state.sales_copilot_repository)
    return await run_in_threadpool(service.showrooms)


@router.get("/manager/showrooms/{showroom_id}")
async def manager_showroom_detail(showroom_id: str, request: Request, page: int = Query(1, ge=1),
                                  page_size: int = Query(25, ge=1, le=100),
                                  q: str = Query("", max_length=120),
                                  user: AuthenticatedUser = Depends(get_authenticated_identity)):
    require_manager(user)
    _, eligible, _ = await intake_candidates(request)
    advisors = await request.app.state.auth_service.active_advisors()
    service = LeadAssignment(request.app.state.sales_copilot_repository)
    try:
        return await run_in_threadpool(service.showroom_detail, showroom_id, advisors, eligible, page=page, page_size=page_size, search=q)
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy showroom.") from exc


@router.delete("/manager/showrooms/{showroom_id}", status_code=204)
async def delete_manager_showroom(showroom_id: str, request: Request, user: AuthenticatedUser = Depends(get_authenticated_identity)):
    require_manager(user)
    try:
        await run_in_threadpool(LeadAssignment(request.app.state.sales_copilot_repository).delete_showroom,
                                showroom_id, record=await showroom_audit(request, user))
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy showroom.") from exc
    except AssignmentQueueConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/manager/showrooms/{showroom_id}/review-assignment")
async def review_manager_showroom(showroom_id: str, request: Request, user: AuthenticatedUser = Depends(get_authenticated_identity)):
    require_manager(user)
    identities, refresh = await assignment_context(request)
    try:
        return await run_in_threadpool(LeadAssignment(request.app.state.sales_copilot_repository).review_showroom,
                                       showroom_id, identities[1], identities[2], refresh=refresh)
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy showroom.") from exc


@router.post("/manager/showrooms", status_code=201)
@router.put("/manager/showrooms/{showroom_id}")
async def save_manager_showroom(payload: ShowroomSettings, request: Request, showroom_id: str | None = None,
                                user: AuthenticatedUser = Depends(get_authenticated_identity)):
    require_manager(user)
    identities, refresh = await assignment_context(request)
    service = LeadAssignment(request.app.state.sales_copilot_repository)
    try:
        return await run_in_threadpool(service.save_showroom, showroom_id, payload.model_dump(),
                                       identities[0], refresh=refresh, managers=identities[2],
                                       record=await showroom_audit(request, user))
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy showroom.") from exc
    except AssignmentQueueConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/manager/assignment-overview")
async def manager_assignment_overview(request: Request, user: AuthenticatedUser = Depends(get_authenticated_identity),
                                      page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=100),
                                      q: str = Query("", max_length=120), showroom_id: str | None = Query(None, max_length=64),
                                      order: Literal["asc", "desc"] = Query("asc")):
    require_manager(user)
    state = request.app.state
    identities, refresh = await assignment_context(request)
    advisors = await state.auth_service.active_advisors()
    return await run_in_threadpool(LeadAssignment(state.sales_copilot_repository).manager_overview,
                                   advisors, identities[1], refresh=refresh, page=page, page_size=page_size,
                                   search=q, showroom_id=showroom_id, ascending=order == "asc")


@router.put("/manager/advisors/{advisor_id}/intake")
async def manager_advisor_intake(advisor_id: str, payload: AdvisorIntakeSettings, request: Request,
                                 user: AuthenticatedUser = Depends(get_authenticated_identity)):
    require_manager(user)
    identities, refresh = await assignment_context(request)
    try:
        return await run_in_threadpool(LeadAssignment(request.app.state.sales_copilot_repository).save_intake,
                                       advisor_id, payload.model_dump(), identities[0], refresh=refresh)
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy tư vấn viên đang hoạt động.") from exc


@router.post("/manager/assignment-queue/{customer_id}/assign")
async def manager_assign_waiting(customer_id: str, payload: QueueAssignmentRequest, request: Request,
                                 user: AuthenticatedUser = Depends(get_authenticated_identity)):
    require_manager(user)
    identities, refresh = await assignment_context(request)
    try:
        return await run_in_threadpool(LeadAssignment(request.app.state.sales_copilot_repository).assign_queued,
                                       customer_id, user.user_id, identities[1], payload.advisor_id, refresh=refresh)
    except LookupError as exc:
        raise HTTPException(404, "Yêu cầu đã được xử lý hoặc không còn trong hàng chờ.") from exc
    except AppointmentConflictError as exc:
        raise appointment_conflict(exc) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.patch("/manager/assignment-queue/{customer_id}/showroom", status_code=204)
async def manager_move_waiting(customer_id: str, payload: QueueShowroomRequest, request: Request,
                               user: AuthenticatedUser = Depends(get_authenticated_identity)):
    require_manager(user)
    identities, refresh = await assignment_context(request)
    try:
        await run_in_threadpool(LeadAssignment(request.app.state.sales_copilot_repository).move_waiting,
                                customer_id, payload.showroom_id, identities[2], refresh=refresh)
    except LookupError as exc:
        raise HTTPException(404, "Yêu cầu đã được xử lý hoặc không còn trong hàng chờ.") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/manager/customers/{customer_id}/assignment-history")
async def manager_assignment_history(customer_id: str, request: Request,
                                     user: AuthenticatedUser = Depends(get_authenticated_identity)):
    require_manager(user)
    try:
        return await run_in_threadpool(LeadAssignment(request.app.state.sales_copilot_repository).history, customer_id)
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy khách hàng.") from exc


@router.get("/manager/lead-attention")
async def manager_lead_attention(request: Request, user: AuthenticatedUser = Depends(get_authenticated_identity),
                                 page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
                                 q: str = Query("", max_length=120), advisor_id: str | None = Query(None, max_length=120),
                                 sort: Literal["overdue", "drives"] | None = Query(None),
                                 order: Literal["asc", "desc"] = Query("desc")):
    require_manager(user)
    return await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).manager_attention,
                                   page_size, page=page, search=q, advisor_id=advisor_id, sort=sort, ascending=order == "asc")


@router.get("/manager/advisor-qualification")
async def manager_advisor_qualification(request: Request, user: AuthenticatedUser = Depends(get_authenticated_identity)):
    """Return server-computed qualification state for every active advisor."""
    require_manager(user)
    advisors = await request.app.state.auth_service.active_advisors()
    checker = getattr(request.app.state, "advisor_qualification_details", None)
    rows = []
    for advisor in advisors:
        details = await checker(advisor.user_id) if checker else {"qualified": False, "status": "NOT_CONFIGURED"}
        rows.append({"advisor_id": advisor.user_id, "display_name": advisor.display_name, **details})
    return rows
