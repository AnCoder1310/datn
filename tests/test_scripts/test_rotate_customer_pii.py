from contextlib import closing
from sqlite3 import connect

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from backend.app.config import get_settings
from backend.app.services.customer_pii import CustomerPII, PIIUnavailableError
from scripts.rotate_customer_pii import rotate_copy


@pytest.fixture
def mapping_copy(tmp_path, monkeypatch):
    settings = get_settings()
    old, new = Fernet.generate_key(), Fernet.generate_key()
    monkeypatch.setattr(settings, "sales_pii_key", SecretStr(old.decode()))
    monkeypatch.setattr(settings, "sales_pii_previous_key", None)
    pii = CustomerPII(customer_id="a")
    masked = pii.mask("Điện thoại 0901234567")
    path = tmp_path / "copy.db"
    with closing(connect(path)) as connection, connection:
        connection.execute(
            "CREATE TABLE copilot_intelligence_heads "
            "(customer_id TEXT PRIMARY KEY, pii_mapping TEXT NOT NULL, revision INTEGER NOT NULL)"
        )
        connection.execute("INSERT INTO copilot_intelligence_heads VALUES (?, ?, ?)", ("a", pii.encrypt(), 1))
    monkeypatch.setattr(settings, "sales_pii_key", SecretStr(new.decode()))
    monkeypatch.setattr(settings, "sales_pii_previous_key", SecretStr(old.decode()))
    return path, masked


def mapping(path):
    with closing(connect(path)) as connection:
        return connection.execute(
            "SELECT pii_mapping, revision FROM copilot_intelligence_heads WHERE customer_id = 'a'"
        ).fetchone()


def test_rotate_copy_dry_run_then_apply_is_idempotent(mapping_copy, monkeypatch):
    path, masked = mapping_copy
    old = mapping(path)
    assert rotate_copy(path) == (1, 1)
    assert mapping(path) == old
    assert rotate_copy(path, apply=True) == (1, 1)
    assert rotate_copy(path, apply=True) == (1, 0)
    monkeypatch.setattr(get_settings(), "sales_pii_previous_key", None)
    new, revision = mapping(path)
    assert revision == 2
    assert CustomerPII(new, customer_id="a").restore(masked) == "Điện thoại 0901234567"
    with pytest.raises(PIIUnavailableError):
        CustomerPII(old[0], customer_id="a")


@pytest.mark.parametrize("invalid", ["invalid", ""])
def test_rotation_rolls_back_if_any_mapping_is_invalid(mapping_copy, invalid):
    path, _ = mapping_copy
    old = mapping(path)
    with closing(connect(path)) as connection, connection:
        connection.execute("INSERT INTO copilot_intelligence_heads VALUES ('z', ?, 1)", (invalid,))
    with pytest.raises(ValueError, match="No changes were saved"):
        rotate_copy(path, apply=True)
    assert mapping(path) == old
