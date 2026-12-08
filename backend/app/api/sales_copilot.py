"""API endpoints for AI Sales Copilot.

Customer workspace endpoints. Private lookup uses the same service as /api/v1/copilot.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, date, datetime
from hashlib import sha256
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from backend.app.api.copilot import current_copilot_user
from backend.app.api.schedule_admin import router as schedule_router
from backend.app.integrations.appointment_guards import ACTIVE_APPOINTMENTS
from backend.app.integrations.customer_intelligence_store import AnalysisConflictError
from backend.app.integrations.sales_copilot_repository import (
    UNASSIGNED_ADVISOR,
    AppointmentConflictError,
    AssignmentQueueConflict,
)
from backend.app.knowledge.index_readiness import IndexNotReadyError, load_snapshot
from backend.app.models.auth import AccountStatusChange, AuthenticatedUser, UserRole
from backend.app.models.copilot import CopilotQueryRequest, QueryText
from backend.app.models.sales_copilot import (
    ChatMessageCreate,
    ChatMessageResponse,
    ConversationResponse,
    CustomerProfileSnapshot,
    LeadStage,
    MessageDraftResponse,
    SalesPreferences,
    SenderRole,
)
from backend.app.services.advisor_qualification import QUALIFICATION_REQUIRED
from backend.app.services.copilot_query import customer_lookup_history, run_copilot_request
from backend.app.services.customer_catalog import customer_vehicle_catalog
from backend.app.services.customer_pii import CustomerModelError, PIIUnavailableError
from backend.app.services.customer_portal import MAX_AVATAR_BYTES, CustomerPortal, public_appointment, request_cost
from backend.app.services.public_lead_routing import (
    DEFAULT_PUBLIC_LEAD_ADVISOR_ID,
    WEIGHTS,
    LeadAssignment,
    intake_candidates,
)
from backend.app.services.sales_agenda_service import SalesAgendaService, validate_interval
from backend.app.services.sales_conversation_service import SalesConversationService
from backend.app.services.sales_copilot_analyzer import SalesCopilotAnalyzer
from backend.app.services.sales_copilot_assistant import DraftKnowledgeError, SalesCopilotAssistant

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/sales-copilot", tags=["Sales Copilot"])
router.include_router(schedule_router)


def role_value(user: Any) -> str:
    """Normalize enum-backed and string-backed identities at the API boundary."""
    role = getattr(user, "role", None)
    return str(getattr(role, "value", role or "")).casefold()


def appointment_conflict(exc):
    return HTTPException(409, {"code": "appointment_conflict", "message": str(exc), "alternatives": exc.alternatives})

@router.get("/public/showrooms")
async def public_showrooms(request: Request):
    """Return active showroom choices for the public booking form."""
    return await run_in_threadpool(request.app.state.sales_copilot_repository.list_active_showrooms)

def require_manager(user: AuthenticatedUser) -> None:
    if role_value(user) != "manager":
        raise HTTPException(status_code=403, detail="Chỉ quản lý mới có quyền này.")


async def get_current_user(request: Request) -> AuthenticatedUser:
    """Use the same authenticated advisor identity for CRM and private lookup."""
    return await current_copilot_user(request)

async def get_authenticated_identity(request: Request) -> AuthenticatedUser:
    return await request.app.state.current_user(request)


class ShowroomSettings(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=160)
    address: str = Field(min_length=1, max_length=255)
    city: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=30)
    status: Literal["active", "inactive"] = "active"
    advisor_ids: list[str] = Field(default_factory=list, max_length=200)


class AdvisorIntakeSettings(BaseModel):
    capacity: int | None = Field(default=None, ge=1, le=10000)
    accepting: bool = True


class QueueAssignmentRequest(BaseModel):
    advisor_id: str | None = Field(default=None, min_length=1, max_length=120)


class QueueShowroomRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    showroom_id: str = Field(min_length=1, max_length=64)


class ManagerCustomerContact(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, min_length=6, max_length=30, pattern=r"^\+?[0-9][0-9 ().-]*$")


class ManagerCustomerCreate(ManagerCustomerContact):
    showroom_id: str = Field(min_length=1, max_length=64)
    advisor_id: str = Field(min_length=1, max_length=120)


def _showroom_manager_scope(repo, manager_id):
    membership = repo.manager_showrooms.c
    rooms = repo.showrooms.c
    return (select(rooms.id).select_from(repo.showrooms.join(repo.manager_showrooms))
            .where(membership.manager_id == manager_id, rooms.status == "active"))


def _require_showroom_manager(user):
    if user.role != UserRole.SHOWROOM_MANAGER:
        raise HTTPException(403, "Chỉ quản lý showroom được sử dụng chức năng này.")


@router.get("/showroom-manager/showrooms")
async def scoped_showrooms(request: Request, user: AuthenticatedUser = Depends(get_authenticated_identity)):
    _require_showroom_manager(user)
    repo = request.app.state.sales_copilot_repository

    def read():
        repo.ensure_schema()
        rooms = repo.showrooms
        with repo.engine.connect() as conn:
            return [dict(row) for row in conn.execute(select(rooms).where(
                rooms.c.id.in_(_showroom_manager_scope(repo, user.user_id)),
            ).order_by(rooms.c.name, rooms.c.id)).mappings()]

    return await run_in_threadpool(read)


@router.get("/showroom-manager/showrooms/{showroom_id}/customers")
async def scoped_showroom_customers(showroom_id: str, request: Request, page: int = Query(1, ge=1),
                                   page_size: int = Query(25, ge=1, le=100), q: str = Query("", max_length=120),
                                   user: AuthenticatedUser = Depends(get_authenticated_identity)):
    _require_showroom_manager(user)
    state = request.app.state
    advisors = await state.auth_service.active_advisors()
    _, eligible, _ = await intake_candidates(request)

    def read():
        repo = state.sales_copilot_repository
        routing = LeadAssignment(repo)
        with repo.engine.begin() as conn:
            repo.lock_assignments(conn)
            if conn.scalar(_showroom_manager_scope(repo, user.user_id).where(repo.showrooms.c.id == showroom_id)) is None:
                raise HTTPException(404, "Không tìm thấy showroom.")
            names = {advisor.user_id: advisor.display_name for advisor in advisors}
            customers = routing._customer_directory(conn, names, page=page, page_size=page_size, search=q, showroom_id=showroom_id)
            choices = routing.candidates(conn, eligible, showroom_id, scheduled=True, cost=WEIGHTS["new"])
            return customers | {"assignable_advisors": [
                {"id": advisor.user_id, "name": advisor.display_name}
                for advisor in advisors if advisor.user_id in choices
            ]}

    return await run_in_threadpool(read)


@router.patch("/showroom-manager/customers/{customer_id}", status_code=204)
async def scoped_customer_contact(customer_id: str, payload: ManagerCustomerContact, request: Request,
                                  user: AuthenticatedUser = Depends(get_authenticated_identity)):
    _require_showroom_manager(user)
    state = request.app.state
    repo = state.sales_copilot_repository
    audit = state.audit_repository
    fields = payload.model_dump(exclude_unset=True)

    def update():
        audit.ensure_schema()

        def in_scope(conn, showroom_id):
            return conn.scalar(_showroom_manager_scope(repo, user.user_id)
                               .where(repo.showrooms.c.id == showroom_id)) is not None

        def record(conn):
            audit.record("SHOWROOM_CUSTOMER_CONTACT_UPDATED", user.user_id, user.role, "customer", customer_id,
                         "Cập nhật liên hệ khách hàng trong phạm vi showroom.",
                         {"fields": sorted(fields)}, connection=conn)

        LeadAssignment(repo).update_customer_contact(customer_id, fields, showroom_scope=in_scope, record=record)

    try:
        await run_in_threadpool(update)
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy khách hàng.") from exc
    except AssignmentQueueConflict as exc:
        raise HTTPException(409, str(exc)) from exc


async def assignment_context(request):
    state = request.app.state
    refresh = getattr(state, "assignment_identities", None)
    prepare = getattr(state, "prepare_assignment", None)
    if prepare is not None:
        await run_in_threadpool(prepare)
    return (await intake_candidates(request) if refresh is None else ((), (), ())), refresh


@router.post("/showroom-manager/customers", status_code=201)
async def create_scoped_customer(payload: ManagerCustomerCreate, request: Request,
                                 user: AuthenticatedUser = Depends(get_authenticated_identity)):
    _require_showroom_manager(user)
    identities, refresh = await assignment_context(request)
    repo = request.app.state.sales_copilot_repository

    def create():
        def in_scope(conn, showroom_id):
            return conn.scalar(_showroom_manager_scope(repo, user.user_id)
                               .where(repo.showrooms.c.id == showroom_id)) is not None

        return LeadAssignment(repo).create_managed_customer(payload.model_dump(), user.user_id, identities[1],
                                                            refresh=refresh, showroom_scope=in_scope)

    try:
        return await run_in_threadpool(create)
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy showroom.") from exc
    except AssignmentQueueConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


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


@router.get("/advisor/me/showrooms")
async def advisor_showrooms(request: Request, user: AuthenticatedUser = Depends(get_authenticated_identity)):
    if role_value(user) != "advisor":
        raise HTTPException(403, "Chỉ tư vấn viên có quyền xem showroom được phân công của mình.")
    service = LeadAssignment(request.app.state.sales_copilot_repository)
    return await run_in_threadpool(service.advisor_showrooms, user.user_id)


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


async def showroom_audit(request, actor):
    audit = getattr(request.app.state, "audit_repository", None)
    if audit is None:
        return None
    await run_in_threadpool(audit.ensure_schema)

    def record(conn, showroom_id, before, after):
        audit.record("SHOWROOM_CHANGED", actor.user_id, "manager", "showroom", showroom_id,
                     "Quản lý cập nhật showroom và phân công nhân sự.",
                     {"before": before, "after": after}, connection=conn)

    return record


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


@router.get("/customer/me")
async def customer_workspace_identity(
    request: Request, user: AuthenticatedUser = Depends(get_authenticated_identity),
):
    """Return only the customer record linked to the authenticated identity."""
    from backend.app.models.auth import UserRole
    if user.role is not UserRole.CUSTOMER:
        raise HTTPException(status_code=403, detail="Customer access required.")
    customer = await run_in_threadpool(request.app.state.sales_copilot_repository.customer_for_auth_user, user.user_id)
    if not customer:
        raise HTTPException(status_code=404, detail="Customer profile is not linked yet.")
    return {"customer": customer}


@router.get("/customer/me/appointments")
async def customer_appointments(
    request: Request, user: AuthenticatedUser = Depends(get_authenticated_identity),
):
    """Return only appointments belonging to the authenticated customer."""
    from backend.app.models.auth import UserRole
    if user.role is not UserRole.CUSTOMER:
        raise HTTPException(status_code=403, detail="Customer access required.")
    repository = request.app.state.sales_copilot_repository
    customer = await run_in_threadpool(repository.customer_for_auth_user, user.user_id)
    if not customer:
        raise HTTPException(status_code=404, detail="Customer profile is not linked yet.")
    tasks = await run_in_threadpool(repository.list_tasks_for_customer, customer["id"])
    public_fields = ("id", "title", "starts_at", "ends_at", "location", "status")
    return {"customer_id": customer["id"], "appointments": [
        {key: task.get(key) for key in public_fields} for task in tasks
        if task.get("item_type") == "appointment" and task.get("status") != "needs_review"
    ]}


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


class AnalyzeRequest(BaseModel):
    pass


class SalesChatRequest(BaseModel):
    query: QueryText


class HistoryChatRequest(SalesChatRequest):
    analysis_id: str | None = Field(default=None, min_length=1, max_length=64)


class ProposalChanges(BaseModel):
    model_config = {"extra": "forbid"}
    confirm_overlap: bool = False
    title: str | None = Field(default=None, min_length=1, max_length=200, pattern=r"\S")
    priority: Literal["low", "medium", "high"] | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    location: str | None = Field(default=None, max_length=1000)
    description: str | None = Field(default=None, max_length=4000)
    item_type: Literal["task", "appointment"] | None = None

    @model_validator(mode="after")
    def no_empty_values(self):
        if any(getattr(self, f) is None for f in self.model_fields_set - {"starts_at", "ends_at"}):
            raise ValueError("Thay đổi cần có giá trị hợp lệ.")
        return self


class ProposalReviewRequest(BaseModel):
    approve: bool
    changes: ProposalChanges = Field(default_factory=ProposalChanges)


class MilestoneConfirmation(BaseModel):
    revoke: bool = False


def intelligence_store(request, customer_id, user):
    from backend.app.integrations.customer_intelligence_store import IntelligenceStore
    store = IntelligenceStore(request.app.state.sales_copilot_repository)
    try:
        store.authorize(customer_id, user.user_id)
    except LookupError:
        raise HTTPException(404, "Không tìm thấy khách hàng.") from None
    return store


@router.get("/customers/{customer_id}/intelligence")
async def customer_intelligence(customer_id: str, request: Request, user=Depends(get_current_user)):
    from backend.app.integrations.customer_intelligence_store import IntelligenceStore

    def load():
        store = IntelligenceStore(request.app.state.sales_copilot_repository)
        with store.repo.customer_read(customer_id, user.user_id) as conn:
            return {**store.status(customer_id, conn), "proposals": store.proposals(customer_id, conn),
                    "milestones": store.milestone_history(customer_id, conn),
                    "stage_history": store.stage_history(customer_id, conn), "chat": store.chats(customer_id, conn)}

    try:
        return await run_in_threadpool(load)
    except LookupError:
        raise HTTPException(404, "Không tìm thấy khách hàng.") from None


@router.post("/customers/{customer_id}/history-chat")
async def history_chat(customer_id: str, payload: HistoryChatRequest, request: Request, user=Depends(get_current_user)):
    from backend.app.services.customer_history import HistoryUnavailableError
    from backend.app.services.intelligence_engine import IntelligenceEngine
    try:
        return await IntelligenceEngine(request.app.state.sales_copilot_repository).chat(
            customer_id, user.user_id, payload.analysis_id, payload.query
        )
    except LookupError:
        raise HTTPException(404, "Không tìm thấy khách hàng hoặc phiên phân tích.") from None
    except HistoryUnavailableError as exc:
        raise HTTPException(409, str(exc)) from None
    except PIIUnavailableError:
        raise HTTPException(503, "Cấu hình bảo vệ dữ liệu khách hàng đang gặp lỗi. Bạn vẫn có thể đọc tin nhắn gốc trong hội thoại.") from None
    except ValueError:
        raise HTTPException(409, "Lịch sử hội thoại hiện chưa sẵn sàng. Vui lòng thử lại.") from None


@router.get("/customers/{customer_id}/analyses/{analysis_id}/messages/{message_id}")
async def analyzed_source(customer_id: str, analysis_id: str, message_id: str, request: Request, user=Depends(get_current_user)):
    from backend.app.integrations.customer_intelligence_store import IntelligenceStore

    def load():
        store = IntelligenceStore(request.app.state.sales_copilot_repository)
        with store.repo.customer_read(customer_id, user.user_id) as conn:
            analysis = store.analysis(customer_id, analysis_id, conn)
            return next((m for m in (analysis or {}).get("messages", []) if m["id"] == message_id), None)

    try:
        message = await run_in_threadpool(load)
        if message:
            return message
    except LookupError:
        pass
    raise HTTPException(404, "Tin không thuộc phạm vi phiên phân tích.")


@router.post("/customers/{customer_id}/proposals/{proposal_id}/review")
async def review_proposal(customer_id: str, proposal_id: str, payload: ProposalReviewRequest, request: Request, user=Depends(get_current_user)):
    store = intelligence_store(request, customer_id, user)
    try:
        return await run_in_threadpool(store.review, customer_id, user.user_id, proposal_id, payload.approve, payload.changes.model_dump(exclude_unset=True))
    except LookupError:
        raise HTTPException(404, "Không tìm thấy đề xuất hoặc công việc.") from None
    except AppointmentConflictError as exc:
        raise appointment_conflict(exc) from None
    except (ValueError, TypeError) as exc:
        detail = str(exc) if str(exc).startswith(("Khung giờ", "Tin nguồn", "Lịch đích", "Hãy xác nhận")) else "Dữ liệu duyệt chưa hợp lệ; lịch hẹn cần thời gian và địa điểm."
        raise HTTPException(422, detail) from None


@router.post("/customers/{customer_id}/milestones/{event_id}/confirm")
async def confirm_milestone(customer_id: str, event_id: str, payload: MilestoneConfirmation, request: Request, user=Depends(get_current_user)):
    store = intelligence_store(request, customer_id, user)
    try:
        return await run_in_threadpool(store.confirm_milestone, customer_id, user.user_id, event_id, payload.revoke)
    except LookupError:
        raise HTTPException(404, "Không tìm thấy khách hàng.") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


class UpdateTaskStatusRequest(BaseModel):
    status: Literal["pending", "in_progress", "completed", "cancelled", "needs_review"] | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200, pattern=r"\S")
    priority: Literal["low", "medium", "high"] | None = None
    due_at: datetime | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    location: str | None = Field(default=None, max_length=1000)
    item_type: Literal["task", "appointment"] | None = None
    description: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def validate_edit(self):
        if not self.model_fields_set or any(getattr(self, field) is None for field in self.model_fields_set - {"due_at", "starts_at", "ends_at"}):
            raise ValueError("Cần ít nhất một thay đổi hợp lệ.")
        return self


class ProfileFactRequest(BaseModel):
    field: Literal["interested_models", "budget_vnd", "usage_purpose", "payment_method", "down_payment_vnd", "purchase_timeline", "charging_condition"]
    value: Any

    @model_validator(mode="after")
    def validate_value(self):
        profile = CustomerProfileSnapshot.model_validate({self.field: self.value})
        self.value = getattr(profile, self.field)
        if len(str(self.value)) > 2000:
            raise ValueError("Dữ kiện quá dài.")
        if self.field in {"budget_vnd", "down_payment_vnd"} and self.value is not None and self.value < 0:
            raise ValueError("Số tiền phải không âm.")
        return self


class CreateFollowupTaskRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200, pattern=r"\S")
    priority: Literal["low", "medium", "high"] = "medium"
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    location: str = Field(default="", max_length=1000)
    item_type: Literal["task", "appointment"] = "task"
    description: str = Field(default="", max_length=4000)
    source_message_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_schedule(self):
        validate_interval(self.starts_at, self.ends_at, required=self.item_type == "appointment")
        if self.item_type == "appointment" and not self.location.strip():
            raise ValueError("Lịch hẹn cần địa điểm.")
        return self


class CreatePersonalTaskRequest(CreateFollowupTaskRequest):
    customer_id: str | None = Field(default=None, min_length=1, max_length=64)


class CustomerNoteRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    content: str = Field(min_length=1, max_length=2000)


class UpdateLeadStageRequest(BaseModel):
    stage: LeadStage | None
    reason: str = Field(default="", max_length=400)


class TransferCustomerRequest(BaseModel):
    advisor_id: str = Field(min_length=1, max_length=120)
    expected_advisor_id: str | None = Field(default=None, min_length=1, max_length=120)
    reason: str = Field(default="", max_length=400)


class RescheduleAppointmentRequest(BaseModel):
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    location: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_range(self):
        validate_interval(self.starts_at, self.ends_at, required=True)
        return self


# -------------------------------------------------------------
# Endpoints
# -------------------------------------------------------------

@router.get("/dashboard")
async def dashboard(request: Request, user: AuthenticatedUser = Depends(get_current_user),
                    activity_days: int = 7,
                    work_filter: Literal["today", "upcoming", "stale", "unscheduled", "review", "completed"] = "today",
                    work_page: int = Query(default=1, ge=1)):
    if activity_days not in (7, 30):
        raise HTTPException(status_code=422, detail="Chỉ hỗ trợ 7 hoặc 30 ngày.")
    return await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).dashboard,
                                  user.user_id, activity_days=activity_days, work_filter=work_filter, work_page=work_page)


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


NotificationType = Literal[
    "appointment", "assignment", "advisor_changed", "chat_message", "lead_transferred",
    "lead_unassigned", "manager_notice", "public_consultation", "public_test_drive", "roleplay_result", "showroom_changed",
]


class NotificationPreference(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool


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


@router.get("/calendar")
async def calendar(request: Request, week_start: date, user: AuthenticatedUser = Depends(get_current_user)):
    return await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).calendar,
                                  user.user_id, week_start)


@router.get("/tasks/overlaps")
async def task_overlaps(request: Request, starts_at: AwareDatetime, ends_at: AwareDatetime,
                        exclude_id: str | None = None, user: AuthenticatedUser = Depends(get_current_user)):
    try:
        return await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).overlaps,
                                      user.user_id, starts_at, ends_at, exclude_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/appointments/check", status_code=204)
async def check_appointment_slot(request: Request, starts_at: AwareDatetime, ends_at: AwareDatetime,
                                 exclude_id: str | None = Query(None, max_length=64),
                                 user: AuthenticatedUser = Depends(get_current_user)):
    try:
        await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).check_appointment,
                                user.user_id, starts_at, ends_at, exclude_id)
    except AppointmentConflictError as exc:
        raise appointment_conflict(exc) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/tasks", status_code=201)
async def create_personal_task(payload: CreatePersonalTaskRequest, request: Request,
                               user: AuthenticatedUser = Depends(get_current_user)):
    try:
        return await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).create,
                                      user.user_id, payload.model_dump() | {"title": payload.title.strip()})
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy khách hàng.") from exc
    except AppointmentConflictError as exc:
        raise appointment_conflict(exc) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None

@router.get("/conversations", response_model=list[dict[str, Any]], dependencies=[Depends(require_qualified_advisor)])
async def list_conversations(
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """List all customer conversations assigned to this sales rep."""
    service: SalesConversationService = request.app.state.sales_conversation_service
    rows = await run_in_threadpool(service.list_advisor_conversations, user.user_id)
    chat = getattr(request.app.state, "live_chat", None)
    if chat is not None:
        counts = await run_in_threadpool(chat.unread_counts, user, [row["conversation_id"] for row in rows])
        for row in rows:
            row["unread_count"] = counts.get(row["conversation_id"], 0)
    return rows


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse,
            dependencies=[Depends(require_conversation_access)])
async def get_conversation_details(
    conversation_id: str,
    request: Request,
    message_limit: int | None = Query(default=None, ge=1, le=100),
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Get conversation message history and current analysis state."""
    service: SalesConversationService = request.app.state.sales_conversation_service
    try:
        details = await run_in_threadpool(service.get_conversation_details, conversation_id, message_limit,
                                          user_id=user.user_id, customer=role_value(user) == "customer")
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.") from exc
    if not details:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.")
    return details


