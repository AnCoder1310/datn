"""Cookie authentication endpoints and reusable current-user dependency."""

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel
from redis.exceptions import RedisError

from backend.app.config import Settings
from backend.app.models.auth import (
    AccountAlreadyExistsError,
    AuthenticatedUser,
    ChangePasswordRequest,
    CreateCustomerRequest,
    LoginRequest,
    UpdateProfileRequest,
)
from backend.app.modules.admin.account_router import register_account_admin_routes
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
                detail="Vui lòng đăng nhập để tiếp tục.",
            ) from exc
        if user.must_change_password and not allow_password_change:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn cần đổi mật khẩu trước khi tiếp tục.")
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
                status_code=503, detail="Dịch vụ đăng nhập tạm thời gián đoạn. Vui lòng thử lại sau ít giây.", headers={"Retry-After": "5"},
            ) from None
        if retry_after:
            raise HTTPException(
                status_code=429, detail="Bạn đã thử quá nhiều lần. Vui lòng thử lại sau.",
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
                detail="Tên đăng nhập hoặc mật khẩu không đúng.",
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
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mật khẩu hiện tại không đúng.") from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
        response.delete_cookie(
            key=settings.auth_cookie_name,
            path="/",
            secure=settings.auth_cookie_secure,
            httponly=True,
            samesite="lax",
        )

    register_account_admin_routes(router, service, current_user)

    @router.post(
        "/customers", response_model=AuthenticatedUser, status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(admit_signup)], responses=rate_limit_responses,
    )
    async def create_customer(payload: CreateCustomerRequest) -> AuthenticatedUser:
        """Create a customer identity. Verification/CRM linkage is completed by the portal flow."""
        try:
            return await service.create_customer(username=payload.username, display_name=payload.display_name, password=payload.password)
        except AccountAlreadyExistsError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Tên đăng nhập đã tồn tại.") from exc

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
