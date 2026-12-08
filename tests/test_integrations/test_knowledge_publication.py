"""Copilot publication against real Chroma and an isolated application database."""

from datetime import timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine

from backend.app.config import get_settings
from backend.app.knowledge.embedding import KnowledgeEmbeddingService
from backend.app.knowledge.index_readiness import IndexNotReadyError
from backend.app.knowledge.publication import (
    KnowledgeDecision,
    KnowledgeDraftEdit,
    KnowledgeDraftInput,
    KnowledgePublication,
    PublicationConflictError,
    apply_draft,
)
from backend.app.knowledge.validity import today_in_vietnam
from backend.app.knowledge.vector_store import ChromaVectorStore
from backend.app.models.auth import AuthenticatedUser, UserRole


@pytest.fixture
def publication(tmp_path, monkeypatch):
    monkeypatch.setenv("VECTOR_STORE_TYPE", "chroma")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "hash")
    get_settings.cache_clear()
    engine = create_engine(f"sqlite:///{tmp_path / 'release.sqlite'}")
    service = KnowledgePublication(engine, None)
    monkeypatch.setattr(service, "_store", lambda release_id: ChromaVectorStore(
        persist_dir=str(tmp_path / "vectors"), collection_name=f"kb-release-{release_id}",
    ))
    yield service
    engine.dispose()
    get_settings.cache_clear()


def offer(**overrides):
    return KnowledgeDraftInput.model_validate({
        "title": "Khoảng sáng gầm VF QA", "document_type": "product_specs",
        "product_model": "VF QA", "effective_date": today_in_vietnam(),
        "source": "https://example.test/catalog", "version": "1.0",
        "content": "Mẫu thử VF QA có khoảng sáng gầm 172 mm. Đơn vị tính là milimét.",
    } | overrides)


def approve(service, draft, actor="reviewer"):
    return service.review(actor, draft["proposal_id"], KnowledgeDecision(
        revision=draft["revision"], decision="approve", note="Đã kiểm tra nguồn, phiên bản và hiệu lực.",
    ))


def test_release_pins_dense_sparse_and_keeps_last_good_on_build_failure(publication, monkeypatch):
    first = publication.create("author", offer())
    with pytest.raises(PublicationConflictError):
        publication.publish("author", first["proposal_id"], first["revision"])
    assert publication.capture()[0] is None
    first = approve(publication, first)
    with pytest.raises(PublicationConflictError):
        publication.edit("author", first["proposal_id"], KnowledgeDraftEdit(
            **offer().model_dump(), revision=first["revision"],
        ))
    first = publication.publish("publisher", first["proposal_id"], first["revision"])
    assert first["state"] == "published"
    original_id = f"KB-{first['proposal_id']}"

    snapshot, pinned_loader = publication.capture()
    for adapter in (pinned_loader().dense_search, pinned_loader().sparse_search):
        hits = adapter.search(query="VF QA khoảng sáng gầm 172 mm", product_model="VF QA")
        assert hits and hits[0]["document_id"] == original_id

    # Force a second process/worker load to verify the persisted collection checksum.
    other_worker = KnowledgePublication(publication.engine, None)
    monkeypatch.setattr(other_worker, "_store", publication._store)
    assert other_worker.readiness().fingerprint == snapshot.fingerprint

    tomorrow = today_in_vietnam() + timedelta(days=1)
    followup = publication.create("author", offer(effective_date=tomorrow, version="2.0",
        replaces_id=original_id, content="Mẫu thử VF QA có khoảng sáng gầm mới là 181 mm."))
    followup = approve(publication, followup)
    with monkeypatch.context() as broken:
        broken.setattr(KnowledgeEmbeddingService, "embed_chunks", lambda *_: [])
        with pytest.raises(IndexNotReadyError):
            publication.publish("publisher", followup["proposal_id"], followup["revision"])
    assert publication.readiness().fingerprint == snapshot.fingerprint
    assert publication.proposal(followup["proposal_id"])["state"] == "approved"

    result = publication.publish("publisher", followup["proposal_id"], followup["revision"])
    assert pinned_loader().fingerprint == snapshot.fingerprint
    newest = other_worker.readiness()
    assert newest.fingerprint != snapshot.fingerprint
    for adapter in (newest.dense_search, newest.sparse_search):
        filters = {"product_model": "VF QA", "document_type": "product_specs"}
        hits = adapter.search(query="VF QA khoảng sáng gầm", target_date=tomorrow, **filters)
        assert {hit["document_id"] for hit in hits} == {f"KB-{result['proposal_id']}"}
        current = adapter.search(query="VF QA khoảng sáng gầm", **filters)
        assert {hit["document_id"] for hit in current} == {original_id}
    assert publication.original_document(original_id).expiry_date is None


