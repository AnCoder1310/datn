"""Role matrix for every protected HTTP endpoint (docs/architecture/ROLE_BOUNDARIES.md).

Each endpoint is called with every role that must NOT reach it. The backing services are tripwires:
if a handler ran before the role check, the tripwire would turn the response into a 500. A denied
role must get exactly 403, and an anonymous caller exactly 401, before any validation or data access.
"""

from __future__ import annotations

import re

import pytest
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.testclient import TestClient

from backend.app.api.auth import create_auth_router
from backend.app.api.copilot import router as copilot_router
from backend.app.api.recorded_practice import create_recorded_practice_routers
from backend.app.api.sales_copilot import router as sales_router
from backend.app.config import Settings
from backend.app.models.auth import AuthenticatedUser
from backend.app.modules.shared.practice_errors import PracticeAPIError, practice_exception_handler
from backend.app.services.auth import AuthenticationRequiredError

ROLES = ("manager", "showroom_manager", "advisor", "customer")
ALL = frozenset(ROLES)


class Tripwire:
    """Any use means a handler ran before authorization."""

    def __getattr__(self, name):
        raise AssertionError(f"service touched before authorization: {name}")


def identity(role: str) -> AuthenticatedUser:
    return AuthenticatedUser(user_id=f"{role}-1", username=f"{role}.one", display_name=role, role=role)


async def current_user(request: Request) -> AuthenticatedUser:
    role = request.headers.get("x-test-role")
    if not role:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return identity(role)


async def practice_identity(x_test_role: str | None = Header(None)) -> AuthenticatedUser:
    if not x_test_role:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return identity(x_test_role)


class StubAuthService(Tripwire):
    async def current_user(self, token):
        if not token:
            raise AuthenticationRequiredError("missing")
        return identity(token)


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    settings = Settings(database_url=f"sqlite:///{tmp_path_factory.mktemp('rbac') / 'auth.db'}",
                        embedding_provider="hash", app_env="test")
    app = FastAPI()
    app.state.current_user = current_user
    app.state.sales_copilot_repository = Tripwire()
    app.state.sales_conversation_service = Tripwire()
    app.add_exception_handler(PracticeAPIError, practice_exception_handler)
    practice, manager = create_recorded_practice_routers(Tripwire(), practice_identity)
    for router in (sales_router, copilot_router, practice, manager, create_auth_router(StubAuthService(), settings)):
        app.include_router(router, prefix="/api/v1")
    test_client = TestClient(app, raise_server_exceptions=False)
    test_client.cookie_name = settings.auth_cookie_name
    return test_client


def allowed_roles(method: str, path: str) -> frozenset[str] | None:
    """Return the roles allowed to call an endpoint, or None when it is public/session plumbing."""
    p = path.removeprefix("/api/v1")
    if p.startswith("/sales-copilot/public/"):
        return None
    if p.startswith("/sales-copilot/manager/"):
        return frozenset({"manager"})
    if p.startswith("/sales-copilot/showroom-manager/"):
        return frozenset({"showroom_manager"})
    if p.startswith("/sales-copilot/customer/"):
        return frozenset({"customer"})
    if p.startswith(("/sales-copilot/notifications", "/sales-copilot/notification-preferences")):
        return ALL
    if p == "/sales-copilot/customers/{customer_id}/transfer":
        return frozenset({"advisor", "manager"})
    if p.startswith("/sales-copilot/"):
        return frozenset({"advisor"})
    if p.startswith("/copilot/admin/"):
        return frozenset({"manager"})
    if p.startswith("/copilot/"):
        return frozenset({"advisor"})
    if p == "/practice/scenarios":
        return frozenset({"advisor", "manager"})
    if p.startswith("/practice/"):
        return frozenset({"advisor", "manager"})  # router admits staff; advisor-only actions re-check inside
    if p.startswith("/manager/"):
        return frozenset({"manager"})
    if p.startswith(("/auth/advisors", "/auth/showroom-managers")):
        return frozenset({"manager"})
    return None  # /auth/login, /auth/me, ... are session plumbing for every role


def endpoints(app):
    for path, operations in app.openapi()["paths"].items():
        for method in operations:
            roles = allowed_roles(method, path)
            if roles is not None:
                yield method.upper(), path, roles


def concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "0123456789abcdef0123456789abcdef", path)


def call(client, method, path, role=None):
    headers = {"x-test-role": role} if role else {}
    cookies = {client.cookie_name: role} if role else {}
    client.cookies.clear()
    for key, value in cookies.items():
        client.cookies.set(key, value)
    return client.request(method, concrete(path), headers=headers, json={})


def test_matrix_covers_every_role_area(client):
    covered = {roles for _, _, roles in endpoints(client.app)}
    assert {frozenset({"manager"}), frozenset({"showroom_manager"}), frozenset({"advisor"}),
            frozenset({"customer"}), ALL} <= covered
    assert sum(1 for _ in endpoints(client.app)) > 120


def test_denied_roles_get_403_before_any_work(client):
    failures = []
    for method, path, roles in endpoints(client.app):
        for role in ROLES:
            if role in roles:
                continue
            response = call(client, method, path, role)
            if response.status_code != 403:
                failures.append(f"{role:16} {method:6} {path} -> {response.status_code}")
    assert failures == [], "\n".join(failures)


def test_anonymous_callers_get_401(client):
    failures = []
    for method, path, _roles in endpoints(client.app):
        response = call(client, method, path)
        if response.status_code != 401:
            failures.append(f"{method:6} {path} -> {response.status_code}")
    assert failures == [], "\n".join(failures)
