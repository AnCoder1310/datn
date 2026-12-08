"""End-to-end: showroom -> advisor -> membership -> customer -> manager views."""

import asyncio
from uuid import uuid4

from backend.app.integrations.sales_copilot_repository import UNASSIGNED_ADVISOR
from backend.app.models.sales_copilot import LeadStage, LeadStatus
from backend.app.services.public_lead_routing import LeadAssignment
from tests.test_api.test_live import PASSWORD, live  # noqa: F401  (fixture)

ROOT = "/api/v1/sales-copilot"
NEW_PASSWORD = "Doi-mat-khau-2026!"


def test_customer_catalog_reads_prices_and_specs_from_knowledge(live):  # noqa: F811
    client, auth, *_ = live
    path = f"{ROOT}/customer/me/vehicles"
    assert client.get(path, headers=auth["a"]).status_code == 403
    result = client.get(path, headers=auth["c"])
    assert result.status_code == 200
    rows = {item["model"]: item for item in result.json()}
    assert set(rows) == {"VF 3", "VF 5", "VF 6", "VF 7", "VF 8", "VF 9", "VF Wild"}
    assert rows["VF 9"]["seats"] == 7
    assert rows["VF 9"]["list_price_vnd"] == 1_348_000_000
    assert rows["VF 8"]["list_price_vnd"] == 899_000_000
    assert rows["VF 8"]["range_km"] == 500
    assert rows["VF 5"]["specs"]["battery"]
    assert rows["VF 9"]["variants"][0]["price_vnd"] == rows["VF 9"]["list_price_vnd"]


def login(client, username, password):
    res = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return {"Cookie": "; ".join(f"{k}={v}" for k, v in res.cookies.items())}


def new_customer(client, key):
    auth = client.app.state.auth_service
    from backend.app.models.auth import UserRole
    asyncio.run(auth.seed_user(user_id=key, username=f"user-{key}", display_name=f"Khách {key}",
                               role=UserRole.CUSTOMER, password=PASSWORD))
    return login(client, f"user-{key}", PASSWORD)


def test_customer_withdrawal_clears_waiting_intake_only_for_request_owner(live):  # noqa: F811
    client, auth, repo, *_ = live
    room = client.post(f"{ROOT}/manager/showrooms", headers=auth["m"], json={
        "name": "Showroom chờ", "address": "Địa chỉ QA",
    }).json()["id"]
    shopper = new_customer(client, "khach-rut")
    portal = f"{ROOT}/customer/me"
    sent = client.post(f"{portal}/bookings", headers=shopper, json={
        "kind": "test_drive", "model": "VF 5", "name": "Khách QA", "phone": "0912345678",
        "showroom_id": room, "request_id": str(uuid4()),
    })
    assert sent.status_code == 201, sent.text
    assert sent.json()["assignment_status"] == "waiting"
    before = client.get(f"{portal}/portal", headers=shopper).json()
    assert before["assignment_pending"]
    path = f"{portal}/requests/{before['requests'][0]['id']}"
    assert client.delete(path, headers=auth["c"]).status_code == 404
    assert client.delete(path, headers=shopper).status_code == 204
    after = client.get(f"{portal}/portal", headers=shopper).json()
    assert not after["assignment_pending"]
    assert after["requests"][0]["status"] == "withdrawn"
    assert repo.customer_for_auth_user("khach-rut") is not None


