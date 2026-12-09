from datetime import timedelta

import httpx
import pytest
from fastapi import FastAPI

from backend.app.api.auth import create_auth_router
from backend.app.config import Settings
from backend.app.integrations.auth_repository import SQLAuthRepository
from backend.app.models.auth import UserRole
from backend.app.services.auth import AuthService


async def build_test_app(tmp_path, *, secure_cookie: bool = False) -> FastAPI:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'auth.db'}",
        auth_cookie_secure=secure_cookie,
        embedding_provider="hash",
        app_env="test",
    )
    service = AuthService(SQLAuthRepository(settings.database_url), session_ttl=timedelta(hours=2))
    await service.seed_user(
        user_id="advisor-1",
        username="advisor.one",
        display_name="Advisor One",
        role=UserRole.ADVISOR,
        password="correct horse battery staple",
    )
    await service.seed_user(
        user_id="manager-1",
        username="manager.one",
        display_name="Manager One",
        role=UserRole.MANAGER,
        password="manager secure password",
    )
    app = FastAPI()
    app.include_router(create_auth_router(service, settings), prefix="/api/v1")
    return app


@pytest.mark.asyncio
async def test_login_me_logout_cookie_flow(tmp_path):
    app = await build_test_app(tmp_path)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        anon_session = await client.get("/api/v1/auth/session")
        assert anon_session.status_code == 200
        assert anon_session.json() == {"authenticated": False, "user": None}
        assert (await client.get("/api/v1/auth/me")).status_code == 401
        rejected = await client.post(
            "/api/v1/auth/login",
            json={"username": "advisor.one", "password": "wrong password"},
        )
        assert rejected.status_code == 401
        assert rejected.json() == {"detail": "Tên đăng nhập hoặc mật khẩu không đúng."}

        login = await client.post(
            "/api/v1/auth/login",
            json={"username": " Advisor.One ", "password": "correct horse battery staple"},
        )
        assert login.status_code == 200
        assert login.json() == {
            "user_id": "advisor-1",
            "username": "advisor.one",
            "display_name": "Advisor One",
            "role": "advisor",
            "must_change_password": False,
        }
        cookie = login.headers["set-cookie"].lower()
        assert "httponly" in cookie
        assert "samesite=lax" in cookie
        assert "secure" not in cookie
        assert "max-age=" in cookie
        auth_session = await client.get("/api/v1/auth/session")
        assert auth_session.status_code == 200
        assert auth_session.json()["authenticated"] is True
        assert auth_session.json()["user"]["user_id"] == "advisor-1"
        assert (await client.get("/api/v1/auth/me")).json()["user_id"] == "advisor-1"

        logout = await client.post("/api/v1/auth/logout")
        assert logout.status_code == 204
        assert logout.content == b""
        assert (await client.get("/api/v1/auth/me")).status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize("remember_me", [False, True])
async def test_remember_me_controls_cookie_persistence(tmp_path, remember_me):
    app = await build_test_app(tmp_path, secure_cookie=True)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test") as client:
        login = await client.post("/api/v1/auth/login", json={
            "username": "advisor.one", "password": "correct horse battery staple", "remember_me": remember_me,
        })
        assert login.status_code == 200
        cookie = login.headers["set-cookie"].lower()
        assert ("max-age=" in cookie) is remember_me
        assert "httponly" in cookie and "secure" in cookie
        assert (await client.get("/api/v1/auth/session")).json()["authenticated"] is True


@pytest.mark.asyncio
async def test_production_cookie_can_be_marked_secure(tmp_path):
    app = await build_test_app(tmp_path, secure_cookie=True)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test") as client:
        login = await client.post(
            "/api/v1/auth/login",
            json={"username": "advisor.one", "password": "correct horse battery staple"},
        )
        assert "secure" in login.headers["set-cookie"].lower()


