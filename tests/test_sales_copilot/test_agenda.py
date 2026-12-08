"""Agenda behavior on an isolated DB: access, time zones, aggregates, migration compatibility."""
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, insert, select, update
from sqlalchemy.pool import StaticPool

from backend.app.api.sales_copilot import get_current_user, router
from backend.app.integrations.sales_copilot_repository import SQLSalesCopilotRepository
from backend.app.models.auth import AuthenticatedUser
from backend.app.models.sales_copilot import CustomerProfileSnapshot, FollowupTask, LeadStatus
from backend.app.services.sales_agenda_service import SalesAgendaService
from backend.app.services.sales_conversation_service import SalesConversationService

OWNER = "agenda-sales"
NOW = datetime(2026, 10, 16, 2, tzinfo=UTC)  # Friday, 09:00 Vietnam.
INTERVAL = {"starts_at": "2026-10-16T09:00:00+07:00", "ends_at": "2026-10-16T10:00:00+07:00"}


@pytest.fixture
def agenda():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    repo = SQLSalesCopilotRepository("sqlite://", engine=engine)
    repo.ensure_schema()
    app = FastAPI()
    app.state.sales_copilot_repository = repo
    app.state.sales_conversation_service = SalesConversationService(repo)
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(user_id=OWNER, username=OWNER, display_name="Sales", role="advisor")
    app.include_router(router, prefix="/api/v1")
    with TestClient(app) as client:
        yield repo, SalesAgendaService(repo), client
    engine.dispose()


def task(repo, *, customer=None, conversation=None, owner=OWNER, **values):
    payload = FollowupTask(customer_id=customer, conversation_id=conversation, owner_sales_id=owner,
        task_type="manual_follow_up", title="Một việc", description="", **values)
    repo.save_tasks([payload])
    with repo.engine.connect() as conn:
        return conn.execute(select(repo.tasks.c.id).order_by(repo.tasks.c.created_at.desc()).limit(1)).scalar_one()


def test_exact_personal_scope_and_legacy_tasks_are_not_auto_scheduled(agenda):
    repo, service, _ = agenda
    customer = repo.create_customer(name="Được giao", advisor_id=OWNER)
    conversation = repo.get_or_create_conversation(customer)
    for _ in range(6):
        task(repo, customer=customer, conversation=conversation, due_at=NOW)
    for _ in range(5):
        task(repo, customer=customer, conversation=conversation, owner="another-sales", due_at=NOW)
    alien = repo.create_customer(name="Ngoài phạm vi", advisor_id="another-sales")
    task(repo, customer=alien, owner=OWNER)
    data = service.dashboard(OWNER, work_filter="unscheduled", now=NOW)
    assert data["kpis"]["total_tasks"] == 6
    assert data["unscheduled"]["total"] == 6
    assert len(data["work_items"]["items"]) == 6
    assert not service.calendar(OWNER, date(2026, 10, 16))["items"]
    with repo.engine.connect() as conn:
        assert conn.execute(select(repo.tasks.c.due_at).limit(1)).scalar() is not None


@pytest.mark.parametrize("changes", [{"starts_at": INTERVAL["starts_at"]},
    {"starts_at": "2026-10-16T10:00:00+07:00", "ends_at": "2026-10-16T09:00:00+07:00"},
    {"starts_at": "2026-10-16T09:00:00", "ends_at": "2026-10-16T10:00:00"},
    {"starts_at": INTERVAL["starts_at"], "ends_at": INTERVAL["starts_at"]}])
def test_new_tasks_require_valid_aware_interval(agenda, changes):
    _, _, client = agenda
    assert client.post("/api/v1/sales-copilot/tasks", json={"title": "Việc mới", **changes}).status_code == 422


