from unittest.mock import AsyncMock

import pytest

from backend.app.models.auth import AuthenticatedUser, UserRole


@pytest.mark.asyncio
async def test_health(client):
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


@pytest.mark.asyncio
async def test_chat_empty_message(client):
    response = await client.post("/api/v1/chat", json={"message": ""})
    assert response.status_code == 422  # Validation error


@pytest.mark.asyncio
async def test_chat_provider_failure_does_not_echo_credentials(client, monkeypatch):
    from backend.app.api.routes import agent

    secret = "synthetic-provider-credential"
    monkeypatch.setattr(agent, "ainvoke", AsyncMock(side_effect=ValueError(f"API key: {secret}")))
    response = await client.post("/api/v1/chat", json={"message": "fixture"})
    assert response.status_code == 500
    assert secret not in response.text
    assert response.json() == {"detail": "Dịch vụ chat tạm thời không khả dụng."}


@pytest.mark.asyncio
async def test_agent_status(client):
    response = await client.get("/api/v1/status")
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_practice_scenarios_require_authentication_on_application(client):
    response = await client.get("/api/v1/practice/scenarios")

    assert response.status_code == 401
    assert response.json() == {
        "detail": "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.",
        "code": "unauthenticated",
    }


@pytest.mark.asyncio
async def test_copilot_and_source_routes_require_authentication_on_application(client):
    query = await client.post("/api/v1/copilot/query", json={"query": "Giá VF 8"})
    source = await client.get("/api/v1/copilot/sources/PRICE_LIST_VINFAST_20260921")

    assert query.status_code == 401
    assert source.status_code == 401
    assert query.json() == {"detail": "Vui lòng đăng nhập để tiếp tục."}
    assert source.json() == {"detail": "Vui lòng đăng nhập để tiếp tục."}


@pytest.mark.asyncio
async def test_manager_cannot_use_advisor_copilot_routes(client, monkeypatch):
    async def manager_identity(_request):
        return AuthenticatedUser(
            user_id="manager-test", username="manager.test", display_name="Manager", role=UserRole.MANAGER
        )

    monkeypatch.setattr("backend.app.main.app.state.current_user", manager_identity)
    response = await client.get("/api/v1/copilot/sources/PRICE_LIST_VINFAST_20260921")

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_source_chunk_must_belong_to_requested_document(client, monkeypatch):
    from backend.app.knowledge.chunking import load_and_chunk_corpus

    async def advisor_identity(_request):
        return AuthenticatedUser(
            user_id="advisor-test", username="advisor.test", display_name="Advisor", role=UserRole.ADVISOR
        )

    monkeypatch.setattr("backend.app.main.app.state.current_user", advisor_identity)
    chunks = load_and_chunk_corpus("data/knowledge/corpus.json")
    target = chunks[0]
    other = next(chunk for chunk in chunks if chunk.document_id != target.document_id)
    prefix = "/api/v1/copilot/sources"
    response = await client.get(f"{prefix}/{target.document_id}", params={"chunk_id": target.chunk_id})
    assert response.status_code == 200
    assert response.json()["chunk"]["chunk_id"] == target.chunk_id
    response = await client.get(f"{prefix}/{target.document_id}", params={"chunk_id": other.chunk_id})
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_knowledge_inventory_is_admin_only_and_reports_index_status(client, monkeypatch):
    from backend.app.knowledge.index_readiness import load_snapshot

    role = UserRole.SHOWROOM_MANAGER

    async def identity(_request):
        return AuthenticatedUser(user_id="qa", username="qa", display_name="QA", role=role)

    monkeypatch.setattr("backend.app.main.app.state.current_user", identity)
    path = "/api/v1/copilot/admin/knowledge"
    assert (await client.get(path)).status_code == 403
    role = UserRole.CUSTOMER
    assert (await client.get(path)).status_code == 403
    role = UserRole.MANAGER
    monkeypatch.setattr("backend.app.main.app.state.copilot_readiness", load_snapshot)
    response = await client.get(path)
    assert response.status_code == 200
    documents = response.json()["documents"]
    assert response.json()["ready"] and response.json()["chunk_count"] >= len(documents)
    assert documents and all("content" not in item for item in documents)
    question = documents[0]["document_id"]
    detail = await client.get(f"{path}/{question}")
    assert detail.status_code == 200 and detail.json()["content"]
    assert (await client.get(f"{path}/missing")).status_code == 404

    def unavailable():
        raise RuntimeError("sensitive internal detail")

    monkeypatch.setattr("backend.app.main.app.state.copilot_readiness", unavailable)
    response = await client.get(path)
    assert response.status_code == 200 and response.json()["ready"] is False
    assert "sensitive internal detail" not in response.text
