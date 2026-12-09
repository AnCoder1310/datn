"""Advisor workspace endpoints: CRM conversations, agenda, customer intelligence."""

from __future__ import annotations

import logging
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime
from starlette.concurrency import run_in_threadpool

from backend.app.core.permissions import current_copilot_user, role_value
from backend.app.integrations.customer_intelligence_store import AnalysisConflictError
from backend.app.integrations.sales_copilot_repository import (
    UNASSIGNED_ADVISOR,
    AppointmentConflictError,
    AssignmentQueueConflict,
)
from backend.app.models.auth import AuthenticatedUser
from backend.app.models.copilot import CopilotQueryRequest
from backend.app.models.sales_copilot import (
    ChatMessageCreate,
    ChatMessageResponse,
    ConversationResponse,
    MessageDraftResponse,
    SalesPreferences,
    SenderRole,
)
from backend.app.modules.advisor.dependencies import (
    get_current_user,
    intelligence_store,
    require_conversation_access,
    require_qualified_advisor,
    require_transfer_actor,
)
from backend.app.modules.advisor.schemas import (
    CreateFollowupTaskRequest,
    CreatePersonalTaskRequest,
    CustomerNoteRequest,
    HistoryChatRequest,
    MilestoneConfirmation,
    ProfileFactRequest,
    ProposalReviewRequest,
    RescheduleAppointmentRequest,
    SalesChatRequest,
    TransferCustomerRequest,
    UpdateLeadStageRequest,
    UpdateTaskStatusRequest,
)
from backend.app.modules.shared.dependencies import get_authenticated_identity
from backend.app.modules.shared.http_errors import appointment_conflict
from backend.app.services.copilot_query import customer_lookup_history, run_copilot_request
from backend.app.services.customer_pii import CustomerModelError, PIIUnavailableError
from backend.app.services.public_lead_routing import LeadAssignment, intake_candidates
from backend.app.services.sales_agenda_service import SalesAgendaService
from backend.app.services.sales_conversation_service import SalesConversationService
from backend.app.services.sales_copilot_analyzer import SalesCopilotAnalyzer
from backend.app.services.sales_copilot_assistant import DraftKnowledgeError, SalesCopilotAssistant

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/advisor/me/showrooms")
async def advisor_showrooms(request: Request, user: AuthenticatedUser = Depends(get_authenticated_identity)):
    if role_value(user) != "advisor":
        raise HTTPException(403, "Chỉ tư vấn viên có quyền xem showroom được phân công của mình.")
    service = LeadAssignment(request.app.state.sales_copilot_repository)
    return await run_in_threadpool(service.advisor_showrooms, user.user_id)


@router.get("/customers/{customer_id}/intelligence")
async def customer_intelligence(customer_id: str, request: Request, user=Depends(get_current_user)):
    from backend.app.integrations.customer_intelligence_store import IntelligenceStore

    def load():
        store = IntelligenceStore(request.app.state.sales_copilot_repository)
        with store.repo.customer_read(customer_id, user.user_id) as conn:
            return {**store.status(customer_id, conn), "proposals": store.proposals(customer_id, conn),
                    "milestones": store.milestone_history(customer_id, conn),
                    "stage_history": store.stage_history(customer_id, conn), "chat": store.chats(customer_id, conn)}

    try:
        return await run_in_threadpool(load)
    except LookupError:
        raise HTTPException(404, "Không tìm thấy khách hàng.") from None


@router.post("/customers/{customer_id}/history-chat")
async def history_chat(customer_id: str, payload: HistoryChatRequest, request: Request, user=Depends(get_current_user)):
    from backend.app.services.customer_history import HistoryUnavailableError
    from backend.app.services.intelligence_engine import IntelligenceEngine
    try:
        return await IntelligenceEngine(request.app.state.sales_copilot_repository).chat(
            customer_id, user.user_id, payload.analysis_id, payload.query
        )
    except LookupError:
        raise HTTPException(404, "Không tìm thấy khách hàng hoặc phiên phân tích.") from None
    except HistoryUnavailableError as exc:
        raise HTTPException(409, str(exc)) from None
    except PIIUnavailableError:
        raise HTTPException(503, "Cấu hình bảo vệ dữ liệu khách hàng đang gặp lỗi. Bạn vẫn có thể đọc tin nhắn gốc trong hội thoại.") from None
    except ValueError:
        raise HTTPException(409, "Lịch sử hội thoại hiện chưa sẵn sàng. Vui lòng thử lại.") from None


