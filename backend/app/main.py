import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.agents.copilot.runtime import CopilotAdmission, bounded_io
from backend.app.api.auth import CurrentUserDependency, build_auth_service, create_auth_router
from backend.app.api.copilot import router as copilot_router
from backend.app.api.recorded_practice import create_recorded_practice_routers
from backend.app.api.routes import router as agent_router
from backend.app.api.sales_copilot import router as sales_copilot_router
from backend.app.api.system import router as system_router
from backend.app.config import get_settings
from backend.app.core.security_headers import SecurityHeadersMiddleware
from backend.app.integrations.audit_repository import SQLSalesAuditRepository
from backend.app.integrations.copilot_sessions import SQLCopilotSessionsRepository
from backend.app.integrations.practice_persistence import SQLCheckpointRepository
from backend.app.integrations.practice_records import SQLPracticeRecordsRepository
from backend.app.integrations.practice_runtime import build_practice_service
from backend.app.integrations.sales_copilot_repository import SQLSalesCopilotRepository
from backend.app.integrations.voice_usage import SQLVoiceUsageRepository
from backend.app.knowledge.publication import KnowledgePublication
from backend.app.knowledge.retrieval_service import get_retrieval_service
from backend.app.modules.shared.practice_errors import PracticeAPIError, practice_exception_handler
from backend.app.observability import CopilotTelemetryMiddleware, TelemetryService, configure_logging
from backend.app.realtime.api import router as live_router
from backend.app.realtime.chat import ChatAccess
from backend.app.realtime.events import EventStore
from backend.app.realtime.hub import LiveHub
from backend.app.roleplay_tracing import get_roleplay_tracing
from backend.app.services.advisor_qualification import advisor_can_receive_lead, evaluate_qualification
from backend.app.services.audit_service import SalesAuditService
from backend.app.services.auth_throttle import AuthThrottle
from backend.app.services.deal_diagnostic import DealDiagnosticService
from backend.app.services.local_roleplay_call import LocalRoleplayCallService
from backend.app.services.local_voice_models import LocalDialogue, LocalVoiceModels
from backend.app.services.realtime_roleplay import RealtimeRoleplayService
from backend.app.services.recorded_practice import RecordedPracticeService
from backend.app.services.sales_conversation_service import SalesConversationService
from backend.app.services.sales_copilot_analyzer import SalesCopilotAnalyzer
from backend.app.services.sales_copilot_assistant import SalesCopilotAssistant
from backend.app.services.scenario_generator import ScenarioGeneratorService
from backend.app.services.voice import VoiceService

logger = logging.getLogger(__name__)


class LazyKnowledgeRetriever:
    """Initialize knowledge storage when used, so liveness can report index failures."""

    def retrieve(self, *args, **kwargs):
        return get_retrieval_service().retrieve(*args, **kwargs)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info("Application starting env=%s", settings.app_env)
    if settings.app_env == "production":
        created = await auth_service.bootstrap_manager(
            username=settings.bootstrap_manager_username,
            display_name=settings.bootstrap_manager_display_name,
            password=settings.bootstrap_manager_password,
        )
        if created:
            logger.info("Created the initial manager account")
    try:
        # Existing data is reused. Replacing an index is an explicit ingestion action.
        retriever = get_retrieval_service()
        if retriever.vector_store.count() == 0:
            count = await asyncio.to_thread(retriever.ingest_corpus, reset=False)
            logger.info("Initialized empty knowledge index with %d chunks", count)
    except Exception:
        logger.exception("Knowledge startup failed")
        if settings.app_env == "production":
            raise
    try:
        await bounded_io(app.state.copilot_readiness, 45)
        logger.info("Copilot index is ready")
    except Exception as exc:
        logger.warning("Knowledge startup failed (%s)", type(exc).__name__)
    await app.state.live_hub.start()
    if isinstance(realtime_roleplay, LocalRoleplayCallService):
        realtime_roleplay.warm_speech()
    try:
        yield
    finally:
        await app.state.live_hub.stop()
        await auth_throttle.close()
        await realtime_roleplay.shutdown()
        await asyncio.to_thread(app.state.copilot_telemetry.close)
        await asyncio.to_thread(get_roleplay_tracing().close)
        logger.info("Application shutdown")


_docs_public = get_settings().api_docs_public
app = FastAPI(
    title="AI20K Agent",
    description="AI Agent built with LangGraph",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if _docs_public else None,
    redoc_url="/redoc" if _docs_public else None,
    openapi_url="/openapi.json" if _docs_public else None,
)

app.add_exception_handler(PracticeAPIError, practice_exception_handler)

settings = get_settings()
app.state.copilot_telemetry = TelemetryService(settings)
app.add_middleware(CopilotTelemetryMiddleware, service=app.state.copilot_telemetry)
app.add_middleware(SecurityHeadersMiddleware, enable_hsts=settings.app_env == "production" or settings.auth_cookie_secure)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins.split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "Retry-After"],
)

