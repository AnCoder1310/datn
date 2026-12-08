"""Authenticated HTTP adapters for the shared Copilot service."""

import asyncio
import logging
from datetime import date
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from backend.app.agents.copilot.graph import copilot_agent  # noqa: F401 - compatibility for existing integrations
from backend.app.agents.copilot.runtime import bounded_io
from backend.app.integrations.copilot_sessions import CopilotSessionNotFoundError
from backend.app.knowledge.chunking import chunk_document
from backend.app.knowledge.index_readiness import load_snapshot
from backend.app.knowledge.publication import (
    KnowledgeDecision,
    KnowledgeDraftEdit,
    KnowledgeDraftInput,
    PublicationConflictError,
    publication_policy_type,
)
from backend.app.knowledge.validity import today_in_vietnam
from backend.app.models.auth import UserRole
from backend.app.models.copilot import CopilotQueryRequest, CopilotQueryResponse, SalesKnowledgeQueryRequest
from backend.app.observability import span
from backend.app.services.copilot_query import (  # noqa: F401 - public compatibility
    advisor_lookup_history,
    query_copilot,
    run_copilot_request,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/copilot", tags=["Copilot"])

async def current_copilot_user(request: Request):
    with span("authentication"):
        identity = await request.app.state.current_user(request)
        if identity.role != UserRole.ADVISOR:
            raise HTTPException(status_code=403, detail="Chỉ tư vấn viên được sử dụng Copilot.")
        return identity


async def knowledge_admin(request: Request):
    identity = await request.app.state.current_user(request)
    if identity.role != UserRole.MANAGER:
        raise HTTPException(403, "Chỉ quản trị viên được quản lý kho tri thức.")
    return identity


async def _knowledge_snapshot(request):
    try:
        publication = getattr(request.app.state, "knowledge_publication", None)
        return await bounded_io(publication.corpus if publication is not None else load_snapshot, 10)
    except Exception as exc:
        logger.warning("Knowledge corpus unavailable (%s)", type(exc).__name__)
        raise HTTPException(503, "Kho tài liệu tạm thời chưa đọc được.") from exc


@router.get("/admin/knowledge", dependencies=[Depends(knowledge_admin)])
async def inspect_knowledge_index(request: Request):
    snapshot = await _knowledge_snapshot(request)
    try:
        verified = await bounded_io(request.app.state.copilot_readiness, 15)
        ready = verified.fingerprint == snapshot.fingerprint
    except Exception as exc:
        logger.warning("Knowledge index unavailable (%s)", type(exc).__name__)
        ready = False
    today = today_in_vietnam()
    return {
        "ready": ready, "fingerprint": snapshot.fingerprint, "chunk_count": len(snapshot.chunks),
        "documents": [
            doc.model_dump(exclude={"content"}) | {
                "publication_policy_type": publication_policy_type(doc),
                "validity": "expired" if doc.status == "expired" or (doc.expiry_date and doc.expiry_date < today)
                else "upcoming" if doc.effective_date > today else "current",
            }
            for doc in snapshot.documents
        ],
    }


@router.get("/admin/knowledge/{document_id}", dependencies=[Depends(knowledge_admin)])
async def inspect_knowledge_document(document_id: str, request: Request):
    snapshot = await _knowledge_snapshot(request)
    for doc in snapshot.documents:
        if doc.document_id == document_id:
            return doc
    raise HTTPException(404, "Không tìm thấy tài liệu.")


class PublishKnowledge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1, strict=True)


async def _publication_action(action, *args):
    try:
        return await run_in_threadpool(action, *args)
    except PublicationConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy bản chuẩn bị.") from exc
    except Exception as exc:
        logger.warning("Knowledge publication action failed (%s)", type(exc).__name__)
        raise HTTPException(503, "Thao tác kho tri thức chưa hoàn tất. Tải lại để kiểm tra trạng thái trước khi thử lại.") from exc


@router.get("/admin/knowledge-proposals", dependencies=[Depends(knowledge_admin)])
async def list_knowledge_proposals(request: Request):
    return await _publication_action(request.app.state.knowledge_publication.list_proposals)


@router.get("/admin/knowledge-proposals/{proposal_id}", dependencies=[Depends(knowledge_admin)])
async def read_knowledge_proposal(proposal_id: str, request: Request):
    return await _publication_action(request.app.state.knowledge_publication.proposal, proposal_id)


@router.post("/admin/knowledge-proposals", status_code=201)
async def create_knowledge_proposal(payload: KnowledgeDraftInput, request: Request, actor=Depends(knowledge_admin)):
    return await _publication_action(request.app.state.knowledge_publication.create, actor.user_id, payload)


@router.put("/admin/knowledge-proposals/{proposal_id}")
async def edit_knowledge_proposal(proposal_id: str, payload: KnowledgeDraftEdit, request: Request,
                                  actor=Depends(knowledge_admin)):
    return await _publication_action(request.app.state.knowledge_publication.edit, actor.user_id, proposal_id, payload)


