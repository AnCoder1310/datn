"""Tests for newly added management endpoints: Prompt-to-Scenario, Deal Diagnostic, and Audit Logs."""

import httpx
import pytest
from fastapi import FastAPI, Header, HTTPException

from backend.app.agents.roleplay.scenario_loader import ScenarioRepository
from backend.app.agents.roleplay.state import RoleplayMessage, TerminationStatus
from backend.app.api.practice_errors import PracticeAPIError, practice_exception_handler
from backend.app.api.recorded_practice import create_recorded_practice_routers
from backend.app.integrations.audit_repository import SQLSalesAuditRepository
from backend.app.integrations.practice_records import SQLPracticeRecordsRepository
from backend.app.models.auth import AuthenticatedUser, UserRole
from backend.app.models.evaluation import (
    CriterionEvaluation,
    CriterionStatus,
    CriterionType,
    SessionEvaluationResult,
    TranscriptEvidence,
)
from backend.app.services.audit_service import SalesAuditService
from backend.app.services.deal_diagnostic import DealDiagnosticService
from backend.app.services.practice import PracticeResultView, PracticeSessionView
from backend.app.services.recorded_practice import RecordedPracticeService
from backend.app.services.scenario_generator import ScenarioGeneratorService


async def fake_identity(x_test_identity: str | None = Header(None)) -> AuthenticatedUser:
    if not x_test_identity:
        raise HTTPException(status_code=401, detail="Authentication required.")
    user_id, role = x_test_identity.split(":", 1)
    return AuthenticatedUser(
        user_id=user_id,
        username=f"{user_id}.test",
        display_name=user_id,
        role=UserRole(role),
    )


class StubPracticeWithScenarioRepo:
    def __init__(self, custom_path=None):
        self._scenarios = ScenarioRepository(custom_dataset_path=custom_path)
        self.sessions: dict[str, PracticeSessionView] = {}

    def list_scenarios(self):
        return self._scenarios.list_public()

    def get_scenario(self, scenario_id: str):
        return self._scenarios.get(scenario_id)

    def register_scenario(self, scenario, persist: bool = False):
        return self._scenarios.register(scenario, persist=persist)

    def delete_scenario(self, scenario_id: str):
        return self._scenarios.delete_custom(scenario_id)

    async def start_session(self, scenario_id: str, max_turns: int | None = None):
        session_id = f"sess-{len(self.sessions) + 1}"
        session = PracticeSessionView(
            session_id=session_id,
            scenario_id=scenario_id,
            difficulty="Medium",
            conversation_stage="opening",
            turn_count=1,
            max_turns=max_turns or 10,
            visible_context="Test context",
            termination_status=TerminationStatus.ACTIVE,
            messages=[RoleplayMessage(role="advisor", content="Xin chào")],
        )
        self.sessions[session_id] = session
        return session

    async def get_session(self, session_id: str):
        return self.sessions[session_id]

    async def get_result(self, session_id: str):
        evaluations = [
            CriterionEvaluation(
                criterion=crit,
                status=CriterionStatus.ASSESSED,
                score=3,
                evidence=[TranscriptEvidence(message_id="m1", quote="Quote")],
                reason="Tốt",
            )
            for crit in CriterionType
        ]
        res = SessionEvaluationResult(
            session_id=session_id,
            scenario_id=self.sessions[session_id].scenario_id,
            rubric_version="sales-rubric-v4",
            assessed_criteria_count=5,
            overall_score=3.0,
            evaluations=evaluations,
        )
        return PracticeResultView(session_id=session_id, evaluation_status="complete", result=res)