def test_personal_creation_edit_overlap_and_other_owner_are_private(agenda):
    repo, service, client = agenda
    response = client.post("/api/v1/sales-copilot/tasks", json={"title": "Họp", "item_type": "appointment", "location": "Showroom", **INTERVAL})
    assert response.status_code == 201
    item = response.json()
    assert item["customer_id"] is None and item["conversation_id"] is None
    assert item["starts_at"] == "2026-10-16T02:00:00+00:00"
    assert service.dashboard(OWNER, now=NOW)["kpis"]["today_events"] == 1
    assert len(service.overlaps(OWNER, NOW, datetime(2026, 10, 16, 3, tzinfo=UTC))) == 1
    assert not service.overlaps(OWNER, NOW, datetime(2026, 10, 16, 3, tzinfo=UTC), item["id"])
    assert not service.calendar("other", date(2026, 10, 16))["items"]
    other_id = task(repo, owner="other")
    assert client.patch(f"/api/v1/sales-copilot/tasks/{other_id}", json={"status": "completed"}).status_code == 404
    assert client.patch(f"/api/v1/sales-copilot/tasks/{item['id']}", json={"ends_at": "2026-10-16T01:00:00Z"}).status_code == 422
    assert client.patch(f"/api/v1/sales-copilot/tasks/{item['id']}", json={"starts_at": None, "ends_at": None}).status_code == 422
    client.patch(f"/api/v1/sales-copilot/tasks/{item['id']}", json={"status": "completed"})
    assert service.dashboard(OWNER, now=NOW)["kpis"]["today_events"] == 0
    assert service.calendar(OWNER, date(2026, 10, 16))["items"][0]["status"] == "completed"
    client.patch(f"/api/v1/sales-copilot/tasks/{item['id']}", json={"status": "cancelled"})
    assert not service.calendar(OWNER, date(2026, 10, 16))["items"]


def test_root_creation_with_customer_checks_access_and_reuses_conversation(agenda):
    repo, _, client = agenda
    customer = repo.create_customer(name="Của tôi", advisor_id=OWNER)
    response = client.post("/api/v1/sales-copilot/tasks", json={"title": "Gặp khách", "customer_id": customer, **INTERVAL})
    assert response.status_code == 201
    item = response.json()
    assert item["conversation_id"] and item["customer_id"] == customer
    assert item["starts_at"] == "2026-10-16T02:00:00+00:00"
    assert repo.list_tasks_for_customer(customer)[0]["id"] == item["id"]
    detail = client.get(f"/api/v1/sales-copilot/conversations/{item['conversation_id']}")
    assert detail.status_code == 200
    assert detail.json()["tasks"][0]["starts_at"] == item["starts_at"]
    alien = repo.create_customer(name="Của người khác", advisor_id="another")
    assert client.post("/api/v1/sales-copilot/tasks", json={"title": "Không hợp lệ", "customer_id": alien, **INTERVAL}).status_code == 404


def test_review_approval_requires_schedule_and_does_not_publish_early(agenda):
    repo, service, client = agenda
    item_id = task(repo, status="needs_review", item_type="appointment")
    assert service.dashboard(OWNER, now=NOW, work_filter="review")["work_items"]["total"] == 1
    assert not service.calendar(OWNER, date(2026, 10, 16))["items"]
    url = f"/api/v1/sales-copilot/tasks/{item_id}"
    assert client.patch(url, json={"status": "pending"}).status_code == 422
    assert client.patch(url, json={"status": "completed"}).status_code == 422
    assert client.patch(url, json={"status": "pending", "location": "Showroom", **INTERVAL}).status_code == 200
    assert len(service.calendar(OWNER, date(2026, 10, 16))["items"]) == 1


def test_legacy_appointment_without_location_can_be_completed_but_not_rescheduled(agenda):
    repo, _, client = agenda
    customer = repo.create_customer(name="Khách đã lái thử", advisor_id=OWNER)
    conversation = repo.get_or_create_conversation(customer)
    task_id = task(repo, customer=customer, conversation=conversation, item_type="appointment",
                   starts_at=NOW, ends_at=NOW + timedelta(hours=1))
    url = f"/api/v1/sales-copilot/tasks/{task_id}"
    later = {"starts_at": (NOW + timedelta(days=1)).isoformat(),
             "ends_at": (NOW + timedelta(days=1, hours=1)).isoformat()}
    rejected = client.patch(url, json=later)
    assert rejected.status_code == 422
    assert rejected.json()["detail"] == "Lịch hẹn cần địa điểm."

    completed = client.patch(url, json={"status": "completed"})
    assert completed.status_code == 200
    item = completed.json()["task"]
    assert item["status"] == "completed" and item["completed_at"]
    assert item["location"] is None and item["starts_at"] == NOW.isoformat()
    assert client.patch(url, json={"status": "completed"}).json()["task"] == item
    assert client.patch(url, json={"status": "pending"}).status_code == 422


