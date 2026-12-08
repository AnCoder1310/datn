import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from backend.app.api.sales_copilot import PublicTestDriveRequest, _record_test_drive
from backend.app.integrations.sales_copilot_repository import SQLSalesCopilotRepository
from backend.app.services.sales_agenda_service import SalesAgendaService


@pytest.fixture
def repo(tmp_path):
    return SQLSalesCopilotRepository(f"sqlite:///{tmp_path / 'bookings.db'}")


def test_public_booking_links_real_input_to_message_and_follow_up(repo):
    payload = PublicTestDriveRequest(name=" Khách kiểm thử ", phone="0900000000", model="VF 7")
    result = _record_test_drive(repo, payload)
    customer_id = result["customer_id"]
    assert repo.get_customer(customer_id)["name"] == "Khách kiểm thử"
    assert repo.get_customer_snapshot(customer_id)["interested_models"] == ["VF 7"]
    assert "VF 7" in repo.list_messages(result["conversation_id"])[0].content
    task, = repo.list_tasks_for_customer(customer_id)
    assert task["conversation_id"] == result["conversation_id"]
    assert task["location"] == "Showroom VinFast"
    assert task["item_type"] == "task"
    assert task["starts_at"] is None and task["ends_at"] is None
    assert task["source_message_ids"] == [repo.list_messages(result["conversation_id"])[0].id]
    notification, = repo.list_notifications("advisor-demo")
    assert notification.payload["conversation_id"] == result["conversation_id"]


def test_public_booking_retry_reuses_existing_assignment(repo):
    payload = PublicTestDriveRequest(name="Khách lặp lại", phone="0900000000", model="VF 7")
    first = _record_test_drive(repo, payload)
    second = _record_test_drive(repo, payload)
    assert second["customer_id"] == first["customer_id"]
    assert second["conversation_id"] == first["conversation_id"]
    assert len(repo.list_customers_for_advisor("advisor-demo")) == 1
    assert len(repo.list_tasks_for_customer(first["customer_id"])) == 1
    assert len(repo.list_notifications("advisor-demo")) == 1


def test_public_booking_rolls_back_every_write_when_follow_up_fails(repo, monkeypatch):
    create = SalesAgendaService.create

    def fail_after_insert(*args, **kwargs):
        create(*args, **kwargs)
        raise OperationalError(None, None, ConnectionError("Write interrupted"))

    monkeypatch.setattr(SalesAgendaService, "create", fail_after_insert)
    with pytest.raises(OperationalError):
        _record_test_drive(repo, PublicTestDriveRequest(name="Khách kiểm thử", phone="0900000000"))
    with repo.engine.connect() as connection:
        for table in (repo.customers, repo.conversations, repo.messages, repo.snapshots, repo.tasks,
                      repo.intelligence_tables["activity_details"]):
            assert connection.scalar(select(func.count()).select_from(table)) == 0


def test_public_booking_rejects_blank_name_and_phone():
    with pytest.raises(ValidationError):
        PublicTestDriveRequest(name="  ", phone="         ")


def test_public_booking_http_reports_validation_and_storage_failure(repo, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.api.sales_copilot import router

    app = FastAPI()
    app.state.sales_copilot_repository = repo
    app.include_router(router)
    client = TestClient(app)
    endpoint = "/sales-copilot/public/test-drive"
    assert client.post(endpoint, json={"name": " ", "phone": "0900000000"}).status_code == 422

    def unavailable(*args, **kwargs):
        raise OperationalError(None, None, ConnectionError("Write interrupted"))

    monkeypatch.setattr(repo, "add_message", unavailable)
    payload = {"name": "Khách kiểm thử", "phone": "0900000000"}
    assert client.post(endpoint, json=payload).status_code == 503
    assert repo.list_customers_for_advisor("advisor-demo") == []


def test_signed_in_rebooking_adds_request_to_existing_customer_without_replacing_crm_profile(repo):
    first = _record_test_drive(repo, PublicTestDriveRequest(name="Khách", phone="0900000000"), auth_user_id="customer-1")
    payload = PublicTestDriveRequest(name="Tên khác", phone="0900000000", model="VF 6")
    second = _record_test_drive(repo, payload, auth_user_id="customer-1", advisor_id="new-routing-result")
    retry = _record_test_drive(repo, payload, auth_user_id="customer-1")
    assert first["customer_id"] == second["customer_id"] == retry["customer_id"]
    assert first["conversation_id"] == second["conversation_id"] == retry["conversation_id"]
    assert len(repo.list_tasks_for_customer(first["customer_id"])) == 2
    assert repo.get_customer(first["customer_id"])["name"] == "Khách"
    assert repo.get_customer(first["customer_id"])["advisor_id"] == "advisor-demo"
    assert repo.get_customer_snapshot(first["customer_id"])["interested_models"] == ["VF 7"]
    anonymous = _record_test_drive(repo, payload)
    assert anonymous["customer_id"] != first["customer_id"]


def test_anonymous_http_response_hides_crm_ids(repo):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.api.sales_copilot import router

    app = FastAPI()
    app.state.sales_copilot_repository = repo
    app.include_router(router)
    payload = {"name": "Khách", "phone": "0900000000"}
    with TestClient(app) as client:
        for _ in range(2):
            response = client.post("/sales-copilot/public/test-drive", json=payload)
            assert response.status_code == 201
            assert response.json()["customer_id"] is None
            assert response.json()["conversation_id"] is None
    assert len(repo.list_customers_for_advisor("advisor-demo")) == 1


def test_public_request_routes_to_qualified_advisor_in_selected_showroom(repo):
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.api.sales_copilot import router

    repo.ensure_schema()
    with repo.engine.begin() as connection:
        connection.execute(repo.showrooms.insert().values(
            id="showroom-b", name="VinFast Sunrise", address="25 Sunrise", created_at=datetime.now(UTC)))
        connection.execute(repo.advisor_showrooms.insert().values(advisor_id="advisor-b", showroom_id="showroom-b"))

    async def active_advisors():
        return [SimpleNamespace(user_id="advisor-a"), SimpleNamespace(user_id="advisor-b")]

    app = FastAPI()
    app.state.sales_copilot_repository = repo
    app.state.public_lead_advisor_id = "advisor-a"
    app.state.auth_service = SimpleNamespace(active_advisors=active_advisors)
    app.include_router(router)
    with TestClient(app) as client:
        payload = {"name": "Khách", "phone": "0900000000", "location": "Tên nhập từ trình duyệt"}
        assert client.post("/sales-copilot/public/test-drive", json=payload | {"showroom_id": "unknown"}).status_code == 422
        assert client.post("/sales-copilot/public/test-drive", json=payload | {"showroom_id": "showroom-b"}).status_code == 201
    assert not repo.list_customers_for_advisor("advisor-a")
    customer, = repo.list_customers_for_advisor("advisor-b")
    assert customer.location == "VinFast Sunrise"