@router.post("/admin/knowledge-proposals/{proposal_id}/review")
async def review_knowledge_proposal(proposal_id: str, payload: KnowledgeDecision, request: Request,
                                    actor=Depends(knowledge_admin)):
    return await _publication_action(request.app.state.knowledge_publication.review, actor.user_id, proposal_id, payload)


@router.post("/admin/knowledge-proposals/{proposal_id}/publish")
async def publish_knowledge_proposal(proposal_id: str, payload: PublishKnowledge, request: Request,
                                     actor=Depends(knowledge_admin)):
    return await _publication_action(request.app.state.knowledge_publication.publish, actor.user_id,
                                     proposal_id, payload.revision)


@router.post("/query", response_model=CopilotQueryResponse)
async def query_session_copilot(
    payload: CopilotQueryRequest, request: Request,
    background_tasks: BackgroundTasks, user=Depends(current_copilot_user),
):
    return await run_copilot_request(payload, request, user, background_tasks=background_tasks)


@router.get("/knowledge")
async def get_advisor_knowledge_history(
    request: Request, user=Depends(current_copilot_user),
    before_seq: int | None = Query(default=None, ge=1), limit: int = Query(default=20, ge=1, le=100),
):
    return await advisor_lookup_history(request, user, before_seq=before_seq, limit=limit)


@router.post("/knowledge", response_model=CopilotQueryResponse)
async def query_advisor_knowledge(
    payload: SalesKnowledgeQueryRequest, request: Request,
    background_tasks: BackgroundTasks, user=Depends(current_copilot_user),
):
    return await run_copilot_request(
        CopilotQueryRequest(query=payload.query), request, user,
        background_tasks=background_tasks, advisor_lookup=True,
    )


@router.post("/knowledge/stream")
async def stream_advisor_knowledge(
    payload: SalesKnowledgeQueryRequest, request: Request,
    background_tasks: BackgroundTasks, user=Depends(current_copilot_user),
):
    return await run_copilot_request(
        CopilotQueryRequest(query=payload.query), request, user,
        background_tasks=background_tasks, advisor_lookup=True, stream=True,
    )


@router.post("/query/stream")
async def stream_copilot_query(
    payload: CopilotQueryRequest, request: Request,
    background_tasks: BackgroundTasks, user=Depends(current_copilot_user),
):
    return await run_copilot_request(payload, request, user, background_tasks=background_tasks, stream=True)


@router.get("/sessions")
async def list_copilot_sessions(
    request: Request, user=Depends(current_copilot_user)
) -> list[dict[str, Any]]:
    repository = request.app.state.copilot_sessions
    return await asyncio.to_thread(repository.list_conversations, user.user_id)


@router.get("/sessions/{session_id}")
async def get_copilot_session_detail(
    session_id: str, request: Request, user=Depends(current_copilot_user)
) -> dict[str, Any]:
    repository = request.app.state.copilot_sessions
    try:
        return await asyncio.to_thread(repository.get_conversation_detail, session_id, user.user_id)
    except CopilotSessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên Copilot.") from exc


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_copilot_session(session_id: str, request: Request, user=Depends(current_copilot_user)):
    try:
        await asyncio.to_thread(request.app.state.copilot_sessions.delete, session_id, user.user_id)
    except CopilotSessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên Copilot.") from exc
    return Response(status_code=204)


@router.get("/sources/{document_id}")
async def get_source_document(
    document_id: str, request: Request, chunk_id: str | None = None,
    effective_to: date | None = None, user=Depends(current_copilot_user)
) -> dict[str, Any]:
    snapshot = await _knowledge_snapshot(request)
    doc = next((item for item in snapshot.documents if item.document_id == document_id), None)
    if doc is None:
        raise HTTPException(404, "Không tìm thấy tài liệu.")
    historical = effective_to is not None and doc.expiry_date != effective_to
    if historical:
        publication = getattr(request.app.state, "knowledge_publication", None)
        original = await bounded_io(lambda: publication.original_document(document_id), 10) if publication else None
        if original is None or original.expiry_date != effective_to:
            raise HTTPException(404, "Không tìm thấy nguồn theo mốc hiệu lực đã dẫn.")
        doc = original
    result = doc.model_dump()
    if chunk_id:
        chunk = (next((item for item in chunk_document(doc) if item.chunk_id == chunk_id), None)
                 if historical else snapshot.chunks.get(chunk_id))
        if chunk is None or chunk.document_id != document_id:
            raise HTTPException(404, "Không tìm thấy đoạn trích trong tài liệu.")
        result["chunk"] = {"chunk_id": chunk.chunk_id, "content": chunk.content, "section": chunk.metadata.section_title,
                           "headers": getattr(chunk.metadata, "headers", None)}
    return result