@router.get("/customers/{customer_id}/analyses/{analysis_id}/messages/{message_id}")
async def analyzed_source(customer_id: str, analysis_id: str, message_id: str, request: Request, user=Depends(get_current_user)):
    from backend.app.integrations.customer_intelligence_store import IntelligenceStore

    def load():
        store = IntelligenceStore(request.app.state.sales_copilot_repository)
        with store.repo.customer_read(customer_id, user.user_id) as conn:
            analysis = store.analysis(customer_id, analysis_id, conn)
            return next((m for m in (analysis or {}).get("messages", []) if m["id"] == message_id), None)

    try:
        message = await run_in_threadpool(load)
        if message:
            return message
    except LookupError:
        pass
    raise HTTPException(404, "Tin không thuộc phạm vi phiên phân tích.")


@router.post("/customers/{customer_id}/proposals/{proposal_id}/review")
async def review_proposal(customer_id: str, proposal_id: str, payload: ProposalReviewRequest, request: Request, user=Depends(get_current_user)):
    store = intelligence_store(request, customer_id, user)
    try:
        return await run_in_threadpool(store.review, customer_id, user.user_id, proposal_id, payload.approve, payload.changes.model_dump(exclude_unset=True))
    except LookupError:
        raise HTTPException(404, "Không tìm thấy đề xuất hoặc công việc.") from None
    except AppointmentConflictError as exc:
        raise appointment_conflict(exc) from None
    except (ValueError, TypeError) as exc:
        detail = str(exc) if str(exc).startswith(("Khung giờ", "Tin nguồn", "Lịch đích", "Hãy xác nhận")) else "Dữ liệu duyệt chưa hợp lệ; lịch hẹn cần thời gian và địa điểm."
        raise HTTPException(422, detail) from None


@router.post("/customers/{customer_id}/milestones/{event_id}/confirm")
async def confirm_milestone(customer_id: str, event_id: str, payload: MilestoneConfirmation, request: Request, user=Depends(get_current_user)):
    store = intelligence_store(request, customer_id, user)
    try:
        return await run_in_threadpool(store.confirm_milestone, customer_id, user.user_id, event_id, payload.revoke)
    except LookupError:
        raise HTTPException(404, "Không tìm thấy khách hàng.") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


# -------------------------------------------------------------
# Endpoints
# -------------------------------------------------------------

@router.get("/dashboard")
async def dashboard(request: Request, user: AuthenticatedUser = Depends(get_current_user),
                    activity_days: int = 7,
                    work_filter: Literal["today", "upcoming", "stale", "unscheduled", "review", "completed"] = "today",
                    work_page: int = Query(default=1, ge=1)):
    if activity_days not in (7, 30):
        raise HTTPException(status_code=422, detail="Chỉ hỗ trợ 7 hoặc 30 ngày.")
    return await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).dashboard,
                                  user.user_id, activity_days=activity_days, work_filter=work_filter, work_page=work_page)


@router.get("/calendar")
async def calendar(request: Request, week_start: date, user: AuthenticatedUser = Depends(get_current_user)):
    return await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).calendar,
                                  user.user_id, week_start)


@router.get("/tasks/overlaps")
async def task_overlaps(request: Request, starts_at: AwareDatetime, ends_at: AwareDatetime,
                        exclude_id: str | None = None, user: AuthenticatedUser = Depends(get_current_user)):
    try:
        return await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).overlaps,
                                      user.user_id, starts_at, ends_at, exclude_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/appointments/check", status_code=204)
async def check_appointment_slot(request: Request, starts_at: AwareDatetime, ends_at: AwareDatetime,
                                 exclude_id: str | None = Query(None, max_length=64),
                                 user: AuthenticatedUser = Depends(get_current_user)):
    try:
        await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).check_appointment,
                                user.user_id, starts_at, ends_at, exclude_id)
    except AppointmentConflictError as exc:
        raise appointment_conflict(exc) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/tasks", status_code=201)
