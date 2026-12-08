import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from backend.app.api.sales_copilot import PublicTestDriveRequest, _record_test_drive, router
from backend.app.integrations.practice_persistence import normalize_database_url
from backend.app.integrations.sales_copilot_repository import (
    UNASSIGNED_ADVISOR,
    AssignmentQueueConflict,
    SQLSalesCopilotRepository,
)
from backend.app.models.sales_copilot import LeadStage, LeadStatus
from backend.app.services.public_lead_routing import LeadAssignment

ACTIVE = ("a", "b", "c")
MANAGERS = ("manager",)


@pytest.fixture
def crm(tmp_path):
    url = os.getenv("ASSIGNMENT_TEST_DATABASE_URL")
    if not url:
        repo = SQLSalesCopilotRepository(f"sqlite:///{tmp_path / 'assignment.db'}")
        try:
            yield repo, LeadAssignment(repo)
        finally:
            repo.engine.dispose()
        return
    url = normalize_database_url(url)
    schema = f"assignment_test_{uuid4().hex}"
    admin = create_engine(url)
    with admin.begin() as conn:
        conn.execute(CreateSchema(schema))
    engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        repo = SQLSalesCopilotRepository(url, engine=engine)
        yield repo, LeadAssignment(repo)
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))
        admin.dispose()


def book(repo, number, *, eligible=ACTIVE, showroom_id=None, identity=None):
    return _record_test_drive(
        repo, PublicTestDriveRequest(name=f"Khách {number}", phone=f"090{number:07d}", showroom_id=showroom_id),
        routing=(ACTIVE, eligible, MANAGERS), auth_user_id=identity,
    )


def owner(repo, booking):
    return repo.get_customer(booking["customer_id"])["advisor_id"]


def showroom(service, advisors=("a", "b"), *, name="VinFast Sunrise"):
    return service.save_showroom(None, {"name": name, "address": "25 Sunrise", "city": "Hà Nội",
                                      "status": "active", "advisor_ids": advisors}, ACTIVE)["id"]


def test_ratio_beats_raw_load_and_fairness_rotates_equal_load(crm):
    repo, service = crm
    service.save_intake("a", {"capacity": 8, "accepting": True}, ACTIVE)
    service.save_intake("b", {"capacity": 24, "accepting": True}, ACTIVE)
    assert owner(repo, book(repo, 1, eligible=("a",))) == "a"
    assert owner(repo, book(repo, 2, eligible=("b",))) == "b"
    assert owner(repo, book(repo, 3, eligible=("b",))) == "b"
    # a: 4/8 = 50%, b: 8/24 = 33%, so b wins despite having more work.
    result = book(repo, 4, eligible=("a", "b"))
    assert owner(repo, result) == "b"
    entry, = service.history(result["customer_id"])
    assert entry["assignment_type"] == "automatic" and entry["source"] == "public_test_drive"
    assert entry["workload"] == 8 and entry["capacity"] == 24
    service.save_intake("a", {"capacity": 8, "accepting": True}, ACTIVE)
    service.save_intake("b", {"capacity": 24, "accepting": True}, ACTIVE)
    assert owner(repo, book(repo, 5, eligible=("a", "b"))) == "a"  # equal 50%, a received its prior lead first
    assert owner(repo, book(repo, 6, eligible=("a", "b"))) == "b"


def test_weight_each_customer_once_and_ignore_closed_profiles(crm):
    repo, service = crm
    cid = repo.create_customer(name="Khách tư vấn", advisor_id="a")
    conv = repo.get_or_create_conversation(cid)
    repo.add_message(conv, "sales", "Em gửi thông tin")
    assert owner(repo, book(repo, 9, eligible=("a",), identity="returning")) == "a"
    repeated = book(repo, 10, eligible=("b",), identity="returning")
    assert owner(repo, repeated) == "a"
    closed = repo.create_customer(name="Khách đã đóng", advisor_id="a")
    repo.save_lead_score(LeadStatus(customer_id=closed, stage=LeadStage.LOST, rationale="Khách dừng"))
    with repo.engine.connect() as conn:
        weights = service.overview(conn, ("a", "b"))
    assert weights["a"]["workload"] == 5
    assert weights["a"]["active_customers"] == 2
    assert weights["a"]["weights"] == {cid: 1, repeated["customer_id"]: 4}
    assert weights["b"]["workload"] == 0


