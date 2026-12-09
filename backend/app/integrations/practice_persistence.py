"""Database-backed persistence adapters for Practice sessions."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from threading import Lock
from typing import Any

from sqlalchemy import Column, DateTime, MetaData, String, Table, Text, create_engine, event, insert, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError


@event.listens_for(Engine, "connect")
def _enforce_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
    """SQLite ignores FOREIGN KEY constraints unless each connection opts in; PostgreSQL always enforces them.

    Every repository builds its engine from ``normalize_database_url`` in this module, so the hook is
    registered before any engine opens a connection. Other databases are left untouched.
    """
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()


def normalize_database_url(database_url: str) -> str:
    """Select the psycopg v3 dialect for common hosted PostgreSQL URLs."""
    if database_url.startswith("postgres://"):
        return "postgresql+psycopg://" + database_url.removeprefix("postgres://")
    if database_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + database_url.removeprefix("postgresql://")
    return database_url


class SQLCheckpointRepository:
    """Persist validated role-play state as JSON behind the checkpoint contract."""

    notify_attempt = None

    def __init__(self, database_url: str, *, engine: Engine | None = None) -> None:
        self._engine = engine or create_engine(normalize_database_url(database_url), pool_pre_ping=True)
        self._metadata = MetaData()
        self._table = Table(
            "practice_checkpoints",
            self._metadata,
            # Session IDs are generated UUIDs, but the wider contract permits up to 120 chars.
            Column("session_id", String(120), primary_key=True),
            Column("state_json", Text, nullable=False),
            Column("updated_at", DateTime(timezone=True), nullable=False),
        )
        self._schema_ready = False
        self._schema_lock = Lock()

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._schema_lock:
            if not self._schema_ready:
                self._metadata.create_all(self._engine)
                self._schema_ready = True

    async def initialize(self, session_id: str, state: dict[str, Any]) -> dict[str, Any]:
        """Insert the initial state without replacing a checkpoint created by another worker."""
        self._ensure_schema()
        try:
            with self._engine.begin() as connection:
                connection.execute(insert(self._table).values(
                    session_id=session_id,
                    state_json=json.dumps(state, ensure_ascii=False, separators=(",", ":"), sort_keys=True),
                    updated_at=datetime.now(UTC),
                ))
        except IntegrityError:
            existing = await self.load(session_id)
            if existing is None:
                raise
            return existing
        return state

    async def save(self, session_id: str, state: dict[str, Any]) -> None:
        self._save(session_id, state, expected_revision=None)

    async def save_if_current(self, session_id: str, state: dict[str, Any], expected_revision: int) -> bool:
        return self._save(session_id, state, expected_revision=expected_revision)

    def _save(self, session_id: str, state: dict[str, Any], *, expected_revision: int | None) -> bool:
        if not session_id.strip():
            raise ValueError("session_id must not be blank")
        payload = json.dumps(state, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        now = datetime.now(UTC)
        self._ensure_schema()
        with self._engine.begin() as connection:
            exists = connection.execute(
                select(self._table.c.state_json).where(self._table.c.session_id == session_id)
            ).first()
            if exists is None:
                if expected_revision is not None:
                    return False
                connection.execute(
                    insert(self._table).values(session_id=session_id, state_json=payload, updated_at=now)
                )
                return True

            condition = self._table.c.session_id == session_id
            before = json.loads(exists.state_json)
            if expected_revision is not None:
                if before.get("checkpoint_revision", 0) != expected_revision:
                    return False
                # Compare the stored snapshot at write time so a second worker cannot overwrite it.
                condition &= self._table.c.state_json == exists.state_json
            written = connection.execute(update(self._table).where(condition)
                                         .values(state_json=payload, updated_at=now))
            if not written.rowcount:
                return False
            if self.notify_attempt is not None and any(
                before.get(key) != state.get(key) for key in
                ("messages", "pending_advisor_message", "termination_status")
            ):
                self.notify_attempt(connection, session_id, "transcript")
            return True

    async def load(self, session_id: str) -> dict[str, Any] | None:
        if not session_id.strip():
            raise ValueError("session_id must not be blank")
        self._ensure_schema()
        with self._engine.connect() as connection:
            payload = connection.execute(
                select(self._table.c.state_json).where(self._table.c.session_id == session_id)
            ).scalar_one_or_none()
        if payload is None:
            return None
        loaded = json.loads(payload)
        if not isinstance(loaded, dict):
            raise ValueError("stored practice checkpoint must be a JSON object")
        return loaded