async def create_personal_task(payload: CreatePersonalTaskRequest, request: Request,
                               user: AuthenticatedUser = Depends(get_current_user)):
    try:
        return await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).create,
                                      user.user_id, payload.model_dump() | {"title": payload.title.strip()})
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy khách hàng.") from exc
    except AppointmentConflictError as exc:
        raise appointment_conflict(exc) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None

@router.get("/conversations", response_model=list[dict[str, Any]], dependencies=[Depends(require_qualified_advisor)])
async def list_conversations(
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """List all customer conversations assigned to this sales rep."""
    service: SalesConversationService = request.app.state.sales_conversation_service
    rows = await run_in_threadpool(service.list_advisor_conversations, user.user_id)
    chat = getattr(request.app.state, "live_chat", None)
    if chat is not None:
        counts = await run_in_threadpool(chat.unread_counts, user, [row["conversation_id"] for row in rows])
        for row in rows:
            row["unread_count"] = counts.get(row["conversation_id"], 0)
    return rows


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse,
            dependencies=[Depends(require_conversation_access)])
async def get_conversation_details(
    conversation_id: str,
    request: Request,
    message_limit: int | None = Query(default=None, ge=1, le=100),
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Get conversation message history and current analysis state."""
    service: SalesConversationService = request.app.state.sales_conversation_service
    try:
        details = await run_in_threadpool(service.get_conversation_details, conversation_id, message_limit,
                                          user_id=user.user_id, customer=role_value(user) == "customer")
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.") from exc
    if not details:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.")
    return details


@router.get("/conversations/{conversation_id}/messages", dependencies=[Depends(require_conversation_access)])
async def get_message_page(
    conversation_id: str, request: Request, before_seq: int | None = Query(default=None, ge=1),
    limit: int = Query(default=30, ge=1, le=100), source_message_id: str | None = Query(default=None, max_length=120),
    user: AuthenticatedUser = Depends(get_current_user),
):
    if before_seq is not None and source_message_id:
        raise HTTPException(status_code=422, detail="Chỉ chọn một mốc tải tin nhắn.")
    repo = request.app.state.sales_copilot_repository
    def load_messages():
        with repo.conversation_read(conversation_id, user.user_id, customer=role_value(user) == "customer") as conn:
            return repo.list_messages(conversation_id, limit=limit, before_seq=before_seq,
                                      source_message_id=source_message_id, connection=conn)

    try:
        messages = await run_in_threadpool(load_messages)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Tin nguồn không thuộc hội thoại này hoặc đã bị xóa.") from exc
    return {"messages": messages, "next_before_seq": messages[0].seq if messages and messages[0].seq > 1 else None}


@router.patch("/conversations/{conversation_id}/profile-fact", dependencies=[Depends(require_conversation_access)])
async def confirm_profile_fact(
    conversation_id: str, payload: ProfileFactRequest, request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    repo = request.app.state.sales_copilot_repository
    service = request.app.state.sales_conversation_service
    try:
        await run_in_threadpool(repo.save_profile_override, conversation_id, payload.field, payload.value, user.user_id)
        details = await run_in_threadpool(service.get_conversation_details, conversation_id, 1, user_id=user.user_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.") from exc
    return details.profile


@router.post("/conversations/{conversation_id}/messages", response_model=ChatMessageResponse,
             dependencies=[Depends(require_conversation_access)])
async def send_sales_message(
    conversation_id: str,
    payload: ChatMessageCreate,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Sales or customer simulator appends a message to the conversation."""
    service: SalesConversationService = request.app.state.sales_conversation_service
    if payload.sender_role == SenderRole.SYSTEM:
        raise HTTPException(status_code=403, detail="Chỉ hệ thống mới được tạo tin nhắn hệ thống.")
    if role_value(user) == "customer" and payload.sender_role not in (None, SenderRole.CUSTOMER):
        raise HTTPException(status_code=403, detail="Customer chỉ được gửi tin nhắn với tư cách khách hàng.")
    role = payload.sender_role if payload.sender_role else (SenderRole.CUSTOMER if role_value(user) == "customer" else SenderRole.SALES)
    if role_value(user) == "advisor" and role == SenderRole.CUSTOMER:
        try:
            return await run_in_threadpool(service.repository.simulate_message, conversation_id, user.user_id, payload.content.strip())
        except PermissionError:
            raise HTTPException(403, "Hội thoại thật chỉ nhận tin nhắn của chính khách hàng.") from None
        except LookupError:
            raise HTTPException(404, "Không tìm thấy cuộc hội thoại.") from None
    try:
        return await run_in_threadpool(service.add_message, conversation_id, payload.content, role,
                                       advisor_id=user.user_id if role_value(user) == "advisor" else None)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.") from exc


@router.post("/conversations/{conversation_id}/analyze", dependencies=[Depends(require_conversation_access)])
async def trigger_conversation_analysis(
    conversation_id: str,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Publish a versioned customer analysis after evidence checks."""
    analyzer: SalesCopilotAnalyzer = request.app.state.sales_copilot_analyzer
    try:
        return await analyzer.analyze_conversation(conversation_id, user.user_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại hoặc phiên phân tích.") from None
    except AnalysisConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except PIIUnavailableError:
        raise HTTPException(status_code=503, detail="Chưa thể xử lý an toàn dữ liệu khách hàng. Hãy liên hệ quản trị viên.") from None
    except CustomerModelError:
        raise HTTPException(status_code=503, detail="AI phân tích khách hàng hiện chưa phản hồi. Hãy thử lại sau.") from None
    except Exception as exc:
        logger.warning("Customer analysis failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Không thể lưu phân tích khách hàng. Hãy thử lại.") from None


@router.get("/preferences", response_model=SalesPreferences)
async def get_preferences(
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Get drafting and notification preferences."""
    repo = request.app.state.sales_copilot_repository
    return await run_in_threadpool(repo.get_preferences, user.user_id)


@router.patch("/preferences", response_model=SalesPreferences)
async def update_preferences(
    payload: SalesPreferences,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Update sales feature flags."""
    repo = request.app.state.sales_copilot_repository
    payload.advisor_id = user.user_id
    return await run_in_threadpool(repo.update_preferences, payload)


@router.post("/conversations/{conversation_id}/draft", response_model=MessageDraftResponse,
             dependencies=[Depends(require_conversation_access)])
async def generate_message_draft(
    conversation_id: str,
    request: Request,
    force: bool = False,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Generate a draft only for this explicit request; sales reviews before use."""
    assistant: SalesCopilotAssistant = request.app.state.sales_copilot_assistant
    try:
        return await assistant.generate_message_draft(conversation_id, user.user_id, force=force)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.") from exc
    except AnalysisConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except PIIUnavailableError:
        raise HTTPException(status_code=503, detail="Chưa thể xử lý an toàn dữ liệu khách hàng. Hãy liên hệ quản trị viên.") from None
    except DraftKnowledgeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    except CustomerModelError:
        raise HTTPException(status_code=503, detail="Dịch vụ AI chưa tạo được bản nháp. Hãy thử lại sau. Bản đã lưu vẫn được giữ.") from None
    except Exception as exc:
        logger.warning("Customer draft failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Chưa thể lưu bản nháp. Hãy thử lại.") from None


@router.get("/conversations/{conversation_id}/draft", response_model=dict[str, Any] | None,
            dependencies=[Depends(require_conversation_access)])
async def get_saved_message_draft(
    conversation_id: str,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Read the saved draft without triggering retrieval or an LLM call."""
    repo = request.app.state.sales_copilot_repository
    def load_draft():
        with repo.conversation_read(conversation_id, user.user_id) as conn:
            return repo.get_latest_recommendation(conversation_id, "draft", connection=conn)

    try:
        return await run_in_threadpool(load_draft)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.") from exc


@router.post("/conversations/{conversation_id}/tasks", status_code=201,
             dependencies=[Depends(require_conversation_access)])
async def create_followup_task(
    conversation_id: str,
    payload: CreateFollowupTaskRequest,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return await run_in_threadpool(
            SalesAgendaService(request.app.state.sales_copilot_repository).create,
            user.user_id, payload.model_dump() | {"title": payload.title.strip()},
            conversation_id=conversation_id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.") from exc
    except AppointmentConflictError as exc:
        raise appointment_conflict(exc) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/conversations/{conversation_id}/messages/{message_id}/suggest-tasks",
             dependencies=[Depends(require_conversation_access)])
async def suggest_tasks_from_message(
    conversation_id: str,
    message_id: str,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Extract 1 or more suggested tasks/appointments from a specific chat message."""
    from backend.app.services.intelligence_engine import IntelligenceEngine
    try:
        return await IntelligenceEngine(request.app.state.sales_copilot_repository).suggest_tasks_from_message(
            conversation_id, message_id, user.user_id
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except PIIUnavailableError:
        raise HTTPException(503, "Chưa thể xử lý an toàn dữ liệu khách hàng. Hãy liên hệ quản trị viên.") from None
    except CustomerModelError:
        raise HTTPException(503, "AI chưa thể đề xuất công việc. Bạn vẫn có thể tạo công việc thủ công.") from None
    except Exception as exc:
        logger.warning("Customer task suggestion failed (%s)", type(exc).__name__)
        raise HTTPException(500, "Chưa thể hiển thị gợi ý công việc. Vui lòng thử lại.") from None



@router.post("/conversations/{conversation_id}/copilot-chat")
async def copilot_contextual_chat(
    conversation_id: str,
    payload: SalesChatRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    user: AuthenticatedUser = Depends(current_copilot_user),
):
    """Private, durable customer lookup through the shared Copilot workflow."""
    return await run_copilot_request(
        CopilotQueryRequest(query=payload.query), request, user,
        background_tasks=background_tasks, customer_conversation_id=conversation_id,
    )


@router.post("/conversations/{conversation_id}/copilot-chat/stream")
async def stream_customer_lookup(
    conversation_id: str, payload: SalesChatRequest, request: Request,
    background_tasks: BackgroundTasks, user=Depends(current_copilot_user),
):
    return await run_copilot_request(
        CopilotQueryRequest(query=payload.query), request, user, stream=True,
        background_tasks=background_tasks, customer_conversation_id=conversation_id,
    )


@router.get("/conversations/{conversation_id}/copilot-chat")
async def get_customer_lookup_history(
    conversation_id: str, request: Request, user=Depends(current_copilot_user),
    before_seq: int | None = Query(default=None, ge=1), limit: int = Query(default=20, ge=1, le=100),
):
    return await customer_lookup_history(request, user, conversation_id, before_seq=before_seq, limit=limit)


@router.post("/conversations/{conversation_id}/notes", status_code=204)
async def add_customer_note(conversation_id: str, payload: CustomerNoteRequest, request: Request,
                            user: AuthenticatedUser = Depends(get_current_user)):
    try:
        await run_in_threadpool(request.app.state.sales_copilot_repository.add_customer_note,
                                conversation_id, user.user_id, payload.content)
    except LookupError:
        raise HTTPException(404, "Không tìm thấy cuộc hội thoại.") from None


@router.patch("/conversations/{conversation_id}/lead-stage", dependencies=[Depends(require_conversation_access)])
async def update_lead_stage(
    conversation_id: str, payload: UpdateLeadStageRequest, request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    service: SalesConversationService = request.app.state.sales_conversation_service
    try:
        return await run_in_threadpool(service.update_lead_stage, conversation_id, user.user_id,
                                      payload.stage, payload.reason)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc hội thoại.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.patch("/tasks/{task_id}")
async def update_task_status(
    task_id: str,
    payload: UpdateTaskStatusRequest,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Mark follow-up task done, rescheduled, or cancelled."""
    try:
        task = await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).edit,
                                      user.user_id, task_id, payload.model_dump(exclude_unset=True))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy nhiệm vụ.") from exc
    except AppointmentConflictError as exc:
        raise appointment_conflict(exc) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"status": "success", "task_id": task_id, "new_status": payload.status, "task": task}


@router.post("/appointments/{task_id}/reschedule")
async def reschedule_appointment(task_id: str, payload: RescheduleAppointmentRequest, request: Request,
                                 user: AuthenticatedUser = Depends(get_current_user)):
    try:
        task = await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).edit,
                                       user.user_id, task_id, payload.model_dump(exclude_none=True), appointment_only=True)
    except LookupError:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch hẹn hoặc bạn không có quyền.") from None
    except AppointmentConflictError as exc:
        raise appointment_conflict(exc) from None
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"status": "success", "appointment": task}


@router.post("/appointments/{task_id}/cancel")
async def cancel_appointment(task_id: str, request: Request, user: AuthenticatedUser = Depends(get_current_user)):
    try:
        task = await run_in_threadpool(SalesAgendaService(request.app.state.sales_copilot_repository).edit,
                                       user.user_id, task_id, {"status": "cancelled"}, appointment_only=True)
    except LookupError:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch hẹn hoặc bạn không có quyền.") from None
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"status": "success", "appointment": task}


@router.post("/customers/{customer_id}/transfer", dependencies=[Depends(require_transfer_actor)])
async def transfer_customer(customer_id: str, payload: TransferCustomerRequest, request: Request,
                            user: AuthenticatedUser = Depends(get_authenticated_identity)):
    """Transfer a lead with ownership validation and an in-transaction notification."""
    if role_value(user) not in {"advisor", "manager"}:
        raise HTTPException(403, "Bạn không có quyền chuyển khách hàng này.")
    repo = request.app.state.sales_copilot_repository
    customer = await run_in_threadpool(repo.get_customer, customer_id)
    if not customer:
        raise HTTPException(status_code=404, detail="Không tìm thấy khách hàng.")
    if customer["advisor_id"] == UNASSIGNED_ADVISOR:
        raise HTTPException(409, "Hãy phân công khách đang chờ ở mục Showroom.")
    if customer["advisor_id"] != user.user_id and role_value(user) != "manager":
        raise HTTPException(status_code=403, detail="Bạn không có quyền chuyển khách hàng này.")
    if payload.expected_advisor_id is not None and customer["advisor_id"] != payload.expected_advisor_id:
        raise HTTPException(status_code=409, detail="Khách hàng đã được chuyển bởi người khác.")
    refresh = getattr(request.app.state, "assignment_identities", None)
    prepare = getattr(request.app.state, "prepare_assignment", None)
    if prepare is not None:
        await run_in_threadpool(prepare)

    identities = await intake_candidates(request) if refresh is None else None

    def validate_receiver(conn, advisor_id):
        active, eligible, _ = refresh(conn) if refresh is not None else identities
        if advisor_id not in active:
            raise HTTPException(422, "Tư vấn viên nhận bàn giao phải đang hoạt động.")
        if advisor_id not in eligible:
            raise HTTPException(422, "Tư vấn viên nhận bàn giao chưa đạt chuẩn tư vấn khách thật.")
        current = repo.get_customer(customer_id, connection=conn)
        if current and advisor_id != current["advisor_id"] and advisor_id not in LeadAssignment(repo).candidates(
            conn, [advisor_id], current["showroom_id"],
        ):
            raise HTTPException(422, "Tư vấn viên nhận bàn giao chưa thể tiếp nhận tại showroom này hoặc đã đủ tải.")
    try:
        result = await run_in_threadpool(repo.transfer_customer, customer_id, customer["advisor_id"], payload.advisor_id,
                                       actor_id=user.user_id, reason=payload.reason,
                                       validate_receiver=validate_receiver)
    except LookupError:
        raise HTTPException(status_code=409, detail="Khách hàng đã được chuyển bởi người khác.") from None
    except (AppointmentConflictError, AssignmentQueueConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"status": "success", **result}


@router.post("/seed-demo-data")
async def seed_demo_data(
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Seed or re-sync the 3 real customer conversations from message_sales.docx."""
    service: SalesConversationService = request.app.state.sales_conversation_service
    res = await run_in_threadpool(service.seed_real_conversations_from_docx, "data/message_sales.docx", user.user_id)
    return {"status": "success", "seeded": res}