def test_calendar_monday_boundaries_and_midnight_intersection(agenda):
    _, service, client = agenda
    for start, end in [("2026-10-11T23:00:00+07:00", "2026-10-12T01:00:00+07:00"),
                       ("2026-10-18T23:00:00+07:00", "2026-10-19T01:00:00+07:00"),
                       ("2026-10-19T00:00:00+07:00", "2026-10-19T01:00:00+07:00")]:
        assert client.post("/api/v1/sales-copilot/tasks", json={"title": "Qua ngày", "starts_at": start, "ends_at": end}).status_code == 201
    result = service.calendar(OWNER, date(2026, 10, 18))
    assert result["week_start"] == "2026-10-12" and len(result["items"]) == 2
    assert len(service.calendar(OWNER, date(2026, 10, 19))["items"]) == 2


def test_dashboard_orders_today_pages_work_and_keeps_the_next_five_events(agenda):
    repo, service, _ = agenda
    def add(title, start, end):
        return service.create(OWNER, {"title": title, "starts_at": NOW + timedelta(minutes=start),
            "ends_at": NOW + timedelta(minutes=end), "item_type": "task", "description": ""})
    add("Đã qua", -120, -60)
    add("Sắp bắt đầu", 60, 120)
    add("Đang diễn ra", -30, 30)
    for index in range(12):
        add(f"Xa {index}", 8 * 1440 + index * 60, 8 * 1440 + index * 60 + 30)
    data = service.dashboard(OWNER, now=NOW)
    assert [item["title"] for item in data["work_items"]["items"]] == ["Đang diễn ra", "Sắp bắt đầu", "Đã qua"]
    assert data["kpis"]["today_events"] == 3 and data["kpis"]["upcoming_events"] == 1
    assert len(data["upcoming_events"]) == 5
    assert data["upcoming_events"][0]["title"] == "Sắp bắt đầu"
    assert data["upcoming_events"][-1]["title"] == "Xa 3"
    task(repo)
    for index in range(10):
        task(repo, priority="low")
    second_page = service.dashboard(OWNER, now=NOW, work_filter="unscheduled", work_page=2)["work_items"]
    assert second_page["total"] == 11 and second_page["page"] == 2 and len(second_page["items"]) == 1


def test_dashboard_uses_confirmations_dedupes_context_and_aggregates_messages(agenda):
    repo, service, _ = agenda
    customer = repo.create_customer(name="Khách", advisor_id=OWNER)
    conversation = repo.get_or_create_conversation(customer)
    repo.save_lead_score(LeadStatus(customer_id=customer, stage="discovery"))
    repo.save_facts_and_snapshot(customer, [], CustomerProfileSnapshot(interested_models=["VF 6"], unresolved_questions=[" Điểm sạc ", "Tài chính"]))
    repo.save_profile_override(conversation, "interested_models", ["VF 8", "vf8", "VF 8 Plus"], OWNER)
    repo.save_recommendation_or_draft(conversation, "lead_stage_override", {"stage": "appointment"})
    repo.add_message(conversation, "customer", "Một")
    repo.add_message(conversation, "sales", "Hai")
    repo.add_message(conversation, "customer", "Ba")
    repo.add_message(conversation, "system", "Không đổi trạng thái chờ")
    with repo.engine.begin() as conn:
        conn.execute(update(repo.messages).values(sent_at=NOW))
        conn.execute(insert(repo.memories).values(conversation_id=conversation, quick_summary="", detailed_summary="", timeline_json="[]", pending_items_json='["điểm sạc"]', key_promises_json="[]", version=1, updated_at=NOW))
    data = service.dashboard(OWNER, now=NOW)
    assert data["stage_distribution"] == [{"stage": "needs_confirmation", "count": 1}]
    assert data["model_interest"] == [{"model": "VF 8", "count": 1}]
    assert data["kpis"]["waiting_customers"] == 1
    assert len(data["customer_intelligence"][0]["issues"]) == 2
    assert len(data["message_activity"]) == 7
    assert data["message_activity"][-1] == {"date": "2026-10-16", "customer": 2, "sales": 1}
    assert all(row["customer"] == row["sales"] == 0 for row in data["message_activity"][:-1])


