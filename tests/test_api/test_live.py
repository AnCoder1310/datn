import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, contextmanager
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.app.api.auth import CurrentUserDependency, create_auth_router
from backend.app.api.sales_copilot import PublicTestDriveRequest, _record_test_drive
from backend.app.api.sales_copilot import router as sales_router
from backend.app.config import Settings
from backend.app.integrations.audit_repository import SQLSalesAuditRepository
from backend.app.integrations.auth_repository import SQLAuthRepository
from backend.app.integrations.practice_records import SQLPracticeRecordsRepository
from backend.app.integrations.sales_copilot_repository import SQLSalesCopilotRepository
from backend.app.models.auth import UserRole
from backend.app.realtime.api import router
from backend.app.realtime.chat import ChatAccess
from backend.app.realtime.events import EventStore
from backend.app.realtime.hub import LiveHub
from backend.app.services.auth import AuthService
from backend.app.services.sales_agenda_service import SalesAgendaService
from backend.app.services.sales_conversation_service import SalesConversationService

PASSWORD = "TestLivePassword123!"
ORIGIN = "http://testserver"


@pytest.fixture
def live(tmp_path):
    with live_application(f"sqlite:///{tmp_path / 'live.sqlite'}") as application:
        yield application


@contextmanager
def live_application(url):
    repo = SQLSalesCopilotRepository(url)
    repo.ensure_schema()
    store = EventStore(repo.engine)
    hub = LiveHub(store)
    auth = AuthService(SQLAuthRepository(url))
    roles = {"a": UserRole.ADVISOR, "b": UserRole.ADVISOR, "c": UserRole.CUSTOMER, "m": UserRole.MANAGER}
    async def seed():
        for key, role in roles.items():
            await auth.seed_user(user_id=key, username=f"user-{key}", display_name=key, role=role, password=PASSWORD)
        return {key: (await auth.login(f"user-{key}", PASSWORD))[0] for key in roles}
    cookies = asyncio.run(seed())
    customer_id = repo.create_customer("Test customer", "a", auth_user_id="c")
    cid = repo.get_or_create_conversation(customer_id)

    @asynccontextmanager
    async def lifespan(application):
        await hub.start()
        repo.live_events = store
        try:
            yield
        finally:
            await hub.stop()

    app = FastAPI(lifespan=lifespan)
    settings = Settings(database_url=url)
    app.state.live_hub = hub
    app.state.live_chat = ChatAccess(repo, store)
    app.state.live_origins = {ORIGIN}
    app.state.current_user = CurrentUserDependency(auth, settings.auth_cookie_name)
    app.state.auth_service = auth
    app.state.audit_repository = SQLSalesAuditRepository(url)
    app.state.sales_copilot_repository = repo
    app.state.sales_conversation_service = SalesConversationService(repo)
    app.include_router(create_auth_router(auth, settings), prefix="/api/v1")
    app.include_router(router, prefix="/api/v1")
    app.include_router(sales_router, prefix="/api/v1")
    auth_headers = {key: {"Cookie": f"{settings.auth_cookie_name}={value}"} for key, value in cookies.items()}
    with TestClient(app) as client:
        yield client, auth_headers, repo, store, cid, customer_id, hub


def socket_headers(auth, origin=ORIGIN):
    return {**auth, "Origin": origin}


def next_typed(socket, kind):
    for _ in range(15):
        frame = socket.receive_json()
        if frame.get("event", {}).get("event_type") == kind:
            return frame["event"]
    raise AssertionError(f"No {kind} event")


def test_conversation_list_and_detail_share_the_advisor_qualification_gate(live):
    client, auth, _, _, cid, _, _ = live
    qualified = False

    async def check(advisor_id):
        assert advisor_id == "a"
        return qualified

    client.app.state.advisor_qualification_checker = check
    conversations = "/api/v1/sales-copilot/conversations"
    for path in (conversations, f"{conversations}/{cid}", f"/api/v1/live/chat/{cid}"):
        response = client.get(path, headers=auth["a"])
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "advisor_qualification_required"
        assert "được quản lý duyệt" in response.json()["detail"]["message"]

    qualified = True
    listing = client.get(conversations, headers=auth["a"])
    assert listing.status_code == 200
    assert [row["conversation_id"] for row in listing.json()] == [cid]


def test_connected_participants_chat_receipts_and_idempotent_recovery(live):
    client, auth, repo, store, cid, _, _ = live
    path = f"/api/v1/live/chat/{cid}"
    ws = "/api/v1/live/ws"
    key = str(uuid4())
    with client.websocket_connect(ws, headers=socket_headers(auth["a"])) as advisor, \
         client.websocket_connect(ws, headers=socket_headers(auth["a"])) as tab, \
         client.websocket_connect(ws, headers=socket_headers(auth["c"])) as customer:
        first = advisor.receive_json()
        assert first["type"] == tab.receive_json()["type"] == customer.receive_json()["type"] == "ready"
        advisor.send_json({"type": "ping"})
        assert advisor.receive_json() == {"type": "pong"}
        customer.send_json({"type": "typing", "conversation_id": cid, "active": True})
        for peer in (advisor, tab):
            event = next_typed(peer, "chat.typing")
            assert event["entity_id"] == cid and event["payload"]["state"] == "typing"

        assert client.post(f"/api/v1/sales-copilot/conversations/{cid}/messages",
                           json={"content": "Giả lập", "sender_role": "customer"}, headers=auth["a"]).status_code == 403
        body = {"content": "Tôi cần lịch lái thử.", "request_id": key}
        sent = client.post(path, json=body, headers=auth["c"])
        assert sent.status_code == 201, sent.text
        assert client.post(path, json=body, headers=auth["c"]).json()["id"] == sent.json()["id"]
        assert client.post(path, json=body | {"content": "Khác"}, headers=auth["c"]).status_code == 409
        assert client.get(path, headers=auth["b"]).status_code == 404
        assert client.get(path, headers=auth["m"]).status_code == 404
        for peer in (advisor, tab, customer):
            notice = next_typed(peer, "chat.message")
            assert notice["payload"] == {"seq": 1}
            assert "lái thử" not in str(notice)

        assert client.get(path + "/receipt", headers=auth["a"]).json()["unread_count"] == 1
        assert client.post(path + "/receipt", json={"seq": 1}, headers=auth["a"]).status_code == 204
        assert next_typed(customer, "chat.receipt")["payload"]["state"] == "delivered"
        assert client.get(path + "/receipt", headers=auth["c"]).json()["peer"] == {"delivered_seq": 1, "read_seq": 0}
        assert client.post(path + "/receipt", json={"seq": 1, "read": True}, headers=auth["a"]).status_code == 204
        assert next_typed(customer, "chat.receipt")["payload"]["state"] == "read"
        assert client.get(path + "/receipt", headers=auth["c"]).json()["peer"]["read_seq"] == 1
        assert client.post(path + "/receipt", json={"seq": 2, "read": True}, headers=auth["a"]).status_code == 422

    assert len(repo.list_messages(cid)) == 1
    events = client.get(f"/api/v1/live/events?after={first['cursor']}", headers=auth["a"]).json()
    assert [row["event_type"] for row in events["events"]].count("chat.message") == 1
    assert not client.get(f"/api/v1/live/events?after={first['cursor']}", headers=auth["b"]).json()["events"]
    assert EventStore(repo.engine).head() == store.head()


