"""Review and publish immutable Copilot knowledge releases."""

import json
import math
import re
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from threading import Lock
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator
from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, MetaData, String, Table, Text, select

from backend.app.config import get_settings
from backend.app.knowledge.chunking import chunk_embedding_text
from backend.app.knowledge.index_readiness import (
    IndexNotReadyError,
    check_copilot_index,
    embedding_identity,
    inspect_records,
    load_snapshot,
    parse_snapshot,
)
from backend.app.knowledge.schemas import DocumentType, KnowledgeDocument, canonical_product_model
from backend.app.knowledge.validity import today_in_vietnam


class PublicationConflictError(ValueError):
    """The requested transition would invalidate the current release or review."""


class KnowledgeDraftInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    document_type: DocumentType
    product_model: str = Field(min_length=1, max_length=80)
    policy_type: str | None = Field(default=None, min_length=1, max_length=80)
    competitor_model: str | None = Field(default=None, min_length=1, max_length=80)
    effective_date: date
    expiry_date: date | None = None
    source: HttpUrl
    version: str = Field(min_length=1, max_length=40)
    content: str = Field(min_length=1, max_length=50_000)
    replaces_id: str | None = Field(default=None, min_length=1, max_length=120)

    @field_validator("product_model")
    @classmethod
    def normalize_model(cls, value):
        normalized = canonical_product_model(value)
        if re.match(r"^VF[\s-]*\d", value, re.I) and not re.fullmatch(r"VF \d+", normalized):
            raise ValueError("Chỉ nhập dòng xe, ví dụ VF 6. Ghi phiên bản ở tiêu đề và nội dung tài liệu.")
        return normalized

    @field_validator("policy_type")
    @classmethod
    def normalize_policy(cls, value):
        return " ".join(value.casefold().split()) if value is not None else None

    @model_validator(mode="after")
    def dates_and_scope(self):
        if self.expiry_date is not None and self.expiry_date < self.effective_date:
            raise ValueError("Ngày hết hiệu lực phải từ ngày bắt đầu.")
        if self.source.scheme != "https" or self.source.username or self.source.password:
            raise ValueError("Nguồn phải là đường dẫn HTTPS không chứa thông tin đăng nhập.")
        if self.document_type == DocumentType.POLICY and not self.policy_type:
            raise ValueError("Tài liệu chính sách cần có nhóm chính sách.")
        if self.document_type == DocumentType.PRODUCT_SPECS and self.product_model == "ALL":
            raise ValueError("Hãy chọn dòng xe cụ thể cho tài liệu thông số.")
        if self.document_type == DocumentType.PROMOTION and self.expiry_date is None:
            raise ValueError("Ưu đãi cần có ngày hết hiệu lực.")
        return self


class KnowledgeDraftEdit(KnowledgeDraftInput):
    revision: int = Field(ge=1, strict=True)


class KnowledgeDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    revision: int = Field(ge=1, strict=True)
    decision: Literal["approve", "reject", "reopen"]
    note: str = Field(min_length=1, max_length=400)


# Legacy policies shared general-purpose tags despite covering distinct topics.
_LEGACY_POLICY_TOPICS = {
    "CHARGING_TARIFF_VINFAST_20261004": "charging tariff",
    "POLICY_CHARGING_VINFAST_20260424": "charging incentive",
    "POLICY_CHARGING_VINFAST_20260919": "charging incentive",
    "POLICY_DEPOSIT_TERMS_20260922": "deposit",
    "POLICY_SALES_CONTRACT_20260314": "sales contract",
    "POLICY_SALES_CONTRACT_20260720": "sales contract",
}


def publication_policy_type(doc):
    return _LEGACY_POLICY_TOPICS.get(doc.document_id, doc.policy_type)


