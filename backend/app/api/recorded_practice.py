"""Auth-gated Practice history and manager-review routes."""

from collections.abc import Awaitable, Callable
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from backend.app.agents.roleplay.contracts import ScenarioContract
from backend.app.agents.roleplay.graph import (
    RoleplayScenarioNotFoundError,
    RoleplaySessionConflictError,
    RoleplaySessionNotFoundError,
)
from backend.app.agents.roleplay.scenario_loader import ScenarioNotFoundError, ScenarioSummary
from backend.app.agents.roleplay.state_reducer import StateTransitionError
from backend.app.api.practice import AdvisorMessageRequest, CreatePracticeSessionRequest
from backend.app.api.practice_errors import PracticeAPIError, PracticeRoute, session_conflict
from backend.app.integrations.audit_repository import AuditLogListResponse
from backend.app.integrations.voice_usage import VoiceUsageSummary
from backend.app.models.auth import AuthenticatedUser
from backend.app.services.deal_diagnostic import DealDiagnosticResult
from backend.app.services.local_roleplay_call import LocalRoleplayCallService
from backend.app.services.local_voice_models import MAX_WAV_BYTES
from backend.app.services.practice import PracticeResultView, PracticeSessionView
from backend.app.services.practice_records import (
    AdvisorPerformance,
    AdvisorProgress,
    AssignmentConflictError,
    AssignmentRecord,
    AttemptNotFoundError,
    AttemptPage,
    AttemptSummary,
    CreateAssignmentInput,
    CreateTodoInput,
    ManagerDashboard,
    ManagerReviewDecision,
    ManagerReviewRecord,
    ManagerTodo,
    ReviewValidationError,
    TeamOverview,
    TodoNotFoundError,
    TrainingPlan,
    TrainingPlanContent,
    TrainingPlanCreate,
    UpdateTodoInput,
)
from backend.app.services.realtime_roleplay import RealtimeError, RealtimeRoleplayService
from backend.app.services.recorded_practice import RecordedAttemptDetail, RecordedPracticeService, TargetedSessionView
from backend.app.services.scenario_generator import GenerateScenarioRequest
from backend.app.services.targeted_training import TrainingFocusUnavailableError
from backend.app.services.voice import (
    MAX_AUDIO_BYTES,
    VoiceInputError,
    VoiceProviderError,
    VoiceProviderUnavailableError,
    VoiceService,
)

IdentityDependency = Callable[..., Awaitable[AuthenticatedUser]]
SessionId = Annotated[str, Path(min_length=1, max_length=120)]


class TargetedTrainingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: UUID


class CustomerSpeechRequest(BaseModel):
    message_id: str
    gender: Literal["female", "male"] = "female"


class RealtimeOffer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sdp: str = Field(min_length=20, max_length=48_000, pattern=r"^v=0[\r\n]")


class LocalCallRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transport: Literal["local"]


RealtimeCallId = Annotated[str, Path(pattern=r"^[a-f0-9]{32}$")]