def test_websocket_origin_auth_cleanup_notifications_and_manager_scope(live):
    client, auth, _, _, _, _, hub = live
    ws = "/api/v1/live/ws"
    for headers in ({}, {"Origin": ORIGIN}, socket_headers(auth["a"], "https://other.invalid")):
        with pytest.raises(WebSocketDisconnect), client.websocket_connect(ws, headers=headers):
            pass
    assert client.get("/api/v1/live/presence", headers=auth["a"]).status_code == 403
    assert client.get("/api/v1/live/manager-summary", headers=auth["a"]).status_code == 403
    with client.websocket_connect(ws, headers=socket_headers(auth["m"])) as manager:
        manager.receive_json()
        with client.websocket_connect(ws, headers=socket_headers(auth["a"])) as advisor:
            advisor.receive_json()
            advisor.send_json({"type": "presence", "activity": "roleplay"})
            assert next_typed(manager, "presence.changed")["entity_id"] == "a"
            assert client.get("/api/v1/live/presence", headers=auth["m"]).json() == {"a": "roleplay"}
            body = {"advisor_id": "a", "title": "Thông báo", "body": "Nội dung", "request_id": str(uuid4())}
            assert client.post("/api/v1/live/announce", json=body, headers=auth["b"]).status_code == 403
            first = client.post("/api/v1/live/announce", json=body, headers=auth["m"])
            assert first.status_code == 201, first.text
            assert client.post("/api/v1/live/announce", json=body, headers=auth["m"]).json()["id"] == first.json()["id"]
            next_typed(advisor, "notification.changed")
            nid = first.json()["id"]
            base = "/api/v1/sales-copilot/notifications"
            assert client.get(f"{base}/unread-count", headers=auth["a"]).json() == {"count": 1}
            assert client.get(f"{base}?kind=manager_notice&offset=0", headers=auth["a"]).json()[0]["id"] == nid
            assert client.patch(f"{base}/{nid}/read", headers=auth["b"]).status_code == 404
            assert client.patch(f"{base}/read-all", headers=auth["a"]).status_code == 204
            next_typed(advisor, "notification.changed")
            assert client.get(f"{base}/unread-count", headers=auth["a"]).json() == {"count": 0}
        next_typed(manager, "presence.changed")
        assert client.get("/api/v1/live/presence", headers=auth["m"]).json() == {}
    assert not hub.peers.get("a")


def test_atomic_workflows_and_transfer_revokes_chat_replay(live):
    client, auth, repo, store, cid, customer_id, _ = live
    start = store.head()
    with pytest.raises(RuntimeError), repo.engine.begin() as connection:
        repo.create_notification("a", "test", "Not committed", "", connection=connection)
        raise RuntimeError("roll back business data")
    assert store.head() == start and repo.list_notifications("a") == []

    booking = _record_test_drive(repo, PublicTestDriveRequest(name="Khách", phone="0901234567", model="VF 7"), advisor_id="a")
    assert booking["success"]
    initial = client.get(f"/api/v1/live/events?after={start}", headers=auth["a"]).json()["events"]
    assert {"lead.created", "agenda.changed", "notification.changed"} <= {item["event_type"] for item in initial}
    assert client.get("/api/v1/live/manager-summary", headers=auth["m"]).json() == {"leads": 2, "appointments": 0}

    repo.add_message(cid, "customer", "Private")
    repo.transfer_customer(customer_id, "a", "b", actor_id="m")
    advisor_events = client.get(f"/api/v1/live/events?after={start}", headers=auth["a"]).json()["events"]
    assert not any(item["entity_id"] == cid for item in advisor_events)
    assert client.get(f"/api/v1/live/chat/{cid}", headers=auth["a"]).status_code == 404
    assert client.get(f"/api/v1/live/chat/{cid}", headers=auth["b"]).json()["messages"][0]["content"] == "Private"

    task = repo.list_tasks_for_customer(booking["customer_id"])[0]
    SalesAgendaService(repo).edit("a", task["id"], {"status": "cancelled"})
    records = SQLPracticeRecordsRepository("sqlite://", engine=repo.engine)
    records.live_events = store
    records.notifications = repo
    asyncio.run(records.register("s1", "scenario", "a"))
    asyncio.run(records.mark_evaluation_pending("s1"))
    events = client.get(f"/api/v1/live/events?after={start}", headers=auth["a"]).json()["events"]
    assert any(row["event_type"] == "agenda.changed" and row["payload"]["state"] == "cancelled" for row in events)
    assert any(row["event_type"] == "practice.changed" and row["payload"]["state"] == "evaluating" for row in events)


def test_customer_agenda_does_not_expose_internal_crm_fields(live):
    client, auth, repo, _, cid, _, _ = live
    from datetime import UTC, datetime, timedelta

    start = datetime.now(UTC)
    SalesAgendaService(repo).create("a", {"title": "Lái thử", "description": "Ghi chú nội bộ",
        "item_type": "appointment", "starts_at": start, "ends_at": start + timedelta(hours=1),
        "location": "Showroom"}, conversation_id=cid)
    self_agenda = client.get("/api/v1/sales-copilot/customer/me/appointments", headers=auth["c"]).json()
    appointment, = self_agenda["appointments"]
    assert appointment["title"] == "Lái thử"
    assert set(appointment) == {"id", "title", "starts_at", "ends_at", "location", "status"}
    assert client.get("/api/v1/sales-copilot/customer/me/appointments", headers=auth["b"]).status_code == 403