def test_publish_price_revision_reuses_verified_vectors(publication, monkeypatch):
    previous = next(doc for doc in publication.corpus().documents
                    if doc.document_type == "price_list" and doc.status == "active")
    first = approve(publication, publication.create("author", offer(
        title="Bảng giá VinFast", product_model="all", document_type="price_list",
        replaces_id=previous.document_id, version="qa-price-1",
        content="Giá niêm yết VF 5 trong dữ liệu thử là 529 triệu đồng.",
    )))
    first = publication.publish("publisher", first["proposal_id"], first["revision"])
    first_id = f"KB-{first['proposal_id']}"
    newer = approve(publication, publication.create("author", offer(
        title="Bảng giá VinFast", product_model="ALL", document_type="price_list",
        effective_date=today_in_vietnam() + timedelta(days=1), replaces_id=first_id, version="qa-price-2",
        content="Giá niêm yết VF 5 trong dữ liệu thử là 539 triệu đồng.",
    )))
    original_embed = KnowledgeEmbeddingService.embed_chunks
    embedded = []

    def track_embeddings(self, chunks):
        embedded.extend(chunk.document_id for chunk in chunks)
        return original_embed(self, chunks)

    monkeypatch.setattr(KnowledgeEmbeddingService, "embed_chunks", track_embeddings)
    newer = publication.publish("publisher", newer["proposal_id"], newer["revision"])
    newer_id = f"KB-{newer['proposal_id']}"
    assert embedded and set(embedded) == {newer_id}
    index = publication.readiness()
    for adapter in (index.dense_search, index.sparse_search):
        for date, document_id, amount in (
            (today_in_vietnam(), first_id, "529"),
            (today_in_vietnam() + timedelta(days=1), newer_id, "539"),
        ):
            hits = adapter.search(query="Giá niêm yết VF 5", product_model="VF 5",
                                  document_type="price_list", target_date=date)
            assert hits and {hit["document_id"] for hit in hits} == {document_id}
            assert any(amount in hit["content"] for hit in hits)


def test_publication_detects_model_alias_and_replaces_only_matching_policy(publication):
    with pytest.raises(ValidationError, match="Chỉ nhập dòng xe"):
        offer(product_model="VF 5 Plus")
    vf5 = next(doc for doc in publication.corpus().documents if doc.product_model == "VF 5")
    draft = offer(product_model="vf-5", version="alternate", competitor_model="ignored", policy_type="ignored")
    assert draft.product_model == "VF 5"
    with pytest.raises(PublicationConflictError, match="trùng thời gian"):
        apply_draft(publication.corpus(), draft, "duplicate", today=today_in_vietnam())
    assert apply_draft(publication.corpus(), draft.model_copy(update={"replaces_id": vf5.document_id}),
                       "replacement", today=today_in_vietnam())[-1].product_model == "VF 5"

    policy = offer(document_type="policy", product_model="ALL", policy_type="  DEPOSIT  ",
                   replaces_id="POLICY_DEPOSIT_TERMS_20260922", version="qa-deposit-2",
                   content="Điều kiện đặt cọc được ghi trong phiếu nhận cọc.")
    docs = {doc.document_id: doc for doc in apply_draft(publication.corpus(), policy, "deposit",
                                                       today=today_in_vietnam())}
    assert docs["KB-deposit"].policy_type == "deposit"
    assert docs[policy.replaces_id].expiry_date == today_in_vietnam() - timedelta(days=1)
    assert docs["POLICY_SALES_CONTRACT_20260720"].expiry_date is None
    with pytest.raises(PublicationConflictError, match="cùng dòng xe và chủ đề"):
        apply_draft(publication.corpus(), policy.model_copy(update={"replaces_id": "POLICY_SALES_CONTRACT_20260720"}),
                    "wrong-scope", today=today_in_vietnam())
    approved = approve(publication, publication.create("author", policy))
    published = publication.publish("publisher", approved["proposal_id"], approved["revision"])
    for adapter in (publication.readiness().dense_search, publication.readiness().sparse_search):
        hits = adapter.search(query="Điều kiện đặt cọc VF 6", product_model="VF 6",
                              document_type="policy", policy_type="deposit")
        assert hits and {hit["document_id"] for hit in hits} == {f"KB-{published['proposal_id']}"}
        assert "phiếu nhận cọc" in hits[0]["content"]


