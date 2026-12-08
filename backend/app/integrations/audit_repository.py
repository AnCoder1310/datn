"""SQL storage for Sales Audit logs (compliance and manager review tracking)."""

from __future__ import annotations

import json
from contextlib import nullcontext
from datetime import UTC, date, datetime, time, timedelta
from threading import Lock
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    func,
    insert,
    or_,
    select,
)
from sqlalchemy.engine import Connection, Engine

from backend.app.integrations.practice_persistence import normalize_database_url


class AuditLogRecord(BaseModel):
    id: int
    action: str
    actor_id: str
    actor_role: str
    target_type: str
    target_id: str
    created_at: datetime
    detail: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class AuditLogListResponse(BaseModel):
    items: list[AuditLogRecord]
    page: int
    page_size: int
    total_items: int
    total_pages: int


class SQLSalesAuditRepository:
    """Thread-safe persistent audit log store for compliance and manager actions."""

    live_events = None

    def __init__(self, database_url: str, *, engine: Engine | None = None) -> None:
        self._engine = engine or create_engine(normalize_database_url(database_url), pool_pre_ping=True)
        metadata = MetaData()
        self._table = Table(
            "sales_audit_logs",
            metadata,
            Column("id", Integer, primary_key=True, autoincrement=True),
            Column("action", String(50), nullable=False, index=True),
            Column("actor_id", String(120), nullable=False, index=True),
            Column("actor_role", String(50), nullable=False),
            Column("target_type", String(50), nullable=False),
            Column("target_id", String(120), nullable=False, index=True),
            Column("created_at", DateTime(timezone=True), nullable=False),
            Column("detail", Text, nullable=False),
            Column("metadata_json", Text, nullable=False),
        )
        self._metadata = metadata
        self._schema_ready = False
        self._schema_lock = Lock()

    def ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._schema_lock:
            if not self._schema_ready:
                self._metadata.create_all(self._engine)
                self._schema_ready = True

    async def log(
        self,
        action: str,
        actor_id: str,
        actor_role: str,
        target_type: str,
        target_id: str,
        detail: str,
        metadata: dict[str, Any] | None = None,
        *,
        connection: Connection | None = None,
    ) -> AuditLogRecord:
        return self.record(action, actor_id, actor_role, target_type, target_id, detail, metadata, connection=connection)

    def record(
        self,
        action: str,
        actor_id: str,
        actor_role: str,
        target_type: str,
        target_id: str,
        detail: str,
        metadata: dict[str, Any] | None = None,
        *,
        connection: Connection | None = None,
    ) -> AuditLogRecord:
        if connection is None:
            self.ensure_schema()
        now = datetime.now(UTC)
        meta_dict = metadata or {}
        meta_json = json.dumps(meta_dict, ensure_ascii=False)
        with nullcontext(connection) if connection is not None else self._engine.begin() as connection:
            result = connection.execute(
                insert(self._table).values(
                    action=action,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    target_type=target_type,
                    target_id=target_id,
                    created_at=now,
                    detail=detail,
                    metadata_json=meta_json,
                )
            )
            inserted_id = result.inserted_primary_key[0] if result.inserted_primary_key else 0
            if self.live_events is not None:
                self.live_events.append(connection, "manager.changed", "manager", role="manager", state="audit")
        return AuditLogRecord(
            id=inserted_id,
            action=action,
            actor_id=actor_id,
            actor_role=actor_role,
            target_type=target_type,
            target_id=target_id,
            created_at=now,
            detail=detail,
            metadata=meta_dict,
        )

    async def list_logs(
        self,
        *,
        page: int = 1,
        page_size: int = 50,
        action: str | None = None,
        actor_id: str | None = None,
        search: str | None = None,
        descending: bool = True,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> AuditLogListResponse:
        self.ensure_schema()
        filters = []
        if action:
            filters.append(self._table.c.action == action)
        if actor_id:
            filters.append(self._table.c.actor_id == actor_id)
        if search and search.strip():
            term = search.strip()
            filters.append(or_(*(column.icontains(term, autoescape=True) for column in (
                self._table.c.actor_id, self._table.c.target_id, self._table.c.detail,
            ))))
        local_tz = ZoneInfo("Asia/Ho_Chi_Minh")
        if date_from and date_from != date.min.isoformat():
            start = datetime.combine(date.fromisoformat(date_from), time.min, local_tz).astimezone(UTC)
            filters.append(self._table.c.created_at >= start)
        if date_to and date_to != date.max.isoformat():
            end = datetime.combine(date.fromisoformat(date_to) + timedelta(days=1), time.min, local_tz)
            filters.append(self._table.c.created_at < end.astimezone(UTC))

        with self._engine.connect() as connection:
            total_items = connection.scalar(select(func.count()).select_from(self._table).where(*filters))
            c = self._table.c
            ordering = (c.created_at.desc(), c.id.desc()) if descending else (c.created_at.asc(), c.id.asc())
            rows = connection.execute(select(self._table).where(*filters).order_by(*ordering)
                                      .offset((page - 1) * page_size).limit(page_size)).all()

        items: list[AuditLogRecord] = []
        for row in rows:
            created_at = row.created_at
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=UTC)
            try:
                meta = json.loads(row.metadata_json)
            except (TypeError, ValueError):
                meta = {}
            items.append(
                AuditLogRecord(
                    id=row.id,
                    action=row.action,
                    actor_id=row.actor_id,
                    actor_role=row.actor_role,
                    target_type=row.target_type,
                    target_id=row.target_id,
                    created_at=created_at,
                    detail=row.detail,
                    metadata=meta,
                )
            )

        total_pages = (total_items + page_size - 1) // page_size if page_size > 0 else 0

        return AuditLogListResponse(
            items=items,
            page=page,
            page_size=page_size,
            total_items=total_items,
            total_pages=total_pages,
        )