def test_showroom_capacity_pause_queue_retry_notifications_and_sticky_owner(crm):
    repo, service = crm
    sid = showroom(service, ("a", "b"))
    service.save_intake("a", {"capacity": 3, "accepting": True}, ACTIVE)
    service.save_intake("b", {"capacity": 24, "accepting": False}, ACTIVE)
    first = book(repo, 11, showroom_id=sid, identity="customer")
    assert owner(repo, first) == UNASSIGNED_ADVISOR  # c is eligible globally, but belongs elsewhere.
    assert book(repo, 11, showroom_id=sid, identity="customer")["customer_id"] == first["customer_id"]
    assert book(repo, 12, showroom_id=sid, identity="customer")["customer_id"] == first["customer_id"]
    overview = service.manager_overview([SimpleNamespace(user_id=aid, display_name=aid) for aid in ACTIVE], ACTIVE)
    assert overview["queue_total"] == 1
    assert overview["queue"][0]["eligible_advisor_ids"] == []
    assert len(repo.list_notifications("manager")) == 1
    assert not repo.list_notifications(UNASSIGNED_ADVISOR)
    with pytest.raises(ValueError):
        service.assign_queued(first["customer_id"], "manager", ACTIVE, "c")
    service.save_intake("b", {"capacity": 4, "accepting": True}, ACTIVE)
    service.assign_queued(first["customer_id"], "manager", ACTIVE)
    assert owner(repo, first) == "b"
    assert {task["owner_sales_id"] for task in repo.list_tasks_for_customer(first["customer_id"])} == {"b"}
    assert service.history(first["customer_id"])[0]["assignment_type"] == "automatic"
    assert len(repo.list_notifications("b")) == 1
    with pytest.raises(LookupError):
        service.assign_queued(first["customer_id"], "manager", ACTIVE)
    assert owner(repo, book(repo, 13, eligible=("a", "c"), identity="customer")) == "b"
    assert service.manager_overview([], ())["queue_total"] == 0


def test_inactive_sticky_owner_requires_explicit_reassignment(crm):
    repo, service = crm
    first = book(repo, 14, eligible=("b",), identity="linked")
    second = _record_test_drive(repo, PublicTestDriveRequest(name="Khách cũ", phone="0900000015"),
                                routing=(("a",), ("a",), MANAGERS), auth_user_id="linked")
    assert second["customer_id"] == first["customer_id"]
    assert owner(repo, second) == "b"
    assert len(repo.list_notifications("b")) == 1
    with pytest.raises(AssignmentQueueConflict):
        repo.transfer_customer(first["customer_id"], "b", "a", actor_id="manager")
    with pytest.raises(ValueError, match="chọn người"):
        service.assign_queued(first["customer_id"], "manager", ("a",))
    service.assign_queued(first["customer_id"], "manager", ("a",), "a")
    assert owner(repo, first) == "a"
    assert [event.get("assignment_type") for event in service.history(first["customer_id"])] == [
        "reassignment", None, "automatic",
    ]


def test_leave_and_working_shift_filter_before_assignment(crm):
    repo, service = crm
    sid = showroom(service, ACTIVE)
    now = datetime(2026, 12, 1, 2, tzinfo=UTC)  # Tuesday at 09:00 local.
    with repo.engine.begin() as conn:
        conn.execute(repo.advisor_schedules.insert().values(id="shift", advisor_id="a", showroom_id=sid,
                     weekday=now.weekday(), starts_at="13:00", ends_at="17:00"))
        conn.execute(repo.advisor_leaves.insert().values(id="leave", advisor_id="b",
                     starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=1)))
        assert set(service.candidates(conn, ACTIVE, sid, now=now)) == {"c"}