@pytest.mark.asyncio
async def test_only_manager_can_create_advisor_and_new_account_can_log_in(tmp_path):
    app = await build_test_app(tmp_path)
    payload = {
        "username": " New.Advisor ",
        "display_name": "New Advisor",
        "password": "advisor secure password",
    }
    async with (
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as anonymous,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as advisor,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as manager,
    ):
        assert (await anonymous.post("/api/v1/auth/advisors", json=payload)).status_code == 401
        await advisor.post(
            "/api/v1/auth/login", json={"username": "advisor.one", "password": "correct horse battery staple"}
        )
        assert (await advisor.post("/api/v1/auth/advisors", json=payload)).status_code == 403
        await manager.post(
            "/api/v1/auth/login", json={"username": "manager.one", "password": "manager secure password"}
        )
        created = await manager.post("/api/v1/auth/advisors", json=payload)
        assert created.status_code == 201
        assert created.json()["username"] == "new.advisor"
        assert created.json()["role"] == "advisor"
        assert "password" not in created.json()
        assert (await manager.post("/api/v1/auth/advisors", json=payload)).status_code == 409
        assert (await manager.post("/api/v1/auth/advisors", json={**payload, "role": "manager"})).status_code == 422
        short_password = await manager.post("/api/v1/auth/advisors", json={**payload, "password": "short"})
        assert short_password.status_code == 422
        assert "short" not in short_password.text
        logged_in = await anonymous.post(
            "/api/v1/auth/login", json={"username": "new.advisor", "password": payload["password"]}
        )
        assert logged_in.status_code == 200
        assert logged_in.json()["user_id"] == created.json()["user_id"]
        assert logged_in.json()["must_change_password"] is True
        assert (await anonymous.get("/api/v1/auth/me")).json()["must_change_password"] is True
        assert (await anonymous.post("/api/v1/auth/advisors", json=payload)).status_code == 403
        changed = await anonymous.post(
            "/api/v1/auth/change-password",
            json={"current_password": payload["password"], "new_password": "advisor independent secure password"},
        )
        assert changed.status_code == 204
        assert (await anonymous.get("/api/v1/auth/me")).status_code == 401
        relogin = await anonymous.post(
            "/api/v1/auth/login",
            json={"username": "new.advisor", "password": "advisor independent secure password"},
        )
        assert relogin.json()["must_change_password"] is False


@pytest.mark.asyncio
async def test_manager_can_rename_active_advisor_without_editing_identity(tmp_path):
    app = await build_test_app(tmp_path)
    path = "/api/v1/auth/advisors/advisor-1"
    async with (
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as manager,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as advisor,
    ):
        data = {"display_name": " Tư vấn viên mới "}
        assert (await manager.patch(path, json=data)).status_code == 401
        assert (await advisor.post("/api/v1/auth/login", json={"username": "advisor.one", "password": "wrong"})).status_code == 401
        assert (await advisor.post("/api/v1/auth/login", json={"username": "advisor.one", "password": "correct horse battery staple"})).status_code == 200
        assert (await advisor.patch(path, json=data)).status_code == 403
        assert (await manager.post("/api/v1/auth/login", json={"username": "manager.one", "password": "manager secure password"})).status_code == 200
        assert (await manager.patch(path, json={"display_name": "  "})).status_code == 422
        assert (await manager.patch(path, json=data | {"role": "manager"})).status_code == 422
        assert (await manager.patch("/api/v1/auth/advisors/manager-1", json=data)).status_code == 404
        changed = (await manager.patch(path, json=data)).json()
        assert changed["display_name"] == "Tư vấn viên mới" and changed["username"] == "advisor.one"
        assert (await advisor.get("/api/v1/auth/me")).json() == changed


@pytest.mark.asyncio
async def test_login_cooldown_is_scoped_and_ignores_untrusted_headers(tmp_path):
    app = await build_test_app(tmp_path)
    path = "/api/v1/auth/login"
    bad_login = {"username": " Advisor.One ", "password": "invalid fixture password"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("192.0.2.10", 10000)), base_url="http://test",
    ) as client:
        for attempt in range(8):
            response = await client.post(path, json=bad_login, headers={"X-Forwarded-For": f"198.51.100.{attempt}"})
            assert response.status_code == 401
            assert response.json() == {"detail": "Tên đăng nhập hoặc mật khẩu không đúng."}
        limited = await client.post(path, json=bad_login)
        assert limited.status_code == 429
        assert 0 < int(limited.headers["Retry-After"]) <= 300
        assert "set-cookie" not in limited.headers
        valid_other_account = await client.post(
            path, json={"username": "manager.one", "password": "manager secure password"},
        )
        assert valid_other_account.status_code == 200

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("192.0.2.11", 10000)), base_url="http://test",
    ) as client:
        valid = await client.post(path, json={**bad_login, "password": "correct horse battery staple"})
        assert valid.status_code == 200