@pytest.mark.asyncio
async def test_management_extensions_flow(tmp_path, monkeypatch):
    # The scenario generator calls an LLM. Model the provider boundary as unavailable so this flow
    # exercises the documented offline template, never a real provider call.
    def provider_unavailable(**_kwargs):
        raise ValueError("API key for LLM provider openrouter is not configured")

    monkeypatch.setattr("backend.app.services.scenario_generator.get_llm", provider_unavailable)
    records = SQLPracticeRecordsRepository(f"sqlite:///{tmp_path / 'records.db'}")
    audit_repo = SQLSalesAuditRepository(f"sqlite:///{tmp_path / 'records.db'}")
    audit_service = SalesAuditService(audit_repo)
    practice = StubPracticeWithScenarioRepo(tmp_path / "custom.json")

    service = RecordedPracticeService(
        practice=practice,
        records=records,
        audit_service=audit_service,
        scenario_generator=ScenarioGeneratorService(),
        deal_diagnostic=DealDiagnosticService(),
    )

    practice_router, manager_router = create_recorded_practice_routers(service, fake_identity)
    app = FastAPI()
    app.add_exception_handler(PracticeAPIError, practice_exception_handler)
    app.include_router(practice_router, prefix="/api/v1")
    app.include_router(manager_router, prefix="/api/v1")

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 1. Advisor tries to generate scenario -> 403 Forbidden
        adv_gen = await client.post(
            "/api/v1/manager/scenarios/generate",
            headers={"X-Test-Identity": "adv-1:advisor"},
            json={"prompt": "Khách muốn mua VF 3", "difficulty": "Medium"},
        )
        assert adv_gen.status_code == 403

        # 2. Manager generates scenario -> 200 OK
        mgr_gen = await client.post(
            "/api/v1/manager/scenarios/generate",
            headers={"X-Test-Identity": "mgr-1:manager"},
            json={"prompt": "Khách nữ 27 tuổi muốn mua VF 3 chạy phố thay xe máy điện", "difficulty": "Medium"},
        )
        assert mgr_gen.status_code == 200
        scenario_data = mgr_gen.json()
        assert "VF 3" in scenario_data["title"] or "VF 3" in scenario_data["scenario_id"]

        # 3. Manager registers the new scenario -> 201 Created
        create_res = await client.post(
            "/api/v1/manager/scenarios",
            headers={"X-Test-Identity": "mgr-1:manager"},
            json=scenario_data,
        )
        assert create_res.status_code == 201
        registered_summary = create_res.json()
        assert registered_summary["scenario_id"] == scenario_data["scenario_id"]

        # 4. Check scenarios list includes the newly registered scenario
        scenarios_res = await client.get(
            "/api/v1/practice/scenarios",
            headers={"X-Test-Identity": "adv-1:advisor"},
        )
        assert scenarios_res.status_code == 200
        scenario_ids = [s["scenario_id"] for s in scenarios_res.json()]
        assert scenario_data["scenario_id"] in scenario_ids

        # 5. Start a session with the new scenario and complete it
        start_res = await client.post(
            "/api/v1/practice/sessions",
            headers={"X-Test-Identity": "adv-1:advisor"},
            json={"scenario_id": scenario_data["scenario_id"]},
        )
        assert start_res.status_code == 201
        session_id = start_res.json()["session_id"]

        eval_result = (await practice.get_result(session_id)).result
        await records.complete(session_id, eval_result)

        # 6. Advisor views diagnostic for own session
        diag_res = await client.get(
            f"/api/v1/practice/{session_id}/diagnostic",
            headers={"X-Test-Identity": "adv-1:advisor"},
        )
        assert diag_res.status_code == 200
        diag_data = diag_res.json()
        assert diag_data["deal_status"] in {"WON", "RISK", "LOST"}
        assert len(diag_data["remediation_advice"]) > 0

        # Another advisor cannot view someone else's diagnostic -> 404
        diag_adv2 = await client.get(
            f"/api/v1/practice/{session_id}/diagnostic",
            headers={"X-Test-Identity": "adv-2:advisor"},
        )
        assert diag_adv2.status_code == 404

        # Manager can view diagnostic -> 200 OK
        mgr_diag = await client.get(
            f"/api/v1/manager/reviews/{session_id}/diagnostic",
            headers={"X-Test-Identity": "mgr-1:manager"},
        )
        assert mgr_diag.status_code == 200

        # 7. Manager views audit logs
        audit_res = await client.get(
            "/api/v1/manager/audit-logs",
            headers={"X-Test-Identity": "mgr-1:manager"},
        )
        assert audit_res.status_code == 200
        logs = audit_res.json()["items"]
        actions = [log["action"] for log in logs]
        assert "SCENARIO_GENERATED" in actions
        assert "SCENARIO_CREATED" in actions

        headers = {"X-Test-Identity": "mgr-1:manager"}
        delete_path = f"/api/v1/manager/scenarios/{scenario_data['scenario_id']}"
        blocked = await client.delete(delete_path, headers=headers)
        assert blocked.status_code == 409
        assert "phiên luyện tập" in blocked.json()["detail"]
        assert (await client.get(f"/api/v1/manager/reviews/{session_id}/diagnostic", headers=headers)).status_code == 200

        new_id = f"{scenario_data['scenario_id']}_UNUSED"
        unused = scenario_data | {"scenario_id": new_id}
        assert (await client.post("/api/v1/manager/scenarios", headers=headers, json=unused)).status_code == 201
        assert (await client.delete(f"/api/v1/manager/scenarios/{new_id}", headers=headers)).status_code == 200
        scenarios_after = await client.get("/api/v1/practice/scenarios", headers=headers)
        scenario_ids = [item["scenario_id"] for item in scenarios_after.json()]
        assert new_id not in scenario_ids
        assert scenario_data["scenario_id"] in scenario_ids

        table_path = "/api/v1/manager/attempts/page"
        response = await client.get(table_path, headers=headers, params={"status": "pending", "q": session_id,
                                                                        "page": 8, "page_size": 1})
        assert response.status_code == 200, response.text
        assert response.json()["total_items"] == 1 and response.json()["page"] == 1
        assert response.json()["items"][0]["session_id"] == session_id
        assert (await client.get(table_path, headers={"X-Test-Identity": "adv-1:advisor"})).status_code == 403
        assert (await client.get(table_path, headers=headers, params={"status": "approved"})).json()["items"] == []
        assert (await client.get(table_path, headers=headers, params={"q": "%"})).json()["items"] == []
        audit_path = "/api/v1/manager/audit-logs"
        results = await client.get(audit_path, headers=headers, params={"q": new_id, "pageSize": 1, "order": "asc"})
        assert results.status_code == 200
        assert results.json()["total_items"] == 2
        assert results.json()["items"][0]["action"] == "SCENARIO_CREATED"