def test_dashboard_reads_are_bounded_and_never_create_conversations(agenda):
    repo, service, client = agenda
    for i in range(12):
        repo.create_customer(name=f"Chưa hội thoại {i}", advisor_id=OWNER)
    statements = []
    def capture(conn, cursor, statement, *args):
        statements.append(statement)
    event.listen(repo.engine, "before_cursor_execute", capture)
    try:
        response = client.get("/api/v1/sales-copilot/dashboard?activity_days=30&work_page=2")
    finally:
        event.remove(repo.engine, "before_cursor_execute", capture)
    assert response.status_code == 200 and len(response.json()["message_activity"]) == 30
    assert len(statements) == 9 and all(statement.lstrip().upper().startswith("SELECT") for statement in statements)
    with repo.engine.connect() as conn:
        assert not conn.execute(select(repo.conversations)).all()
    assert client.get("/api/v1/sales-copilot/dashboard?activity_days=8").status_code == 422
    assert client.get("/api/v1/sales-copilot/calendar?week_start=invalid").status_code == 422


def test_dashboard_appointment_sections_respect_local_day_status_and_owner(agenda):
    _, service, _ = agenda

    def add(title, start, *, kind="appointment", owner=OWNER, status="pending"):
        values = {"title": title, "starts_at": start, "ends_at": start + timedelta(minutes=30),
                  "item_type": kind, "location": "Showroom", "status": status}
        return service.create(owner, values)

    now = datetime(2026, 10, 18, 16, 55, tzinfo=UTC)
    add("Hôm nay", now - timedelta(hours=1))
    add("Ngày mai", now + timedelta(minutes=5))
    add("Đã hủy", now + timedelta(minutes=9), status="cancelled")
    add("Đã xong", now - timedelta(hours=2), status="completed")
    add("Việc cá nhân", now, kind="task")
    add("Lịch người khác", now, owner="another-advisor")

    result = service.dashboard(OWNER, now=now)
    assert [item["title"] for item in result["today_appointments"]] == ["Hôm nay"]
    assert [item["title"] for item in result["upcoming_appointments"]] == ["Ngày mai"]