def test_parallel_intake_cannot_overbook_single_remaining_slot(crm):
    repo, service = crm
    service.save_intake("a", {"capacity": 4, "accepting": True}, ACTIVE)
    barrier = Barrier(4)

    def reserve(number):
        barrier.wait(timeout=5)
        return book(repo, number, eligible=("a",))

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(reserve, (20, 21, 22, 23)))
    assert sorted(owner(repo, result) for result in results) == [UNASSIGNED_ADVISOR] * 3 + ["a"]
    assert len(repo.list_notifications("a")) == 1
    assert len(repo.list_notifications("manager")) == 3


def test_manager_config_workflow_and_public_api_use_real_data(crm):
    repo, _ = crm
    app = FastAPI()
    app.state.sales_copilot_repository = repo

    from backend.app.api.sales_copilot import get_authenticated_identity

    async def identity(x_role: str = Header(default="manager")):
        return SimpleNamespace(user_id=x_role, role=x_role)

    async def advisors():
        return [SimpleNamespace(user_id=aid, display_name=aid) for aid in ACTIVE]

    understood = {"a"}

    async def qualified(aid):
        return aid in understood

    app.state.auth_service = SimpleNamespace(active_advisors=advisors)
    app.state.advisor_qualification_checker = qualified
    app.dependency_overrides[get_authenticated_identity] = identity
    app.include_router(router)
    base = "/sales-copilot"
    with TestClient(app) as client:
        assert client.get(f"{base}/manager/showrooms").json() == []
        data = {"name": "Showroom thật", "address": "Địa chỉ mới", "advisor_ids": ["b"]}
        assert client.post(f"{base}/manager/showrooms", json=data, headers={"x-role": "advisor"}).status_code == 403
        created = client.post(f"{base}/manager/showrooms", json=data)
        assert created.status_code == 201, created.text
        sid = created.json()["id"]
        assert client.get(f"{base}/public/showrooms").json()[0]["id"] == sid
        assert client.put(f"{base}/manager/advisors/b/intake", json={"capacity": 0}).status_code == 422
        payload = {"name": "Khách mới", "phone": "0900310255", "showroom_id": sid}
        assert client.post(f"{base}/public/test-drive", json=payload).status_code == 201
        overview = client.get(f"{base}/manager/assignment-overview")
        assert overview.status_code == 200, overview.text
        item, = overview.json()["queue"]
        cid = item["customer_id"]
        assert item["eligible_advisor_ids"] == []
        assert client.post(f"{base}/customers/{cid}/transfer", json={"advisor_id": "a"},
                           headers={"x-role": "manager"}).status_code == 409
        assert owner(repo, item) == UNASSIGNED_ADVISOR
        assign = f"{base}/manager/assignment-queue/{cid}/assign"
        assert client.post(assign, json={"advisor_id": "b"}).status_code == 422
        understood.add("b")
        assert client.post(assign, json={"advisor_id": "b"}).status_code == 200
        assert owner(repo, item) == "b"
        assert client.get(f"{base}/manager/customers/{cid}/assignment-history").json()[0]["assignment_type"] == "manual"
        assert client.put(f"{base}/manager/showrooms/{sid}", json=data | {"status": "inactive"}).status_code == 200
        assert client.get(f"{base}/public/showrooms").json() == []
        assert client.post(f"{base}/public/test-drive", json=payload).status_code == 201
        assert client.post(f"{base}/public/test-drive", json=payload | {"phone": "0900310256"}).status_code == 422


def test_retry_after_showroom_rename_reuses_original_request(crm):
    repo, service = crm
    sid = showroom(service, ("a",))
    first = book(repo, 29, showroom_id=sid)
    service.save_showroom(sid, {"name": "Tên mới", "address": "25 Sunrise", "status": "active",
                                "advisor_ids": ["a"]}, ACTIVE)
    second = book(repo, 29, showroom_id=sid)
    assert second["customer_id"] == first["customer_id"]
    assert len(repo.list_notifications("a")) == 1
    assert len(repo.list_tasks_for_customer(first["customer_id"])) == 1