sales_copilot_repo = SQLSalesCopilotRepository(settings.database_url)
sales_copilot_repo.ensure_schema()
live_store = EventStore(sales_copilot_repo.engine)
auth_service = build_auth_service(settings, live_events=live_store)
auth_throttle = AuthThrottle(
    settings.auth_rate_limit_redis_url.get_secret_value() if settings.auth_rate_limit_redis_url else None,
)
current_user = CurrentUserDependency(auth_service, settings.auth_cookie_name)
app.state.current_user = current_user
app.state.auth_service = auth_service
app.state.public_lead_allow_demo_fallback = settings.app_env != "production"
app.state.advisor_qualification_checker = None
app.state.copilot_admission = CopilotAdmission(settings)
app.state.copilot_sessions = SQLCopilotSessionsRepository(
    settings.database_url,
    ttl_hours=settings.copilot_session_ttl_hours,
)


audit_repo = SQLSalesAuditRepository(settings.database_url)
app.state.knowledge_publication = KnowledgePublication(sales_copilot_repo.engine, audit_repo)
app.state.copilot_readiness = app.state.knowledge_publication.readiness
audit_service = SalesAuditService(audit_repo)
scenario_generator = ScenarioGeneratorService(settings)
deal_diagnostic = DealDiagnosticService(settings)

practice_records = SQLPracticeRecordsRepository(settings.database_url)
checkpoint = SQLCheckpointRepository(settings.database_url)
local_dialogue = (
    LocalDialogue(
        settings.local_voice_dialogue_model,
        base_url=str(settings.local_voice_dialogue_url),
        timeout=settings.local_voice_dialogue_timeout_seconds,
    )
    if settings.practice_call_backend == "local"
    else None
)
recorded_practice = RecordedPracticeService(
    build_practice_service(
        retrieval_service=LazyKnowledgeRetriever(),
        checkpoint=checkpoint,
        local_voice_model_factory=(lambda: local_dialogue) if local_dialogue is not None else None,
    ),
    practice_records,
    auth_service,
    audit_service=audit_service,
    scenario_generator=scenario_generator,
    deal_diagnostic=deal_diagnostic,
)
async def _advisor_qualified(advisor_id: str):
    evaluation = await practice_records.latest_approved_evaluation(advisor_id)
    return advisor_can_receive_lead(evaluation)

app.state.advisor_qualification_checker = _advisor_qualified


def _prepare_assignment():
    auth_service.prepare_assignment_accounts()
    practice_records._ensure_schema()


def _assignment_identities(connection, *, lock=True):
    accounts = auth_service.assignment_accounts(connection, lock=lock)
    active = [account["user_id"] for account in accounts if account["role"] == "advisor"]
    evaluations = practice_records.approved_evaluations_for_assignment(connection, active)
    eligible = [account["user_id"] for account in accounts if account["role"] == "advisor" and not account["must_change_password"]
                and advisor_can_receive_lead(evaluations.get(account["user_id"]))]
    managers = [account["user_id"] for account in accounts if account["role"] == "manager"]
    return active, eligible, managers


app.state.prepare_assignment = _prepare_assignment
app.state.assignment_identities = _assignment_identities

async def _advisor_qualification_details(advisor_id: str):
    evaluation = await practice_records.latest_approved_evaluation(advisor_id)
    return evaluate_qualification(evaluation).__dict__

app.state.advisor_qualification_details = _advisor_qualification_details
app.state.audit_repository = audit_repo
app.state.audit_service = audit_service
realtime_roleplay = (
    LocalRoleplayCallService(recorded_practice, settings, LocalVoiceModels(settings.local_voice_models_dir, local_dialogue))
    if local_dialogue is not None
    else RealtimeRoleplayService(recorded_practice, settings)
)
voice_service = VoiceService(
    recorded_practice,
    SQLVoiceUsageRepository(settings.database_url),
    settings,
    local_synthesizer=realtime_roleplay.speech if isinstance(realtime_roleplay, LocalRoleplayCallService) else None,
)
practice_router, manager_router = create_recorded_practice_routers(recorded_practice, current_user, voice_service, realtime_roleplay)

# Sales Copilot Initialization
app.state.sales_copilot_repository = sales_copilot_repo
app.state.live_hub = LiveHub(live_store, settings.live_redis_url or None, settings.live_redis_channel)
app.state.live_chat = ChatAccess(sales_copilot_repo, live_store)
app.state.live_origins = {origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()}
sales_copilot_repo.live_events = live_store
practice_records.live_events = live_store
practice_records.notifications = sales_copilot_repo
audit_repo.live_events = live_store
checkpoint.notify_attempt = practice_records.notify_attempt
app.state.sales_conversation_service = SalesConversationService(sales_copilot_repo)
app.state.sales_copilot_analyzer = SalesCopilotAnalyzer(sales_copilot_repo)
app.state.sales_copilot_assistant = SalesCopilotAssistant(sales_copilot_repo)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(agent_router)
api_router.include_router(create_auth_router(auth_service, settings, throttle=auth_throttle))
api_router.include_router(copilot_router)
api_router.include_router(sales_copilot_router)
api_router.include_router(live_router)
api_router.include_router(practice_router)
api_router.include_router(manager_router)
app.include_router(api_router)
app.include_router(system_router)