@router.get("/conversations/{conversation_id}/messages", dependencies=[Depends(require_conversation_access)])
async def get_message_page(
    conversation_id: str, request: Request, before_seq: int | None = Query(default=None, ge=1),
    limit: int = Query(default=30, ge=1, le=100), source_message_id: str | None = Query(default=None, max_length=120),
    user: AuthenticatedUser = Depends(get_current_user),
):
    if before_seq is not None and source_message_id:
        raise HTTPException(status_code=422, detail="Chỉ chọn một mốc tải tin nhắn.")
    repo = request.app.state.sales_copilot_repository
    def load_messages():
        with repo.conversation_read(conversation_id, user.user_id, customer=role_value(user) == "customer") as conn:
            return repo.list_messages(conversation_id, limit=limit, before_seq=before_seq,
                                      source_message_id=source_message_id, connection=conn)

    try:
        messages = await run_in_threadpool(load_messages)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Tin nguồn không thuộc hội thoại này hoặc đã bị xóa.") from exc
    return {"messages": messages, "next_before_seq": messages[0].seq if messages and messages[0].seq > 1 else None}


@router.patch("/conversations/{conversation_id}/profile-fact", dependencies=[Depends(require_conversation_access)])
async def confirm_profile_fact(
    conversation_id: str, payload: ProfileFactRequest, request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    repo = request.app.state.sales_copilot_repository
    service = request.app.state.sales_conversation_service
    try:
        await run_in_threadpool(repo.save_profile_override, conversation_id, payload.field, payload.value, user.user_id)
        details = await run_in_threadpool(service.get_conversation_details, conversation_id, 1, user_id=user.user_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.") from exc
    return details.profile


@router.post("/conversations/{conversation_id}/messages", response_model=ChatMessageResponse,
             dependencies=[Depends(require_conversation_access)])
async def send_sales_message(
    conversation_id: str,
    payload: ChatMessageCreate,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Sales or customer simulator appends a message to the conversation."""
    service: SalesConversationService = request.app.state.sales_conversation_service
    if payload.sender_role == SenderRole.SYSTEM:
        raise HTTPException(status_code=403, detail="Chỉ hệ thống mới được tạo tin nhắn hệ thống.")
    if role_value(user) == "customer" and payload.sender_role not in (None, SenderRole.CUSTOMER):
        raise HTTPException(status_code=403, detail="Customer chỉ được gửi tin nhắn với tư cách khách hàng.")
    role = payload.sender_role if payload.sender_role else (SenderRole.CUSTOMER if role_value(user) == "customer" else SenderRole.SALES)
    if role_value(user) == "advisor" and role == SenderRole.CUSTOMER:
        try:
            return await run_in_threadpool(service.repository.simulate_message, conversation_id, user.user_id, payload.content.strip())
        except PermissionError:
            raise HTTPException(403, "Hội thoại thật chỉ nhận tin nhắn của chính khách hàng.") from None
        except LookupError:
            raise HTTPException(404, "Không tìm thấy cuộc hội thoại.") from None
    try:
        return await run_in_threadpool(service.add_message, conversation_id, payload.content, role,
                                       advisor_id=user.user_id if role_value(user) == "advisor" else None)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.") from exc


@router.post("/conversations/{conversation_id}/analyze", dependencies=[Depends(require_conversation_access)])
async def trigger_conversation_analysis(
    conversation_id: str,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Publish a versioned customer analysis after evidence checks."""
    analyzer: SalesCopilotAnalyzer = request.app.state.sales_copilot_analyzer
    try:
        return await analyzer.analyze_conversation(conversation_id, user.user_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại hoặc phiên phân tích.") from None
    except AnalysisConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except PIIUnavailableError:
        raise HTTPException(status_code=503, detail="Chưa thể xử lý an toàn dữ liệu khách hàng. Hãy liên hệ quản trị viên.") from None
    except CustomerModelError:
        raise HTTPException(status_code=503, detail="AI phân tích khách hàng hiện chưa phản hồi. Hãy thử lại sau.") from None
    except Exception as exc:
        logger.warning("Customer analysis failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Không thể lưu phân tích khách hàng. Hãy thử lại.") from None


@router.get("/preferences", response_model=SalesPreferences)
async def get_preferences(
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Get drafting and notification preferences."""
    repo = request.app.state.sales_copilot_repository
    return await run_in_threadpool(repo.get_preferences, user.user_id)


@router.patch("/preferences", response_model=SalesPreferences)
async def update_preferences(
    payload: SalesPreferences,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Update sales feature flags."""
    repo = request.app.state.sales_copilot_repository
    payload.advisor_id = user.user_id
    return await run_in_threadpool(repo.update_preferences, payload)


@router.post("/conversations/{conversation_id}/draft", response_model=MessageDraftResponse,
             dependencies=[Depends(require_conversation_access)])
async def generate_message_draft(
    conversation_id: str,
    request: Request,
    force: bool = False,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Generate a draft only for this explicit request; sales reviews before use."""
    assistant: SalesCopilotAssistant = request.app.state.sales_copilot_assistant
    try:
        return await assistant.generate_message_draft(conversation_id, user.user_id, force=force)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.") from exc
    except AnalysisConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except PIIUnavailableError:
        raise HTTPException(status_code=503, detail="Chưa thể xử lý an toàn dữ liệu khách hàng. Hãy liên hệ quản trị viên.") from None
    except DraftKnowledgeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    except CustomerModelError:
        raise HTTPException(status_code=503, detail="Dịch vụ AI chưa tạo được bản nháp. Hãy thử lại sau. Bản đã lưu vẫn được giữ.") from None
    except Exception as exc:
        logger.warning("Customer draft failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Chưa thể lưu bản nháp. Hãy thử lại.") from None


@router.get("/conversations/{conversation_id}/draft", response_model=dict[str, Any] | None,
            dependencies=[Depends(require_conversation_access)])
async def get_saved_message_draft(
    conversation_id: str,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Read the saved draft without triggering retrieval or an LLM call."""
    repo = request.app.state.sales_copilot_repository
    def load_draft():
        with repo.conversation_read(conversation_id, user.user_id) as conn:
            return repo.get_latest_recommendation(conversation_id, "draft", connection=conn)

    try:
        return await run_in_threadpool(load_draft)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.") from exc


@router.post("/conversations/{conversation_id}/tasks", status_code=201,
             dependencies=[Depends(require_conversation_access)])
async def create_followup_task(
    conversation_id: str,
    payload: CreateFollowupTaskRequest,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return await run_in_threadpool(
            SalesAgendaService(request.app.state.sales_copilot_repository).create,
            user.user_id, payload.model_dump() | {"title": payload.title.strip()},
            conversation_id=conversation_id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.") from exc
    except AppointmentConflictError as exc:
        raise appointment_conflict(exc) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/conversations/{conversation_id}/messages/{message_id}/suggest-tasks",
             dependencies=[Depends(require_conversation_access)])
async def suggest_tasks_from_message(
    conversation_id: str,
    message_id: str,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Extract 1 or more suggested tasks/appointments from a specific chat message."""
    from backend.app.services.intelligence_engine import IntelligenceEngine
    try:
        return await IntelligenceEngine(request.app.state.sales_copilot_repository).suggest_tasks_from_message(
            conversation_id, message_id, user.user_id
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except PIIUnavailableError:
        raise HTTPException(503, "Chưa thể xử lý an toàn dữ liệu khách hàng. Hãy liên hệ quản trị viên.") from None
    except CustomerModelError:
        raise HTTPException(503, "AI chưa thể đề xuất công việc. Bạn vẫn có thể tạo công việc thủ công.") from None
    except Exception as exc:
        logger.warning("Customer task suggestion failed (%s)", type(exc).__name__)
        raise HTTPException(500, "Chưa thể hiển thị gợi ý công việc. Vui lòng thử lại.") from None



@router.post("/conversations/{conversation_id}/copilot-chat")
async def copilot_contextual_chat(
    conversation_id: str,
    payload: SalesChatRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    user: AuthenticatedUser = Depends(current_copilot_user),
):
    """Private, durable customer lookup through the shared Copilot workflow."""
    return await run_copilot_request(
        CopilotQueryRequest(query=payload.query), request, user,
        background_tasks=background_tasks, customer_conversation_id=conversation_id,
    )


@router.post("/conversations/{conversation_id}/copilot-chat/stream")
async def stream_customer_lookup(
    conversation_id: str, payload: SalesChatRequest, request: Request,
    background_tasks: BackgroundTasks, user=Depends(current_copilot_user),
):
    return await run_copilot_request(
        CopilotQueryRequest(query=payload.query), request, user, stream=True,
        background_tasks=background_tasks, customer_conversation_id=conversation_id,
    )


@router.get("/conversations/{conversation_id}/copilot-chat")
async def get_customer_lookup_history(
    conversation_id: str, request: Request, user=Depends(current_copilot_user),
    before_seq: int | None = Query(default=None, ge=1), limit: int = Query(default=20, ge=1, le=100),
):
    return await customer_lookup_history(request, user, conversation_id, before_seq=before_seq, limit=limit)


@router.post("/conversations/{conversation_id}/notes", status_code=204)
async def add_customer_note(conversation_id: str, payload: CustomerNoteRequest, request: Request,
                            user: AuthenticatedUser = Depends(get_current_user)):
    try:
        await run_in_threadpool(request.app.state.sales_copilot_repository.add_customer_note,
                                conversation_id, user.user_id, payload.content)
    except LookupError:
        raise HTTPException(404, "Không tìm thấy cuộc hội thoại.") from None


@router.patch("/conversations/{conversation_id}/lead-stage", dependencies=[Depends(require_conversation_access)])
async def update_lead_stage(
    conversation_id: str, payload: UpdateLeadStageRequest, request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    service: SalesConversationService = request.app.state.sales_conversation_service
    try:
        return await run_in_threadpool(service.update_lead_stage, conversation_id, user.user_id,
                                      payload.stage, payload.reason)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.patch("/tasks/{task_id}")
async def update_task_status(
    task_id: str,
    payload: UpdateTaskStatusRequest,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Mark follow-up task done, rescheduled, or cancelled."""
    try:
        task = await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).edit,
                                      user.user_id, task_id, payload.model_dump(exclude_unset=True))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy nhiệm vụ.") from exc
    except AppointmentConflictError as exc:
        raise appointment_conflict(exc) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"status": "success", "task_id": task_id, "new_status": payload.status, "task": task}


@router.post("/appointments/{task_id}/reschedule")
async def reschedule_appointment(task_id: str, payload: RescheduleAppointmentRequest, request: Request,
                                 user: AuthenticatedUser = Depends(get_current_user)):
    try:
        task = await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).edit,
                                       user.user_id, task_id, payload.model_dump(exclude_none=True), appointment_only=True)
    except LookupError:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch hẹn hoặc bạn không có quyền.") from None
    except AppointmentConflictError as exc:
        raise appointment_conflict(exc) from None
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"status": "success", "appointment": task}


@router.post("/appointments/{task_id}/cancel")
async def cancel_appointment(task_id: str, request: Request, user: AuthenticatedUser = Depends(get_current_user)):
    try:
        task = await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).edit,
                                       user.user_id, task_id, {"status": "cancelled"}, appointment_only=True)
    except LookupError:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch hẹn hoặc bạn không có quyền.") from None
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"status": "success", "appointment": task}