def test_showroom_advisor_customer_flow(live):  # noqa: F811
    client, auth, repo, *_ = live
    management = f"{ROOT}/manager/showrooms"

    # 1. Showroom CRUD + permissions
    assert client.post(management, headers=auth["a"], json={"name": "X", "address": "Y"}).status_code == 403
    room = client.post(management, headers=auth["m"], json={"name": "Showroom Vinh", "address": "Vinh",
                                                             "city": "Nghệ An", "advisor_ids": []}).json()["id"]
    paused = client.post(management, headers=auth["m"], json={"name": "Showroom Tạm dừng", "address": "Huế",
                                                               "status": "inactive", "advisor_ids": []}).json()["id"]

    # 2. Create advisor directly into a showroom (manager only, active showroom only, nothing created on reject)
    body = {"username": "tvv.moi", "display_name": "TVV Mới", "password": PASSWORD}
    assert client.post("/api/v1/auth/advisors", headers=auth["a"], json=body | {"showroom_ids": [room]}).status_code == 403
    assert client.post("/api/v1/auth/advisors", headers=auth["m"], json=body | {"showroom_ids": [paused]}).status_code == 422
    assert client.post("/api/v1/auth/advisors", headers=auth["m"], json=body | {"showroom_ids": ["missing"]}).status_code == 422
    created = client.post("/api/v1/auth/advisors", headers=auth["m"], json=body | {"showroom_ids": [room]})
    assert created.status_code == 201, created.text
    advisor_id = created.json()["user_id"]
    rooms = {row["id"]: row for row in client.get(management, headers=auth["m"]).json()}
    assert rooms[room]["advisor_ids"] == [advisor_id]
    detail = client.get(f"{management}/{room}", headers=auth["m"]).json()
    assert [row["id"] for row in detail["staff"]] == [advisor_id]
    assert detail["staff"][0]["qualified"] is False  # must change password first
    overview = client.get(f"{ROOT}/manager/assignment-overview", headers=auth["m"]).json()
    assert next(a for a in overview["advisors"] if a["id"] == advisor_id)["showrooms"] == ["Showroom Vinh"]

    # 3. Customer sees the showroom's active advisors (new one listed but not yet selectable)
    shopper = new_customer(client, "khach1")
    roster = client.get(f"{ROOT}/customer/me/showrooms/{room}/advisors", headers=shopper).json()
    assert [(a["id"], a["selectable"]) for a in roster["advisors"]] == [(advisor_id, False)]
    assert roster["advisors"][0]["reason"] == "Chưa hoàn tất thiết lập tài khoản"
    listed = client.get(f"{ROOT}/customer/me/showrooms", headers=shopper).json()
    assert [(r["id"], r["accepting"]) for r in listed] == [(room, False)]

    # After first-login password change the advisor becomes eligible and visible to customers
    advisor_auth = login(client, "tvv.moi", PASSWORD)
    assert client.post("/api/v1/auth/change-password", headers=advisor_auth,
                       json={"current_password": PASSWORD, "new_password": NEW_PASSWORD}).status_code == 204
    listed = client.get(f"{ROOT}/customer/me/showrooms", headers=shopper).json()
    assert [(r["id"], r["accepting"]) for r in listed] == [(room, True)]
    roster = client.get(f"{ROOT}/customer/me/showrooms/{room}/advisors", headers=shopper).json()
    assert roster["advisors"][0]["selectable"] is True
    assert roster["advisors"][0]["online"] is False
    assert roster["advisors"][0]["reason"] is None

    # 4. Customer request choosing that advisor -> correct customer/advisor/showroom relation
    res = client.post(f"{ROOT}/customer/me/bookings", headers=shopper, json={
        "kind": "consultation", "name": "Nguyễn Văn Khách", "phone": "0912345678", "showroom_id": room,
        "advisor_id": advisor_id, "request_id": str(uuid4())})
    assert res.status_code == 201, res.text
    assert res.json()["assignment_status"] == "assigned" and res.json()["advisor_name"] == "TVV Mới"
    saved = repo.customer_for_auth_user("khach1")
    assert (saved["advisor_id"], saved["showroom_id"]) == (advisor_id, room)

    # 5. Manager showroom page lists the customer; search + pagination work
    detail = client.get(f"{management}/{room}", headers=auth["m"]).json()
    assert detail["customer_total"] == 1 and detail["customers"][0]["id"] == saved["id"]
    assert detail["staff"][0]["showroom_customers"] == 1
    assert client.get(f"{management}/{room}", params={"q": "nguyen"}, headers=auth["m"]).json()["customer_filtered_total"] == 1
    assert client.get(f"{management}/{room}", params={"q": "Nguyễn"}, headers=auth["m"]).json()["customer_filtered_total"] == 1
    assert client.get(f"{management}/{room}", params={"q": "TVV"}, headers=auth["m"]).json()["customer_filtered_total"] == 1
    assert client.get(f"{management}/{room}", params={"q": "không-có"}, headers=auth["m"]).json()["customers"] == []
    assert client.get(f"{management}/{room}", params={"page": 9, "page_size": 1}, headers=auth["m"]).json()["customer_page"] == 1
    assert client.get(f"{management}/{room}", headers=auth["a"]).status_code == 403

    # 6. Customers created without an explicit showroom inherit their advisor's showroom
    other = repo.create_customer("Khách tạo từ CRM", advisor_id)
    assert repo.get_customer(other)["showroom_id"] == room

    # 7. Manual transfer keeps the relation consistent
    client.put(f"{management}/{room}", headers=auth["m"], json={"name": "Showroom Vinh", "address": "Vinh",
                                                                "city": "Nghệ An", "advisor_ids": [advisor_id, "b"]})
    moved = client.post(f"{ROOT}/customers/{other}/transfer", headers=auth["m"],
                        json={"advisor_id": "b", "reason": "test"})
    assert moved.status_code == 200, moved.text
    assert (repo.get_customer(other)["advisor_id"], repo.get_customer(other)["showroom_id"]) == ("b", room)

    # 8. Waiting queue filtered by showroom
    queue = client.get(f"{ROOT}/manager/assignment-overview", params={"showroom_id": room}, headers=auth["m"]).json()
    assert queue["queue_total"] == 0


def test_legacy_customers_without_showroom_are_repaired_on_membership_change(live):  # noqa: F811
    client, auth, repo, *_ = live
    existing = repo.customer_for_auth_user("c")
    assert existing["showroom_id"] is None
    legacy = repo.create_customer("Khách cũ", "b")  # b has no showroom yet -> stays unlinked
    room = client.post(f"{ROOT}/manager/showrooms", headers=auth["m"], json={
        "name": "Showroom A", "address": "A", "advisor_ids": ["a"]}).json()["id"]
    linked = client.get(f"{ROOT}/manager/showrooms/{room}", headers=auth["m"]).json()["customers"]
    assert [row["id"] for row in linked] == [existing["id"]]
    assert repo.get_customer(existing["id"])["showroom_id"] == room
    assert repo.get_customer(legacy)["showroom_id"] is None