def test_parallel_booking_and_expired_replay(live):
    client, auth, repo, store, _, _, _ = live
    payload = PublicTestDriveRequest(name="Khách", phone="0901234567", model="VF 8")
    with ThreadPoolExecutor(2) as workers:
        bookings = list(workers.map(lambda _: _record_test_drive(repo, payload, advisor_id="a"), range(2)))
    assert bookings[0]["conversation_id"] == bookings[1]["conversation_id"]
    assert len(repo.list_notifications("a")) == 1
    store.prune(retain=1)
    replay = client.get("/api/v1/live/events?after=0", headers=auth["a"]).json()
    assert replay == {"reset": True, "cursor": store.head(), "events": [], "more": False, "recipient": "a"}


def test_revoked_cookie_disconnects_existing_socket(live):
    client, auth, _, _, _, _, _ = live
    with client.websocket_connect("/api/v1/live/ws", headers=socket_headers(auth["a"])) as socket:
        assert socket.receive_json()["type"] == "ready"
        assert client.post("/api/v1/auth/logout", headers=auth["a"]).status_code == 204
        socket.send_json({"type": "ping"})
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()


def test_private_crm_notes_refresh_only_the_advisor(live):
    client, auth, _, store, cid, _, _ = live
    path = f"/api/v1/sales-copilot/conversations/{cid}"
    after = store.head()
    assert client.post(f"{path}/notes", headers=auth["c"], json={"content": "Không có quyền"}).status_code == 403
    assert client.post(f"{path}/notes", headers=auth["a"], json={"content": "Ghi chú nghiệp vụ"}).status_code == 204
    assert client.get(path, headers=auth["c"]).status_code == 403
    assert client.get(path, headers=auth["a"]).json()["activities"][0]["text"] == "Ghi chú nghiệp vụ"
    recovery = f"/api/v1/live/events?after={after}"
    assert client.get(recovery, headers=auth["c"]).json()["events"] == []
    events = client.get(recovery, headers=auth["a"]).json()["events"]
    assert [event["event_type"] for event in events] == ["crm.changed"]
    assert events[0]["payload"] == {}


def test_manager_attention_and_transfer_use_real_pending_requests(live):
    client, auth, repo, _, _, _, _ = live
    result = _record_test_drive(repo, PublicTestDriveRequest(name="Cần lái thử", phone="0900000009"), advisor_id="a")
    base = "/api/v1/sales-copilot"
    endpoint = f"{base}/manager/lead-attention"
    assert client.get(endpoint, headers=auth["a"]).status_code == 403
    row, = client.get(endpoint, headers=auth["m"]).json()["items"]
    assert row["customer_id"] == result["customer_id"]
    assert row["pending_test_drives"] == 1 and row["overdue"] == 0
    transfer = f"{base}/customers/{row['customer_id']}/transfer"
    change = {"advisor_id": "b", "expected_advisor_id": "a", "reason": "Cân bằng khối lượng"}
    assert client.post(transfer, headers=auth["c"], json=change).status_code == 403
    assert client.post(transfer, headers=auth["m"], json=change | {"advisor_id": "m"}).status_code == 422
    assert client.post(transfer, headers=auth["m"], json=change).status_code == 200
    assert client.post(transfer, headers=auth["m"], json=change).status_code == 409
    assert client.get(endpoint, headers=auth["m"]).json()["items"][0]["advisor_id"] == "b"
    task, = repo.list_tasks_for_customer(row["customer_id"])
    assert task["owner_sales_id"] == "b"


def test_customer_portal_preferences_and_consultation_use_own_account(live):
    client, auth, repo, _, cid, _, _ = live
    root = "/api/v1/sales-copilot/customer/me"
    assert client.get(f"{root}/portal", headers=auth["a"]).status_code == 403
    assert client.get(f"{root}/portal", headers=auth["c"]).json()["advisor_name"] == "a"
    assert client.patch(f"{root}/contact", json={"phone": "12"}, headers=auth["c"]).status_code == 422
    contact = {"phone": "0901234567", "email": "customer@example.test", "purchase_needs": "Đi lại", "address": "Địa chỉ kiểm thử"}
    assert client.patch(f"{root}/contact", json=contact, headers=auth["c"]).status_code == 204
    for _ in range(2):
        assert client.put(f"{root}/favorites/VF%205", headers=auth["c"]).status_code == 204
    dashboard = client.get(f"{root}/portal", headers=auth["c"]).json()
    assert dashboard["favorites"] == ["VF 5"]
    assert dashboard["profile"] == contact | {"avatar_version": None}
    assert "advisor_id" not in dashboard
    assert client.delete(f"{root}/favorites/VF%205", headers=auth["c"]).status_code == 204
    from backend.app.services.public_lead_routing import LeadAssignment
    room = LeadAssignment(repo).save_showroom(None, {"name": "Tư vấn", "address": "Địa chỉ",
        "status": "active", "advisor_ids": ["a"]}, ["a"])
    booking = {"kind": "consultation", "name": "Khách", "phone": contact["phone"],
               "request_id": str(uuid4()), "showroom_id": room["id"]}
    for _ in range(2):
        response = client.post(f"{root}/bookings", json=booking, headers=auth["c"])
        assert response.status_code == 201, response.text
        assert response.json()["status"] == "requested"
        assert response.json()["conversation_id"] == cid
    dashboard = client.get(f"{root}/portal", headers=auth["c"]).json()
    request, = dashboard["requests"]
    assert request["kind"] == "consultation" and request["status"] == "requested"
    assert dashboard["favorites"] == []
    assert repo.list_notifications("a")[0].notification_type == "public_consultation"
    assert request["can_withdraw"]
    path = f"{root}/requests/{request['id']}"
    assert client.delete(path, headers=auth["a"]).status_code == 403
    for _ in range(2):
        result = client.delete(path, headers=auth["c"])
        assert result.status_code == 204, result.text
    withdrawn, = client.get(f"{root}/portal", headers=auth["c"]).json()["requests"]
    assert withdrawn["status"] == "withdrawn" and not withdrawn["can_withdraw"]
    repeat = client.post(f"{root}/bookings", json=booking | {"request_id": str(uuid4())}, headers=auth["c"])
    assert repeat.status_code == 201, repeat.text
    assert {item["status"] for item in client.get(f"{root}/portal", headers=auth["c"]).json()["requests"]} == {
        "requested", "withdrawn",
    }


