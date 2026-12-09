"""Scoped-admin (``showroom_manager``) endpoints, limited to the showrooms the manager runs."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from backend.app.integrations.sales_copilot_repository import AssignmentQueueConflict
from backend.app.models.auth import AuthenticatedUser
from backend.app.modules.admin.dependencies import (
    _require_showroom_manager,
    _showroom_manager_scope,
    require_showroom_manager_identity,
)
from backend.app.modules.admin.schemas import ManagerCustomerContact, ManagerCustomerCreate
from backend.app.modules.shared.dependencies import get_authenticated_identity
from backend.app.modules.shared.lead_assignment import assignment_context
from backend.app.services.public_lead_routing import WEIGHTS, LeadAssignment, intake_candidates

router = APIRouter(dependencies=[Depends(require_showroom_manager_identity)])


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