@router.post("/customers/{customer_id}/transfer")
async def transfer_customer(customer_id: str, payload: TransferCustomerRequest, request: Request,
                            user: AuthenticatedUser = Depends(get_authenticated_identity)):
    """Transfer a lead with ownership validation and an in-transaction notification."""
    if role_value(user) not in {"advisor", "manager"}:
        raise HTTPException(403, "Bạn không có quyền chuyển khách hàng này.")
    repo = request.app.state.sales_copilot_repository
    customer = await run_in_threadpool(repo.get_customer, customer_id)
    if not customer:
        raise HTTPException(status_code=404, detail="Không tìm thấy khách hàng.")
    if customer["advisor_id"] == UNASSIGNED_ADVISOR:
        raise HTTPException(409, "Hãy phân công khách đang chờ ở mục Showroom.")
    if customer["advisor_id"] != user.user_id and role_value(user) != "manager":
        raise HTTPException(status_code=403, detail="Bạn không có quyền chuyển khách hàng này.")
    if payload.expected_advisor_id is not None and customer["advisor_id"] != payload.expected_advisor_id:
        raise HTTPException(status_code=409, detail="Khách hàng đã được chuyển bởi người khác.")
    refresh = getattr(request.app.state, "assignment_identities", None)
    prepare = getattr(request.app.state, "prepare_assignment", None)
    if prepare is not None:
        await run_in_threadpool(prepare)

    identities = await intake_candidates(request) if refresh is None else None

    def validate_receiver(conn, advisor_id):
        active, eligible, _ = refresh(conn) if refresh is not None else identities
        if advisor_id not in active:
            raise HTTPException(422, "Tư vấn viên nhận bàn giao phải đang hoạt động.")
        if advisor_id not in eligible:
            raise HTTPException(422, "Tư vấn viên nhận bàn giao chưa đạt chuẩn tư vấn khách thật.")
        current = repo.get_customer(customer_id, connection=conn)
        if current and advisor_id != current["advisor_id"] and advisor_id not in LeadAssignment(repo).candidates(
            conn, [advisor_id], current["showroom_id"],
        ):
            raise HTTPException(422, "Tư vấn viên nhận bàn giao chưa thể tiếp nhận tại showroom này hoặc đã đủ tải.")
    try:
        result = await run_in_threadpool(repo.transfer_customer, customer_id, customer["advisor_id"], payload.advisor_id,
                                       actor_id=user.user_id, reason=payload.reason,
                                       validate_receiver=validate_receiver)
    except LookupError:
        raise HTTPException(status_code=409, detail="Khách hàng đã được chuyển bởi người khác.") from None
    except (AppointmentConflictError, AssignmentQueueConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"status": "success", **result}