def test_customer_booking_reserves_only_real_slots_and_is_visible_to_advisor(live):
    from datetime import UTC, datetime, timedelta

    from backend.app.services.public_lead_routing import LeadAssignment
    from backend.app.services.sales_agenda_service import TZ

    client, auth, repo, _, _, customer_id, _ = live
    room = LeadAssignment(repo).save_showroom(None, {"name": "Showroom kiểm thử", "address": "Địa chỉ kiểm thử",
        "status": "active", "advisor_ids": ["a"]}, ["a"])
    tomorrow = datetime.now(TZ).date() + timedelta(days=1)
    with repo.engine.begin() as connection:
        connection.execute(repo.advisor_schedules.insert().values(id="test-hours", advisor_id="a",
            showroom_id=room["id"], weekday=tomorrow.weekday(), starts_at="09:00", ends_at="11:00", active=True))
        connection.execute(repo.advisor_leaves.insert().values(id="leave", advisor_id="a",
            starts_at=datetime.fromisoformat(f"{tomorrow}T09:00:00+07:00").astimezone(UTC),
            ends_at=datetime.fromisoformat(f"{tomorrow}T09:30:00+07:00").astimezone(UTC)))

    root = "/api/v1/sales-copilot/customer/me"
    query = {"showroom_id": room["id"], "day": tomorrow.isoformat()}
    url = f"{root}/slots"
    slots = client.get(url, params=query, headers=auth["c"]).json()["slots"]
    assert [value[11:16] for value in slots] == ["09:30", "10:00", "10:30"]
    body = {"kind": "test_drive", "model": "VF 7", "name": "Khách", "phone": "0901234567",
            "showroom_id": room["id"], "starts_at": slots[0], "request_id": str(uuid4()),
            "notes": "Chi tiết dành cho tư vấn viên"}
    requests = [body, body | {"request_id": str(uuid4())}]
    with ThreadPoolExecutor(2) as workers:
        results = list(workers.map(lambda data: client.post(f"{root}/bookings", json=data, headers=auth["c"]), requests))
    assert sorted(response.status_code for response in results) == [201, 409]
    body, res = next((data, response) for data, response in zip(requests, results) if response.status_code == 201)
    assert res.status_code == 201, res.text
    item = res.json()["appointment"]
    assert item["can_manage"] and item["kind"] == "test_drive"
    assert "description" not in item
    assert client.post(f"{root}/bookings", json=body, headers=auth["c"]).json()["appointment"]["id"] == item["id"]
    taken = client.post(f"{root}/bookings", json=body | {"request_id": str(uuid4())}, headers=auth["c"])
    assert taken.status_code == 409
    assert slots[0] not in client.get(url, params=query, headers=auth["c"]).json()["slots"]
    assert repo.list_tasks_for_customer(customer_id)[0]["description"].endswith(body["notes"])
    assert repo.list_notifications("c")[0].notification_type == "appointment"

    alien_id = repo.create_customer("Khách khác", "a", auth_user_id="another")
    alien = SalesAgendaService(repo).create("a", {"title": "Lịch riêng", "item_type": "appointment",
        "location": "Riêng", "starts_at": datetime.fromisoformat(slots[2]),
        "ends_at": datetime.fromisoformat(slots[2]) + timedelta(minutes=30), "customer_id": alien_id})
    assert client.delete(f"{root}/bookings/{alien['id']}", headers=auth["c"]).status_code == 404
    assert alien["id"] not in {row["id"] for row in client.get(f"{root}/portal", headers=auth["c"]).json()["appointments"]}

    endpoint = f"{root}/bookings/{item['id']}"
    updated = client.patch(endpoint, json={"showroom_id": room["id"], "starts_at": slots[1]}, headers=auth["c"])
    assert updated.status_code == 200, updated.text
    assert datetime.fromisoformat(updated.json()["starts_at"]) == datetime.fromisoformat(slots[1])
    assert client.delete(endpoint, headers=auth["c"]).status_code == 204
    assert client.get(f"{root}/portal", headers=auth["c"]).json()["appointments"][0]["status"] == "cancelled"


def test_avatar_is_owned_validated_and_normalized(live):
    from io import BytesIO

    from PIL import Image

    client, auth, _, _, _, _, _ = live
    route = "/api/v1/sales-copilot/customer/me/avatar"
    assert client.put(route, headers=auth["c"], content=b"<svg/>").status_code == 422
    assert client.put(route, headers=auth["c"], content=b"x" * (1024 * 1024 + 1)).status_code == 413
    source = BytesIO()
    Image.new("RGB", (512, 256), "white").save(source, "PNG")
    assert client.put(route, headers=auth["c"], content=source.getvalue()).status_code == 204
    assert client.get(route, headers=auth["a"]).status_code == 403
    result = client.get(route, headers=auth["c"])
    assert result.headers["content-type"] == "image/jpeg"
    assert result.headers["cache-control"] == "private, no-store"
    assert Image.open(BytesIO(result.content)).size == (256, 128)
    assert client.delete(route, headers=auth["c"]).status_code == 204
    assert client.get(route, headers=auth["c"]).status_code == 404


