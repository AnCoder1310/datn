"""Admin account management: advisors and showroom managers.

These routes are registered on the ``/auth`` router (paths unchanged: ``/api/v1/auth/advisors*``,
``/api/v1/auth/showroom-managers*``). Every handler requires the ``manager`` role.
"""

from fastapi import APIRouter, Depends, HTTPException, Path, Request, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select

from backend.app.models.auth import (
    AccountAlreadyExistsError,
    AccountStatusChange,
    AdvisorAccount,
    AuthenticatedUser,
    CreateAdvisorRequest,
    CreateShowroomManagerRequest,
    ShowroomManagerScope,
    UpdateProfileRequest,
    UserRole,
)
from backend.app.services.auth import AuthService


def register_account_admin_routes(router: APIRouter, service: AuthService, current_user) -> None:
    """Add the manager-only account routes to ``router`` (the ``/auth`` router)."""

    async def manager_only(request: Request) -> None:
        # Runs before body validation, so other roles get 403 instead of learning the payload shape.
        actor = await current_user(request)
        if actor.role is not UserRole.MANAGER:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Chỉ quản trị viên được thực hiện thao tác này.")

    @router.post("/advisors", response_model=AuthenticatedUser, status_code=status.HTTP_201_CREATED, dependencies=[Depends(manager_only)])
    async def create_advisor(payload: CreateAdvisorRequest, request: Request) -> AuthenticatedUser:
        actor = await current_user(request)
        if actor.role is not UserRole.MANAGER:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Chỉ quản lý mới được thực hiện thao tác này.")
        if not 12 <= len(payload.password) <= 1024:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Mật khẩu phải có từ 12 đến 1024 ký tự.")
        showroom_ids = list(dict.fromkeys(payload.showroom_ids))
        audit = getattr(request.app.state, "audit_repository", None)
        if audit is not None:
            await run_in_threadpool(audit.ensure_schema)

        def record(conn, account):
            audit.record("ADVISOR_CREATED", actor.user_id, "manager", "advisor", account.user_id,
                         "Quản lý tạo tài khoản tư vấn viên.",
                         {"showroom_ids": showroom_ids}, connection=conn)

        provision = None
        if showroom_ids:
            from backend.app.services.public_lead_routing import LeadAssignment

            repo = getattr(request.app.state, "sales_copilot_repository", None)
            if repo is None:
                raise HTTPException(status_code=422, detail="Chưa cấu hình kho showroom.")
            routing = await run_in_threadpool(LeadAssignment, repo)

            def provision(advisor_id, connection):
                routing.join_showrooms(advisor_id, showroom_ids, connection=connection)
        try:
            advisor = await service.create_advisor(
                username=payload.username,
                display_name=payload.display_name,
                password=payload.password,
                provision=provision,
                record=record if audit is not None else None,
            )
        except AccountAlreadyExistsError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Tên đăng nhập đã tồn tại.") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return advisor

    @router.post("/showroom-managers", response_model=AuthenticatedUser, status_code=201, dependencies=[Depends(manager_only)])
    async def create_showroom_manager(payload: CreateShowroomManagerRequest, request: Request) -> AuthenticatedUser:
        from backend.app.services.public_lead_routing import LeadAssignment

        actor = await current_user(request)
        if actor.role is not UserRole.MANAGER:
            raise HTTPException(403, "Chỉ quản trị viên được tạo quản lý showroom.")
        if not 12 <= len(payload.password) <= 1024:
            raise HTTPException(422, "Mật khẩu phải có từ 12 đến 1024 ký tự.")
        repo = request.app.state.sales_copilot_repository
        audit = request.app.state.audit_repository
        routing = await run_in_threadpool(LeadAssignment, repo)
        await run_in_threadpool(audit.ensure_schema)
        showroom_ids = list(dict.fromkeys(payload.showroom_ids))

        def provision(user_id, conn):
            repo.lock_assignments(conn)
            if not routing.showrooms_active(showroom_ids, connection=conn):
                raise ValueError("Chỉ có thể cấp quyền cho showroom đang hoạt động.")
            conn.execute(repo.manager_showrooms.insert(), [
                {"manager_id": user_id, "showroom_id": showroom_id} for showroom_id in showroom_ids
            ])

        def record(conn, account):
            audit.record("SHOWROOM_MANAGER_CREATED", actor.user_id, "manager", "user", account.user_id,
                         "Tạo tài khoản quản lý showroom.", {"showroom_ids": showroom_ids}, connection=conn)

        try:
            return await service.create_staff_account(username=payload.username, display_name=payload.display_name,
                                                      password=payload.password, role=UserRole.SHOWROOM_MANAGER,
                                                      provision=provision, record=record)
        except AccountAlreadyExistsError as exc:
            raise HTTPException(409, "Tên đăng nhập đã tồn tại.") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.get("/showroom-managers", dependencies=[Depends(manager_only)])
    async def list_showroom_managers(request: Request):
        actor = await current_user(request)
        if actor.role is not UserRole.MANAGER:
            raise HTTPException(403, "Chỉ quản trị viên được xem danh sách quản lý showroom.")
        accounts = await service.showroom_manager_accounts()
        repo = request.app.state.sales_copilot_repository

        def read():
            repo.ensure_schema()
            membership = repo.manager_showrooms.c
            ids_by_manager = {}
            with repo.engine.connect() as conn:
                for manager, showroom in conn.execute(select(membership.manager_id, membership.showroom_id)
                                                      .order_by(membership.showroom_id)):
                    ids_by_manager.setdefault(manager, []).append(showroom)
            return [account.model_dump() | {"showroom_ids": ids_by_manager.get(account.user_id, [])}
                    for account in accounts]

        return await run_in_threadpool(read)

    @router.put("/showroom-managers/{manager_id}/scope", status_code=204, dependencies=[Depends(manager_only)])
    async def update_showroom_manager_scope(payload: ShowroomManagerScope, request: Request,
                                            manager_id: str = Path(min_length=1, max_length=120)) -> None:
        from backend.app.services.public_lead_routing import LeadAssignment

        actor = await current_user(request)
        if actor.role is not UserRole.MANAGER:
            raise HTTPException(403, "Chỉ quản trị viên được cập nhật phạm vi quản lý.")
        repo = request.app.state.sales_copilot_repository
        audit = request.app.state.audit_repository
        showroom_ids = sorted(set(payload.showroom_ids))

        def update():
            service.prepare_assignment_accounts()
            routing = LeadAssignment(repo)
            audit.ensure_schema()
            scopes = repo.manager_showrooms
            with repo.engine.begin() as conn:
                repo.lock_assignments(conn)
                if not service.is_showroom_manager(conn, manager_id):
                    raise HTTPException(404, "Không tìm thấy quản lý showroom.")
                before = list(conn.scalars(select(scopes.c.showroom_id).where(scopes.c.manager_id == manager_id)
                                           .order_by(scopes.c.showroom_id)))
                added = set(showroom_ids) - set(before)
                if added and not routing.showrooms_active(added, connection=conn):
                    raise HTTPException(422, "Chỉ có thể cấp quyền cho showroom đang hoạt động.")
                if before == showroom_ids:
                    return
                conn.execute(scopes.delete().where(scopes.c.manager_id == manager_id))
                if showroom_ids:
                    conn.execute(scopes.insert(), [
                        {"manager_id": manager_id, "showroom_id": showroom_id} for showroom_id in showroom_ids
                    ])
                audit.record("SHOWROOM_MANAGER_SCOPE_CHANGED", actor.user_id, "manager", "user", manager_id,
                             "Cập nhật phạm vi quản lý showroom.", {"before": before, "after": showroom_ids}, connection=conn)

        await run_in_threadpool(update)

    @router.patch("/advisors/{advisor_id}", response_model=AuthenticatedUser, dependencies=[Depends(manager_only)])
    async def rename_advisor(payload: UpdateProfileRequest, request: Request,
                             advisor_id: str = Path(min_length=1, max_length=120)) -> AuthenticatedUser:
        actor = await current_user(request)
        if actor.role is not UserRole.MANAGER:
            raise HTTPException(status_code=403, detail="Chỉ quản lý được sửa tên tư vấn viên.")
        audit = getattr(request.app.state, "audit_repository", None)
        if audit is not None:
            await run_in_threadpool(audit.ensure_schema)

        def record(conn, target, before, after):
            audit.record("ADVISOR_RENAMED", actor.user_id, "manager", "advisor", target,
                         "Quản lý cập nhật tên tư vấn viên.",
                         {"before": {"display_name": before}, "after": {"display_name": after}}, connection=conn)

        advisor = await service.rename_advisor(advisor_id, payload.display_name,
                                               record=record if audit is not None else None)
        if advisor is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy tư vấn viên đang hoạt động.")
        return advisor

    @router.get("/advisors", response_model=list[AdvisorAccount], dependencies=[Depends(manager_only)])
    async def list_advisor_accounts(request: Request) -> list[AdvisorAccount]:
        actor = await current_user(request)
        if actor.role is not UserRole.MANAGER:
            raise HTTPException(status_code=403, detail="Chỉ quản lý mới được thực hiện thao tác này.")
        return await service.advisor_accounts()

    @router.patch("/advisors/{advisor_id}/status", status_code=204, dependencies=[Depends(manager_only)])
    async def change_advisor_status(payload: AccountStatusChange, request: Request,
                                    advisor_id: str = Path(min_length=1, max_length=120)) -> None:
        from backend.app.integrations.sales_copilot_repository import AssignmentQueueConflict
        from backend.app.services.public_lead_routing import LeadAssignment

        actor = await current_user(request)
        if actor.role is not UserRole.MANAGER:
            raise HTTPException(status_code=403, detail="Chỉ quản lý mới được thực hiện thao tác này.")
        repo = request.app.state.sales_copilot_repository
        audit = request.app.state.audit_repository
        routing = await run_in_threadpool(LeadAssignment, repo)
        await run_in_threadpool(audit.ensure_schema)

        def record(conn, target, active):
            audit.record("ADVISOR_STATUS_CHANGED", actor.user_id, "manager", "advisor", target,
                         "Quản lý cập nhật trạng thái tài khoản tư vấn viên.",
                         {"before": {"active": not active}, "after": {"active": active}}, connection=conn)

        try:
            await service.set_advisor_active(advisor_id, payload.active, lock=repo.lock_assignments,
                                             guard=routing.require_advisor_handover, record=record)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail="Không tìm thấy tư vấn viên.") from exc
        except AssignmentQueueConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
