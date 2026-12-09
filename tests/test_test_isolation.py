"""The suite must never touch the development database or a real AI provider."""

import socket
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from backend.app.config import get_settings
from backend.app.services.llm import get_llm
from tests.conftest import DEV_DATA_DIR, REPO_ROOT, forbidden_database_reason


def test_application_uses_a_throwaway_database():
    url = get_settings().database_url
    assert url.startswith("sqlite:///")
    path = Path(url.removeprefix("sqlite:///")).resolve()
    assert DEV_DATA_DIR not in path.parents
    assert path.parent != REPO_ROOT
    assert forbidden_database_reason(url) is None


@pytest.mark.parametrize("url", [
    f"sqlite:///{DEV_DATA_DIR / 'app.db'}",
    "sqlite:///./data/app.db",
    f"sqlite:///{REPO_ROOT / 'local.db'}",
    "postgresql://user:secret@db/app",
    "postgresql+psycopg://user:secret@prod-host/vinfast",
])
def test_development_and_production_databases_are_refused(url, monkeypatch):
    monkeypatch.chdir(REPO_ROOT)
    assert forbidden_database_reason(url)
    with pytest.raises(RuntimeError, match="Tests may not open this database"):
        create_engine(url)


@pytest.mark.parametrize("url", ["sqlite://", "sqlite:///:memory:", "postgresql://u:p@localhost/app_test"])
def test_disposable_databases_are_allowed(url):
    assert forbidden_database_reason(url) is None


def test_a_refused_sqlite_database_is_not_created(tmp_path, monkeypatch):
    target = DEV_DATA_DIR / "pytest-must-not-exist.db"
    with pytest.raises(RuntimeError):
        create_engine(f"sqlite:///{target}")
    assert not target.exists()


def test_tmp_path_databases_work(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'scratch.db'}")
    with engine.connect() as connection:
        assert connection.execute(text("select 1")).scalar() == 1


def test_provider_keys_are_cleared_so_llm_is_not_configured():
    settings = get_settings()
    assert not settings.openrouter_api_key and not settings.openai_api_key
    with pytest.raises(ValueError, match="not configured"):
        get_llm()


def test_outbound_network_is_refused_but_loopback_is_allowed():
    with socket.socket() as sock, pytest.raises(ConnectionRefusedError, match="Outbound network is disabled"):
        sock.connect(("203.0.113.10", 443))
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    try:
        with socket.create_connection(server.getsockname(), timeout=2):
            pass
    finally:
        server.close()


@pytest.mark.external
def test_external_marker_is_skipped_by_default(request):
    # Reached only when external tests were requested explicitly.
    assert request.config.getoption("--run-external") or __import__("os").environ.get("RUN_EXTERNAL_TESTS") == "1"
