"""Auth-gated advisor Practice routes.

The manager-review routes moved to ``backend.app.modules.admin.practice_review_router``;
``create_recorded_practice_routers`` still returns ``(practice, manager)`` for existing callers.
"""

from collections.abc import Awaitable, Callable
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from backend.app.agents.roleplay.graph import (
    RoleplayScenarioNotFoundError,
    RoleplaySessionConflictError,
    RoleplaySessionNotFoundError,
)
from backend.app.agents.roleplay.scenario_loader import ScenarioNotFoundError, ScenarioSummary
from backend.app.agents.roleplay.state_reducer import StateTransitionError
from backend.app.api.practice import AdvisorMessageRequest, CreatePracticeSessionRequest
from backend.app.models.auth import AuthenticatedUser
from backend.app.modules.admin.practice_review_router import create_manager_review_router
from backend.app.modules.shared.practice_errors import PracticeAPIError, PracticeRoute, session_conflict
from backend.app.services.deal_diagnostic import DealDiagnosticResult
from backend.app.services.local_roleplay_call import LocalRoleplayCallService
from backend.app.services.local_voice_models import MAX_WAV_BYTES
from backend.app.services.practice import PracticeResultView, PracticeSessionView
from backend.app.services.practice_records import (
    AdvisorProgress,
    AssignmentRecord,
    AttemptNotFoundError,
    AttemptSummary,
    TrainingPlan,
)
from backend.app.services.realtime_roleplay import RealtimeError, RealtimeRoleplayService
from backend.app.services.recorded_practice import RecordedAttemptDetail, RecordedPracticeService, TargetedSessionView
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
    actor = Annotated[AuthenticatedUser, Depends(get_identity)]

    async def staff_only(identity: actor) -> None:
        # Router-level guard: Practice is for advisors (managers may browse scenarios). Runs before validation.
        if identity.role not in ("advisor", "manager"):
            raise PracticeAPIError("forbidden")

    practice = APIRouter(prefix="/practice", tags=["practice"], route_class=PracticeRoute,
                         dependencies=[Depends(staff_only)])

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

    return practice, create_manager_review_router(service, get_identity, voice_service)
