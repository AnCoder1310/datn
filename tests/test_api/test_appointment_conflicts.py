"""Booking and hold races against a real app and a temporary SQL database."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, time, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from backend.app.services.advisor_availability import TZ, check_suggested_appointments
from backend.app.services.public_lead_routing import LeadAssignment
from backend.app.services.sales_agenda_service import SalesAgendaService
from tests.test_api.test_live import live, live_application, new_portal_customer  # noqa: F401
from tests.test_sales_copilot.test_lead_assignment import crm  # noqa: F401

ROOT = "/api/v1/sales-copilot"
PORTAL = f"{ROOT}/customer/me"


@pytest.fixture
def schedule(live):  # noqa: F811
    return seed_schedule(live)


def seed_schedule(application):
    client, auth, repo, *_ = application
    room = LeadAssignment(repo).save_showroom(None, {
        "name": "VinFast Vinh", "address": "Vinh", "status": "active", "advisor_ids": ["a"],
    }, ["a"])["id"]
    day = datetime.now(TZ).date() + timedelta(days=1)
    start = datetime.combine(day, time(9), TZ)
    with repo.engine.begin() as conn:
        conn.execute(insert(repo.advisor_schedules).values(
            id="shift", advisor_id="a", showroom_id=room, weekday=day.weekday(),
            starts_at="09:00", ends_at="12:00",
        ))
    return client, auth, repo, room, start


def booking(room, start, *, kind="consultation", hold_id=None):
    return {
        "kind": kind, "name": "Khách kiểm thử", "phone": "0901234567", "showroom_id": room,
        "advisor_id": "a", "starts_at": start.isoformat(), "request_id": str(uuid4()),
        **({"model": "VF 5"} if kind == "test_drive" else {}),
        **({"hold_id": hold_id} if hold_id else {}),
    }


def assert_booking_race_has_one_winner(schedule):
    client, auth, repo, room, start = schedule
    customers = [(auth["c"], "consultation"), (new_portal_customer(client), "test_drive")]
    barrier = Barrier(2)

    def submit(args):
        headers, kind = args
        barrier.wait(timeout=5)
        return client.post(f"{PORTAL}/bookings", headers=headers, json=booking(room, start, kind=kind))

    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(submit, customers))
    assert sorted(result.status_code for result in responses) == [201, 409]
    failed = next(result for result in responses if result.status_code == 409).json()["detail"]
    assert failed["code"] == "appointment_conflict"
    assert datetime.fromisoformat(failed["alternatives"][0]["starts_at"]) == start + timedelta(minutes=30)
    with repo.engine.connect() as conn:
        assert len(repo.appointment_blocks(conn, "a", start, start + timedelta(minutes=30))) == 1


def test_two_customers_same_advisor_same_time_only_one_booking(schedule):
    assert_booking_race_has_one_winner(schedule)


def test_postgres_booking_race():
    url = os.getenv("VINFAST_TEST_APPLICATION_DATABASE_URL")
    if not url:
        pytest.skip("Supply an empty disposable PostgreSQL database for the application fixture.")
    with live_application(url) as application:
        assert_booking_race_has_one_winner(seed_schedule(application))


def test_hold_blocks_other_customer_and_advisor_then_expires_or_releases(schedule):
    client, auth, repo, room, start = schedule
    other = new_portal_customer(client)
    hold_url = f"{PORTAL}/appointment-holds"
    slot = {"showroom_id": room, "starts_at": start.isoformat(), "advisor_id": "a"}
    reservation = client.post(hold_url, json=slot, headers=auth["c"])
    assert reservation.status_code == 201, reservation.text
    held = reservation.json()["id"]
    assert client.delete(f"{hold_url}/{held}", headers=other).status_code == 204
    denied = client.post(hold_url, json=slot, headers=other)
    assert denied.status_code == 409 and denied.json()["detail"]["alternatives"]
    assert client.post(f"{PORTAL}/bookings", headers=other, json=booking(room, start, hold_id=held)).status_code == 409
    new_start = start + timedelta(minutes=15)
    payload = {"item_type": "appointment", "title": "Lái thử", "location": "VinFast Vinh",
               "starts_at": new_start.isoformat(), "ends_at": (new_start + timedelta(minutes=30)).isoformat()}
    denied = client.post(f"{ROOT}/tasks", headers=auth["a"], json=payload)
    assert denied.status_code == 409 and denied.json()["detail"]["alternatives"]
    queried = client.get(f"{PORTAL}/slots", headers=other, params={"showroom_id": room, "day": start.date().isoformat()})
    assert start not in [datetime.fromisoformat(value) for value in queried.json()["slots"]]

    holds = repo.appointment_holds
    with repo.engine.begin() as conn:
        conn.execute(update(holds).where(holds.c.id == held).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    expired = client.post(f"{PORTAL}/bookings", headers=auth["c"], json=booking(room, start, hold_id=held))
    assert expired.status_code == 409 and "hết hạn" in expired.json()["detail"]["message"]
    replacement = client.post(hold_url, json=slot, headers=other)
    assert replacement.status_code == 201
    assert client.delete(f"{hold_url}/{replacement.json()['id']}", headers=other).status_code == 204
    assert client.post(f"{ROOT}/tasks", headers=auth["a"], json=payload).status_code == 201


def test_failed_reschedule_keeps_old_time_and_cancellation_reopens_new_time(schedule):
    client, auth, repo, room, start = schedule
    other = new_portal_customer(client)
    original_result = client.post(f"{PORTAL}/bookings", headers=auth["c"], json=booking(room, start))
    assert original_result.status_code == 201
    original = original_result.json()["appointment"]
    moved = start + timedelta(hours=1)
    second_request = booking(room, moved, kind="test_drive")
    second = client.post(f"{PORTAL}/bookings", headers=other, json=second_request).json()["appointment"]
    url = f"{PORTAL}/bookings/{original['id']}"
    destination = {"showroom_id": room, "starts_at": moved.isoformat()}
    rejected = client.patch(url, headers=auth["c"], json=destination)
    assert rejected.status_code == 409
    agenda = SalesAgendaService(repo)
    assert agenda.get("a", original["id"])["starts_at"] == original["starts_at"]
    holds_url = f"{PORTAL}/appointment-holds"
    unchanged = client.post(holds_url, headers=auth["c"], json={
        "showroom_id": room, "starts_at": start.isoformat(), "task_id": original["id"],
    })
    assert unchanged.status_code == 201
    assert client.delete(f"{holds_url}/{unchanged.json()['id']}", headers=auth["c"]).status_code == 204
    assert client.delete(f"{PORTAL}/bookings/{second['id']}", headers=other).status_code == 204
    assert client.post(f"{PORTAL}/bookings", headers=other, json=second_request).status_code == 409
    hold = client.post(holds_url, headers=auth["c"], json=destination | {"task_id": original["id"]})
    assert hold.status_code == 201
    assert client.post(f"{PORTAL}/bookings", headers=other, json=booking(room, start)).status_code == 409
    changed = client.patch(url, headers=auth["c"], json=destination | {"hold_id": hold.json()["id"]})
    assert changed.status_code == 200, changed.text
    assert datetime.fromisoformat(changed.json()["starts_at"]) == moved
    assert client.post(f"{PORTAL}/bookings", headers=other, json=booking(room, start)).status_code == 201


def test_database_blocks_cross_type_overlap_and_unchecked_confirmation(schedule):
    _, _, repo, _, start = schedule
    values = {"title": "Tư vấn", "location": "VinFast Vinh", "item_type": "appointment",
              "starts_at": start, "ends_at": start + timedelta(minutes=45)}
    current = SalesAgendaService(repo).create("a", values, task_type="customer_consultation")
    t = repo.tasks
    with repo.engine.begin() as conn:
        original = dict(conn.execute(select(t).where(t.c.id == current["id"])).mappings().one())
    row = original | {"id": "manual-db-write", "task_type": "test_drive",
                      "starts_at": (start + timedelta(minutes=15)).astimezone(UTC)}
    with pytest.raises(IntegrityError, match="sales_appointment_overlap"), repo.engine.begin() as conn:
        conn.execute(insert(t).values(**row))
    with repo.engine.begin() as conn:
        conn.execute(insert(t).values(**(row | {"status": "needs_review"})))
    with pytest.raises(IntegrityError, match="sales_appointment_overlap"), repo.engine.begin() as conn:
        conn.execute(update(t).where(t.c.id == row["id"]).values(status="pending"))

    result = check_suggested_appointments(repo, "a", [{
        "item_type": "appointment", "starts_at": start.isoformat(), "ends_at": (start + timedelta(minutes=30)).isoformat(),
    }])[0]
    assert result["starts_at"] is None and result["schedule_notice"]
    assert result["alternatives"]
    assert all(datetime.fromisoformat(option["starts_at"]) >= start + timedelta(minutes=45) for option in result["alternatives"])


def test_advisor_and_portal_respect_shifts_leave_and_half_open_intervals(schedule):
    client, auth, repo, room, start = schedule
    leave_start = start + timedelta(minutes=30)
    with repo.engine.begin() as conn:
        conn.execute(insert(repo.advisor_leaves).values(id="leave", advisor_id="a",
            starts_at=leave_start.astimezone(UTC), ends_at=(leave_start + timedelta(minutes=30)).astimezone(UTC)))

    def params(at):
        return {"starts_at": at.isoformat(), "ends_at": (at + timedelta(minutes=30)).isoformat()}

    check = f"{ROOT}/appointments/check"
    for invalid in (start - timedelta(minutes=30), leave_start):
        denied = client.get(check, headers=auth["a"], params=params(invalid))
        assert denied.status_code == 409 and denied.json()["detail"]["alternatives"]
    assert client.get(check, headers=auth["a"], params=params(start)).status_code == 204
    listed = client.get(f"{PORTAL}/slots", headers=auth["c"], params={"showroom_id": room, "day": start.date().isoformat()})
    slots = [datetime.fromisoformat(value) for value in listed.json()["slots"]]
    assert start in slots and leave_start not in slots and leave_start + timedelta(minutes=30) in slots


def test_direct_database_writers_cannot_race_appointment_and_hold(crm):  # noqa: F811
    repo, routing = crm
    room = routing.save_showroom(None, {"name": "Vinh", "address": "Nghệ An", "advisor_ids": ["a"]}, ["a"])["id"]
    now = datetime.now(UTC)
    start = now + timedelta(days=1)
    end = start + timedelta(minutes=30)
    barrier = Barrier(2)
    commands = (
        insert(repo.tasks).values(id="direct-apt", owner_sales_id="a", task_type="test_drive", title="Lái thử",
            description="", item_type="appointment", starts_at=start, ends_at=end, created_at=now, status="pending"),
        insert(repo.appointment_holds).values(id="direct-hold", advisor_id="a", auth_user_id="shopper", showroom_id=room,
            starts_at=start, ends_at=end, expires_at=now + timedelta(minutes=3)),
    )

    def write(command):
        try:
            with repo.engine.begin() as connection:
                # No application lock or overlap query. The database decides the winner.
                barrier.wait(timeout=5)
                connection.execute(command)
            return "accepted"
        except IntegrityError as exc:
            assert "sales_appointment_overlap" in str(exc.orig)
            return "blocked"

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(write, commands)) == ["accepted", "blocked"]
    with repo.engine.connect() as conn:
        assert len(repo.appointment_blocks(conn, "a", start, end)) == 1


def test_manager_schedule_writes_protect_commitments_and_record_changes(schedule):
    client, auth, repo, room, start = schedule
    manager = auth["m"]
    path = f"{ROOT}/manager/advisors/a/availability"
    shift = {"showroom_id": room, "weekday": start.weekday(), "starts_at": "09:00", "ends_at": "12:00"}
    block = {"starts_at": start.isoformat(), "ends_at": (start + timedelta(minutes=30)).isoformat(), "reason": "Nghỉ"}
    assert client.get(path, headers=auth["c"]).status_code == 403
    assert client.post(f"{path}/shifts", headers=auth["a"], json=shift).status_code == 403
    assert client.post(f"{path}/shifts", headers=manager, json=shift).status_code == 409
    assert client.post(f"{path}/shifts", headers=manager, json=shift | {"ends_at": "08:00"}).status_code == 422
    assert client.put(f"{ROOT}/manager/advisors/b/availability/shifts/shift", headers=manager, json=shift).status_code == 404

    reserve = client.post(f"{PORTAL}/appointment-holds", headers=auth["c"], json={
        "showroom_id": room, "advisor_id": "a", "starts_at": start.isoformat(),
    })
    assert reserve.status_code == 201, reserve.text
    assert client.delete(f"{path}/shifts/shift", headers=manager).status_code == 409
    assert client.post(f"{path}/blocks", json=block, headers=manager).status_code == 409
    showroom = f"{ROOT}/manager/showrooms/{room}"
    payload = {"name": "VinFast Vinh", "address": "Vinh", "advisor_ids": ["a"], "status": "inactive"}
    assert client.put(showroom, json=payload, headers=manager).status_code == 409
    assert client.post(f"{PORTAL}/bookings", headers=auth["c"], json=booking(
        room, start, hold_id=reserve.json()["id"],
    )).status_code == 201
    assert client.put(showroom, json=payload, headers=manager).status_code == 409
    assert client.put(f"{path}/shifts/shift", headers=manager, json=shift | {"starts_at": "09:30"}).status_code == 409

    later = block | {"starts_at": (start + timedelta(minutes=30)).isoformat(),
                     "ends_at": (start + timedelta(minutes=60)).isoformat()}
    result = client.post(f"{path}/blocks", headers=manager, json=later)
    assert result.status_code == 201, result.text
    block_id = result.json()["id"]
    assert client.post(f"{path}/blocks", json=later, headers=manager).status_code == 409
    slots = client.get(f"{PORTAL}/slots", headers=auth["c"],
                       params={"showroom_id": room, "day": str(start.date())}).json()["slots"]
    assert start + timedelta(minutes=30) not in {datetime.fromisoformat(slot) for slot in slots}
    assert client.delete(f"{path}/blocks/{block_id}", headers=manager).status_code == 204
    assert client.get(path, headers=manager).json()["blocks"] == []
    assert client.put(f"{path}/shifts/shift", headers=manager, json=shift | {"ends_at": "12:30"}).status_code == 200
    duplicate = client.post(f"{ROOT}/manager/showrooms", headers=manager, json=payload | {"name": "vinfast vinh"})
    assert duplicate.status_code == 409
    with repo.engine.connect() as conn:
        assert conn.exec_driver_sql(
            "SELECT COUNT(*) FROM sales_audit_logs WHERE action = 'ADVISOR_SCHEDULE_CHANGED'"
        ).scalar_one() == 3


def test_customer_account_status_respects_holds_and_keeps_booking_history(schedule):
    client, auth, repo, room, start = schedule
    customer_id = repo.customer_for_auth_user("c")["id"]
    url = f"{ROOT}/manager/customers/{customer_id}/account-status"
    inactive = {"active": False}
    assert client.patch(url, headers=auth["a"], json=inactive).status_code == 403
    assert client.patch(url, headers=auth["c"], json=inactive).status_code == 403
    assert client.patch(f"{ROOT}/manager/customers/missing/account-status",
                        headers=auth["m"], json=inactive).status_code == 404
    hold = client.post(f"{PORTAL}/appointment-holds", headers=auth["c"], json={
        "showroom_id": room, "advisor_id": "a", "starts_at": start.isoformat(),
    }).json()
    assert client.patch(url, headers=auth["m"], json=inactive).status_code == 409
    created = client.post(f"{PORTAL}/bookings", headers=auth["c"], json=booking(room, start, hold_id=hold["id"]))
    assert created.status_code == 201, created.text
    appointment_id = created.json()["appointment"]["id"]
    assert client.patch(url, headers=auth["m"], json=inactive).status_code == 409
    assert client.delete(f"{PORTAL}/bookings/{appointment_id}", headers=auth["c"]).status_code == 204

    assert client.patch(url, headers=auth["m"], json=inactive).status_code == 204
    assert client.patch(url, headers=auth["m"], json=inactive).status_code == 204
    assert client.get(f"{PORTAL}/portal", headers=auth["c"]).status_code == 401
    result = client.get(f"{ROOT}/manager/customers", headers=auth["m"]).json()
    row = next(customer for customer in result["items"] if customer["id"] == customer_id)
    assert row["account_active"] is False and "auth_user_id" not in row
    assert client.patch(url, headers=auth["m"], json={"active": True}).status_code == 204
    assert client.get(f"{PORTAL}/portal", headers=auth["c"]).status_code == 401

    with repo.engine.connect() as conn:
        assert conn.execute(select(repo.tasks.c.status).where(repo.tasks.c.id == appointment_id)).scalar_one() == "cancelled"
        assert conn.exec_driver_sql(
            "SELECT COUNT(*) FROM sales_audit_logs WHERE action = 'CUSTOMER_ACCOUNT_STATUS_CHANGED'"
        ).scalar_one() == 2