def _scope(doc):
    policy = publication_policy_type(doc) if doc.document_type == DocumentType.POLICY else None
    competitor = doc.competitor_model if doc.document_type == DocumentType.BATTLECARD else None
    return (
        doc.document_type, canonical_product_model(doc.product_model).casefold(),
        " ".join((policy or "").casefold().split()), (competitor or "").casefold(),
    )


def apply_draft(snapshot, draft, proposal_id, *, today):
    """Preserve old citations and bound historical eligibility at the transition date."""
    if draft.effective_date < today:
        raise PublicationConflictError("Bản phát hành mới phải có hiệu lực từ hôm nay hoặc muộn hơn.")
    new = KnowledgeDocument.model_validate(
        draft.model_dump(mode="json", exclude={"replaces_id"}) | {"document_id": f"KB-{proposal_id}"}
    )
    before = next((doc for doc in snapshot.documents if doc.document_id == draft.replaces_id), None)
    documents = list(snapshot.documents)
    if draft.replaces_id:
        if (before is None or _scope(before) != _scope(new) or before.status != "active"
                or before.version.casefold() == new.version.casefold() or before.effective_date >= new.effective_date
                or (before.expiry_date and before.expiry_date < new.effective_date - timedelta(days=1))):
            raise PublicationConflictError(
                "Bản thay thế phải cùng dòng xe và chủ đề, khác phiên bản, "
                "có hiệu lực sau ngày bắt đầu của bản cũ và liền với mốc chuyển tiếp."
            )
        documents[documents.index(before)] = before.model_copy(update={"expiry_date": new.effective_date - timedelta(days=1)})
    if new.document_type in {DocumentType.PRODUCT_SPECS, DocumentType.PRICE_LIST, DocumentType.POLICY}:
        for doc in documents:
            if doc.status == "expired" and doc.expiry_date is None:
                continue
            if (_scope(doc) == _scope(new) and (doc.expiry_date or date.max) >= new.effective_date
                    and (new.expiry_date or date.max) >= doc.effective_date):
                raise PublicationConflictError("Có tài liệu cùng phạm vi trùng thời gian. Hãy chọn bản thay thế hoặc điều chỉnh ngày.")
    return tuple([*documents, new])