def test_portal_showroom_roster_rechecks_qualification_presence_and_handover(live):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select, text

    from backend.app.realtime.chat import presence
    from backend.app.services.public_lead_routing import LeadAssignment

    client, auth, repo, _, cid, customer_id, _ = live
    routing = LeadAssignment(repo)
    rooms = [
        routing.save_showroom(None, {"name": label, "address": "Địa chỉ", "status": status,
            "advisor_ids": ids}, ["a", "b"])
        for label, status, ids in [("Hà Nội", "active", ["a"]), ("Đà Nẵng", "active", ["b"]),
                                   ("Bảo trì", "inactive", ["a"]), ("Chưa có đội", "active", [])]
    ]
    first, second, inactive, _ = rooms
    root = "/api/v1/sales-copilot/customer/me"
    def advisors(room):
        return client.get(f"{root}/showrooms/{room['id']}/advisors", headers=auth["c"])
    with repo.engine.begin() as connection:
        connection.execute(presence.insert().values(id="online-a", advisor_id="a", activity="busy",
            expires=datetime.now(UTC) + timedelta(minutes=2)))
        connection.execute(presence.insert().values(id="expired-b", advisor_id="b", activity="available",
            expires=datetime.now(UTC) - timedelta(minutes=1)))
    listed = client.get(f"{root}/showrooms", headers=auth["c"]).json()
    assert {room["id"] for room in listed} == {first["id"], second["id"]}
    assert client.get(f"{root}/showrooms", headers=auth["a"]).status_code == 403
    assert advisors(inactive).status_code == 404
    online, = advisors(first).json()["advisors"]
    offline, = advisors(second).json()["advisors"]
    assert (online["id"], online["online"], online["selectable"]) == ("a", True, True)
    assert (offline["id"], offline["online"], offline["selectable"]) == ("b", False, True)

    async def qualify(advisor):
        return advisor == "a"

    booking = {"kind": "consultation", "name": "Khách", "phone": "0901234567", "request_id": str(uuid4())}
    def submit(room, preferred):
        return client.post(f"{root}/bookings", json=booking | {"showroom_id": room["id"], "advisor_id": preferred}, headers=auth["c"])
    client.app.state.advisor_qualification_checker = qualify
    assert advisors(second).json()["advisors"][0]["selectable"] is False
    assert submit(second, "b").status_code == 409
    client.app.state.advisor_qualification_checker = None
    assert submit(first, "b").status_code == 409
    with repo.engine.begin() as connection:
        connection.execute(text("UPDATE users SET active = false WHERE user_id = 'b'"))
    assert advisors(second).json()["advisors"] == []
    assert submit(second, "b").status_code == 409
    with repo.engine.begin() as connection:
        connection.execute(text("UPDATE users SET active = true WHERE user_id = 'b'"))

    retained = submit(first, None)
    assert retained.status_code == 201 and retained.json()["advisor_name"] == "a"
    waiting = submit(second, "b")
    assert waiting.status_code == 201 and waiting.json()["assignment_status"] == "waiting"
    assert submit(second, "b").json()["assignment_status"] == "waiting"
    assert repo.get_customer(customer_id)["advisor_id"] == "a"
    assert client.get(f"/api/v1/live/chat/{cid}", headers=auth["b"]).status_code == 404
    overview = client.get("/api/v1/sales-copilot/manager/assignment-overview", headers=auth["m"]).json()
    row, = overview["queue"]
    assert row["preferred_advisor_id"] == "b" and row["showroom_id"] == second["id"]
    assert row["eligible_advisor_ids"] == ["b"]
    portal = client.get(f"{root}/portal", headers=auth["c"]).json()
    assert {request["status"] for request in portal["requests"]} == {"requested", "waiting_assignment"}
    path = f"/api/v1/sales-copilot/manager/assignment-queue/{customer_id}/assign"
    assert client.post(path, json={"advisor_id": "b"}, headers=auth["m"]).status_code == 200
    assert repo.get_customer(customer_id)["advisor_id"] == "b"
    assert client.get(f"/api/v1/live/chat/{cid}", headers=auth["b"]).status_code == 200
    assert client.get(f"/api/v1/live/chat/{cid}", headers=auth["a"]).status_code == 404
    assert any(item.notification_type == "advisor_changed" for item in repo.list_notifications("c"))
    with repo.engine.connect() as connection:
        assert connection.scalar(select(repo.assignment_queue.c.customer_id)) is None


def new_portal_customer(client):
    username = f"person-{uuid4().hex[:10]}"
    account = {"username": username, "password": PASSWORD}
    registered = client.post("/api/v1/auth/customers", json=account | {"display_name": username})
    assert registered.status_code == 201, registered.text
    login = client.post("/api/v1/auth/login", json=account)
    assert login.status_code == 200
    return {"Cookie": "; ".join(f"{name}={value}" for name, value in login.cookies.items())}


def test_portal_concurrent_recommendations_balance_load_and_queue_when_unavailable(live):
    from collections import Counter

    from backend.app.integrations.sales_copilot_repository import UNASSIGNED_ADVISOR
    from backend.app.services.public_lead_routing import LeadAssignment

    client, auth, repo, _, _, _, _ = live
    routing = LeadAssignment(repo)
    room = routing.save_showroom(None, {"name": "Showroom", "address": "Địa chỉ",
        "status": "active", "advisor_ids": ["a", "b"]}, ["a", "b"])
    root = "/api/v1/sales-copilot/customer/me"
    callers = [new_portal_customer(client) for _ in range(4)]
    request = {"kind": "test_drive", "name": "Khách", "phone": "0901234567",
               "showroom_id": room["id"], "model": "VF 7", "request_id": str(uuid4())}
    def submit(headers):
        return client.post(f"{root}/bookings", json=request, headers=headers)
    with ThreadPoolExecutor(5) as workers:
        responses = list(workers.map(submit, [*callers, callers[0]]))
    assert all(item.status_code == 201 for item in responses), [item.text for item in responses]
    results = [item.json() for item in responses]
    assert results[0]["customer_id"] == results[-1]["customer_id"]
    assert all(item["assignment_status"] == "assigned" for item in results)
    counts = Counter(repo.get_customer(item["customer_id"])["advisor_id"] for item in results[:-1])
    assert counts == {"a": 2, "b": 2}
    assert len(repo.list_tasks_for_customer(results[0]["customer_id"])) == 1

    for advisor in ("a", "b"):
        routing.save_intake(advisor, {"capacity": None, "accepting": False}, ["a", "b"])
    queued_headers = new_portal_customer(client)
    assert client.post(f"{root}/bookings", json=request | {"advisor_id": "b"}, headers=queued_headers).status_code == 409
    queued = submit(queued_headers).json()
    assert queued["assignment_status"] == "waiting" and queued["advisor_name"] is None
    customer = repo.get_customer(queued["customer_id"])
    assert (customer["advisor_id"], customer["showroom_id"]) == (UNASSIGNED_ADVISOR, room["id"])
    overview = client.get("/api/v1/sales-copilot/manager/assignment-overview", headers=auth["m"]).json()
    row, = overview["queue"]
    assert row["showroom_id"] == room["id"] and row["eligible_advisor_ids"] == []


