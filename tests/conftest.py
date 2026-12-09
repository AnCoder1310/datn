"""Shared pytest setup.

Two guards run before anything from ``backend.app`` is imported, because importing ``main`` opens
the configured database and creates its schema:

* **Database isolation.** Every run gets its own throwaway SQLite file. ``DATABASE_URL`` from the
  shell or from ``.env`` is ignored; set ``TEST_DATABASE_URL`` to point the suite at a disposable
  database on purpose. A SQLAlchemy hook refuses any connection to the development data directory
  (``data/``) or to a non-SQLite database whose name does not contain ``test``.
* **No real AI providers.** Provider API keys are cleared so ``get_llm`` reports "not configured"
  and services use their offline paths, and outbound sockets to anything but loopback are refused.
  Tests that really call a provider are marked ``@pytest.mark.external`` and only run with
  ``--run-external`` (or ``RUN_EXTERNAL_TESTS=1``) when the keys are present.
"""

import atexit
import os
import shutil
import socket
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

REPO_ROOT = Path(__file__).resolve().parents[1]
DEV_DATA_DIR = (REPO_ROOT / "data").resolve()
PROVIDER_KEYS = ("OPENROUTER_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GROK_API_KEY",
                 "DEEPSEEK_API_KEY", "ELEVENLABS_API_KEY", "LANGSMITH_API_KEY", "LANGCHAIN_API_KEY")
RUN_EXTERNAL = os.environ.get("RUN_EXTERNAL_TESTS") == "1"
_REAL_PROVIDER_KEYS = {key: os.environ.get(key) for key in PROVIDER_KEYS}


# ---------------------------------------------------------------------------------------------
# Database isolation: decided before the application is imported.
# ---------------------------------------------------------------------------------------------
def _test_database_url() -> str:
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        return explicit
    worker = os.environ.get("PYTEST_XDIST_WORKER", "main")
    directory = tempfile.mkdtemp(prefix=f"ai-sale-pytest-{worker}-")
    atexit.register(shutil.rmtree, directory, True)
    return f"sqlite:///{Path(directory) / 'app.db'}"


def forbidden_database_reason(url) -> str | None:
    """Why a test may not use this database, or ``None`` when it is disposable."""
    from sqlalchemy.engine import make_url

    url = make_url(str(url))
    if url.get_backend_name() == "sqlite":
        database = url.database or ""
        if database in ("", ":memory:") or database.startswith("file::memory:"):
            return None
        path = Path(database.removeprefix("file:").split("?")[0])
        resolved = (path if path.is_absolute() else Path.cwd() / path).resolve()
        if resolved == DEV_DATA_DIR or DEV_DATA_DIR in resolved.parents:
            return f"SQLite file inside the development data directory ({resolved})"
        if resolved.parent == REPO_ROOT:
            return f"SQLite file in the repository root ({resolved.name})"
        return None
    if "test" not in (url.database or "").lower():
        return f"{url.get_backend_name()} database {url.database!r} is not named as a test database"
    return None


os.environ["DATABASE_URL"] = _test_database_url()
if reason := forbidden_database_reason(os.environ["DATABASE_URL"]):
    raise pytest.UsageError(f"Refusing to run tests against a non-disposable database: {reason}")

for _key in PROVIDER_KEYS:
    os.environ[_key] = ""

for _k in ['MODEL_NAME', 'OPENROUTER_MODEL_NAME', 'PRACTICE_JUDGE_MODEL', 'EMBEDDING_PROVIDER', 'OPENROUTER_BASE_URL', 'LANGCHAIN_PROJECT']:
    os.environ.pop(_k, None)

import sqlalchemy  # noqa: E402
import sqlalchemy.engine  # noqa: E402
from sqlalchemy import event  # noqa: E402
from sqlalchemy.engine import Engine  # noqa: E402

_real_create_engine = sqlalchemy.create_engine