def test_overlapping_draft_rejected_and_approval_checks_revision(publication):
    approved = approve(publication, publication.create("author", offer()))
    publication.publish("publisher", approved["proposal_id"], approved["revision"])
    draft = publication.create("author", offer(version="2.0"))
    with pytest.raises(PublicationConflictError, match="trùng thời gian"):
        approve(publication, draft)
    assert publication.proposal(draft["proposal_id"])["state"] == "draft"
    rejected = publication.review("reviewer", draft["proposal_id"], KnowledgeDecision(
        revision=draft["revision"], decision="reject", note="Hai bản trùng thời gian.",
    ))
    assert rejected["state"] == "rejected"
    with pytest.raises(PublicationConflictError):
        publication.review("reviewer", draft["proposal_id"], KnowledgeDecision(
            revision=draft["revision"], decision="reopen", note="Cần điều chỉnh ngày.",
        ))
    reopened = publication.review("reviewer", draft["proposal_id"], KnowledgeDecision(
        revision=rejected["revision"], decision="reopen", note="Cần điều chỉnh ngày.",
    ))
    assert reopened["state"] == "draft" and reopened["reviewer_id"] is None
    with pytest.raises(PublicationConflictError, match="hôm nay"):
        apply_draft(publication.corpus(), offer(effective_date=today_in_vietnam() - timedelta(days=1)),
                    "invalid", today=today_in_vietnam())


@pytest.mark.asyncio
async def test_admin_publish_makes_a_source_visible_to_advisor(client, monkeypatch, publication):
    from backend.app.main import app

    role = UserRole.ADVISOR

    async def identity(_request):
        return AuthenticatedUser(user_id="qa", username="qa", display_name="QA", role=role)

    monkeypatch.setattr(app.state, "current_user", identity)
    monkeypatch.setattr(app.state, "knowledge_publication", publication)
    monkeypatch.setattr(app.state, "copilot_readiness", publication.readiness)
    path = "/api/v1/copilot/admin/knowledge-proposals"
    payload = offer().model_dump(mode="json")
    assert (await client.post(path, json=payload)).status_code == 403
    role = UserRole.MANAGER
    response = await client.post(path, json=payload)
    assert response.status_code == 201, response.text
    proposal = response.json()
    item = f"{path}/{proposal['proposal_id']}"
    source = f"/api/v1/copilot/sources/KB-{proposal['proposal_id']}"
    assert "content" not in (await client.get(path)).json()[0]["document"]
    assert (await client.post(f"{item}/publish", json={"revision": 1})).status_code == 409
    review = await client.post(f"{item}/review", json={"revision": 1, "decision": "approve", "note": "Nguồn đã đối chiếu."})
    assert review.status_code == 200, review.text
    role = UserRole.ADVISOR
    assert (await client.get(source)).status_code == 404
    role = UserRole.MANAGER
    result = await client.post(f"{item}/publish", json={"revision": 2})
    assert result.status_code == 200, result.text
    role = UserRole.ADVISOR
    response = await client.get(source, params={"chunk_id": f"KB-{proposal['proposal_id']}_0"})
    assert response.status_code == 200
    assert "172 mm" in response.json()["chunk"]["content"]


@pytest.mark.asyncio
async def test_sales_graph_cites_published_specs_and_abstains_before_they_apply(publication, monkeypatch):
    from backend.app.agents.copilot.graph import copilot_agent
    from tests.test_agents.test_copilot_agentic import checked, generated, intake, scripted

    quote = "VF 99 có khoảng sáng gầm 172 mm"
    document = offer(product_model="VF 99", title="Khoảng sáng gầm VF 99", content=f"{quote}.")
    approved = approve(publication, publication.create("author", document))
    published = publication.publish("publisher", approved["proposal_id"], approved["revision"])
    catalog, loader = publication.capture()
    monkeypatch.setattr(get_settings(), "openrouter_api_key", "")
    decision = intake(requirements=[{"requirement_id": "R1", "description": "Khoảng sáng gầm VF 99"}])
    decision["product_models"] = ["VF 99"]
    decision["simple_search"].update(query="Khoảng sáng gầm VF 99", product_model="VF 99")
    response = scripted(monkeypatch, [decision, generated(quote), checked(scope=quote)])
    query = "Khoảng sáng gầm VF 99 là bao nhiêu?"
    result = await copilot_agent.ainvoke({"query": query, "catalog_snapshot": catalog, "readiness_loader": loader})
    final = result["final_response"]
    assert final.status == "answered"
    assert final.citations[0].document_id == f"KB-{published['proposal_id']}"
    assert final.citations[0].version == "1.0"
    assert "VF 99" in response.payloads[0]["catalog"]["product_model"]

    corrective = {"searches": [{"query": "Thông số gầm VF 99", "product_model": "VF 99",
                               "document_type": "product_specs", "requirement_ids": ["R1"]}]}
    scripted(monkeypatch, [decision, corrective])
    result = await copilot_agent.ainvoke({
        "query": query, "target_date": document.effective_date - timedelta(days=1),
        "catalog_snapshot": catalog, "readiness_loader": loader,
    })
    assert result["final_response"].status == "abstained"
    assert not result["final_response"].citations