@pytest.mark.asyncio
async def test_signup_throttles_invalid_submissions_and_auth_never_echoes_credentials(tmp_path):
    app = await build_test_app(tmp_path)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        bad = {"username": "valid-name", "display_name": "Name", "password": "demo-secret"}
        for _ in range(10):
            response = await client.post("/api/v1/auth/customers", json=bad)
            assert response.status_code == 422
            assert bad["password"] not in response.text
            assert "input" not in response.json()["detail"][0]
        limited = await client.post("/api/v1/auth/customers", json={**bad, "password": "long synthetic password"})
        assert limited.status_code == 429
        assert int(limited.headers["Retry-After"]) > 0

        malformed = await client.post(
            "/api/v1/auth/login",
            content=b'{"password":"synthetic-malformed-json-secret"',
            headers={"Content-Type": "application/json"},
        )
        assert malformed.status_code == 422
        assert "synthetic-malformed-json-secret" not in malformed.text

        oversized = await client.post("/api/v1/auth/login", json={"username": "missing", "password": "x" * 1025})
        assert oversized.status_code == 422
        assert "xxxxx" not in oversized.text
        unknown_field = await client.post("/api/v1/auth/login", json={
            "username": "missing", "password": "fixture", "sensitive-unknown-field": "ignored",
        })
        assert unknown_field.status_code == 422
        assert "sensitive-unknown-field" not in unknown_field.text


@pytest.mark.asyncio
async def test_login_source_has_a_combined_attempt_budget(tmp_path):
    app = await build_test_app(tmp_path)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for index in range(30):
            response = await client.post("/api/v1/auth/login", json={"username": f"fixture-{index}"})
            assert response.status_code == 422
        blocked = await client.post("/api/v1/auth/login", json={
            "username": "manager.one", "password": "manager secure password",
        })
        assert blocked.status_code == 429
        assert 0 < int(blocked.headers["Retry-After"]) <= 60


@pytest.mark.asyncio
async def test_customer_cannot_supply_or_gain_manager_role(tmp_path):
    app = await build_test_app(tmp_path)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        body = {"username": "customer.valid", "display_name": "Fixture", "password": "long synthetic password"}
        assert (await client.post("/api/v1/auth/customers", json={**body, "role": "manager"})).status_code == 422
        assert (await client.post("/api/v1/auth/customers", json={**body, "username": " a "})).status_code == 422
        created = await client.post("/api/v1/auth/customers", json=body)
        assert created.status_code == 201
        assert created.json()["role"] == "customer"
        assert (await client.post("/api/v1/auth/login", json={
            "username": body["username"], "password": body["password"],
        })).status_code == 200
        assert (await client.patch("/api/v1/auth/advisors/advisor-1", json={
            "display_name": "Unauthorized rename",
        })).status_code == 403
        assert (await client.patch("/api/v1/auth/profile", json={
            "display_name": "Fixture", "user_id": "manager-1", "role": "manager",
        })).status_code == 422
        assert (await client.get("/api/v1/auth/me")).json()["role"] == "customer"


@pytest.mark.asyncio
async def test_trusted_proxy_preserves_distinct_client_throttle_budgets(tmp_path):
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    app = ProxyHeadersMiddleware(await build_test_app(tmp_path), trusted_hosts=["192.0.2.1"])
    transport = httpx.ASGITransport(app=app, client=("192.0.2.1", 10000))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        for _ in range(30):
            malformed = await client.post(
                "/api/v1/auth/login", json={"username": "fixture"},
                headers={"X-Forwarded-For": "198.51.100.2"},
            )
            assert malformed.status_code == 422
        blocked = await client.post(
            "/api/v1/auth/login", json={"username": "fixture"},
            headers={"X-Forwarded-For": "198.51.100.2"},
        )
        assert blocked.status_code == 429
        admitted = await client.post(
            "/api/v1/auth/login", json={"username": "manager.one", "password": "manager secure password"},
            headers={"X-Forwarded-For": "198.51.100.3"},
        )
        assert admitted.status_code == 200