def test_advisor_registration_rolls_back_memberships_when_account_conflicts(live):  # noqa: F811
    client, auth, _, *_ = live
    path = f"{ROOT}/manager/showrooms"
    room = client.post(path, headers=auth["m"], json={"name": "Vinh", "address": "Vinh"}).json()["id"]
    result = client.post("/api/v1/auth/advisors", headers=auth["m"], json={
        "username": "user-a", "display_name": "Duplicate", "password": PASSWORD, "showroom_ids": [room],
    })
    assert result.status_code == 409
    assert client.get(f"{path}/{room}", headers=auth["m"]).json()["staff"] == []


def test_manager_directory_includes_waiting_closed_and_crm_created_customers(live):  # noqa: F811
    client, auth, repo, *_ = live
    rooms, directory = f"{ROOT}/manager/showrooms", f"{ROOT}/manager/customers"
    room = client.post(rooms, headers=auth["m"], json={
        "name": "VinFast Vinh", "address": "Nghệ An", "advisor_ids": ["a"],
    }).json()["id"]
    pending_room = client.post(rooms, headers=auth["m"], json={
        "name": "Showroom phụ", "address": "Nghệ An", "advisor_ids": ["b"],
    }).json()["id"]
    payload = {"name": "Đỗ Nguyễn", "phone": "0900000001", "advisor_id": "a", "showroom_id": room}
    assert client.get(directory, headers=auth["a"]).status_code == 403
    assert client.post(directory, headers=auth["c"], json=payload).status_code == 403
    assert client.post(directory, headers=auth["m"], json=payload | {"showroom_id": pending_room}).status_code == 422
    created = client.post(directory, headers=auth["m"], json=payload)
    assert created.status_code == 201, created.text
    stored = created.json()
    assert repo.get_customer(stored["id"])["showroom_id"] == room
    assert repo.get_customer(stored["id"])["advisor_id"] == "a"
    assert client.get(f"{ROOT}/conversations/{stored['conversation_id']}", headers=auth["a"]).status_code == 200
    assert client.get(f"{ROOT}/conversations/{stored['conversation_id']}", headers=auth["b"]).status_code == 404
    repo.save_lead_score(LeadStatus(customer_id=stored["id"], stage=LeadStage.WON))
    result = client.get(f"{rooms}/{room}", headers=auth["m"], params={"q": "do nguyen"}).json()
    assert [row["id"] for row in result["customers"]] == [stored["id"]]
    assert result["staff"][0]["showroom_customers"] == 1  # closed customers do not consume intake load

    with repo.engine.begin() as conn:
        waiting = repo.create_customer("Khách chờ", UNASSIGNED_ADVISOR, connection=conn)
        LeadAssignment(repo).enqueue(conn, waiting, pending_room, "showroom_unavailable", [])
    result = client.get(directory, headers=auth["m"], params={"showroom_id": pending_room}).json()
    assert [(row["id"], row["waiting"], row["showroom_id"]) for row in result["items"]] == [(waiting, True, pending_room)]
    result = client.get(directory, headers=auth["m"], params={"advisor_id": "a", "page": 2, "page_size": 1}).json()
    assert result["total_items"] == 2 and result["page"] == 2 and len(result["items"]) == 1
    assert client.get(directory, headers=auth["m"], params={"q": payload["phone"]}).json()["items"][0]["id"] == stored["id"]
    contact_path = f"{directory}/{stored['id']}"
    changes = {"name": "Khách đổi thông tin", "phone": "0900000008"}
    assert client.patch(contact_path, headers=auth["a"], json=changes).status_code == 403
    assert client.patch(contact_path, headers=auth["m"], json=changes | {"advisor_id": "b"}).status_code == 422
    assert client.patch(contact_path, headers=auth["m"], json=changes).status_code == 204
    saved = repo.get_customer(stored["id"])
    assert (saved["name"], saved["phone"], saved["advisor_id"], saved["showroom_id"]) == (
        changes["name"], changes["phone"], "a", room,
    )
    options = f"{contact_path}/transfer-options"
    assert client.get(options, headers=auth["a"]).status_code == 403
    assert client.get(options, headers=auth["m"]).json() == []  # b works at another showroom
    assert client.get(f"{directory}/{waiting}/transfer-options", headers=auth["m"]).status_code == 409
    assert client.put(f"{rooms}/{room}", headers=auth["m"], json={
        "name": "VinFast Vinh", "address": "Nghệ An", "advisor_ids": ["a", "b"],
    }).status_code == 200
    assert client.get(options, headers=auth["m"]).json() == [{"id": "b", "name": "b"}]
    assert client.post(f"{ROOT}/customers/{stored['id']}/transfer", headers=auth["m"], json={
        "advisor_id": "b", "expected_advisor_id": "a", "reason": "Điều phối khách tại showroom",
    }).status_code == 200
    saved = repo.get_customer(stored["id"])
    assert (saved["advisor_id"], saved["showroom_id"]) == ("b", room)