def _guarded_create_engine(url, *args, **kwargs):
    # Checked before the engine exists, so a forbidden SQLite file is never even created.
    if reason := forbidden_database_reason(url):
        raise RuntimeError(f"Tests may not open this database: {reason}")
    return _real_create_engine(url, *args, **kwargs)


# Patched before ``backend.app`` is imported, so every ``from sqlalchemy import create_engine`` gets it.
sqlalchemy.create_engine = _guarded_create_engine
sqlalchemy.engine.create_engine = _guarded_create_engine


@event.listens_for(Engine, "engine_connect")
def _refuse_non_disposable_database(connection):
    if reason := forbidden_database_reason(connection.engine.url):
        raise RuntimeError(f"Tests may not connect to this database: {reason}")


previous_embedding_provider = os.environ.get("EMBEDDING_PROVIDER")
os.environ["EMBEDDING_PROVIDER"] = "hash"

from backend.app.config import get_settings  # noqa: E402
from backend.app.main import app  # noqa: E402

if previous_embedding_provider is None:
    os.environ.pop("EMBEDDING_PROVIDER")
else:
    os.environ["EMBEDDING_PROVIDER"] = previous_embedding_provider

if reason := forbidden_database_reason(get_settings().database_url):
    raise pytest.UsageError(f"Application settings point at a non-disposable database: {reason}")


# ---------------------------------------------------------------------------------------------
# Outbound network: loopback only, unless a test is explicitly external.
# ---------------------------------------------------------------------------------------------
_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex


def _is_local(address) -> bool:
    if isinstance(address, (str, bytes)):  # AF_UNIX
        return True
    host = str(address[0]).lower()
    return host in {"localhost", "::1", "0.0.0.0"} or host.startswith("127.") or host == "testserver"


def _guarded(real):
    def connect(sock, address):
        if not _is_local(address):
            raise ConnectionRefusedError(
                f"Outbound network is disabled in tests ({address!r}). Mock the provider, or mark the test "
                "@pytest.mark.external and run with --run-external."
            )
        return real(sock, address)
    return connect


def pytest_addoption(parser):
    parser.addoption("--run-external", action="store_true", default=False,
                     help="Run tests marked 'external' that call real AI providers (needs API keys).")


def pytest_configure(config):
    config.addinivalue_line("markers", "external: calls a real external provider; skipped unless --run-external")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--run-external") or RUN_EXTERNAL:
        return
    skip = pytest.mark.skip(reason="external provider test: run with --run-external and real API keys")
    for item in items:
        if "external" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def block_outbound_network(request, monkeypatch):
    if "external" in request.keywords:
        for key, value in _REAL_PROVIDER_KEYS.items():
            if value:
                monkeypatch.setenv(key, value)
        get_settings.cache_clear()
        yield
        get_settings.cache_clear()
        return
    monkeypatch.setattr(socket.socket, "connect", _guarded(_real_connect))
    monkeypatch.setattr(socket.socket, "connect_ex", _guarded(_real_connect_ex))
    yield


@pytest_asyncio.fixture
async def client():
    """Async HTTP client for testing API endpoints."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def mock_llm():
    """Mock LLM to avoid calling OpenAI during tests.

    Usage in test:
        def test_something(mock_llm):
            # LLM calls will return mock response instead of hitting OpenAI
            ...
    """
    mock = AsyncMock()
    mock.ainvoke.return_value = AsyncMock(content="Mocked LLM response")
    return mock

@pytest.fixture(autouse=True)
def isolate_model_env():
    for _var in ['MODEL_NAME', 'OPENROUTER_MODEL_NAME', 'PRACTICE_JUDGE_MODEL', 'EMBEDDING_PROVIDER', 'OPENROUTER_BASE_URL', 'LANGCHAIN_PROJECT']:
        os.environ.pop(_var, None)
    yield
    for _var in ['MODEL_NAME', 'OPENROUTER_MODEL_NAME', 'PRACTICE_JUDGE_MODEL', 'EMBEDDING_PROVIDER', 'OPENROUTER_BASE_URL', 'LANGCHAIN_PROJECT']:
        os.environ.pop(_var, None)