def create_recorded_practice_routers(
    service: RecordedPracticeService,
    get_identity: IdentityDependency,
    voice_service: VoiceService | None = None,
    realtime: RealtimeRoleplayService | None = None,
) -> tuple[APIRouter, APIRouter]:
    """Construct a replacement Practice router and manager router.

    Mount these instead of the legacy Practice router, never alongside it.
    """
    practice = APIRouter(prefix="/practice", tags=["practice"], route_class=PracticeRoute)
    manager = APIRouter(prefix="/manager", tags=["manager-review"], route_class=PracticeRoute)
    actor = Annotated[AuthenticatedUser, Depends(get_identity)]

    def require_role(identity: AuthenticatedUser, *roles: str) -> None:
        if identity.role not in roles:
            raise PracticeAPIError("forbidden")

    @practice.get("/scenarios", response_model=list[ScenarioSummary])
    async def list_scenarios(identity: actor) -> list[ScenarioSummary]:
        require_role(identity, "advisor", "manager")
        return service.list_scenarios()

    @practice.post("/sessions", response_model=PracticeSessionView, status_code=status.HTTP_201_CREATED)
    async def start_session(request: CreatePracticeSessionRequest, identity: actor) -> PracticeSessionView:
        require_role(identity, "advisor")
        try:
            return await service.start_session(
                request.scenario_id,
                identity.user_id,
                max_turns=request.max_turns,
                assignment_id=request.assignment_id,
            )
        except RoleplayScenarioNotFoundError as exc:
            raise PracticeAPIError("session_not_found") from exc

    @practice.post("/{session_id}/targeted", response_model=TargetedSessionView, status_code=status.HTTP_201_CREATED)
    async def start_targeted(session_id: SessionId, request: TargetedTrainingRequest, identity: actor) -> TargetedSessionView:
        require_role(identity, "advisor")
        try:
            return await service.start_targeted(session_id, identity.user_id, request.request_id)
        except (AttemptNotFoundError, RoleplaySessionNotFoundError, RoleplayScenarioNotFoundError, ScenarioNotFoundError) as exc:
            raise PracticeAPIError("session_not_found") from exc
        except TrainingFocusUnavailableError as exc:
            raise PracticeAPIError("validation_error", status_code=409,
                                   detail="Phiên này chưa có kỹ năng đủ căn cứ để luyện lại.") from exc
        except RoleplaySessionConflictError as exc:
            raise session_conflict(exc) from exc

    @practice.get("/assignments", response_model=list[AssignmentRecord])
    async def advisor_assignments(identity: actor) -> list[AssignmentRecord]:
        require_role(identity, "advisor")
        return await service.advisor_assignments(identity.user_id)

    @practice.get("/training-plans", response_model=list[TrainingPlan])
    async def advisor_training_plans(identity: actor):
        require_role(identity, "advisor")
        return await service.training_plans(identity.user_id)

    @practice.get("/history", response_model=list[AttemptSummary])
    async def history(identity: actor, scenario_id: str | None = Query(None, max_length=120)) -> list[AttemptSummary]:
        require_role(identity, "advisor")
        return await service.history(identity.user_id, scenario_id)

    @practice.get("/progress", response_model=AdvisorProgress)
    async def advisor_progress(identity: actor) -> AdvisorProgress:
        require_role(identity, "advisor")
        return await service.advisor_progress(identity.user_id)

    @practice.post("/{session_id}/message", response_model=PracticeSessionView)
    async def send_message(
        session_id: SessionId, request: AdvisorMessageRequest, identity: actor
    ) -> PracticeSessionView:
        require_role(identity, "advisor")
        try:
            return await service.send_message(session_id, identity.user_id, request.message)
        except (AttemptNotFoundError, RoleplaySessionNotFoundError) as exc:
            raise PracticeAPIError("session_not_found") from exc
        except (RoleplaySessionConflictError, StateTransitionError) as exc:
            raise session_conflict(exc) from exc

    @practice.post("/{session_id}/retry-reply", response_model=PracticeSessionView)
    async def retry_customer_reply(session_id: SessionId, identity: actor) -> PracticeSessionView:
        require_role(identity, "advisor")
        try:
            return await service.retry_customer_reply(session_id, identity.user_id)
        except (AttemptNotFoundError, RoleplaySessionNotFoundError) as exc:
            raise PracticeAPIError("session_not_found") from exc
        except RoleplaySessionConflictError as exc:
            raise session_conflict(exc) from exc

    if voice_service is not None:

        @practice.post("/{session_id}/voice/transcribe")
        async def transcribe_voice(
            session_id: SessionId,
            request: Request,
            identity: actor,
            duration_seconds: float = Query(..., gt=0),
        ) -> dict[str, str]:
            require_role(identity, "advisor")
            mime_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
            audio = bytearray()
            async for chunk in request.stream():
                audio.extend(chunk)
                if len(audio) > MAX_AUDIO_BYTES:
                    raise PracticeAPIError("voice_invalid_audio", status_code=413)
            try:
                transcript = await voice_service.transcribe(
                    session_id, identity.user_id, bytes(audio), mime_type, duration_seconds
                )
                return {"transcript": transcript}
            except (AttemptNotFoundError, RoleplaySessionNotFoundError) as exc:
                raise PracticeAPIError("session_not_found") from exc
            except VoiceInputError as exc:
                raise PracticeAPIError(exc.code) from exc
            except VoiceProviderUnavailableError as exc:
                raise PracticeAPIError("voice_not_configured") from exc
            except VoiceProviderError as exc:
                raise PracticeAPIError("voice_failed") from exc

        @practice.post("/{session_id}/voice/speech")
        async def customer_speech(session_id: SessionId, request: CustomerSpeechRequest, identity: actor) -> Response:
            require_role(identity, "advisor")
            try:
                audio = await voice_service.synthesize(session_id, identity.user_id, request.message_id, request.gender)
                return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
            except (AttemptNotFoundError, RoleplaySessionNotFoundError) as exc:
                raise PracticeAPIError("session_not_found") from exc
            except VoiceInputError as exc:
                raise PracticeAPIError(exc.code) from exc
            except VoiceProviderUnavailableError as exc:
                raise PracticeAPIError("voice_not_configured") from exc
            except VoiceProviderError as exc:
                raise PracticeAPIError("voice_failed") from exc

    if realtime is not None:
        def owned_call(session_id, call_id, identity):
            require_role(identity, "advisor")
            try:
                return realtime.current(session_id, identity.user_id, call_id)
            except LookupError as exc:
                raise PracticeAPIError("session_not_found") from exc

        @practice.get("/{session_id}/realtime")
        async def realtime_availability(session_id: SessionId, identity: actor, response: Response):
            require_role(identity, "advisor")
            response.headers["Cache-Control"] = "no-store"
            try:
                return await realtime.availability(session_id, identity.user_id)
            except (AttemptNotFoundError, RoleplaySessionNotFoundError) as exc:
                raise PracticeAPIError("session_not_found") from exc

        @practice.post("/{session_id}/realtime")
        async def start_realtime(
            session_id: SessionId, payload: RealtimeOffer | LocalCallRequest, identity: actor, response: Response,
        ):
            require_role(identity, "advisor")
            response.headers["Cache-Control"] = "no-store"
            try:
                if isinstance(payload, LocalCallRequest):
                    if not isinstance(realtime, LocalRoleplayCallService):
                        raise PracticeAPIError("voice_not_configured")
                    return await realtime.start(session_id, identity.user_id)
                return await realtime.start(session_id, identity.user_id, payload.sdp)
            except (AttemptNotFoundError, RoleplaySessionNotFoundError) as exc:
                raise PracticeAPIError("session_not_found") from exc
            except RoleplaySessionConflictError as exc:
                raise session_conflict(exc) from exc
            except RealtimeError as exc:
                raise PracticeAPIError(exc.code, detail=str(exc)) from exc

        if isinstance(realtime, LocalRoleplayCallService):
            @practice.post("/{session_id}/realtime/{call_id}/turn")
            async def local_call_turn(session_id: SessionId, call_id: RealtimeCallId, identity: actor, request: Request):
                call = owned_call(session_id, call_id, identity)
                if request.headers.get("content-type") != "audio/wav":
                    raise PracticeAPIError("voice_invalid_audio")
                audio = bytearray()
                async for chunk in request.stream():
                    if len(audio) + len(chunk) > MAX_WAV_BYTES:
                        raise PracticeAPIError("voice_invalid_audio", status_code=413)
                    audio.extend(chunk)
                try:
                    result = await realtime.turn(call, bytes(audio))
                    return JSONResponse(result, headers={"Cache-Control": "no-store"})
                except RoleplaySessionConflictError as exc:
                    raise session_conflict(exc) from exc
                except RealtimeError as exc:
                    raise PracticeAPIError(exc.code, detail=str(exc)) from exc

            @practice.get("/{session_id}/realtime/{call_id}/speech/{speech_id}")
            async def local_call_speech(
                session_id: SessionId, call_id: RealtimeCallId, speech_id: RealtimeCallId, identity: actor,
            ):
                call = owned_call(session_id, call_id, identity)
                try:
                    speech = realtime.take_speech(call, speech_id)
                except LookupError as exc:
                    raise PracticeAPIError("session_not_found") from exc
                return StreamingResponse(
                    realtime.speech_stream(call, speech),
                    media_type="audio/mpeg",
                    headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
                )

        @practice.get("/{session_id}/realtime/{call_id}/events")
        async def realtime_events(session_id: SessionId, call_id: RealtimeCallId, identity: actor):
            call = owned_call(session_id, call_id, identity)
            return StreamingResponse(realtime.events(call), media_type="text/event-stream", headers={
                "Cache-Control": "no-cache, no-store, no-transform", "X-Accel-Buffering": "no",
            })

        @practice.post("/{session_id}/realtime/{call_id}/interrupt", status_code=204)
        async def interrupt_realtime(session_id: SessionId, call_id: RealtimeCallId, identity: actor):
            call = owned_call(session_id, call_id, identity)
            try:
                await realtime.interrupt(call)
            except Exception as exc:
                raise PracticeAPIError("voice_failed", detail="Chưa ngắt được lời khách. Hãy thử kết nối lại.") from exc

        @practice.post("/{session_id}/realtime/{call_id}/stop")
        async def stop_realtime(session_id: SessionId, call_id: RealtimeCallId, identity: actor):
            return await realtime.stop(owned_call(session_id, call_id, identity))

    @practice.post("/{session_id}/finish", response_model=PracticeResultView)
    async def finish_session(session_id: SessionId, identity: actor) -> PracticeResultView:
        require_role(identity, "advisor")
        try:
            return await service.finish_session(session_id, identity.user_id)
        except (AttemptNotFoundError, RoleplaySessionNotFoundError) as exc:
            raise PracticeAPIError("session_not_found") from exc
        except RoleplaySessionConflictError as exc:
            raise session_conflict(exc) from exc

    @practice.get("/{session_id}/result", response_model=PracticeResultView)
    async def advisor_result(session_id: SessionId, identity: actor) -> PracticeResultView:
        require_role(identity, "advisor")
        try:
            return await service.advisor_result(session_id, identity.user_id)
        except (AttemptNotFoundError, RoleplaySessionNotFoundError) as exc:
            raise PracticeAPIError("session_not_found") from exc

    @practice.get("/{session_id}/attempt", response_model=RecordedAttemptDetail)
    async def advisor_detail(session_id: SessionId, identity: actor) -> RecordedAttemptDetail:
        require_role(identity, "advisor")
        try:
            return await service.advisor_detail(session_id, identity.user_id)
        except (AttemptNotFoundError, RoleplaySessionNotFoundError) as exc:
            raise PracticeAPIError("session_not_found") from exc

    @practice.get("/{session_id}/diagnostic", response_model=DealDiagnosticResult)
    async def advisor_deal_diagnostic(session_id: SessionId, identity: actor) -> DealDiagnosticResult:
        require_role(identity, "advisor")
        try:
            return await service.diagnose_session(session_id, identity.user_id, is_manager=False)
        except (AttemptNotFoundError, RoleplaySessionNotFoundError) as exc:
            raise PracticeAPIError("session_not_found") from exc

    @practice.get("/{session_id}", response_model=PracticeSessionView)
    async def advisor_session(session_id: SessionId, identity: actor) -> PracticeSessionView:
        require_role(identity, "advisor")
        try:
            return await service.advisor_session(session_id, identity.user_id)
        except (AttemptNotFoundError, RoleplaySessionNotFoundError) as exc:
            raise PracticeAPIError("session_not_found") from exc

    @manager.get("/reviews", response_model=list[AttemptSummary])
    async def review_queue(identity: actor) -> list[AttemptSummary]:
        require_role(identity, "manager")
        return await service.review_queue()

    @manager.get("/attempts", response_model=list[AttemptSummary])
    async def manager_history(
        identity: actor,
        advisor_id: str | None = Query(None, min_length=1, max_length=120),
        scenario_id: str | None = Query(None, min_length=1, max_length=120),
        limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ) -> list[AttemptSummary]:
        require_role(identity, "manager")
        return await service.manager_history(advisor_id, scenario_id, limit, offset)

    @manager.get("/attempts/page", response_model=AttemptPage)
    async def manager_history_page(
        identity: actor,
        advisor_id: str | None = Query(None, min_length=1, max_length=120),
        scenario_id: str | None = Query(None, min_length=1, max_length=120),
        attempt_status: Literal["approved", "pending", "failed"] | None = Query(None, alias="status"),
        q: str = Query("", max_length=120),
        page: int = Query(1, ge=1),
        page_size: int = Query(10, ge=1, le=100),
        order: Literal["asc", "desc"] = Query("desc"),
    ):
        require_role(identity, "manager")
        return await service.manager_history_page(
            advisor_id=advisor_id, scenario_id=scenario_id, status=attempt_status, search=q,
            page=page, page_size=page_size, descending=order == "desc",
        )

    @manager.get("/overview", response_model=TeamOverview)
    async def team_overview(identity: actor) -> TeamOverview:
        require_role(identity, "manager")
        return await service.team_overview()

    @manager.get("/dashboard", response_model=ManagerDashboard)
    async def manager_dashboard(identity: actor, weeks: int = Query(8, ge=1, le=26)) -> ManagerDashboard:
        require_role(identity, "manager")
        return await service.manager_dashboard(weeks)

    @manager.get("/todos", response_model=list[ManagerTodo])
    async def list_todos(identity: actor) -> list[ManagerTodo]:
        require_role(identity, "manager")
        return await service.list_todos(identity.user_id)

    @manager.post("/todos", response_model=ManagerTodo, status_code=status.HTTP_201_CREATED)
    async def create_todo(request: CreateTodoInput, identity: actor) -> ManagerTodo:
        require_role(identity, "manager")
        return await service.create_todo(identity.user_id, request.text)

    @manager.patch("/todos/{todo_id}", response_model=ManagerTodo)
    async def update_todo(
        todo_id: Annotated[str, Path(min_length=1, max_length=120)], request: UpdateTodoInput, identity: actor
    ) -> ManagerTodo:
        require_role(identity, "manager")
        try:
            return await service.set_todo_done(identity.user_id, todo_id, request.done)
        except TodoNotFoundError as exc:
            raise PracticeAPIError("todo_not_found") from exc

    @manager.get("/advisors", response_model=list[AdvisorPerformance])
    async def advisor_performance(identity: actor) -> list[AdvisorPerformance]:
        require_role(identity, "manager")
        return await service.advisor_performance()

    @manager.get("/assignments", response_model=list[AssignmentRecord])
    async def manager_assignments(identity: actor) -> list[AssignmentRecord]:
        require_role(identity, "manager")
        return await service.manager_assignments()

    @manager.post("/assignments", response_model=AssignmentRecord, status_code=status.HTTP_201_CREATED)
    async def create_assignment(request: CreateAssignmentInput, identity: actor) -> AssignmentRecord:
        require_role(identity, "manager")
        return await service.create_assignment(identity.user_id, request)

    @manager.get("/training-plans", response_model=list[TrainingPlan])
    async def manager_training_plans(identity: actor):
        require_role(identity, "manager")
        return await service.training_plans()

    @manager.post("/training-plans", status_code=201, response_model=TrainingPlan)
    async def create_training_plan(payload: TrainingPlanCreate, identity: actor):
        require_role(identity, "manager")
        try:
            return await service.create_training_plan(identity.user_id, payload)
        except AssignmentConflictError as exc:
            raise PracticeAPIError("validation_error", status_code=409, detail=str(exc)) from exc

    @manager.put("/training-plans/{plan_id}", response_model=TrainingPlan)
    async def update_training_plan(plan_id: SessionId, payload: TrainingPlanContent, identity: actor):
        require_role(identity, "manager")
        return await change_plan(identity.user_id, plan_id, payload)

    @manager.post("/training-plans/{plan_id}/archive", response_model=TrainingPlan)
    async def archive_training_plan(plan_id: SessionId, identity: actor):
        require_role(identity, "manager")
        return await change_plan(identity.user_id, plan_id, None)

    async def change_plan(manager_id, plan_id, payload):
        try:
            return await service.change_training_plan(manager_id, plan_id, payload)
        except LookupError as exc:
            raise PracticeAPIError("training_plan_not_found") from exc
        except AssignmentConflictError as exc:
            raise PracticeAPIError("validation_error", status_code=409, detail=str(exc)) from exc

    @manager.get("/reviews/{session_id}", response_model=RecordedAttemptDetail)
    async def manager_detail(session_id: SessionId, identity: actor) -> RecordedAttemptDetail:
        require_role(identity, "manager")
        try:
            return await service.manager_detail(session_id)
        except (AttemptNotFoundError, RoleplaySessionNotFoundError) as exc:
            raise PracticeAPIError("session_not_found") from exc

    if voice_service is not None:

        @manager.get("/reviews/{session_id}/voice/usage", response_model=VoiceUsageSummary)
        async def manager_voice_usage(session_id: SessionId, identity: actor) -> VoiceUsageSummary:
            require_role(identity, "manager")
            try:
                return await voice_service.manager_usage_summary(session_id)
            except AttemptNotFoundError as exc:
                raise PracticeAPIError("session_not_found") from exc

    @manager.get("/reviews/{session_id}/diagnostic", response_model=DealDiagnosticResult)
    async def manager_deal_diagnostic(session_id: SessionId, identity: actor) -> DealDiagnosticResult:
        require_role(identity, "manager")
        try:
            return await service.diagnose_session(session_id, identity.user_id, is_manager=True)
        except (AttemptNotFoundError, RoleplaySessionNotFoundError) as exc:
            raise PracticeAPIError("session_not_found") from exc

    @manager.post("/scenarios/generate", response_model=ScenarioContract)
    async def generate_scenario(request: GenerateScenarioRequest, identity: actor) -> ScenarioContract:
        require_role(identity, "manager")
        return await service.generate_scenario(identity.user_id, request.prompt, request.difficulty)

    @manager.post("/scenarios", response_model=ScenarioSummary, status_code=status.HTTP_201_CREATED)
    async def create_scenario(scenario: ScenarioContract, identity: actor) -> ScenarioSummary:
        require_role(identity, "manager")
        return await service.create_scenario(identity.user_id, scenario)

    @manager.delete("/scenarios/{scenario_id}", status_code=status.HTTP_200_OK)
    async def delete_scenario(
        scenario_id: Annotated[str, Path(min_length=1, max_length=120)], identity: actor
    ) -> dict[str, str]:
        require_role(identity, "manager")
        try:
            await service.delete_scenario(identity.user_id, scenario_id)
            return {"status": "deleted", "scenario_id": scenario_id}
        except AssignmentConflictError as exc:
            raise PracticeAPIError("assignment_conflict", detail=str(exc)) from exc
        except ScenarioNotFoundError as exc:
            raise PracticeAPIError("validation_error", detail="Không tìm thấy kịch bản.") from exc
        except ValueError as exc:
            raise PracticeAPIError("validation_error", detail=str(exc)) from exc
        except OSError as exc:
            raise PracticeAPIError("validation_error", detail="Không thể cập nhật kho kịch bản.") from exc

    @manager.get("/audit-logs", response_model=AuditLogListResponse)
    async def list_audit_logs(
        identity: actor,
        page: int = Query(1, ge=1),
        page_size: int = Query(50, ge=1, le=100, alias="pageSize"),
        action: str | None = Query(None, max_length=50),
        q: str | None = Query(None, max_length=120),
        order: Literal["asc", "desc"] = Query("desc"),
        date_from: date | None = Query(None, alias="dateFrom"),
        date_to: date | None = Query(None, alias="dateTo"),
    ) -> AuditLogListResponse:
        require_role(identity, "manager")
        if date_from and date_to and date_from > date_to:
            raise PracticeAPIError("validation_error", detail="Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.")
        return await service.list_audit_logs(
            page=page,
            page_size=page_size,
            action=action,
            search=q,
            descending=order == "desc",
            date_from=date_from.isoformat() if date_from else None,
            date_to=date_to.isoformat() if date_to else None,
        )

    @manager.patch("/reviews/{session_id}", response_model=ManagerReviewRecord)
    async def approve(session_id: SessionId, decision: ManagerReviewDecision, identity: actor) -> ManagerReviewRecord:
        require_role(identity, "manager")
        try:
            return await service.approve(session_id, identity.user_id, decision)
        except AttemptNotFoundError as exc:
            raise PracticeAPIError("session_not_found") from exc
        except ReviewValidationError as exc:
            raise PracticeAPIError("validation_error", detail=str(exc)) from exc

    return practice, manager