@router.post("/seed-demo-data")
async def seed_demo_data(
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Seed or re-sync the 3 real customer conversations from message_sales.docx."""
    service: SalesConversationService = request.app.state.sales_conversation_service
    res = await run_in_threadpool(service.seed_real_conversations_from_docx, "data/message_sales.docx", user.user_id)
    return {"status": "success", "seeded": res}


class PublicEnquiryRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=8, max_length=20)
    model: str | None = Field(default=None, min_length=1, max_length=50)
    location: str | None = Field(default="Showroom VinFast", max_length=120)
    showroom_id: str | None = Field(default=None, min_length=1, max_length=64)
    notes: str | None = Field(default="", max_length=500)
    preferred_date: str | None = Field(default=None, max_length=100)


class PublicTestDriveRequest(PublicEnquiryRequest):
    model: str = Field(default="VF 7", min_length=1, max_length=50)


def _record_test_drive(repo, payload: PublicEnquiryRequest, *, advisor_id: str = DEFAULT_PUBLIC_LEAD_ADVISOR_ID,
                       auth_user_id: str | None = None, routing=None, refresh_routing=None, kind="test_drive",
                       portal_selection=False, preferred_advisor_id=None, customer_is_active=None, request_id=None):
    agenda = SalesAgendaService(repo)
    is_drive = kind == "test_drive"
    prefix = "public-test-drive" if is_drive else "public-consultation"
    request_label = "lái thử" if is_drive else "tư vấn"
    with repo.engine.begin() as connection:
        repo.lock_assignments(connection)
        if auth_user_id and customer_is_active is not None and not customer_is_active(connection, auth_user_id):
            raise HTTPException(401, "Tài khoản khách hàng đã ngừng hoạt động.")
        location = payload.location or "Showroom VinFast"
        showroom_active = True
        if payload.showroom_id:
            showroom = connection.execute(select(repo.showrooms.c.name, repo.showrooms.c.status).where(
                repo.showrooms.c.id == payload.showroom_id,
            )).first()
            showroom_active = showroom is not None and showroom.status == "active"
            if showroom:
                location = showroom.name[:120]
        requested_location = payload.showroom_id or location
        identity = [auth_user_id, payload.phone, payload.model, payload.preferred_date or "", requested_location]
        if portal_selection and preferred_advisor_id:
            identity.append(preferred_advisor_id)
        signature = json.dumps(identity, ensure_ascii=False)
        dedupe_key = f"{prefix}:{sha256(signature.encode()).hexdigest()}"
        previous = repo.get_task_by_dedupe_key(dedupe_key, connection=connection)
        if previous is None and is_drive and not preferred_advisor_id:
            legacy_key = f"public-test-drive:{payload.phone}:{payload.model}:{payload.preferred_date or ''}:{location}"
            old_key = f"{legacy_key}:{payload.showroom_id}" if payload.showroom_id else legacy_key
            if auth_user_id:
                old_key = f"{auth_user_id}:{old_key}"
            old_digest = sha256(old_key.encode()).hexdigest()
            previous = repo.get_task_by_dedupe_key(f"public-test-drive:{old_digest}", connection=connection)
            if previous is None and not payload.showroom_id and len(legacy_key) <= 120:
                previous = repo.get_task_by_dedupe_key(legacy_key, connection=connection)
        if previous and previous["status"] == "cancelled" and portal_selection and request_id:
            dedupe_key = f"{prefix}:{sha256(f'{signature}:{request_id}'.encode()).hexdigest()}"
            previous = repo.get_task_by_dedupe_key(dedupe_key, connection=connection)
        if previous:
            allowed = True
            if auth_user_id:
                try:
                    repo.customer_owned_conversation(previous["conversation_id"], auth_user_id, connection=connection)
                except LookupError:
                    allowed = False
            if allowed:
                result = {
                    "success": True,
                    "customer_id": previous["customer_id"],
                    "conversation_id": previous["conversation_id"],
                    "message": f"Yêu cầu {request_label} đã được ghi nhận trước đó.",
                }
                if portal_selection:
                    queue = repo.assignment_queue.c
                    waiting = connection.scalar(select(queue.customer_id).where(queue.customer_id == previous["customer_id"],
                                                                              queue.showroom_id == payload.showroom_id))
                    if waiting or previous["owner_sales_id"] == UNASSIGNED_ADVISOR:
                        result.update(assignment_status="waiting", message="Yêu cầu đã được ghi nhận và đang chờ phân công tại showroom đã chọn.")
                    else:
                        result.update(assignment_status="assigned", advisor_id=previous["owner_sales_id"])
                return result
        if not showroom_active:
            raise HTTPException(422, "Showroom đã ngừng tiếp nhận yêu cầu. Vui lòng chọn lại.")
        customer = repo.customer_for_auth_user(auth_user_id, connection=connection, for_update=True) if auth_user_id else None
        if refresh_routing is not None:
            routing = refresh_routing(connection)
        assignment = LeadAssignment(repo)
        reason = None
        if portal_selection or (customer and routing is not None and payload.showroom_id):
            advisor_id, selected, reason = assignment.portal_request_choice(
                connection, customer, routing[1], payload.showroom_id, preferred_advisor_id, request_cost(kind),
            )
            if not customer:
                customer_id = repo.create_customer(name=payload.name, advisor_id=advisor_id, phone=payload.phone,
                    location=location, showroom_id=payload.showroom_id,
                    auth_user_id=auth_user_id, connection=connection)
                if selected:
                    assignment.record_portal_assignment(connection, customer_id, advisor_id, selected, payload.showroom_id,
                                                        user_id=auth_user_id, preferred=preferred_advisor_id)
            else:
                customer_id = customer["id"]
                if selected and customer["advisor_id"] == UNASSIGNED_ADVISOR:
                    repo.transfer_customer(customer_id, UNASSIGNED_ADVISOR, advisor_id, actor_id=auth_user_id,
                        connection=connection, showroom_id=payload.showroom_id, source="customer_portal",
                        assignment_type="manual" if preferred_advisor_id else "automatic",
                        reason="customer_selected" if preferred_advisor_id else "weighted_least_load")
                    assignment.mark_assigned(connection, advisor_id)
                elif not reason:
                    assignment.link_current_showroom(connection, customer, payload.showroom_id, auth_user_id)
        elif customer:
            customer_id, advisor_id = customer["id"], customer["advisor_id"]
            if routing is not None and advisor_id != UNASSIGNED_ADVISOR and advisor_id not in routing[0]:
                reason = "owner_unavailable"
        else:
            selected = {}
            if routing is not None:
                advisor_id, selected = assignment.choose(connection, routing[1], payload.showroom_id)
                if not advisor_id:
                    advisor_id = UNASSIGNED_ADVISOR
                    reason = "showroom_unavailable" if payload.showroom_id else "no_capacity"
            customer_id = repo.create_customer(
                name=payload.name, advisor_id=advisor_id, phone=payload.phone,
                location=location, showroom_id=payload.showroom_id,
                auth_user_id=auth_user_id, connection=connection,
            )
            if selected:
                assignment.mark_assigned(connection, advisor_id)
                repo.record_customer_event(connection, customer_id, "assignment", "system",
                    from_advisor_id=None, to_advisor_id=advisor_id, assignment_type="automatic",
                    source=prefix.replace("-", "_"), reason="weighted_least_load", showroom_id=payload.showroom_id,
                    workload=selected["workload"], capacity=selected["capacity"], load_ratio=selected["load_ratio"])
        if reason:
            assignment.enqueue(connection, customer_id, payload.showroom_id, reason, routing[2],
                               preferred_advisor_id=preferred_advisor_id, update_choice=portal_selection)
        conversation_id = repo.get_or_create_conversation(customer_id, connection=connection)
        if not customer and payload.model:
            snapshot = CustomerProfileSnapshot(interested_models=[payload.model])
            repo.save_facts_and_snapshot(customer_id, [], snapshot, connection=connection)
        vehicle = f" xe {payload.model}" if payload.model else ""
        place = f" tại {location}" if payload.showroom_id or is_drive else ""
        content = f"Xin chào VinFast, tôi là {payload.name}. Tôi muốn đăng ký {request_label}{vehicle}{place}."
        if payload.preferred_date:
            content += f" Thời gian mong muốn: {payload.preferred_date}."
        if payload.notes:
            content += f" Nhu cầu thêm: {payload.notes}"
        source = repo.add_message(conversation_id, SenderRole.CUSTOMER, content, connection=connection)
        agenda.create(advisor_id, {
            "title": (f"Tư vấn & xếp lịch lái thử {payload.model} cho {payload.name}" if is_drive
                      else f"Xếp lịch tư vấn{vehicle} cho {payload.name}"),
            "item_type": "task",
            "priority": "high",
            "source_message_ids": [source.id],
            "due_window": payload.preferred_date,
            "location": location,
            "description": f"Khách yêu cầu {request_label} trực tuyến. Liên hệ {payload.phone}.",
            "dedupe_key": dedupe_key,
        }, conversation_id=conversation_id, connection=connection)
        repo.record_customer_event(connection, customer_id, f"{kind}_requested", auth_user_id or "public",
                                   source_message_id=source.id, model=payload.model, showroom_id=payload.showroom_id,
                                   location=location, preferred_date=payload.preferred_date,
                                   preferred_advisor_id=preferred_advisor_id,
                                   assignment_status="waiting" if reason else "assigned")
        if advisor_id != UNASSIGNED_ADVISOR and not reason:
            repo.create_notification(
                advisor_id,
                prefix.replace("-", "_"),
                f"Có khách đăng ký {request_label}",
                f"{payload.name} muốn {request_label}{vehicle}{place}.",
                {"customer_id": customer_id, "conversation_id": conversation_id, "preferred_date": payload.preferred_date},
                connection=connection,
            )

    result = {
        "success": True,
        "customer_id": customer_id,
        "conversation_id": conversation_id,
        "message": f"VinFast đã nhận yêu cầu {request_label}. Tư vấn viên sẽ liên hệ để xác nhận lịch.",
    }
    if portal_selection:
        if reason:
            message = ("Đã ghi nhận yêu cầu bàn giao. Tư vấn viên hiện tại vẫn phụ trách cho đến khi quản lý xác nhận."
                       if reason == "customer_handover" else
                       "Đã ghi nhận yêu cầu. Yêu cầu đang chờ phân công tại showroom đã chọn.")
            result.update(assignment_status="waiting", message=message)
        else:
            result.update(assignment_status="assigned", advisor_id=advisor_id)
    return result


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


# Authenticated Customer Portal. All IDs are resolved from the session.
PortalModel = Literal["VF 3", "VF 5", "VF 6", "VF 7", "VF 8", "VF 9", "VF Wild"]


async def require_customer(user: AuthenticatedUser = Depends(get_authenticated_identity)):
    if role_value(user) != "customer":
        raise HTTPException(403, "Chỉ tài khoản khách hàng có quyền truy cập.")
    return user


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


class PortalContact(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    email: str | None = Field(default=None, max_length=120, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    phone: str | None = Field(default=None, pattern=r"^0[0-9]{9,10}$")
    purchase_needs: str | None = Field(default=None, max_length=500)
    address: str | None = Field(default=None, max_length=255)


class PortalBookingRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    kind: Literal["test_drive", "consultation"]
    model: PortalModel | None = None
    showroom_id: str = Field(min_length=1, max_length=64)
    advisor_id: str | None = Field(default=None, min_length=1, max_length=120)
    starts_at: AwareDatetime | None = None
    hold_id: str | None = Field(default=None, min_length=1, max_length=64)
    request_id: UUID
    preferred_day: date | None = None
    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(pattern=r"^0[0-9]{9,10}$")
    notes: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def check_selection(self):
        if self.kind == "test_drive" and not self.model:
            raise ValueError("Chọn dòng xe để đăng ký lái thử.")
        if self.hold_id and not self.starts_at:
            raise ValueError("Giữ chỗ cần khung giờ cụ thể.")
        return self


class PortalSlot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    showroom_id: str = Field(min_length=1, max_length=64)
    starts_at: AwareDatetime


class PortalReschedule(PortalSlot):
    hold_id: str | None = Field(default=None, min_length=1, max_length=64)


class PortalHold(PortalSlot):
    advisor_id: str | None = Field(default=None, min_length=1, max_length=120)
    task_id: str | None = Field(default=None, min_length=1, max_length=64)


def _portal(request):
    state = request.app.state
    return CustomerPortal(state.sales_copilot_repository,
                          customer_is_active=getattr(getattr(state, "auth_service", None), "customer_is_active", None))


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


async def _portal_assignment_result(request, result):
    advisor_id = result.pop("advisor_id", None)
    auth = getattr(request.app.state, "auth_service", None)
    advisor = await auth.active_advisor(advisor_id) if auth and advisor_id else None
    return {**result, "advisor_name": advisor.display_name if advisor else None}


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
