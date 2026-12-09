"""BUG-06: SQLite must enforce the foreign keys the schema declares, like PostgreSQL does."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, delete, insert, text
from sqlalchemy.exc import IntegrityError

from backend.app.integrations.sales_copilot_repository import SQLSalesCopilotRepository


@pytest.fixture
def repo(tmp_path):
    repository = SQLSalesCopilotRepository(f"sqlite:///{tmp_path / 'fk.db'}")
    repository.ensure_schema()
    return repository


def test_every_sqlite_connection_has_foreign_keys_on(repo, tmp_path):
    with repo.engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
    # Engines created anywhere in the app get the same setting, not only the repositories'.
    other = create_engine(f"sqlite:///{tmp_path / 'other.db'}")
    with other.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_orphan_rows_are_rejected(repo):
    now = datetime.now(UTC)
    with pytest.raises(IntegrityError), repo.engine.begin() as connection:
        connection.execute(insert(repo.conversations).values(
            id="conv-orphan", customer_id="no-such-customer", created_at=now, updated_at=now))
    with pytest.raises(IntegrityError), repo.engine.begin() as connection:
        connection.execute(insert(repo.customers).values(
            id="cust-orphan", name="Khách", advisor_id="adv-1", showroom_id="no-such-showroom", created_at=now))


def test_parent_with_children_cannot_be_deleted(repo):
    customer = repo.create_customer(name="Khách thử", advisor_id="adv-1")
    repo.get_or_create_conversation(customer)
    # No ON DELETE rule is declared, so the delete is restricted (NO ACTION), exactly as on PostgreSQL.
    with pytest.raises(IntegrityError), repo.engine.begin() as connection:
        connection.execute(delete(repo.customers).where(repo.customers.c.id == customer))
    with repo.engine.connect() as connection:
        assert connection.execute(text("select count(*) from copilot_customers where id = :id"), {"id": customer}).scalar() == 1


def test_valid_rows_still_insert(repo):
    customer = repo.create_customer(name="Khách hợp lệ", advisor_id="adv-1")
    conversation = repo.get_or_create_conversation(customer)
    assert repo.add_message(conversation, "customer", "Xin chào").content == "Xin chào"