def test_new_customer_can_book_specific_offline_advisor_with_future_slot(live):
    from datetime import datetime, timedelta

    from backend.app.services.public_lead_routing import LeadAssignment
    from backend.app.services.sales_agenda_service import TZ

    client, _, repo, _, _, _, _ = live
    room = LeadAssignment(repo).save_showroom(None, {"name": "Showroom B", "address": "Địa chỉ",
        "status": "active", "advisor_ids": ["b"]}, ["a", "b"])
    day = datetime.now(TZ).date() + timedelta(days=1)
    with repo.engine.begin() as connection:
        connection.execute(repo.advisor_schedules.insert().values(id="b-shift", advisor_id="b",
            showroom_id=room["id"], weekday=day.weekday(), starts_at="09:00", ends_at="10:00", active=True))
    headers = new_portal_customer(client)
    root = "/api/v1/sales-copilot/customer/me"
    query = {"showroom_id": room["id"], "day": str(day), "advisor_id": "b"}
    slots = client.get(f"{root}/slots", params=query, headers=headers).json()["slots"]
    assert len(slots) == 2
    assert client.get(f"{root}/slots", params=query | {"advisor_id": "a"}, headers=headers).json()["slots"] == []
    response = client.post(f"{root}/bookings", headers=headers, json={"kind": "test_drive", "name": "Khách",
        "phone": "0901234567", "showroom_id": room["id"], "model": "VF 7", "advisor_id": "b",
        "starts_at": slots[0], "request_id": str(uuid4())})
    assert response.status_code == 201, response.text
    assert response.json()["advisor_name"] == "b"
    assert response.json()["appointment"]["status"] == "pending"


def test_manager_showroom_lifecycle_profile_and_safe_reassignment(live):
    from datetime import UTC, datetime, timedelta

    from backend.app.services.sales_agenda_service import SalesAgendaService

    client, auth, repo, _, cid, customer_id, _ = live
    root = "/api/v1/sales-copilot"
    management = f"{root}/manager/showrooms"
    advisor_profile = f"{root}/advisor/me/showrooms"
    primary = {"name": "Showroom Đông", "address": "Địa chỉ Đông", "status": "active", "advisor_ids": ["a"]}
    secondary = primary | {"name": "Showroom Tây", "address": "Địa chỉ Tây", "advisor_ids": ["b"]}
    assert client.post(management, headers=auth["a"], json=primary).status_code == 403
    first = client.post(management, headers=auth["m"], json=primary).json()["id"]
    second = client.post(management, headers=auth["m"], json=secondary).json()["id"]
    first_path = f"{management}/{first}"
    assert client.get(first_path, headers=auth["a"]).status_code == 403
    assert client.delete(first_path, headers=auth["c"]).status_code == 403
    assert client.delete(first_path, headers=auth["m"]).status_code == 409
    assert client.get(advisor_profile, headers=auth["c"]).status_code == 403
    assert [row["id"] for row in client.get(advisor_profile, headers=auth["a"]).json()] == [first]
    assert [row["id"] for row in client.get(advisor_profile, headers=auth["b"]).json()] == [second]
    assert client.patch("/api/v1/auth/profile", headers=auth["a"], json={"display_name": "A", "showroom_id": second}).status_code == 422

    request = {"kind": "consultation", "name": "Khách", "phone": "0901234567", "showroom_id": first,
               "request_id": str(uuid4())}
    res = client.post(f"{root}/customer/me/bookings", headers=auth["c"], json=request)
    assert res.status_code == 201 and res.json()["advisor_name"] == "a"
    assert repo.get_customer(customer_id)["showroom_id"] == first
    detail = client.get(first_path, headers=auth["m"]).json()
    assert detail["customer_total"] == 1 and detail["staff"][0]["showroom_customers"] == 1
    assert [(row["id"], row["name"], row["advisor_id"], row["showroom_id"]) for row in detail["customers"]] == [
        (customer_id, "Test customer", "a", first),
    ]
    assert client.get(first_path, params={"q": "unmatched"}, headers=auth["m"]).json()["customer_filtered_total"] == 0
    available = client.get(f"{root}/customer/me/showrooms/{first}/advisors", headers=auth["c"]).json()
    assert available["advisors"][0]["active_customers"] == 1

    start = datetime.now(UTC) + timedelta(days=1)
    task = SalesAgendaService(repo).create("a", {"title": "Lịch hiện có", "item_type": "appointment",
        "location": "Showroom Đông", "starts_at": start, "ends_at": start + timedelta(minutes=30)}, conversation_id=cid)
    assert client.put(first_path, headers=auth["m"], json=primary | {"status": "inactive"}).status_code == 409
    SalesAgendaService(repo).edit("a", task["id"], {"status": "cancelled"})
    assert client.put(first_path, headers=auth["m"], json=primary | {"status": "inactive"}).status_code == 200
    assert client.get(advisor_profile, headers=auth["a"]).json()[0]["status"] == "inactive"
    assert [room["id"] for room in client.get(f"{root}/customer/me/showrooms", headers=auth["c"]).json()] == [second]
    assert client.put(first_path, headers=auth["m"], json=primary | {"status": "inactive", "advisor_ids": []}).status_code == 200
    assert client.get(advisor_profile, headers=auth["a"]).json() == []
    assert client.delete(first_path, headers=auth["m"]).status_code == 409
    queue = client.get(f"{root}/manager/assignment-overview", headers=auth["m"]).json()["queue"]
    waiting, = queue
    assert waiting["customer_id"] == customer_id and waiting["reason"] == "owner_unavailable"
    assert client.get(f"{root}/customer/me/portal", headers=auth["c"]).json()["assignment_pending"] is True
    move = f"{root}/manager/assignment-queue/{customer_id}/showroom"
    assert client.patch(move, headers=auth["a"], json={"showroom_id": second}).status_code == 403
    assert client.patch(move, headers=auth["m"], json={"showroom_id": first}).status_code == 422
    assert client.patch(move, headers=auth["m"], json={"showroom_id": second}).status_code == 204
    assign = f"{root}/manager/assignment-queue/{customer_id}/assign"
    assert client.post(assign, headers=auth["m"], json={"advisor_id": "b"}).status_code == 200
    with repo.engine.connect() as conn:
        assert conn.execute(repo.tasks.select().where(repo.tasks.c.id == task["id"])).one().status == "cancelled"
    assert repo.get_customer(customer_id)["showroom_id"] == second
    assert client.get(f"{root}/customer/me/portal", headers=auth["c"]).json()["assignment_pending"] is False
    assert client.get(f"/api/v1/live/chat/{cid}", headers=auth["b"]).status_code == 200
    assert client.get(f"/api/v1/live/chat/{cid}", headers=auth["a"]).status_code == 404
    assert any(item.notification_type == "advisor_changed" for item in repo.list_notifications("c"))
    assert client.delete(first_path, headers=auth["m"]).status_code == 409

    unused = client.post(management, headers=auth["m"], json=primary | {
        "name": "Showroom nháp", "advisor_ids": [], "status": "inactive"}).json()["id"]
    unused_data = primary | {"name": "Showroom nháp", "advisor_ids": []}
    assert client.put(f"{management}/{unused}", headers=auth["m"], json=unused_data).status_code == 200
    assert client.get(f"{management}/{unused}", headers=auth["m"]).json()["showroom"]["status"] == "active"
    assert client.put(f"{management}/{unused}", headers=auth["m"], json=unused_data | {"status": "inactive"}).status_code == 200
    assert client.delete(f"{management}/{unused}", headers=auth["m"]).status_code == 204
    assert client.get(f"{management}/{unused}", headers=auth["m"]).status_code == 404


