"""Regression checks for failure reporting, citations and source validity."""

from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from httpx import Request
from openai import APIConnectionError

from backend.app.agents.copilot import nodes
from backend.app.agents.copilot.nodes import CopilotDependencyError
from backend.app.agents.copilot.nodes import retrieval as retrieval_nodes
from backend.app.agents.copilot.state import SearchRequest
from backend.app.api.copilot import CopilotQueryRequest, query_copilot, router
from backend.app.knowledge.index_readiness import load_snapshot
from backend.app.knowledge.schemas import ChunkMetadata
from backend.app.knowledge.validity import is_document_retrievable
from tests.test_agents.test_copilot_agentic import draft_state, scripted

EVIDENCE = {
    "chunk_id": "price-1",
    "document_id": "price-list",
    "content": "Giá VF 8 trong bảng giá.",
    "title": "Bảng giá",
    "section": None,
    "page": None,
    "source_uri": "https://example.com/price.pdf",
    "effective_from": "2026-01-01",
    "effective_to": None,
    "status": "active",
    "version": "1",
    "product_model": "VF 8",
    "retrieval_method": "bm25",
    "native_score": 5.0,
    "rank": 1,
    "dense_score": None,
    "bm25_score": 5.0,
    "rrf_score": 0.016,
}


@pytest.mark.asyncio
async def test_retrieval_failure_is_not_an_empty_knowledge_result(monkeypatch):
    class BrokenSearch:
        def search(self, **kwargs):
            raise TimeoutError("provider unavailable")

    monkeypatch.setattr(retrieval_nodes, "get_dense_search_engine", lambda: BrokenSearch())
    monkeypatch.setattr(retrieval_nodes, "get_bm25_search_engine", lambda: BrokenSearch())
    monkeypatch.setattr(retrieval_nodes, "get_settings", lambda: SimpleNamespace(retrieval_timeout_seconds=5))
    with pytest.raises(CopilotDependencyError, match="retrieval dependencies unavailable"):
        await nodes._search(SearchRequest(query="Giá VF 8"), {})


@pytest.mark.asyncio
async def test_generation_failure_is_not_abstention(monkeypatch):
    scripted(monkeypatch, [ConnectionError("offline"), ConnectionError("offline")])
    with pytest.raises(CopilotDependencyError, match="generate_answer unavailable"):
        await nodes.generate_answer(draft_state())


@pytest.mark.asyncio
async def test_retry_does_not_attach_citation_to_unsupported_claim(monkeypatch):
    scripted(monkeypatch, [{"answer": "Giảm giá 50%.", "citation_ids": ["C1"]}])
    result = await nodes.generate_answer(draft_state())
    assert result["draft_answer"] is None
    assert result["generation_count"] == 2


@pytest.mark.asyncio
async def test_api_reports_dependency_failure_for_retry(monkeypatch):
    async def broken_graph(state, **kwargs):
        raise CopilotDependencyError("generation unavailable")

    monkeypatch.setattr("backend.app.api.copilot.copilot_agent.ainvoke", broken_graph)
    with pytest.raises(HTTPException) as exc:
        await query_copilot(CopilotQueryRequest(query="Giá VF 8"))
    assert exc.value.status_code == 503


@pytest.mark.asyncio
async def test_api_uses_current_corpus_excerpts_after_provider_503(monkeypatch):
    class UnavailableProviderError(RuntimeError):
        status_code = 503

    async def broken_graph(state, **kwargs):
        raise CopilotDependencyError("intake unavailable") from UnavailableProviderError()

    monkeypatch.setattr("backend.app.api.copilot.copilot_agent.ainvoke", broken_graph)
    snapshot = load_snapshot()
    request_id = "a" * 32
    result = await query_copilot(CopilotQueryRequest(query="Giá VF3 bao nhiêu?"),
                                 snapshot=snapshot, request_id=request_id)
    assert result.request_id == request_id and result.status == "partial"
    assert result.reason_code == "retrieval_degraded"
    assert len(result.citations) == 1
    citation = result.citations[0]
    assert citation.document_type == "price_list"
    assert citation.excerpt == snapshot.chunks[citation.chunk_id].content
    assert "[C1]" in result.answer
    assert is_document_retrievable(snapshot.chunks[citation.chunk_id].metadata)

    historical = await query_copilot(CopilotQueryRequest(query="Giá VF3", target_date="2020-01-01"),
                                     snapshot=snapshot, request_id=request_id)
    assert historical.status == "abstained" and historical.citations == []


@pytest.mark.asyncio
async def test_vf9_lookup_distinguishes_verified_sources_from_missing_costs_during_outage(monkeypatch):
    async def broken_graph(state, **kwargs):
        state["runtime"].events.append({"llm": True, "error_type": "APIConnectionError", "failure_kind": "provider"})
        request = Request("POST", "https://example.test/v1/chat/completions")
        raise CopilotDependencyError("provider unavailable") from APIConnectionError(request=request)

    monkeypatch.setattr("backend.app.api.copilot.copilot_agent.ainvoke", broken_graph)
    result = await query_copilot(CopilotQueryRequest(
        query="Tuổi thọ pin VF9, chính sách bảo hành pin và chi phí thay pin hết bảo hành? "
              "So với Hyundai Palisade, tổng chi phí sử dụng 5–7 năm ra sao? Việc sạc Hà Tĩnh đến Hà Nội có bất tiện?",
        target_date="2026-12-06",
    ), snapshot=load_snapshot())
    assert result.status == "partial"
    assert [citation.document_id for citation in result.citations] == [
        "POLICY_VF9_BATTERY_WARRANTY_20260309",
        "CHARGING_VGREEN_STATION_LOOKUP_20261206",
    ]
    assert any("báo giá" in gap for gap in result.missing_information)
    assert any("tổng chi phí" in gap for gap in result.missing_information)
    assert any("tuyến cụ thể" in gap for gap in result.missing_information)


