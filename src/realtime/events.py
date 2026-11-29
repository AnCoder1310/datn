"""Durable invalidation feed. Business records remain the source of truth."""
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (
    BigInteger,
    Column,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    and_,
    delete,
    func,
    insert,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.exc import IntegrityError

EventType = Literal[
    "notification.changed", "chat.message", "chat.receipt", "chat.typing",
    "crm.changed", "lead.created", "lead.transferred", "agenda.changed",
    "practice.changed", "manager.changed", "presence.changed",
]
EntityType = Literal["notifications", "conversation", "customer", "lead", "agenda", "practice", "manager", "advisor"]
Role = Literal["advisor", "customer", "manager"]


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    cursor: int | None = None
    event_id: str
    event_type: EventType
    entity_type: EntityType
    entity_id: str | None = None
    recipient: str | None = None
    timestamp: datetime
    payload: dict[Literal["state", "seq"], str | int] = Field(default_factory=dict)


metadata = MetaData()
sequence = Table("live_event_sequence", metadata,
                 Column("id", Integer, primary_key=True), Column("value", BigInteger, nullable=False))
events = Table(
    "live_events", metadata,
    Column("cursor", BigInteger, primary_key=True, autoincrement=False),
    Column("event_id", String(32), nullable=False),
    Column("recipient", String(120)),
    Column("role", String(20)),
    Column("publisher", String(32), nullable=False),
    Column("envelope", String(2048), nullable=False),
    Index("ix_live_events_recipient_cursor", "recipient", "cursor"),
    Index("ix_live_events_role_cursor", "role", "cursor"),
)


class EventStore:
    def __init__(self, engine):
        self.engine = engine
        self.wake = lambda: None
        self.publisher = uuid4().hex

    def initialize(self):
        try:
            with self.engine.begin() as connection:
                if connection.dialect.name == "postgresql":
                    connection.execute(text("SELECT pg_advisory_xact_lock(641571041)"))
                metadata.create_all(connection)
                if connection.scalar(select(sequence.c.id)) is None:
                    connection.execute(insert(sequence).values(id=1, value=0))
        except IntegrityError:
            # A second worker initialized the counter concurrently.
            with self.engine.connect() as connection:
                if connection.scalar(select(sequence.c.id)) != 1:
                    raise

    def append(self, connection, event_type: EventType, entity_type: EntityType, entity_id=None,
               *, recipient=None, role: Role | None = None, state=None, seq=None):
        if (recipient is None) == (role is None):
            raise ValueError("Event requires one audience")
        payload = {}
        if state is not None:
            payload["state"] = state
        if seq is not None:
            payload["seq"] = seq
        cursor = connection.scalar(update(sequence).where(sequence.c.id == 1)
                                   .values(value=sequence.c.value + 1).returning(sequence.c.value))
        event = Event(cursor=cursor, event_id=uuid4().hex, event_type=event_type, entity_type=entity_type,
                      entity_id=entity_id, timestamp=datetime.now(UTC), payload=payload)
        connection.execute(insert(events).values(cursor=cursor, event_id=event.event_id, recipient=recipient,
                                                role=role, publisher=self.publisher, envelope=event.model_dump_json()))
        self.wake()

    def record(self, *args, **kwargs):
        with self.engine.begin() as connection:
            self.append(connection, *args, **kwargs)
        self.wake()

    def head(self):
        with self.engine.connect() as connection:
            return connection.scalar(select(sequence.c.value)) or 0

    def read(self, cursor, *, user=None, limit=200):
        query = select(events).where(events.c.cursor > cursor)
        if user is not None:
            query = query.where(or_(events.c.recipient == user.user_id, events.c.role == str(user.role)))
        with self.engine.connect() as connection:
            return [(Event.model_validate_json(row.envelope), row.recipient, row.role, row.publisher)
                    for row in connection.execute(query.order_by(events.c.cursor).limit(limit))]

    def pruned(self, cursor):
        with self.engine.connect() as connection:
            first = connection.scalar(select(func.min(events.c.cursor)))
            head = connection.scalar(select(sequence.c.value)) or 0
            return cursor > head or (first is not None and cursor < first - 1)

    def prune(self, retain=50000):
        with self.engine.begin() as connection:
            cutoff = select(sequence.c.value - retain).scalar_subquery()
            connection.execute(delete(events).where(and_(events.c.cursor > 0, events.c.cursor <= cutoff)))