def test_manager_can_review_qualifications_and_queue_only_once(live):
    from sqlalchemy import text

    from backend.app.services.public_lead_routing import LeadAssignment

    client, auth, repo, _, _, customer_id, _ = live
    showroom = LeadAssignment(repo).save_showroom(None, {"name": "Kiểm thử", "address": "Địa chỉ",
        "status": "active", "advisor_ids": ["a", "b"]}, ["a", "b"])
    with repo.engine.begin() as conn:
        conn.execute(repo.customers.update().where(repo.customers.c.id == customer_id).values(showroom_id=showroom["id"]))
        conn.execute(text("INSERT INTO password_change_required (user_id) VALUES ('a')"))
    root = "/api/v1/sales-copilot"
    roster = client.get(f"{root}/customer/me/showrooms/{showroom['id']}/advisors", headers=auth["c"]).json()
    assert {row["id"]: row["selectable"] for row in roster["advisors"]} == {"a": False, "b": True}
    url = f"{root}/manager/showrooms/{showroom['id']}/review-assignment"
    assert client.post(url, headers=auth["m"]).json() == {"queued": 1}
    assert client.post(url, headers=auth["m"]).json() == {"queued": 0}
    assert repo.get_customer(customer_id)["advisor_id"] == "a"


def test_advisor_lifecycle_revokes_sessions_and_preserves_history(live):
    client, auth, repo, _, _, customer, _ = live
    path = "/api/v1/auth/advisors"
    assert client.get(path, headers=auth["a"]).status_code == 403
    assert client.patch(f"{path}/b/status", headers=auth["a"], json={"active": False}).status_code == 403
    assert client.patch(f"{path}/a/status", headers=auth["m"], json={"active": False}).status_code == 409
    assert client.patch(f"{path}/m/status", headers=auth["m"], json={"active": False}).status_code == 404
    assert client.patch(f"{path}/b/status", headers=auth["m"], json={"active": "false"}).status_code == 422
    notice = repo.create_notification("b", "manager_notice", "Training follow-up", "")
    assert client.patch(f"{path}/b/status", headers=auth["m"], json={"active": False}).status_code == 204
    assert client.get("/api/v1/auth/me", headers=auth["b"]).status_code == 401
    assert client.post("/api/v1/auth/login", json={"username": "user-b", "password": PASSWORD}).status_code == 401
    listing = client.get(path, headers=auth["m"]).json()
    assert next(row for row in listing if row["user_id"] == "b")["active"] is False
    assert all("password_hash" not in row and "password_salt" not in row for row in listing)
    assert client.patch(f"{path}/b/status", headers=auth["m"], json={"active": True}).status_code == 204
    assert client.get("/api/v1/auth/me", headers=auth["b"]).status_code == 401
    assert client.post("/api/v1/auth/login", json={"username": "user-b", "password": PASSWORD}).status_code == 200
    assert repo.list_notifications("b")[0].id == notice.id
    assert repo.get_customer(customer) is not None
    with repo.engine.connect() as conn:
        assert conn.exec_driver_sql(
            "SELECT COUNT(*) FROM sales_audit_logs WHERE action = 'ADVISOR_STATUS_CHANGED'"
        ).scalar_one() == 2


def test_notification_dismissal_preserves_idempotency_and_is_owner_scoped(live):
    client, auth, repo, *_ = live
    base = "/api/v1/sales-copilot/notifications"
    first = repo.announce("a", "Thông báo QA", "Nội dung", "qa-notice-key")
    second = repo.create_notification("a", "manager_notice", "Thông báo khác", "")
    assert client.delete(f"{base}/{first.id}", headers=auth["b"]).status_code == 404
    assert client.patch(f"{base}/{first.id}/unread", headers=auth["b"]).status_code == 404
    assert client.patch(f"{base}/{first.id}/read", headers=auth["a"]).status_code == 200
    assert client.patch(f"{base}/{first.id}/unread", headers=auth["a"]).status_code == 204
    assert client.get(f"{base}/unread-count", headers=auth["a"]).json() == {"count": 2}
    assert client.patch(f"{base}/{first.id}/read", headers=auth["a"]).status_code == 200
    assert client.delete(f"{base}/read", headers=auth["b"]).status_code == 204
    assert client.delete(f"{base}/read", headers=auth["a"]).status_code == 204
    assert [item["id"] for item in client.get(base, headers=auth["a"]).json()] == [second.id]
    assert repo.announce("a", first.title, first.body, first.id).id == first.id
    assert client.delete(f"{base}/{second.id}", headers=auth["a"]).status_code == 204
    assert client.delete(f"{base}/{second.id}", headers=auth["a"]).status_code == 204
    assert client.get(base, headers=auth["a"]).json() == []
    assert client.get(f"{base}/unread-count", headers=auth["a"]).json() == {"count": 0}