@pytest.mark.asyncio
async def test_review_rolls_back_if_audit_fails_and_retries_once(tmp_path, monkeypatch):
    from backend.app.services.practice_records import ManagerReviewDecision, ReviewConflictError

    db = f"sqlite:///{tmp_path / 'records.db'}"
    records = SQLPracticeRecordsRepository(db)
    audit_repo = SQLSalesAuditRepository(db)
    audit = SalesAuditService(audit_repo)
    practice = StubPracticeWithScenarioRepo(tmp_path / "custom.json")
    service = RecordedPracticeService(practice, records, audit_service=audit)
    session = await service.start_session("SCENARIO_01_VF5_TAXI", "advisor")
    evaluation = await practice.get_result(session.session_id)
    await records.complete(session.session_id, evaluation.result)
    decision = ManagerReviewDecision()
    original = audit.log_review_approval

    async def failed(*args, **kwargs):
        await original(*args, **kwargs)
        raise RuntimeError("audit write interrupted")

    monkeypatch.setattr(audit, "log_review_approval", failed)
    with pytest.raises(RuntimeError, match="audit write interrupted"):
        await service.approve(session.session_id, "manager", decision)
    assert await records.review_details(session.session_id) is None
    assert (await audit_repo.list_logs()).total_items == 0

    monkeypatch.setattr(audit, "log_review_approval", original)
    await service.approve(session.session_id, "manager", decision)
    with pytest.raises(ReviewConflictError):
        await service.approve(session.session_id, "manager", decision)
    assert (await audit_repo.list_logs()).total_items == 1


@pytest.mark.asyncio
async def test_assignment_due_date_uses_vietnam_midnight_and_audit_is_atomic(tmp_path, monkeypatch):
    from datetime import UTC, date, datetime

    import backend.app.services.recorded_practice as recorded_module
    from backend.app.services.practice_records import AssignmentConflictError, CreateAssignmentInput

    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 26, 17, tzinfo=UTC).astimezone(tz)

    class ActiveAdvisors:
        async def active_advisor(self, advisor_id):
            return advisor_id

    monkeypatch.setattr(recorded_module, "datetime", FixedDatetime)
    db = f"sqlite:///{tmp_path / 'records.db'}"
    records = SQLPracticeRecordsRepository(db)
    audit_repo = SQLSalesAuditRepository(db)
    audit = SalesAuditService(audit_repo)
    service = RecordedPracticeService(StubPracticeWithScenarioRepo(tmp_path / "custom.json"),
                                      records, ActiveAdvisors(), audit_service=audit)
    past = CreateAssignmentInput(advisor_id="advisor", scenario_id="SCENARIO_01_VF5_TAXI",
                                 title="Tập xử lý phản đối", due_date=date(2026, 11, 26))
    with pytest.raises(AssignmentConflictError, match="past"):
        await service.create_assignment("manager", past)
    today = past.model_copy(update={"due_date": date(2026, 11, 27)})

    with monkeypatch.context() as patches:
        async def audit_unavailable(*args, **kwargs):
            raise RuntimeError("audit unavailable")

        patches.setattr(audit, "log_assignment_created", audit_unavailable)
        with pytest.raises(RuntimeError, match="audit unavailable"):
            await service.create_assignment("manager", today)
    assert await records.assignments("advisor") == []
    saved = await service.create_assignment("manager", today)
    assert saved.due_date == date(2026, 11, 27)
    assert (await audit_repo.list_logs()).items[0].target_id == saved.assignment_id
