"""Admin (manager) review of advisor practice: reviews, team dashboard, scenarios, training plans, audit log.

Mounted under ``/api/v1/manager``. Every endpoint requires the ``manager`` role; the check runs on the
server for each request.
"""

from collections.abc import Awaitable, Callable
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, status

from backend.app.agents.roleplay.contracts import ScenarioContract
from backend.app.agents.roleplay.graph import RoleplaySessionNotFoundError
from backend.app.agents.roleplay.scenario_loader import ScenarioNotFoundError, ScenarioSummary
from backend.app.integrations.audit_repository import AuditLogListResponse
from backend.app.integrations.voice_usage import VoiceUsageSummary
from backend.app.models.auth import AuthenticatedUser
from backend.app.modules.shared.practice_errors import PracticeAPIError, PracticeRoute
from backend.app.services.deal_diagnostic import DealDiagnosticResult
from backend.app.services.practice_records import (
    AdvisorPerformance,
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
from backend.app.services.recorded_practice import RecordedAttemptDetail, RecordedPracticeService
from backend.app.services.scenario_generator import GenerateScenarioRequest
from backend.app.services.voice import VoiceService

IdentityDependency = Callable[..., Awaitable[AuthenticatedUser]]
SessionId = Annotated[str, Path(min_length=1, max_length=120)]


def create_manager_review_router(
    service: RecordedPracticeService,
    get_identity: IdentityDependency,
    voice_service: VoiceService | None = None,
) -> APIRouter:
    actor = Annotated[AuthenticatedUser, Depends(get_identity)]

    async def manager_only(identity: actor) -> None:
        # Router-level guard: checked before request validation for every manager-review endpoint.
        if identity.role != "manager":
            raise PracticeAPIError("forbidden")

    manager = APIRouter(prefix="/manager", tags=["manager-review"], route_class=PracticeRoute,
                        dependencies=[Depends(manager_only)])

    def require_role(identity: AuthenticatedUser, *roles: str) -> None:
        if identity.role not in roles:
            raise PracticeAPIError("forbidden")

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

    return manager
