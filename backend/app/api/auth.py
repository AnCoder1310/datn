"""Cookie authentication endpoints and reusable current-user dependency."""

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field
from redis.exceptions import RedisError
from sqlalchemy import select

from backend.app.config import Settings
from backend.app.models.auth import (
    AccountAlreadyExistsError,
    AccountStatusChange,
    AdvisorAccount,
    AuthenticatedUser,
    ChangePasswordRequest,
    CreateAdvisorRequest,
    CreateCustomerRequest,
    CreateShowroomManagerRequest,
    LoginRequest,
    ShowroomManagerScope,
    UserRole,
)
from backend.app.services.auth import (
    AuthenticationRequiredError,
    AuthService,
    InvalidCredentialsError,
)
from backend.app.services.auth_throttle import AuthThrottle


class AuthRoute(APIRoute):
    """Keep credential input out of FastAPI's validation responses."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def route_handler(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                errors = [
                    {
                        "loc": ("body",) if error["type"] == "extra_forbidden" else error["loc"],
                        "msg": error["msg"],
                        "type": error["type"],
                    }
                    for error in exc.errors()
                ]
                raise HTTPException(status_code=422, detail=errors) from None

        return route_handler


class CurrentUserDependency:
    def __init__(self, service: AuthService, cookie_name: str) -> None:
        self._service = service
        self._cookie_name = cookie_name

    async def __call__(self, request: Request) -> AuthenticatedUser:
        return await self.authenticate(request)

    async def authenticate(self, request: Request, *, allow_password_change: bool = False) -> AuthenticatedUser:
        try:
            user = await self._service.current_user(request.cookies.get(self._cookie_name))
        except AuthenticationRequiredError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
            ) from exc
        if user.must_change_password and not allow_password_change:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Password change required.")
        return user


def build_auth_service(settings: Settings, live_events=None) -> AuthService:
    from backend.app.integrations.auth_repository import SQLAuthRepository

    repo = SQLAuthRepository(settings.database_url)
    repo.live_events = live_events
    return AuthService(
        repo,
        session_ttl=timedelta(hours=settings.auth_session_ttl_hours),
    )


def create_auth_router(service: AuthService, settings: Settings, *, throttle: AuthThrottle | None = None) -> APIRouter:
    router = APIRouter(prefix="/auth", tags=["auth"], route_class=AuthRoute)
    current_user = CurrentUserDependency(service, settings.auth_cookie_name)
    admission = throttle if throttle is not None else AuthThrottle()

    async def admit(request: Request, action: str, limit: int, seconds: int, *, username: str = "") -> None:
        # ASGI supplies the peer address. Uvicorn handles trusted proxy headers.
        source = request.client.host if request.client else "unknown"
        try:
            retry_after = await admission.consume(action, source, limit, seconds, username=username)
        except RedisError:
            raise HTTPException(
                status_code=503, detail="Authentication temporarily unavailable.", headers={"Retry-After": "5"},
            ) from None
        if retry_after:
            raise HTTPException(
                status_code=429, detail="Too many attempts. Try again later.",
                headers={"Retry-After": str(retry_after)},
            )

    async def admit_login(request: Request) -> None:
        await admit(request, "login-source", 30, 60)

    async def admit_signup(request: Request) -> None:
        await admit(request, "signup-source", 10, 300)

    rate_limit_responses = {
        429: {"description": "Too many attempts", "headers": {"Retry-After": {"schema": {"type": "integer"}}}},
        503: {"description": "Authentication temporarily unavailable"},
    }

    @router.post(
        "/login", response_model=AuthenticatedUser,
        dependencies=[Depends(admit_login)], responses=rate_limit_responses,
    )
    async def login(payload: LoginRequest, request: Request, response: Response) -> AuthenticatedUser:
        await admit(request, "login-pair", 8, 300, username=payload.username)
        try:
            token, user = await service.login(payload.username, payload.password)
        except InvalidCredentialsError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password.",
            ) from exc
        response.set_cookie(
            key=settings.auth_cookie_name,
            value=token,
            max_age=int(service.session_ttl.total_seconds()) if payload.remember_me else None,
            httponly=True,
            secure=settings.auth_cookie_secure,
            samesite="lax",
            path="/",
        )
        return user

    class SessionStatusResponse(BaseModel):
        authenticated: bool
        user: AuthenticatedUser | None = None

    @router.get("/session", response_model=SessionStatusResponse)
    async def session(request: Request) -> SessionStatusResponse:
        cookie = request.cookies.get(settings.auth_cookie_name)
        if not cookie:
            return SessionStatusResponse(authenticated=False, user=None)
        try:
            user = await service.current_user(cookie)
            return SessionStatusResponse(authenticated=True, user=user)
        except AuthenticationRequiredError:
            return SessionStatusResponse(authenticated=False, user=None)

    @router.get("/me", response_model=AuthenticatedUser)
    async def me(request: Request) -> AuthenticatedUser:
        return await current_user.authenticate(request, allow_password_change=True)

    class UpdateProfileRequest(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
        display_name: str = Field(min_length=1, max_length=200)

    @router.patch("/profile", response_model=AuthenticatedUser)
    async def update_profile(payload: UpdateProfileRequest, request: Request) -> AuthenticatedUser:
        user = await current_user(request)
        await service.update_display_name(user.user_id, payload.display_name.strip())
        return AuthenticatedUser(
            user_id=user.user_id,
            username=user.username,
            display_name=payload.display_name.strip(),
            role=user.role,
            must_change_password=user.must_change_password,
        )

    @router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
    async def change_password(payload: ChangePasswordRequest, request: Request, response: Response) -> None:
        user = await current_user.authenticate(request, allow_password_change=True)
        try:
            await service.change_password(
                user,
                payload.current_password.get_secret_value(),
                payload.new_password.get_secret_value(),
            )
        except InvalidCredentialsError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid current password.") from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
        response.delete_cookie(
            key=settings.auth_cookie_name,
            path="/",
            secure=settings.auth_cookie_secure,
            httponly=True,
            samesite="lax",
        )

    @router.post("/advisors", response_model=AuthenticatedUser, status_code=status.HTTP_201_CREATED)
    async def create_advisor(payload: CreateAdvisorRequest, request: Request) -> AuthenticatedUser:
        actor = await current_user(request)
        if actor.role is not UserRole.MANAGER:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Manager access required.")
        if not 12 <= len(payload.password) <= 1024:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Invalid password length.")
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
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already exists.") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return advisor

    @router.post("/showroom-managers", response_model=AuthenticatedUser, status_code=201)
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

    @router.get("/showroom-managers")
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

    @router.put("/showroom-managers/{manager_id}/scope", status_code=204)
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

    @router.patch("/advisors/{advisor_id}", response_model=AuthenticatedUser)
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

    @router.get("/advisors", response_model=list[AdvisorAccount])
    async def list_advisor_accounts(request: Request) -> list[AdvisorAccount]:
        actor = await current_user(request)
        if actor.role is not UserRole.MANAGER:
            raise HTTPException(status_code=403, detail="Manager access required.")
        return await service.advisor_accounts()

    @router.patch("/advisors/{advisor_id}/status", status_code=204)
    async def change_advisor_status(payload: AccountStatusChange, request: Request,
                                    advisor_id: str = Path(min_length=1, max_length=120)) -> None:
        from backend.app.integrations.sales_copilot_repository import AssignmentQueueConflict
        from backend.app.services.public_lead_routing import LeadAssignment

        actor = await current_user(request)
        if actor.role is not UserRole.MANAGER:
            raise HTTPException(status_code=403, detail="Manager access required.")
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

    @router.post(
        "/customers", response_model=AuthenticatedUser, status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(admit_signup)], responses=rate_limit_responses,
    )
    async def create_customer(payload: CreateCustomerRequest) -> AuthenticatedUser:
        """Create a customer identity. Verification/CRM linkage is completed by the portal flow."""
        try:
            return await service.create_customer(username=payload.username, display_name=payload.display_name, password=payload.password)
        except AccountAlreadyExistsError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already exists.") from exc

    @router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
    async def logout(request: Request, response: Response) -> None:
        await service.logout(request.cookies.get(settings.auth_cookie_name))
        response.delete_cookie(
            key=settings.auth_cookie_name,
            path="/",
            secure=settings.auth_cookie_secure,
            httponly=True,
            samesite="lax",
        )

    return router