def test_current_lookup_excludes_expired_or_out_of_date_documents():
    metadata = ChunkMetadata(
        chunk_id="c1",
        document_id="p1",
        title="Chính sách",
        document_type="policy",
        product_model="VF 8",
        effective_date=date(2025, 1, 1),
        expiry_date=date(2025, 12, 31),
        status="active",
        source="https://example.com",
        version="1",
    )
    assert not is_document_retrievable(metadata, date(2026, 1, 1))
    metadata.status = "expired"
    assert not is_document_retrievable(metadata)
    assert is_document_retrievable(metadata, date(2025, 6, 1))


def test_public_ingest_endpoint_is_not_registered():
    assert not any(getattr(route, "path", "") == "/copilot/ingest" for route in router.routes)


@pytest.mark.asyncio
async def test_context_does_not_let_one_document_crowd_out_a_price_list():
    product_hits = [{**EVIDENCE, "chunk_id": f"product-{index}", "document_id": "product-vf8"} for index in range(1, 6)]
    price_hit = {**EVIDENCE, "chunk_id": "price-1", "document_id": "price-list"}

    selected = nodes._merge_evidence({}, [*product_hits, price_hit])
    assert len(selected) <= 8
    assert "price-list" in {item["document_id"] for item in selected}
    assert selected[0]["chunk_id"] == product_hits[0]["chunk_id"]


@pytest.mark.asyncio
async def test_context_keeps_sparse_price_evidence():
    product_hits = [{**EVIDENCE, "chunk_id": f"product-{index}", "document_id": "product-vf8"} for index in range(1, 8)]
    price_hit = {
        **EVIDENCE,
        "chunk_id": "price-1",
        "document_id": "price-list",
        "dense_score": None,
        "bm25_score": 2.48,
    }

    selected = nodes._merge_evidence({}, [*product_hits, price_hit])
    assert "price-list" in {item["document_id"] for item in selected}


def _provider_failure(cause, *, kind=None):
    async def broken_graph(state, **kwargs):
        state["runtime"].events.append({"node": "analyze_and_route", "error_type": type(cause).__name__,
                                        "failure_kind": "provider", "provider_status": None,
                                        "provider_error_kind": kind, "llm": True})
        raise CopilotDependencyError("analyze_and_route unavailable") from cause
    return broken_graph


@pytest.mark.asyncio
@pytest.mark.parametrize("cause, kind", [
    (TimeoutError("provider took too long"), None),
    (TimeoutError("provider took too long"), "timeout"),
    (RuntimeError("slow"), "timeout"),
])
async def test_provider_timeout_is_an_error_not_a_degraded_answer(monkeypatch, cause, kind):
    monkeypatch.setattr("backend.app.api.copilot.copilot_agent.ainvoke", _provider_failure(cause, kind=kind))
    with pytest.raises(HTTPException) as failure:
        await query_copilot(CopilotQueryRequest(query="Giá VF3 bao nhiêu?"), snapshot=load_snapshot(), request_id="b" * 32)
    assert failure.value.status_code == 503
    assert "thử lại" in failure.value.detail


@pytest.mark.asyncio
async def test_openai_timeout_counts_as_timeout_even_though_it_is_a_connection_error(monkeypatch):
    from openai import APITimeoutError

    cause = APITimeoutError(request=Request("POST", "https://provider.invalid/v1/chat"))
    monkeypatch.setattr("backend.app.api.copilot.copilot_agent.ainvoke", _provider_failure(cause))
    with pytest.raises(HTTPException) as failure:
        await query_copilot(CopilotQueryRequest(query="Giá VF3 bao nhiêu?"), snapshot=load_snapshot(), request_id="c" * 32)
    assert failure.value.status_code == 503


@pytest.mark.asyncio
async def test_provider_connection_refused_shows_labelled_source_excerpts(monkeypatch):
    cause = APIConnectionError(request=Request("POST", "https://provider.invalid/v1/chat"))
    monkeypatch.setattr("backend.app.api.copilot.copilot_agent.ainvoke", _provider_failure(cause))
    result = await query_copilot(CopilotQueryRequest(query="Giá VF3 bao nhiêu?"), snapshot=load_snapshot(), request_id="d" * 32)
    # Never presented as a normal answer: the status, reason and the gap all say the AI is down.
    assert result.status == "partial" and result.reason_code == "retrieval_degraded"
    assert any("Dịch vụ AI đang gián đoạn" in gap for gap in result.missing_information)
    assert result.citations and all(c.excerpt for c in result.citations)