def test_failed_queue_notification_rolls_back_request_and_can_retry(crm, monkeypatch):
    from sqlalchemy import func, select

    repo, service = crm
    original = repo.create_notification
    with monkeypatch.context() as patch:
        def fail(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError("notify failed")

        patch.setattr(repo, "create_notification", fail)
        with pytest.raises(RuntimeError):
            book(repo, 33, eligible=())
    with repo.engine.connect() as conn:
        for table in (repo.assignment_queue, repo.customers, repo.customer_events, repo.notifications):
            assert conn.scalar(select(func.count()).select_from(table)) == 0
    booked = book(repo, 33, eligible=())
    assert owner(repo, booked) == UNASSIGNED_ADVISOR
    assert len(repo.list_notifications("manager")) == 1
    assert service.manager_overview([], ())["queue_total"] == 1


def test_additive_assignment_schema_preserves_existing_profiles_and_tasks(crm):
    from sqlalchemy import inspect

    repo, _ = crm
    existing = _record_test_drive(repo, PublicTestDriveRequest(name="Hồ sơ cũ", phone="0900123456"), advisor_id="a")
    with repo.engine.begin() as conn:
        repo.assignment_queue.drop(conn)
        repo.assignment_settings.drop(conn)
    upgraded = SQLSalesCopilotRepository(str(repo.engine.url), engine=repo.engine)
    upgraded.ensure_schema()
    assert {"sales_assignment_queue", "sales_assignment_settings"} <= set(inspect(repo.engine).get_table_names())
    assert owner(upgraded, existing) == "a"
    assert len(upgraded.list_tasks_for_customer(existing["customer_id"])) == 1
    assert len(upgraded.list_messages(existing["conversation_id"])) == 1


def test_advisor_preference_migration_preserves_waiting_customers(crm):
    from sqlalchemy import inspect

    repo, _ = crm
    existing = book(repo, 38, eligible=())
    with repo.engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE sales_assignment_queue DROP COLUMN preferred_advisor_id")
    upgraded = SQLSalesCopilotRepository(str(repo.engine.url), engine=repo.engine)
    upgraded.ensure_schema()
    assert "preferred_advisor_id" in {item["name"] for item in inspect(repo.engine).get_columns("sales_assignment_queue")}
    row, = LeadAssignment(upgraded).manager_overview([], ())['queue']
    assert row['customer_id'] == existing['customer_id'] and row['preferred_advisor_id'] is None


def test_showroom_migration_backfills_only_formal_assignment(tmp_path):
    from sqlalchemy import inspect

    repo = SQLSalesCopilotRepository(f"sqlite:///{tmp_path / 'legacy-showroom.db'}")
    with repo.engine.begin() as conn:
        conn.exec_driver_sql("""CREATE TABLE copilot_customers (
            id VARCHAR(64) PRIMARY KEY, auth_user_id VARCHAR(120), name VARCHAR(120),
            phone VARCHAR(30), email VARCHAR(120), location VARCHAR(120), advisor_id VARCHAR(120),
            created_at DATETIME NOT NULL, updated_at DATETIME
        )""")
        repo.showrooms.create(conn)
        repo.customer_events.create(conn)
        conn.execute(repo.showrooms.insert().values(id="room", name="Showroom", address="Địa chỉ", status="active",
                                                    created_at=datetime.now(UTC)))
        conn.exec_driver_sql("""INSERT INTO copilot_customers (id, name, location, advisor_id, created_at)
            VALUES ('confirmed', 'Khách đã gắn', 'Showroom', 'a', CURRENT_TIMESTAMP),
                   ('inferred', 'Khách chưa gắn', 'Showroom', 'a', CURRENT_TIMESTAMP)""")
        repo.record_customer_event(conn, "confirmed", "assignment", "manager", to_advisor_id="a", showroom_id="room")
    repo.ensure_schema()
    assert "showroom_id" in {column["name"] for column in inspect(repo.engine).get_columns("copilot_customers")}
    assert repo.get_customer("confirmed")["showroom_id"] == "room"
    assert repo.get_customer("inferred")["showroom_id"] is None