class KnowledgePublication:
    """A database pointer is switched only after the new dense and sparse indexes verify."""

    def __init__(self, engine, audit, *, baseline=load_snapshot, baseline_readiness=check_copilot_index):
        self.engine, self.audit = engine, audit
        self.baseline, self.baseline_readiness = baseline, baseline_readiness
        self._schema_ready = False
        self._lock = Lock()
        self._loaded = None
        metadata = MetaData()
        self.proposals = Table(
            "knowledge_proposals", metadata,
            Column("proposal_id", String(32), primary_key=True),
            Column("state", String(15), nullable=False),
            Column("revision", Integer, nullable=False),
            Column("author_id", String(120), nullable=False),
            Column("reviewer_id", String(120)),
            Column("review_note", String(400)),
            Column("document", JSON, nullable=False),
            Column("updated_at", DateTime(timezone=True), nullable=False),
        )
        self.releases = Table(
            "knowledge_releases", metadata,
            Column("release_id", String(32), primary_key=True),
            Column("proposal_id", ForeignKey("knowledge_proposals.proposal_id"), nullable=False, unique=True),
            Column("corpus", Text, nullable=False),
            Column("fingerprint", String(64), nullable=False),
            Column("index_meta", JSON, nullable=False),
            Column("published_at", DateTime(timezone=True), nullable=False),
        )
        self.head = Table(
            "knowledge_active_release", metadata,
            Column("id", Integer, primary_key=True),
            Column("release_id", ForeignKey("knowledge_releases.release_id")),
        )
        self.metadata = metadata

    def _ensure_schema(self):
        if self._schema_ready:
            return
        with self._lock:
            if self._schema_ready:
                return
            with self.engine.begin() as conn:
                if conn.dialect.name == "postgresql":
                    conn.exec_driver_sql("SELECT pg_advisory_xact_lock(92810475)")
                else:
                    conn.exec_driver_sql("BEGIN IMMEDIATE")
                self.metadata.create_all(conn)
                if conn.scalar(select(self.head.c.id).where(self.head.c.id == 1)) is None:
                    conn.execute(self.head.insert().values(id=1, release_id=None))
            self._schema_ready = True

    def list_proposals(self):
        self._ensure_schema()
        with self.engine.connect() as conn:
            rows = conn.execute(select(self.proposals).order_by(self.proposals.c.updated_at.desc()).limit(100)).mappings()
            return [dict(row) | {"document": {key: value for key, value in row["document"].items() if key != "content"}}
                    for row in rows]

    def proposal(self, proposal_id):
        self._ensure_schema()
        with self.engine.connect() as conn:
            row = conn.execute(select(self.proposals).where(self.proposals.c.proposal_id == proposal_id)).mappings().first()
        if row is None:
            raise LookupError(proposal_id)
        return dict(row)

    def _audit(self, conn, actor, action, proposal_id, **details):
        if self.audit is not None:
            self.audit.record(action, actor, "manager", "knowledge_proposal", proposal_id,
                              "Thay đổi xuất bản kho tri thức.", details, connection=conn)

    def _prepare_audit(self):
        self._ensure_schema()
        if self.audit is not None:
            self.audit.ensure_schema()

    def create(self, actor, payload):
        self._prepare_audit()
        proposal_id = uuid4().hex
        with self.engine.begin() as conn:
            conn.execute(self.proposals.insert().values(
                proposal_id=proposal_id, state="draft", revision=1, author_id=actor,
                document=payload.model_dump(mode="json"), updated_at=datetime.now(UTC),
            ))
            self._audit(conn, actor, "KNOWLEDGE_DRAFT_CREATED", proposal_id, revision=1)
        return self.proposal(proposal_id)

    def _advance(self, conn, proposal_id, revision, expected_state, **values):
        table = self.proposals
        result = conn.execute(table.update().where(
            table.c.proposal_id == proposal_id, table.c.revision == revision, table.c.state == expected_state,
        ).values(revision=revision + 1, updated_at=datetime.now(UTC), **values))
        if not result.rowcount:
            raise PublicationConflictError("Bản nháp đã thay đổi. Tải lại để tiếp tục.")

    def edit(self, actor, proposal_id, payload):
        self._prepare_audit()
        self.proposal(proposal_id)
        with self.engine.begin() as conn:
            self._advance(conn, proposal_id, payload.revision, "draft", document=payload.model_dump(
                mode="json", exclude={"revision"},
            ))
            self._audit(conn, actor, "KNOWLEDGE_DRAFT_EDITED", proposal_id, revision=payload.revision + 1)
        return self.proposal(proposal_id)

    def review(self, actor, proposal_id, payload):
        self._prepare_audit()
        proposal = self.proposal(proposal_id)
        new_state = {"approve": "approved", "reject": "rejected", "reopen": "draft"}[payload.decision]
        expected = proposal["state"]
        allowed = {"approved", "rejected"} if new_state == "draft" else {"draft"}
        if expected not in allowed:
            raise PublicationConflictError("Bản này không cho phép thao tác đã chọn.")
        if new_state == "approved":
            apply_draft(self.corpus(), KnowledgeDraftInput.model_validate(proposal["document"]),
                        proposal_id, today=today_in_vietnam())
        with self.engine.begin() as conn:
            self._advance(conn, proposal_id, payload.revision, expected, state=new_state,
                          reviewer_id=actor if new_state != "draft" else None,
                          review_note=payload.note if new_state != "draft" else None)
            action = "REOPENED" if new_state == "draft" else new_state.upper()
            self._audit(conn, actor, f"KNOWLEDGE_{action}", proposal_id, revision=payload.revision + 1, note=payload.note)
        return self.proposal(proposal_id)

    def _active(self):
        self._ensure_schema()
        with self.engine.connect() as conn:
            row = conn.execute(select(self.releases).join(self.head, self.releases.c.release_id == self.head.c.release_id)
                               .where(self.head.c.id == 1)).mappings().first()
        return dict(row) if row is not None else None

    @staticmethod
    def _parse_release(row):
        snapshot = parse_snapshot(row["corpus"].encode())
        if snapshot.fingerprint != row["fingerprint"]:
            raise IndexNotReadyError("Published corpus checksum mismatch")
        return snapshot

    def corpus(self):
        release = self._active()
        return self._parse_release(release) if release else self.baseline()

    def original_document(self, document_id):
        """Look up the original released metadata for a historical citation."""
        initial = next((doc for doc in self.baseline().documents if doc.document_id == document_id), None)
        if initial is not None or not document_id.startswith("KB-"):
            return initial
        try:
            proposal = self.proposal(document_id.removeprefix("KB-"))
        except LookupError:
            return None
        if proposal["state"] != "published":
            return None
        payload = KnowledgeDraftInput.model_validate(proposal["document"])
        return KnowledgeDocument.model_validate(
            payload.model_dump(mode="json", exclude={"replaces_id"}) | {"document_id": document_id}
        )

    @staticmethod
    def _store(release_id):
        settings = get_settings()
        name = f"kb-release-{release_id}"
        if settings.vector_store_type == "chroma":
            from backend.app.knowledge.vector_store import ChromaVectorStore

            return ChromaVectorStore(collection_name=name)
        if settings.vector_store_type == "pgvector":
            from backend.app.knowledge.pgvector_store import PgVectorStore

            return PgVectorStore(settings.database_url, name)
        raise PublicationConflictError("Cần Chroma hoặc pgvector lưu bền để phát hành tài liệu.")

    @staticmethod
    def _runtime_snapshot(snapshot, store, embedding):
        from backend.app.agents.copilot.tools import BM25SearchEngine, DenseSearchEngine
        from backend.app.knowledge.retrieval_service import RetrievalService

        sparse = BM25SearchEngine(snapshot=snapshot)
        return replace(snapshot, dense_search=DenseSearchEngine(RetrievalService(store, embedding)), sparse_search=sparse)

    def _verify_release(self, release):
        from backend.app.knowledge.embedding import KnowledgeEmbeddingService

        settings = get_settings()
        release_id = release["release_id"]
        expected = {"backend": settings.vector_store_type, "embedding": embedding_identity(settings)}
        if any(release["index_meta"].get(k) != value for k, value in expected.items()):
            raise IndexNotReadyError("Published index provenance differs from configured embedding backend")
        with self._lock:
            cached = self._loaded
            if cached is not None and cached[0] == release_id:
                return cached[1]
            snapshot = self._parse_release(release)
            store = self._store(release_id)
            if inspect_records(store, snapshot) != release["index_meta"]["integrity"]:
                raise IndexNotReadyError("Published index checksum mismatch")
            snapshot = self._runtime_snapshot(snapshot, store, KnowledgeEmbeddingService())
            self._loaded = (release_id, snapshot)
            return snapshot

    def capture(self):
        """Pin the catalog and loader to the same release for the entire turn."""
        release = self._active()
        if not release:
            return None, self.baseline_readiness
        with self._lock:
            cached = self._loaded
        catalog = cached[1] if cached is not None and cached[0] == release["release_id"] else self._parse_release(release)

        def ready():
            try:
                return self._verify_release(release)
            except IndexNotReadyError:
                raise
            except Exception as exc:
                raise IndexNotReadyError("Published index unavailable") from exc

        return catalog, ready

    def readiness(self):
        try:
            _, loader = self.capture()
            return loader()
        except IndexNotReadyError:
            raise
        except Exception as exc:
            raise IndexNotReadyError("Knowledge index unavailable") from exc

    def _previous_vectors(self, release, snapshot, settings):
        if not release or release["index_meta"].get("embedding") != embedding_identity(settings):
            return {}
        if release["index_meta"].get("backend") != settings.vector_store_type:
            return {}
        try:
            store = self._store(release["release_id"])
            records = store.read_records()
            if inspect_records(store, snapshot, records=records) == release["index_meta"]["integrity"]:
                return {chunk_embedding_text(chunk): vector for chunk, vector in records}
        except (IndexNotReadyError, LookupError):
            # An unverified index is never used to seed a new release.
            pass
        return {}

    def publish(self, actor, proposal_id, revision):
        from backend.app.knowledge.embedding import KnowledgeEmbeddingService

        self._prepare_audit()
        proposal = self.proposal(proposal_id)
        if proposal["state"] != "approved" or proposal["revision"] != revision:
            raise PublicationConflictError("Chỉ có thể phát hành đúng bản đã duyệt.")
        previous = self._active()
        previous_id = previous["release_id"] if previous else None
        baseline = self._parse_release(previous) if previous else self.baseline()
        docs = apply_draft(baseline, KnowledgeDraftInput.model_validate(proposal["document"]),
                           proposal_id, today=today_in_vietnam())
        raw = json.dumps([doc.model_dump(mode="json") for doc in docs], ensure_ascii=False, separators=(",", ":"))
        snapshot = parse_snapshot(raw.encode())
        release_id = uuid4().hex
        settings = get_settings()
        embedding = KnowledgeEmbeddingService()
        if embedding.provenance != embedding_identity(settings):
            raise IndexNotReadyError("Embedding provenance mismatch")
        chunks = list(snapshot.chunks.values())
        known_vectors = self._previous_vectors(previous, baseline, settings)
        text_keys = [chunk_embedding_text(chunk) for chunk in chunks]
        missing = {key: chunk for key, chunk in zip(text_keys, chunks, strict=True) if key not in known_vectors}
        fresh = embedding.embed_chunks(list(missing.values()))
        if len(fresh) != len(missing):
            raise IndexNotReadyError("Embedding output cannot be published")
        known_vectors.update(zip(missing, fresh, strict=True))
        vectors = [known_vectors[key] for key in text_keys]
        if (len(vectors) != len(chunks) or not vectors or not vectors[0]
                or any(len(vector) != len(vectors[0]) or not all(map(math.isfinite, vector)) for vector in vectors)):
            raise IndexNotReadyError("Embedding output cannot be published")
        store = self._store(release_id)
        store.upsert_chunks(chunks, vectors)
        integrity = inspect_records(store, snapshot)
        runtime = self._runtime_snapshot(snapshot, store, embedding)
        with self.engine.begin() as conn:
            head = self.head
            # Take the pointer row lock before reading it, including on SQLite.
            conn.execute(head.update().where(head.c.id == 1).values(release_id=head.c.release_id))
            if conn.scalar(select(head.c.release_id).where(head.c.id == 1)) != previous_id:
                raise PublicationConflictError("Một bản khác vừa phát hành. Tải lại và kiểm tra lại mốc hiệu lực.")
            self._advance(conn, proposal_id, revision, "approved", state="published")
            conn.execute(self.releases.insert().values(
                release_id=release_id, proposal_id=proposal_id, corpus=raw, fingerprint=snapshot.fingerprint,
                index_meta={"backend": settings.vector_store_type, "embedding": embedding.provenance, "integrity": integrity},
                published_at=datetime.now(UTC),
            ))
            conn.execute(head.update().where(head.c.id == 1).values(release_id=release_id))
            self._audit(conn, actor, "KNOWLEDGE_PUBLISHED", proposal_id, release_id=release_id,
                        predecessor=previous_id, revision=revision + 1)
        with self._lock:
            self._loaded = (release_id, runtime)
        return self.proposal(proposal_id)