def test_concurrent_appointments_for_one_advisor_cannot_overlap(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from backend.app.integrations.sales_copilot_repository import AppointmentConflictError

    repo = SQLSalesCopilotRepository(f"sqlite:///{tmp_path / 'schedule.db'}")
    service = SalesAgendaService(repo)
    ready = Barrier(2)
    first_slot = {"item_type": "appointment", "title": "Lái thử", "location": "Showroom",
                  "starts_at": NOW, "ends_at": NOW + timedelta(hours=1)}

    def create():
        ready.wait(timeout=5)
        try:
            return service.create(OWNER, first_slot)["id"]
        except AppointmentConflictError:
            return None

    with ThreadPoolExecutor(max_workers=2) as workers:
        ids = [future.result(timeout=10) for future in [workers.submit(create), workers.submit(create)]]
    existing, = [task_id for task_id in ids if task_id]
    adjacent = service.create(OWNER, first_slot | {"starts_at": first_slot["ends_at"], "ends_at": NOW + timedelta(hours=2)})
    with pytest.raises(AppointmentConflictError):
        service.edit(OWNER, adjacent["id"], {"starts_at": NOW, "ends_at": first_slot["ends_at"]})
    service.edit(OWNER, existing, {"status": "cancelled"})
    assert service.edit(OWNER, adjacent["id"], {"starts_at": NOW})["starts_at"] == NOW.isoformat()


def test_rescheduling_preserves_location_and_rejects_plain_tasks(agenda):
    _, service, client = agenda
    base = "/api/v1/sales-copilot"
    task_item = service.create(OWNER, {"title": "Gọi khách"})
    assert client.post(f"{base}/appointments/{task_item['id']}/reschedule", json=INTERVAL).status_code == 404
    source = service.create(OWNER, {"title": "Lái thử", "item_type": "appointment", "location": "Showroom",
                                    "starts_at": NOW + timedelta(hours=1), "ends_at": NOW + timedelta(hours=2)})
    result = client.post(f"{base}/appointments/{source['id']}/reschedule", json=INTERVAL)
    assert result.status_code == 200
    assert service.get(OWNER, source["id"])["location"] == "Showroom"


def test_terminal_appointment_and_repeated_completion(agenda, monkeypatch):
    repo, service, client = agenda
    start = NOW + timedelta(days=1)
    item = service.create(OWNER, {"title": "Lái thử", "item_type": "appointment", "location": "Showroom",
                                  "starts_at": start, "ends_at": start + timedelta(hours=1)})
    events = []
    original = repo.emit_agenda

    def capture(*args, **kwargs):
        events.append(kwargs["state"])
        return original(*args, **kwargs)

    monkeypatch.setattr(repo, "emit_agenda", capture)
    path = f"/api/v1/sales-copilot/tasks/{item['id']}"
    completed = client.patch(path, json={"status": "completed"}).json()["task"]
    replay = client.patch(path, json={"status": "completed"}).json()["task"]
    assert completed["completed_at"] and replay == completed and replay["location"] == "Showroom"
    assert client.patch(path, json={"status": "cancelled"}).status_code == 200
    assert client.patch(path, json={"status": "cancelled"}).status_code == 200
    assert client.patch(path, json={"status": "pending", "item_type": "task"}).status_code == 422
    assert service.get(OWNER, item["id"])["status"] == "cancelled"
    assert events == ["updated", "cancelled"]


def test_task_evidence_and_edits_use_the_same_scope_as_reads(agenda):
    repo, service, client = agenda
    own = repo.create_customer(name="Của tôi", advisor_id=OWNER)
    conv = repo.get_or_create_conversation(own)
    other = repo.create_customer(name="Khách khác của tôi", advisor_id=OWNER)
    other_conv = repo.get_or_create_conversation(other)
    wrong_source = repo.add_message(other_conv, "customer", "Tin của khách khác")
    own_source = repo.add_message(conv, "customer", "Tin của khách này")
    path = f"/api/v1/sales-copilot/conversations/{conv}/tasks"
    assert client.post(path, json={"title": "Báo giá", "source_message_ids": [wrong_source.id]}).status_code == 422
    assert not repo.list_tasks_for_customer(own)
    assert client.post(path, json={"title": "Báo giá", "source_message_ids": [own_source.id]}).status_code == 201
    other_task = task(repo, customer=own, conversation=conv, owner="another-advisor")
    with pytest.raises(LookupError):
        service.edit(OWNER, other_task, {"status": "completed"})


def test_past_legacy_deadline_is_overdue_without_creating_a_calendar_slot(agenda):
    repo, service, _ = agenda
    older = task(repo, due_at=NOW - timedelta(minutes=1))
    task(repo, due_at=NOW + timedelta(minutes=1))
    task(repo)
    overdue = service.dashboard(OWNER, work_filter="stale", now=NOW)
    assert [item["id"] for item in overdue["work_items"]["items"]] == [older]
    assert service.dashboard(OWNER, work_filter="unscheduled", now=NOW)["work_items"]["total"] == 3
    assert not service.calendar(OWNER, NOW.date())["items"]


def test_transferred_conversation_discards_stale_owner_operations(agenda):
    repo, _, client = agenda
    customer = repo.create_customer(name="Chuyển giao", advisor_id=OWNER)
    conv = repo.get_or_create_conversation(customer)
    repo.save_profile_override(conv, "budget_vnd", 100, OWNER)
    repo.transfer_customer(customer, OWNER, "new-advisor", actor_id="manager")
    repo.add_message(conv, "sales", "Nội dung mới", advisor_id="new-advisor")
    with pytest.raises(LookupError):
        repo.add_message(conv, "sales", "Tin từ người phụ trách cũ", advisor_id=OWNER)
    with pytest.raises(LookupError):
        repo.save_profile_override(conv, "budget_vnd", 900, OWNER)
    with pytest.raises(LookupError), repo.conversation_read(conv, OWNER):
        pytest.fail("Old owner must not enter the read scope")
    with repo.conversation_read(conv, "new-advisor") as conn:
        assert [message.content for message in repo.list_messages(conv, connection=conn)] == ["Nội dung mới"]
        profile = repo.get_conversation_metadata(conv, connection=conn)["profile_overrides"]
        assert profile["budget_vnd"]["value"] == 100
    assert client.get(f"/api/v1/sales-copilot/conversations/{conv}/messages").status_code == 404


def test_conversation_rejects_system_role_and_blank_messages(agenda):
    repo, _, client = agenda
    customer = repo.create_customer(name="Tin nhắn hợp lệ", advisor_id=OWNER)
    conv = repo.get_or_create_conversation(customer)
    path = f"/api/v1/sales-copilot/conversations/{conv}/messages"
    assert client.post(path, json={"sender_role": "system", "content": "Tin hệ thống"}).status_code == 403
    assert client.post(path, json={"sender_role": "sales", "content": "  \n  "}).status_code == 422
    assert repo.list_messages(conv) == []
    result = client.post(path, json={"sender_role": "sales", "content": " Xin chào "})
    assert result.status_code == 200 and result.json()["content"] == "Xin chào"