def test_notification_schema_upgrade_keeps_legacy_notifications(tmp_path):
    url = f"sqlite:///{tmp_path / 'before-dismissal.sqlite'}"
    old = SQLSalesCopilotRepository(url)
    notice = old.create_notification("advisor", "manager_notice", "Legacy", "From an earlier version")
    with old.engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE copilot_notifications DROP COLUMN dismissed_at")
    old.engine.dispose()

    upgraded = SQLSalesCopilotRepository(url)
    assert upgraded.list_notifications("advisor")[0].id == notice.id
    assert upgraded.dismiss_notifications("advisor", notice.id)
    reopened = SQLSalesCopilotRepository(url)
    assert reopened.list_notifications("advisor") == []
    with reopened.engine.connect() as conn:
        row = conn.execute(reopened.notifications.select().where(reopened.notifications.c.id == notice.id)).one()
        assert row.title == "Legacy" and row.dismissed_at is not None


def test_showroom_manager_scope_is_checked_on_reads_and_writes(live):
    from backend.app.services.public_lead_routing import LeadAssignment

    client, auth, repo, _, conversation, customer, _ = live
    routing = LeadAssignment(repo)
    room = routing.save_showroom(None, {"name": "A", "address": "A", "advisor_ids": ["a"]}, ["a"])["id"]
    other = routing.save_showroom(None, {"name": "B", "address": "B", "advisor_ids": ["b"]}, ["b"])["id"]
    other_customer = repo.create_customer("Outside showroom", "b", showroom_id=other)
    base = "/api/v1/sales-copilot"
    scope = f"{base}/showroom-manager"
    accounts = "/api/v1/auth/showroom-managers"
    credentials = {"username": "scoped-manager", "password": PASSWORD}
    payload = credentials | {"display_name": "Quản lý A", "showroom_ids": [room]}

    assert client.post(accounts, headers=auth["a"], json=payload).status_code == 403
    created = client.post(accounts, headers=auth["m"], json=payload)
    assert created.status_code == 201, created.text
    manager_id = created.json()["user_id"]
    assert created.json()["role"] == "showroom_manager"
    assert client.post("/api/v1/auth/login", json=credentials).json()["must_change_password"]
    assert client.get(f"{scope}/showrooms").status_code == 403

    password = "replacement-qa-pass-2026"
    assert client.post("/api/v1/auth/change-password", json={
        "current_password": PASSWORD, "new_password": password,
    }).status_code == 204
    assert client.post("/api/v1/auth/login", json=credentials | {"password": password}).status_code == 200
    assert [row["id"] for row in client.get(f"{scope}/showrooms").json()] == [room]
    assert [row["id"] for row in client.get(f"{scope}/showrooms/{room}/customers").json()["items"]] == [customer]
    assert client.get(f"{scope}/showrooms/{other}/customers").status_code == 404
    assert client.get(f"{base}/manager/customers").status_code == 403
    assert client.get("/api/v1/live/manager-summary").status_code == 403
    assert client.get(f"/api/v1/live/chat/{conversation}").status_code == 404
    assert client.patch(f"{scope}/customers/{other_customer}", json={"name": "Hidden"}).status_code == 404
    assert client.patch(f"{scope}/customers/{customer}", json={"name": "Liên hệ mới"}).status_code == 204
    assert repo.get_customer(customer)["name"] == "Liên hệ mới"
    contact = {"name": "Khách mới", "phone": "090 412 3456", "showroom_id": room, "advisor_id": "a"}
    assert client.post(f"{scope}/customers", json=contact | {"showroom_id": other}).status_code == 404
    assert client.post(f"{scope}/customers", json=contact).status_code == 201
    assert client.post(f"{scope}/customers", json=contact | {"phone": "+84 904 123 456"}).status_code == 409

    scope_update = f"{accounts}/{manager_id}/scope"
    assert client.put(scope_update, json={"showroom_ids": [other]}).status_code == 403
    assert client.put(scope_update, headers=auth["m"], json={"showroom_ids": [other]}).status_code == 204
    assert client.get(f"{scope}/showrooms/{room}/customers").status_code == 404
    assert client.patch(f"{scope}/customers/{customer}", json={"name": "Old scope"}).status_code == 404
    assert [row["id"] for row in client.get(f"{scope}/showrooms/{other}/customers").json()["items"]] == [other_customer]
    assert client.put(scope_update, headers=auth["m"], json={"showroom_ids": []}).status_code == 204
    assert client.get(f"{scope}/showrooms").json() == []


def test_notification_preferences_apply_only_to_future_notifications_for_current_user(live):
    client, auth, repo, *_ = live
    path = "/api/v1/sales-copilot/notification-preferences"
    existing = repo.announce("a", "Existing notice", "Hello", "existing-pref")
    assert client.put(f"{path}/manager_notice", headers=auth["a"], json={"enabled": False}).status_code == 204
    assert client.put(f"{path}/manager_notice", headers=auth["a"], json={"enabled": "false"}).status_code == 422
    assert client.put(f"{path}/unknown", headers=auth["a"], json={"enabled": False}).status_code == 422
    assert client.get(path, headers=auth["b"]).json() == {"muted": []}
    assert client.get(path, headers=auth["a"]).json() == {"muted": ["manager_notice"]}

    muted = repo.announce("a", "Muted notice", "Quiet", "muted-pref")
    repo.announce("b", "Different recipient", "Hello", "other-pref")
    appointment = repo.create_notification("a", "appointment", "Appointment", "")
    assert {item.id for item in repo.list_notifications("a")} == {existing.id, appointment.id}
    assert len(repo.list_notifications("b")) == 1
    assert client.put(f"{path}/manager_notice", headers=auth["a"], json={"enabled": True}).status_code == 204
    assert repo.announce("a", "Muted notice", "Quiet", "muted-pref").id == muted.id
    enabled = repo.announce("a", "Enabled notice", "Hello", "enabled-pref")
    assert {item.id for item in repo.list_notifications("a")} == {existing.id, appointment.id, enabled.id}
