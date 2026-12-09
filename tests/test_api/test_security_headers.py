"""BUG-04 security headers and BUG-05 API documentation exposure."""

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.core.security_headers import API_CSP, SecurityHeadersMiddleware


def _app(*, hsts: bool, docs: bool = True) -> FastAPI:
    app = FastAPI(docs_url="/docs" if docs else None, redoc_url="/redoc" if docs else None,
                  openapi_url="/openapi.json" if docs else None)
    app.add_middleware(SecurityHeadersMiddleware, enable_hsts=hsts)

    @app.get("/api/v1/ping")
    def ping():
        return {"ok": True}

    @app.get("/api/v1/stream")
    def stream():
        return StreamingResponse(iter([b"event: status\ndata: {}\n\n", b"event: done\ndata: {}\n\n"]),
                                 media_type="text/event-stream")

    @app.websocket("/api/v1/live/ws")
    async def ws(socket: WebSocket):
        await socket.accept()
        await socket.send_json({"type": "ready"})
        await socket.close()

    return app


def test_api_responses_carry_security_headers():
    response = TestClient(_app(hsts=False)).get("/api/v1/ping")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers["content-security-policy"] == API_CSP
    assert "frame-ancestors 'none'" in API_CSP
    assert "strict-transport-security" not in response.headers


def test_hsts_only_over_https_when_enabled():
    client = TestClient(_app(hsts=True))
    assert "strict-transport-security" not in client.get("/api/v1/ping").headers
    behind_proxy = client.get("/api/v1/ping", headers={"X-Forwarded-Proto": "https"})
    assert behind_proxy.headers["strict-transport-security"].startswith("max-age=31536000")
    https = TestClient(_app(hsts=True), base_url="https://testserver").get("/api/v1/ping")
    assert "strict-transport-security" in https.headers
    disabled = TestClient(_app(hsts=False)).get("/api/v1/ping", headers={"X-Forwarded-Proto": "https"})
    assert "strict-transport-security" not in disabled.headers


def test_streams_and_websockets_still_work():
    client = TestClient(_app(hsts=False))
    response = client.get("/api/v1/stream")
    assert response.text.count("event:") == 2 and response.headers["x-content-type-options"] == "nosniff"
    with client.websocket_connect("/api/v1/live/ws") as socket:
        assert socket.receive_json() == {"type": "ready"}


def test_swagger_keeps_working_in_development_without_the_api_csp():
    client = TestClient(_app(hsts=False, docs=True))
    docs = client.get("/docs")
    assert docs.status_code == 200 and "swagger-ui" in docs.text
    assert "content-security-policy" not in docs.headers
    assert docs.headers["x-frame-options"] == "DENY"
    assert client.get("/openapi.json").status_code == 200


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_docs_are_gone_when_disabled(path):
    assert TestClient(_app(hsts=False, docs=False)).get(path).status_code == 404


@pytest.mark.parametrize("env, explicit, public", [
    ("development", None, True),
    ("test", None, True),
    ("production", None, False),
    ("production", True, True),
    ("development", False, False),
])
def test_docs_follow_the_environment(env, explicit, public):
    values = {"app_env": env, "api_docs_enabled": explicit}
    if env == "production":
        values.update(auth_cookie_secure=True, database_url="postgresql://u:p@db/app", vector_store_type="pgvector",
                      embedding_provider="openai", openai_api_key="sk-test", llm_provider="openai")
    assert Settings(_env_file=None, **values).api_docs_public is public


@pytest.mark.asyncio
async def test_running_application_sends_headers(client):
    response = await client.get("/health")
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["content-security-policy"] == API_CSP
