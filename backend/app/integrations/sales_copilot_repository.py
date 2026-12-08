"""PostgreSQL-backed persistence adapter for AI Sales Copilot.

Stores customers, conversations, 2-sided chat messages, customer profile facts,
rolling conversation memories, smart follow-up tasks, lead scores, and sales preferences.
"""

from __future__ import annotations

import json
import logging
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from threading import Lock
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    desc,
    func,
    insert,
    inspect,
    select,
    text,
    update,
)
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError

from backend.app.integrations.appointment_guards import ACTIVE_APPOINTMENTS, CONFLICT, install_appointment_guards
from backend.app.integrations.practice_persistence import normalize_database_url
from backend.app.models.sales_copilot import (
    ChatMessageResponse,
    CustomerFact,
    CustomerProfileSnapshot,
    CustomerResponse,
    FollowupTask,
    LeadStage,
    LeadStatus,
    SalesNotification,
    SalesPreferences,
    SenderRole,
    TaskStatus,
)

logger = logging.getLogger(__name__)

UNASSIGNED_ADVISOR = "__pending_assignment__"


class AppointmentConflictError(ValueError):
    """An active appointment or leave blocks the requested time."""

    def __init__(self, message, *, alternatives=()):
        super().__init__(message)
        self.alternatives = list(alternatives)

class AssignmentQueueConflict(ValueError):  # noqa: N818
    """A queued customer must be handled by the assignment workflow."""


class SQLSalesCopilotRepository:
    live_events = None

    def __init__(self, database_url: str, *, engine: Engine | None = None) -> None:
        self.engine = engine or create_engine(normalize_database_url(database_url), pool_pre_ping=True)
        self.metadata = MetaData()

        self.customers = Table(
            "copilot_customers",
            self.metadata,
            Column("id", String(64), primary_key=True),
            Column("auth_user_id", String(120), nullable=True, unique=True, index=True),
            Column("name", String(120), nullable=False),
            Column("phone", String(30), nullable=True),
            Column("email", String(120), nullable=True),
            Column("location", String(120), nullable=True),
            Column("showroom_id", String(64), ForeignKey("sales_showrooms.id"), nullable=True, index=True),
            Column("advisor_id", String(120), nullable=False, index=True),
            Column("created_at", DateTime(timezone=True), nullable=False),
            Column("updated_at", DateTime(timezone=True), nullable=True),
        )

        self.customer_events = Table(
            "copilot_customer_events",
            self.metadata,
            Column("id", String(64), primary_key=True),
            Column("customer_id", String(64), ForeignKey("copilot_customers.id"), nullable=False, index=True),
            Column("kind", String(40), nullable=False),
            Column("actor_id", String(120), nullable=False),
            Column("payload_json", Text, nullable=False),
            Column("created_at", DateTime(timezone=True), nullable=False),
        )

        self.portal_preferences = Table(
            "customer_portal_preferences", self.metadata,
            Column("auth_user_id", String(120), primary_key=True),
            Column("email", String(120), nullable=True),
            Column("phone", String(30), nullable=True),
            Column("purchase_needs", String(500), nullable=True),
            Column("address", String(255), nullable=True),
            Column("favorites_json", Text, nullable=False, server_default="[]"),
        )

        self.portal_avatars = Table(
            "customer_portal_avatars", self.metadata,
            Column("auth_user_id", String(120), primary_key=True),
            Column("image", LargeBinary, nullable=False),
            Column("updated_at", DateTime(timezone=True), nullable=False),
        )

        self.conversations = Table(
            "copilot_conversations",
            self.metadata,
            Column("id", String(64), primary_key=True),
            Column("customer_id", String(64), ForeignKey("copilot_customers.id"), nullable=False, index=True),
            Column("last_analyzed_at", DateTime(timezone=True), nullable=True),
            Column("analysis_version", Integer, default=0, nullable=False),
            Column("created_at", DateTime(timezone=True), nullable=False),
            Column("updated_at", DateTime(timezone=True), nullable=False),
        )

        self.messages = Table(
            "copilot_chat_messages",
            self.metadata,
            Column("id", String(64), primary_key=True),
            Column("conversation_id", String(64), ForeignKey("copilot_conversations.id"), nullable=False, index=True),
            Column("sender_role", String(20), nullable=False),
            Column("content", Text, nullable=False),
            Column("seq", Integer, nullable=False),
            Column("sent_at", DateTime(timezone=True), nullable=False),
        )

        self.snapshots = Table(
            "copilot_customer_snapshots",
            self.metadata,
            Column("customer_id", String(64), primary_key=True),
            Column("snapshot_json", Text, nullable=False),
            Column("updated_at", DateTime(timezone=True), nullable=False),
        )

        self.memories = Table(
            "copilot_memories",
            self.metadata,
            Column("conversation_id", String(64), primary_key=True),
            Column("quick_summary", Text, default="", nullable=False),
            Column("detailed_summary", Text, default="", nullable=False),
            Column("timeline_json", Text, default="[]", nullable=False),
            Column("pending_items_json", Text, default="[]", nullable=False),
            Column("key_promises_json", Text, default="[]", nullable=False),
            Column("version", Integer, default=1, nullable=False),
            Column("updated_at", DateTime(timezone=True), nullable=False),
        )

        self.tasks = Table(
            "copilot_followup_tasks",
            self.metadata,
            Column("id", String(64), primary_key=True),
            Column("customer_id", String(64), nullable=True, index=True),
            Column("conversation_id", String(64), nullable=True, index=True),
            Column("owner_sales_id", String(120), nullable=False, index=True),
            Column("task_type", String(50), nullable=False),
            Column("title", String(255), nullable=False),
            Column("description", Text, nullable=False),
            Column("due_at", DateTime(timezone=True), nullable=True),
            Column("due_window", String(100), nullable=True),
            Column("starts_at", DateTime(timezone=True), nullable=True),
            Column("ends_at", DateTime(timezone=True), nullable=True),
            Column("item_type", String(20), nullable=False, server_default="task"),
            Column("priority", String(20), default="medium", nullable=False),
            Column("status", String(30), default="pending", nullable=False),
            Column("source_message_ids_json", Text, default="[]", nullable=False),
            Column("dedupe_key", String(120), nullable=True, index=True),
            Column("created_at", DateTime(timezone=True), nullable=False),
            Column("completed_at", DateTime(timezone=True), nullable=True),
            CheckConstraint("(starts_at IS NULL AND ends_at IS NULL) OR (starts_at IS NOT NULL AND ends_at IS NOT NULL AND ends_at > starts_at)", name="ck_copilot_task_interval"),
            CheckConstraint("item_type IN ('task', 'appointment')", name="ck_copilot_task_item_type"),
            Index("ix_copilot_tasks_owner_schedule", "owner_sales_id", "starts_at", "ends_at"),
        )

        self.lead_scores = Table(
            "copilot_lead_scores",
            self.metadata,
            Column("customer_id", String(64), primary_key=True),
            Column("stage", String(40), default="discovery", nullable=False),
            Column("score", Integer, default=0, nullable=False),
            Column("action_priority", String(20), default="medium", nullable=False),
            Column("rationale", Text, default="", nullable=False),
            Column("breakdown_json", Text, default="[]", nullable=False),
            Column("updated_at", DateTime(timezone=True), nullable=False),
        )

        self.appointment_holds = Table(
            "sales_appointment_holds", self.metadata,
            Column("id", String(64), primary_key=True),
            Column("auth_user_id", String(120), nullable=False, unique=True),
            Column("advisor_id", String(120), nullable=False, index=True),
            Column("showroom_id", String(64), ForeignKey("sales_showrooms.id"), nullable=False),
            Column("booking_id", String(64)),
            Column("starts_at", DateTime(timezone=True), nullable=False),
            Column("ends_at", DateTime(timezone=True), nullable=False),
            Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
            CheckConstraint("ends_at > starts_at", name="ck_sales_hold_interval"),
        )

        self.preferences = Table(
            "copilot_sales_preferences",
            self.metadata,
            Column("advisor_id", String(120), primary_key=True),
            Column("nba_enabled", Boolean, default=False, nullable=False),
            Column("draft_enabled", Boolean, default=False, nullable=False),
            Column("notifications_enabled", Boolean, default=True, nullable=False),
            Column("updated_at", DateTime(timezone=True), nullable=False),
        )

        self.notifications = Table(
            "copilot_notifications",
            self.metadata,
            Column("id", String(64), primary_key=True),
            Column("recipient_id", String(120), nullable=False, index=True),
            Column("notification_type", String(50), nullable=False),
            Column("title", String(255), nullable=False),
            Column("body", Text, nullable=False),
            Column("payload_json", Text, nullable=False, default="{}"),
            Column("read_at", DateTime(timezone=True), nullable=True),
            Column("dismissed_at", DateTime(timezone=True), nullable=True),
            Column("created_at", DateTime(timezone=True), nullable=False),
            Index("ix_copilot_notifications_recipient_created", "recipient_id", "created_at"),
        )
        self.muted_notifications = Table(
            "copilot_muted_notification_types", self.metadata,
            Column("recipient_id", String(120), primary_key=True),
            Column("notification_type", String(50), primary_key=True),
        )

        # Scheduling primitives are deliberately small and normalized. They
        # allow availability to be calculated from persisted data while the
        # existing customer and task tables remain backward compatible.
        self.showrooms = Table(
            "sales_showrooms", self.metadata,
            Column("id", String(64), primary_key=True),
            Column("name", String(160), nullable=False),
            Column("address", String(255), nullable=False),
            Column("city", String(100), nullable=True),
            Column("phone", String(30), nullable=True),
            Column("status", String(20), nullable=False, server_default="active"),
            Column("created_at", DateTime(timezone=True), nullable=False),
        )
        self.advisor_showrooms = Table(
            "sales_advisor_showrooms", self.metadata,
            Column("advisor_id", String(120), primary_key=True),
            Column("showroom_id", String(64), ForeignKey("sales_showrooms.id"), primary_key=True),
            Column("is_primary", Boolean, nullable=False, server_default="0"),
            Column("active", Boolean, nullable=False, server_default="1"),
        )
        self.manager_showrooms = Table(
            "sales_manager_showrooms", self.metadata,
            Column("manager_id", String(120), primary_key=True),
            Column("showroom_id", String(64), ForeignKey("sales_showrooms.id"), primary_key=True, index=True),
        )
        self.assignment_settings = Table(
            "sales_assignment_settings", self.metadata,
            Column("advisor_id", String(120), primary_key=True),
            Column("capacity", Integer, nullable=True),
            Column("accepting", Boolean, nullable=False, server_default="1"),
            Column("last_assigned_at", DateTime(timezone=True), nullable=True),
            CheckConstraint("capacity > 0", name="ck_assignment_positive_capacity"),
        )
        self.assignment_queue = Table(
            "sales_assignment_queue", self.metadata,
            Column("customer_id", String(64), ForeignKey("copilot_customers.id"), primary_key=True),
            Column("showroom_id", String(64), ForeignKey("sales_showrooms.id")),
            Column("preferred_advisor_id", String(120), nullable=True),
            Column("reason", String(40), nullable=False),
            Column("created_at", DateTime(timezone=True), nullable=False),
        )
        self.advisor_schedules = Table(
            "sales_advisor_schedules", self.metadata,
            Column("id", String(64), primary_key=True),
            Column("advisor_id", String(120), nullable=False, index=True),
            Column("showroom_id", String(64), ForeignKey("sales_showrooms.id"), nullable=False),
            Column("weekday", Integer, nullable=False),
            Column("starts_at", String(5), nullable=False),
            Column("ends_at", String(5), nullable=False),
            Column("active", Boolean, nullable=False, server_default="1"),
        )
        self.advisor_leaves = Table(
            "sales_advisor_leaves", self.metadata,
            Column("id", String(64), primary_key=True),
            Column("advisor_id", String(120), nullable=False, index=True),
            Column("starts_at", DateTime(timezone=True), nullable=False),
            Column("ends_at", DateTime(timezone=True), nullable=False),
            Column("reason", String(255), nullable=True),
        )

        self.recommendations = Table(
            "copilot_recommendations_and_drafts",
            self.metadata,
            Column("id", String(64), primary_key=True),
            Column("conversation_id", String(64), nullable=False, index=True),
            Column("type", String(30), nullable=False),
            Column("payload_json", Text, nullable=False),
            Column("status", String(30), default="generated", nullable=False),
            Column("created_at", DateTime(timezone=True), nullable=False),
        )

        from backend.app.integrations.customer_intelligence_store import define_tables
        self.intelligence_tables = define_tables(self.metadata)
        self._ready = False
        self._lock = Lock()

    def ensure_schema(self) -> None:
        if not self._ready:
            with self._lock:
                if not self._ready:
                    with self.engine.begin() as connection:
                        self.lock_schedule(connection, "__sales-copilot-schema__")
                        self.metadata.create_all(connection)
                        columns = {item["name"] for item in inspect(connection).get_columns("copilot_customers")}
                        if "auth_user_id" not in columns:
                            connection.execute(text("ALTER TABLE copilot_customers ADD COLUMN auth_user_id VARCHAR(120)"))
                        if "showroom_id" not in columns:
                            connection.execute(text("ALTER TABLE copilot_customers ADD COLUMN showroom_id VARCHAR(64) REFERENCES sales_showrooms(id)"))
                            self._backfill_customer_showrooms(connection)
                        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_copilot_customers_showroom_id ON copilot_customers (showroom_id)"))
                        queue_columns = {item["name"] for item in inspect(connection).get_columns("sales_assignment_queue")}
                        if "preferred_advisor_id" not in queue_columns:
                            connection.execute(text("ALTER TABLE sales_assignment_queue ADD COLUMN preferred_advisor_id VARCHAR(120)"))
                        preference_columns = {item["name"] for item in inspect(connection).get_columns("customer_portal_preferences")}
                        if "address" not in preference_columns:
                            connection.execute(text("ALTER TABLE customer_portal_preferences ADD COLUMN address VARCHAR(255)"))
                        from backend.app.integrations.notification_migration import add_notification_dismissal
                        add_notification_dismissal(connection, self.notifications.name)
                        self._link_unroomed_customers(connection)
                        install_appointment_guards(connection)
                    from backend.app.integrations.intelligence_migration import migrate_appointment_stages
                    migrate_appointment_stages(self)
                    self._ready = True

    def advisor_home_showroom(self, conn, advisor_id):
        """The single active showroom a customer of this advisor belongs to, or None when ambiguous."""
        if not advisor_id or advisor_id == UNASSIGNED_ADVISOR:
            return None
        member, room = self.advisor_showrooms.c, self.showrooms.c
        rows = conn.execute(select(member.showroom_id, member.is_primary).join(self.showrooms)
            .where(member.advisor_id == advisor_id, member.active.is_(True), room.status == "active")).all()
        primary = [row.showroom_id for row in rows if row.is_primary]
        if len(primary) == 1:
            return primary[0]
        return rows[0].showroom_id if len(rows) == 1 else None

    def _link_unroomed_customers(self, conn, advisor_ids=None):
        """Repair customers that have an advisor but lost their showroom link."""
        c = self.customers.c
        query = select(c.advisor_id).where(c.showroom_id.is_(None), c.advisor_id != UNASSIGNED_ADVISOR)
        if advisor_ids is not None:
            query = query.where(c.advisor_id.in_(list(advisor_ids)))
        owners = conn.scalars(query.distinct()).all()
        for advisor_id in owners:
            showroom_id = self.advisor_home_showroom(conn, advisor_id)
            if showroom_id:
                conn.execute(update(self.customers).where(c.showroom_id.is_(None), c.advisor_id == advisor_id)
                             .values(showroom_id=showroom_id))

    def _backfill_customer_showrooms(self, conn):
        c, e = self.customers.c, self.customer_events.c
        rooms = set(conn.scalars(select(self.showrooms.c.id)))
        if not rooms:
            return
        seen = set()
        rows = conn.execute(select(e.customer_id, e.payload_json, c.advisor_id)
            .join(self.customers, c.id == e.customer_id).where(e.kind == "assignment")
            .order_by(e.created_at.desc(), e.id.desc()))
        for customer_id, payload, advisor_id in rows:
            if customer_id in seen:
                continue
            seen.add(customer_id)
            try:
                event = json.loads(payload)
            except (TypeError, ValueError):
                continue
            if isinstance(event, dict) and event.get("to_advisor_id") == advisor_id and event.get("showroom_id") in rooms:
                conn.execute(update(self.customers).where(c.id == customer_id, c.showroom_id.is_(None))
                             .values(showroom_id=event["showroom_id"]))

    # -------------------------------------------------------------
    # Customer Operations
    # -------------------------------------------------------------
    def emit(self, conn, kind, entity_type, entity_id=None, *, recipient=None, role=None, **payload):
        if self.live_events is not None and recipient != UNASSIGNED_ADVISOR:
            self.live_events.append(conn, kind, entity_type, entity_id, recipient=recipient, role=role, **payload)

    def lock_chat(self, conn, conversation_id):
        # Use the customer row so a send cannot race a transfer. UPDATE also acquires SQLite's write lock.
        customers = self.customers.c
        ref = select(self.conversations.c.customer_id).where(self.conversations.c.id == conversation_id)
        result = conn.execute(update(self.customers).where(customers.id == ref.scalar_subquery())
                              .values(advisor_id=customers.advisor_id))
        if not result.rowcount:
            raise LookupError(conversation_id)

    def conversation_audience(self, conn, conversation_id):
        return conn.execute(select(self.customers.c.advisor_id, self.customers.c.auth_user_id)
                            .join(self.conversations, self.customers.c.id == self.conversations.c.customer_id)
                            .where(self.conversations.c.id == conversation_id)).one_or_none()

    def emit_conversation(self, conn, kind, cid, **payload):
        if self.live_events is not None:
            for actor in set(self.conversation_audience(conn, cid) or ()) - {None, ""}:
                self.emit(conn, kind, "conversation", cid, recipient=actor, **payload)

    def record_customer_event(self, conn, customer_id, kind, actor_id, **payload):
        conn.execute(insert(self.customer_events).values(
            id=uuid4().hex, customer_id=customer_id, kind=kind, actor_id=actor_id,
            payload_json=json.dumps(payload, ensure_ascii=False, default=str), created_at=datetime.now(UTC),
        ))

    def add_customer_note(self, conversation_id, advisor_id, content):
        self.ensure_schema()
        with self.engine.begin() as conn:
            self.lock_chat(conn, conversation_id)
            customer = self.owned_conversation(conversation_id, advisor_id, connection=conn)
            self.record_customer_event(conn, customer["customer_id"], "note", advisor_id, text=content)
            self.emit(conn, "crm.changed", "conversation", conversation_id, recipient=advisor_id)

    def recent_customer_events(self, conn, customer_id, limit=50, *, kinds=None):
        t = self.customer_events.c
        query = select(self.customer_events).where(t.customer_id == customer_id)
        if kinds:
            query = query.where(t.kind.in_(kinds))
        rows = conn.execute(query.order_by(t.created_at.desc(), t.id.desc()).limit(limit)).mappings()
        return [{"id": row["id"], "kind": row["kind"], "actor_id": row["actor_id"],
                 "occurred_at": row["created_at"].isoformat(), **json.loads(row["payload_json"])} for row in rows]

    def emit_agenda(self, conn, advisor, task_id, *, customer_id=None, appointment=False, state="updated"):
        if customer_id and state != "created":
            task = conn.execute(select(self.tasks.c.title, self.tasks.c.status, self.tasks.c.starts_at)
                                .where(self.tasks.c.id == task_id)).mappings().one()
            self.record_customer_event(conn, customer_id, "appointment" if appointment else "task", advisor,
                                       task_id=task_id, state=state, **task)
        self.emit(conn, "agenda.changed", "agenda", task_id, recipient=advisor, state=state)
        self.emit(conn, "manager.changed", "manager", role="manager", state="agenda")
        if appointment and customer_id:
            customer = conn.scalar(select(self.customers.c.auth_user_id).where(self.customers.c.id == customer_id))
            if customer:
                title = {
                    "created": "Lịch hẹn đã được xác nhận",
                    "cancelled": "Lịch hẹn đã bị hủy",
                }.get(state, "Lịch hẹn đã được cập nhật")
                self.create_notification(customer, "appointment", title, "Mở lịch của bạn để xem chi tiết.",
                                         {"task_id": task_id}, connection=conn)
                self.emit(conn, "agenda.changed", "agenda", task_id, recipient=customer, state=state)

    def simulate_message(self, conversation_id, advisor_id, content):
        with self.engine.begin() as conn:
            self.lock_chat(conn, conversation_id)
            advisor, customer = self.conversation_audience(conn, conversation_id)
            if advisor != advisor_id:
                raise LookupError(conversation_id)
            if customer:
                raise PermissionError(conversation_id)
            return self.add_message(conversation_id, SenderRole.CUSTOMER, content, connection=conn)

    def send_chat(self, conversation_id, user, content, request_id):
        self.ensure_schema()
        mid = uuid5(NAMESPACE_URL, f"ai-sale/chat/{user.user_id}/{conversation_id}/{request_id}").hex
        with self.engine.begin() as conn:
            self.lock_chat(conn, conversation_id)
            advisor, customer = self.conversation_audience(conn, conversation_id)
            role = str(user.role)
            if {"advisor": advisor, "customer": customer}.get(role) != user.user_id:
                raise LookupError(conversation_id)
            sender = SenderRole.CUSTOMER if role == "customer" else SenderRole.SALES
            existing = conn.execute(select(self.messages).where(self.messages.c.id == mid)).mappings().first()
            if existing:
                if existing["content"] != content:
                    raise ValueError("Idempotency conflict")
                return ChatMessageResponse.model_validate(existing)
            m = self.messages.c
            recent = conn.scalar(select(func.count()).select_from(self.messages).where(
                m.conversation_id == conversation_id, m.sender_role == sender.value,
                m.sent_at >= datetime.now(UTC) - timedelta(minutes=1),
            ))
            if recent >= 30:
                raise OverflowError("Chat rate limit")
            message = self.add_message(conversation_id, sender, content, message_id=mid, connection=conn)
            recipient = advisor if role == "customer" else customer
            if recipient and recipient != UNASSIGNED_ADVISOR and self.live_events is not None:
                self.create_notification(recipient, "chat_message", "Tin nhắn mới",
                                         "Mở hội thoại để đọc tin nhắn.", {"conversation_id": conversation_id},
                                         connection=conn)
            return message

    def create_customer(
        self,
        name: str,
        advisor_id: str,
        *,
        customer_id: str | None = None,
        auth_user_id: str | None = None,
        phone: str | None = None,
        email: str | None = None,
        location: str | None = None,
        showroom_id: str | None = None,
        connection: Connection | None = None,
    ) -> str:
        self.ensure_schema()
        cid = customer_id or uuid4().hex
        now = datetime.now(UTC)
        with nullcontext(connection) if connection is not None else self.engine.begin() as conn:
            if showroom_id is None:
                showroom_id = self.advisor_home_showroom(conn, advisor_id)
            conn.execute(
                insert(self.customers).values(
                    id=cid,
                    auth_user_id=auth_user_id,
                    name=name,
                    phone=phone,
                    email=email,
                    location=location,
                    showroom_id=showroom_id,
                    advisor_id=advisor_id,
                    created_at=now,
                    updated_at=now,
                )
            )
            if advisor_id != UNASSIGNED_ADVISOR:
                self.emit(conn, "lead.created", "lead", cid, recipient=advisor_id)
            self.emit(conn, "manager.changed", "manager", role="manager", state="lead")
        return cid

    def customer_for_auth_user(self, auth_user_id: str, *, connection: Connection | None = None,
                               for_update=False) -> dict[str, Any] | None:
        self.ensure_schema()
        query = select(self.customers).where(self.customers.c.auth_user_id == auth_user_id)
        with nullcontext(connection) if connection is not None else self.engine.connect() as conn:
            row = conn.execute(query.with_for_update() if for_update else query).mappings().first()
        return dict(row) if row else None

    def transfer_customer(self, customer_id: str, from_advisor_id: str, to_advisor_id: str, *, actor_id: str,
                          reason: str = "", connection: Connection | None = None,
                          assignment_type: str = "handover", showroom_id: str | None = None,
                          source: str = "handover", validate_receiver=None) -> dict[str, Any]:
        """Atomically transfer ownership and open work for a customer."""
        self.ensure_schema()
        with self.appointment_write(), (nullcontext(connection) if connection is not None else self.engine.begin()) as conn:
            if connection is None:
                self.lock_assignments(conn)
            if validate_receiver is not None:
                validate_receiver(conn, to_advisor_id)
            if conn.dialect.name == "postgresql":
                self.lock_schedule(conn, from_advisor_id, to_advisor_id)
            customer = conn.execute(select(self.customers).where(self.customers.c.id == customer_id).with_for_update()).mappings().first()
            if not customer or customer["advisor_id"] != from_advisor_id:
                raise LookupError(customer_id)
            queue_entry = conn.execute(select(self.assignment_queue.c.showroom_id).where(
                self.assignment_queue.c.customer_id == customer_id,
            )).first()
            if assignment_type == "handover" and (queue_entry or from_advisor_id == UNASSIGNED_ADVISOR):
                raise AssignmentQueueConflict("Hãy phân công khách đang chờ ở mục Showroom.")
            if from_advisor_id == to_advisor_id and (not showroom_id or showroom_id == customer["showroom_id"]):
                return {"customer_id": customer_id, "from_advisor_id": from_advisor_id, "to_advisor_id": to_advisor_id}
            target_showroom = showroom_id or customer["showroom_id"] or self.advisor_home_showroom(conn, to_advisor_id)
            if target_showroom and not conn.scalar(select(self.advisor_showrooms.c.advisor_id).join(self.showrooms).where(
                self.advisor_showrooms.c.showroom_id == target_showroom,
                self.advisor_showrooms.c.advisor_id == to_advisor_id, self.advisor_showrooms.c.active.is_(True),
                self.showrooms.c.status == "active",
            )):
                raise AssignmentQueueConflict("Tư vấn viên nhận bàn giao phải thuộc showroom đang tiếp nhận khách này.")
            tasks = self.tasks.c
            scheduled = conn.execute(select(tasks.starts_at, tasks.ends_at).where(
                tasks.customer_id == customer_id, tasks.item_type == "appointment",
                tasks.status.in_(("pending", "in_progress")),
                tasks.starts_at.is_not(None), tasks.ends_at.is_not(None),
            )).all()
            for start, end in scheduled:
                if showroom_id and customer["showroom_id"] and showroom_id != customer["showroom_id"]:
                    raise AppointmentConflictError("Hãy xử lý lịch hẹn đang mở ở showroom hiện tại trước khi chuyển khách sang showroom khác.")
                if from_advisor_id != to_advisor_id:
                    self.ensure_appointment_slot(conn, to_advisor_id, start.replace(tzinfo=start.tzinfo or UTC),
                                                 end.replace(tzinfo=end.tzinfo or UTC))
            conn.execute(update(self.customers).where(self.customers.c.id == customer_id).values(
                advisor_id=to_advisor_id, showroom_id=target_showroom, updated_at=datetime.now(UTC)))
            conn.execute(update(self.tasks).where(self.tasks.c.customer_id == customer_id, self.tasks.c.status.in_(("pending", "in_progress"))).values(owner_sales_id=to_advisor_id))
            if customer["auth_user_id"]:
                conn.execute(delete(self.appointment_holds).where(self.appointment_holds.c.auth_user_id == customer["auth_user_id"]))
            conversation_id = conn.scalar(select(self.conversations.c.id).where(
                self.conversations.c.customer_id == customer_id).order_by(self.conversations.c.updated_at.desc()).limit(1))
            changed_advisor = from_advisor_id != to_advisor_id
            self.create_notification(to_advisor_id, "lead_transferred", "Khách hàng được chuyển giao" if changed_advisor else "Khách hàng chuyển showroom",
                                     "Bạn được giao tiếp nhận một khách hàng mới." if changed_advisor else "Showroom phụ trách khách đã được cập nhật.", {
                                         "customer_id": customer_id, "conversation_id": conversation_id, "from_advisor_id": from_advisor_id, "reason": reason,
                                     }, connection=conn)
            conn.execute(delete(self.assignment_queue).where(self.assignment_queue.c.customer_id == customer_id))
            self.record_customer_event(conn, customer_id, "assignment", actor_id, reason=reason,
                                       from_advisor_id=None if from_advisor_id == UNASSIGNED_ADVISOR else from_advisor_id,
                                       to_advisor_id=to_advisor_id, assignment_type=assignment_type,
                                       source=source, showroom_id=target_showroom, from_showroom_id=customer["showroom_id"])
            for advisor in {from_advisor_id, to_advisor_id} - {UNASSIGNED_ADVISOR}:
                self.emit(conn, "lead.transferred", "lead", recipient=advisor)
            if customer["auth_user_id"]:
                self.create_notification(customer["auth_user_id"], "advisor_changed" if changed_advisor else "showroom_changed",
                                         "Tư vấn viên đã được cập nhật" if changed_advisor else "Showroom phụ trách đã được cập nhật",
                                         "Mở hội thoại để gặp tư vấn viên phụ trách.",
                                         {"conversation_id": conversation_id}, connection=conn)
                self.emit(conn, "lead.transferred", "lead", recipient=customer["auth_user_id"])
            self.emit(conn, "manager.changed", "manager", role="manager", state="lead")
            return {"customer_id": customer_id, "from_advisor_id": from_advisor_id, "to_advisor_id": to_advisor_id}

    def get_customer(self, customer_id: str, *, connection=None) -> dict[str, Any] | None:
        self.ensure_schema()
        with nullcontext(connection) if connection is not None else self.engine.connect() as conn:
            row = conn.execute(
                select(self.customers).where(self.customers.c.id == customer_id)
            ).mappings().first()
        return dict(row) if row else None

    def create_notification(
        self,
        recipient_id: str,
        notification_type: str,
        title: str,
        body: str,
        payload: dict[str, Any] | None = None,
        *,
        connection: Connection | None = None,
        idempotency_key: str | None = None,
    ) -> SalesNotification:
        """Persist one advisor notification in the caller's transaction."""
        self.ensure_schema()
        now = datetime.now(UTC)
        notification_id = idempotency_key or uuid4().hex
        values = {
            "id": notification_id,
            "recipient_id": recipient_id,
            "notification_type": notification_type,
            "title": title,
            "body": body,
            "payload_json": json.dumps(payload or {}, ensure_ascii=False, default=str),
            "created_at": now,
        }
        with nullcontext(connection) if connection is not None else self.engine.begin() as conn:
            muted = self.muted_notifications.c
            suppressed = conn.scalar(select(muted.notification_type).where(
                muted.recipient_id == recipient_id, muted.notification_type == notification_type,
            )) is not None
            if suppressed:
                values["dismissed_at"] = now
            conn.execute(insert(self.notifications).values(**values))
            if not suppressed:
                self.emit(conn, "notification.changed", "notifications", recipient=recipient_id)
        return SalesNotification(
            id=notification_id,
            recipient_id=recipient_id,
            notification_type=notification_type,
            title=title,
            body=body,
            payload=payload or {},
            created_at=now,
        )

    def announce(self, recipient, title, body, key):
        try:
            return self.create_notification(recipient, "manager_notice", title, body, idempotency_key=key)
        except IntegrityError:
            with self.engine.connect() as conn:
                row = conn.execute(select(self.notifications).where(self.notifications.c.id == key)).mappings().first()
            if not row:
                raise
            if (row["recipient_id"], row["title"], row["body"]) != (recipient, title, body):
                raise ValueError("Idempotency conflict") from None
            return SalesNotification(id=key, recipient_id=recipient, notification_type="manager_notice",
                                     title=title, body=body, read_at=row["read_at"], created_at=row["created_at"])

    def get_task_by_dedupe_key(
        self, dedupe_key: str, *, connection: Connection | None = None
    ) -> dict[str, Any] | None:
        """Find a previous workflow item without opening a second transaction."""
        self.ensure_schema()
        query = select(self.tasks).where(self.tasks.c.dedupe_key == dedupe_key).limit(1)
        with nullcontext(connection) if connection is not None else self.engine.connect() as conn:
            row = conn.execute(query).mappings().first()
        return dict(row) if row else None

    def list_notifications(self, recipient_id: str, *, unread_only: bool = False, limit: int = 50, offset: int = 0, kind: str | None = None) -> list[SalesNotification]:
        self.ensure_schema()
        limit = max(1, min(limit, 100))
        query = select(self.notifications).where(self.notifications.c.recipient_id == recipient_id,
                                                 self.notifications.c.dismissed_at.is_(None))
        if unread_only:
            query = query.where(self.notifications.c.read_at.is_(None))
        if kind:
            query = query.where(self.notifications.c.notification_type == kind)
        query = query.order_by(self.notifications.c.created_at.desc(), self.notifications.c.id.desc()).offset(offset).limit(limit)
        with self.engine.connect() as conn:
            rows = conn.execute(query).mappings().all()
        return [
            SalesNotification(
                id=row["id"],
                recipient_id=row["recipient_id"],
                notification_type=row["notification_type"],
                title=row["title"],
                body=row["body"],
                payload=json.loads(row["payload_json"] or "{}"),
                read_at=row["read_at"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def muted_notification_types(self, recipient_id):
        self.ensure_schema()
        types = self.muted_notifications.c
        with self.engine.connect() as conn:
            return list(conn.scalars(select(types.notification_type).where(types.recipient_id == recipient_id)
                                     .order_by(types.notification_type)))

    def set_notification_enabled(self, recipient_id, notification_type, enabled):
        self.ensure_schema()
        table = self.muted_notifications
        with self.engine.begin() as conn:
            self.lock_assignments(conn)
            key = (table.c.recipient_id == recipient_id) & (table.c.notification_type == notification_type)
            if enabled:
                conn.execute(delete(table).where(key))
            elif conn.scalar(select(table.c.notification_type).where(key)) is None:
                conn.execute(insert(table).values(recipient_id=recipient_id, notification_type=notification_type))

    def notification_unread(self, recipient_id):
        self.ensure_schema()
        with self.engine.connect() as conn:
            n = self.notifications.c
            return conn.scalar(select(func.count()).select_from(self.notifications)
                               .where(n.recipient_id == recipient_id, n.dismissed_at.is_(None), n.read_at.is_(None)))

    def mark_notification_read(self, notification_id: str | None, recipient_id: str, *, read: bool = True) -> bool:
        if not read and notification_id is None:
            raise ValueError("A notification ID is required to mark it unread.")
        self.ensure_schema()
        with self.engine.begin() as conn:
            n = self.notifications.c
            targets = update(self.notifications).where(n.recipient_id == recipient_id, n.dismissed_at.is_(None),
                                                        n.read_at.is_(None) if read else n.read_at.is_not(None))
            if notification_id:
                targets = targets.where(n.id == notification_id)
            result = conn.execute(targets.values(read_at=datetime.now(UTC) if read else None))
            if result.rowcount:
                self.emit(conn, "notification.changed", "notifications", recipient=recipient_id)
            return notification_id is None or bool(result.rowcount) or conn.scalar(
                select(n.id).where(n.recipient_id == recipient_id, n.id == notification_id, n.dismissed_at.is_(None))
            ) is not None

    def dismiss_notifications(self, recipient_id: str, notification_id: str | None = None) -> bool:
        self.ensure_schema()
        n = self.notifications.c
        with self.engine.begin() as conn:
            owned = n.recipient_id == recipient_id
            scope = n.read_at.is_not(None) if notification_id is None else n.id == notification_id
            changed = conn.execute(update(self.notifications).where(owned, scope, n.dismissed_at.is_(None))
                                   .values(dismissed_at=datetime.now(UTC)))
            if changed.rowcount:
                self.emit(conn, "notification.changed", "notifications", recipient=recipient_id)
                return True
            return notification_id is None or conn.scalar(select(n.id).where(owned, scope)) is not None

    def list_customers_for_advisor(self, advisor_id: str) -> list[CustomerResponse]:
        self.ensure_schema()
        with self.engine.connect() as conn:
            query = select(self.customers).where(self.customers.c.advisor_id == advisor_id)
            rows = conn.execute(query).mappings().all()
            results = []
            for r in rows:
                cid = r["id"]
                # get score
                score_row = conn.execute(
                    select(self.lead_scores).where(self.lead_scores.c.customer_id == cid)
                ).mappings().first()
                lead_stage = (LeadStage(score_row["stage"]) if score_row["stage"] in LeadStage._value2member_map_ else None) if score_row else LeadStage.NEW

                # get pending tasks count
                pending_count = conn.execute(
                    select(self.tasks).where(
                        self.tasks.c.customer_id == cid,
                        self.tasks.c.status == TaskStatus.PENDING,
                    )
                ).fetchall()

                # get snapshot models
                snap_row = conn.execute(
                    select(self.snapshots).where(self.snapshots.c.customer_id == cid)
                ).mappings().first()
                interested = []
                if snap_row:
                    try:
                        snap_data = json.loads(snap_row["snapshot_json"])
                        interested = snap_data.get("interested_models", [])
                    except Exception:
                        pass

                results.append(
                    CustomerResponse(
                        id=cid,
                        name=r["name"],
                        phone=r["phone"],
                        email=r["email"],
                        location=r["location"],
                        advisor_id=r["advisor_id"],
                        created_at=r["created_at"],
                        updated_at=r["updated_at"],
                        lead_stage=lead_stage,
                        pending_tasks_count=len(pending_count),
                        interested_models=interested,
                    )
                )
            return results

    # -------------------------------------------------------------
    # Conversation & Message Operations
    # -------------------------------------------------------------
    def get_or_create_conversation(self, customer_id: str, *, connection: Connection | None = None) -> str:
        self.ensure_schema()
        with nullcontext(connection) if connection is not None else self.engine.begin() as conn:
            existing = conn.execute(
                select(self.conversations.c.id).where(self.conversations.c.customer_id == customer_id)
            ).scalar()
            if existing:
                return existing

            conv_id = uuid4().hex
            now = datetime.now(UTC)
            conn.execute(
                insert(self.conversations).values(
                    id=conv_id,
                    customer_id=customer_id,
                    analysis_version=0,
                    created_at=now,
                    updated_at=now,
                )
            )
            return conv_id

    def add_message(
        self,
        conversation_id: str,
        sender_role: SenderRole | str,
        content: str,
        sent_at: datetime | None = None,
        message_id: str | None = None,
        *,
        connection: Connection | None = None,
        advisor_id: str | None = None,
    ) -> ChatMessageResponse:
        self.ensure_schema()
        now = sent_at or datetime.now(UTC)
        mid = message_id or uuid4().hex
        role_str = sender_role.value if isinstance(sender_role, SenderRole) else str(sender_role)

        with nullcontext(connection) if connection is not None else self.engine.begin() as conn:
            self.lock_chat(conn, conversation_id)
            if advisor_id is not None:
                self.owned_conversation(conversation_id, advisor_id, connection=conn)
            # find max seq
            last_seq = conn.execute(
                select(self.messages.c.seq)
                .where(self.messages.c.conversation_id == conversation_id)
                .order_by(desc(self.messages.c.seq))
                .limit(1)
            ).scalar()
            next_seq = (last_seq or 0) + 1

            conn.execute(
                insert(self.messages).values(
                    id=mid,
                    conversation_id=conversation_id,
                    sender_role=role_str,
                    content=content,
                    seq=next_seq,
                    sent_at=now,
                )
            )
            conn.execute(
                update(self.conversations)
                .where(self.conversations.c.id == conversation_id)
                .values(updated_at=now)
            )

            self.emit_conversation(conn, "chat.message", conversation_id, seq=next_seq)

        return ChatMessageResponse(
            id=mid,
            conversation_id=conversation_id,
            sender_role=SenderRole(role_str),
            content=content,
            seq=next_seq,
            sent_at=now,
        )

    def add_messages_batch(
        self,
        conversation_id: str,
        messages_data: list[dict[str, Any]],
    ) -> list[ChatMessageResponse]:
        self.ensure_schema()
        if not messages_data:
            return []

        now = datetime.now(UTC)
        insert_rows = []
        response_items = []

        with self.engine.begin() as conn:
            self.lock_chat(conn, conversation_id)
            last_seq = conn.execute(
                select(self.messages.c.seq)
                .where(self.messages.c.conversation_id == conversation_id)
                .order_by(desc(self.messages.c.seq))
                .limit(1)
            ).scalar() or 0

            for idx, item in enumerate(messages_data, start=1):
                mid = item.get("id") or uuid4().hex
                role = item["sender_role"]
                role_str = role.value if isinstance(role, SenderRole) else str(role)
                content = item["content"]
                sent_at = item.get("sent_at") or now
                seq = last_seq + idx

                insert_rows.append({
                    "id": mid,
                    "conversation_id": conversation_id,
                    "sender_role": role_str,
                    "content": content,
                    "seq": seq,
                    "sent_at": sent_at,
                })
                response_items.append(
                    ChatMessageResponse(
                        id=mid,
                        conversation_id=conversation_id,
                        sender_role=SenderRole(role_str),
                        content=content,
                        seq=seq,
                        sent_at=sent_at,
                    )
                )

            conn.execute(insert(self.messages), insert_rows)
            conn.execute(
                update(self.conversations)
                .where(self.conversations.c.id == conversation_id)
                .values(updated_at=now)
            )

            self.emit_conversation(conn, "chat.message", conversation_id, seq=last_seq + len(response_items))
        return response_items

    def customer_override_scope(self, outer=None):
        outer = outer if outer is not None else self.conversations
        scope = self.conversations.alias("override_customer_conversations")
        return self.recommendations.c.conversation_id.in_(select(scope.c.id).where(
            scope.c.customer_id == outer.c.customer_id).correlate(outer))

    def get_conversation_metadata(self, conversation_id: str, *, connection: Connection) -> dict[str, Any] | None:
        """Read one-to-one sections together, without multiplying messages or tasks."""
        self.ensure_schema()
        def latest_payload(kind, *, break_ties=False):
            order = [self.recommendations.c.created_at.desc()]
            if break_ties:
                order.append(self.recommendations.c.id.desc())
            return (
                select(self.recommendations.c.payload_json)
                .where(self.customer_override_scope() if kind in ("profile_overrides", "lead_stage_override") else self.recommendations.c.conversation_id == self.conversations.c.id,
                       self.recommendations.c.type == kind)
                .order_by(*order).limit(1).correlate(self.conversations).scalar_subquery()
            )

        query = (
            select(
                self.conversations,
                self.customers.c.name.label("customer_name"), self.customers.c.location.label("customer_location"),
                self.customers.c.created_at.label("customer_created_at"),
                self.customers.c.auth_user_id.is_not(None).label("linked_customer"),
                self.snapshots.c.snapshot_json,
                *(column.label(f"memory_{column.name}") for column in self.memories.c),
                *(column.label(f"lead_{column.name}") for column in self.lead_scores.c),
                latest_payload("analysis_context", break_ties=True).label("analysis_context"),
                latest_payload("lead_stage_override").label("stage_override"),
                latest_payload("profile_overrides", break_ties=True).label("profile_overrides"),
                select(func.count()).where(self.messages.c.conversation_id == self.conversations.c.id)
                .correlate(self.conversations).scalar_subquery().label("message_total"),
                select(func.max(self.messages.c.seq)).where(self.messages.c.conversation_id == self.conversations.c.id)
                .correlate(self.conversations).scalar_subquery().label("last_message_seq"),
            ).select_from(
                self.conversations
                .outerjoin(self.customers, self.customers.c.id == self.conversations.c.customer_id)
                .outerjoin(self.snapshots, self.snapshots.c.customer_id == self.conversations.c.customer_id)
                .outerjoin(self.memories, self.memories.c.conversation_id == self.conversations.c.id)
                .outerjoin(self.lead_scores, self.lead_scores.c.customer_id == self.conversations.c.customer_id)
            ).where(self.conversations.c.id == conversation_id)
        )
        row = connection.execute(query).mappings().first()
        if row is None:
            return None
        memory = {column.name: row[f"memory_{column.name}"] for column in self.memories.c}
        memory["analysis_context"] = row["analysis_context"]
        lead = {column.name: row[f"lead_{column.name}"] for column in self.lead_scores.c}
        return {
            "record": {column.name: row[column.name] for column in self.conversations.c},
            "linked_customer": bool(row["linked_customer"]),
            "customer": {"name": row["customer_name"], "location": row["customer_location"],
                         "created_at": row["customer_created_at"]} if row["customer_name"] is not None else None,
            "profile": json.loads(row["snapshot_json"]) if row["snapshot_json"] else {},
            "memory": self._memory_data(memory) if memory["conversation_id"] is not None else {},
            "lead": self._lead_data(lead) if lead["customer_id"] is not None else {},
            "override": json.loads(row["stage_override"] or "{}"),
            "profile_overrides": json.loads(row["profile_overrides"] or "{}"),
            "analysis_context": json.loads(row["analysis_context"] or "{}"),
            "message_total": row["message_total"],
            "last_message_seq": row["last_message_seq"] or 0,
        }

    def owned_conversation(self, conversation_id: str, owner_id: str, *, connection: Connection | None = None):
        self.ensure_schema()
        with nullcontext(connection) if connection is not None else self.engine.connect() as conn:
            row = conn.execute(
                select(self.conversations.c.customer_id).join(
                    self.customers, self.customers.c.id == self.conversations.c.customer_id,
                ).where(
                    self.conversations.c.id == conversation_id,
                    self.customers.c.advisor_id == owner_id,
                )
            ).mappings().first()
        if row is None:
            raise LookupError(conversation_id)
        return dict(row)

    @contextmanager
    def _owner_read(self, query, resource_id):
        self.ensure_schema()
        with self.engine.begin() as conn:
            if conn.dialect.name == "sqlite":
                conn.exec_driver_sql("BEGIN")
            elif conn.dialect.name == "postgresql":
                query = query.with_for_update(read=True, of=self.customers)
            if conn.execute(query).first() is None:
                raise LookupError(resource_id)
            yield conn

    def conversation_read(self, conversation_id, user_id, *, customer=False):
        """Keep the ownership check and conversation reads in the same scope."""
        c = self.customers.c
        owner = c.auth_user_id if customer else c.advisor_id
        query = select(c.id).join(self.conversations).where(
            self.conversations.c.id == conversation_id, owner == user_id,
        )
        return self._owner_read(query, conversation_id)

    def customer_read(self, customer_id, advisor_id):
        c = self.customers.c
        return self._owner_read(select(c.id).where(c.id == customer_id, c.advisor_id == advisor_id), customer_id)

    def lock_owned_customer(self, conn, customer_id, advisor_id):
        c = self.customers.c
        result = conn.execute(update(self.customers).where(c.id == customer_id, c.advisor_id == advisor_id)
                              .values(advisor_id=c.advisor_id))
        if not result.rowcount:
            raise LookupError(customer_id)

    def customer_owned_conversation(self, conversation_id: str, auth_user_id: str, *, connection: Connection | None = None):
        self.ensure_schema()
        with nullcontext(connection) if connection is not None else self.engine.connect() as conn:
            row = conn.execute(
                select(self.conversations.c.customer_id).join(
                    self.customers, self.customers.c.id == self.conversations.c.customer_id,
                ).where(
                    self.conversations.c.id == conversation_id,
                    self.customers.c.auth_user_id == auth_user_id,
                )
            ).mappings().first()
        if row is None:
            raise LookupError(conversation_id)
        return dict(row)

    def list_messages(self, conversation_id: str, *, limit: int | None = None, before_seq: int | None = None,
                      source_message_id: str | None = None, connection: Connection | None = None,
                      sender_roles: tuple[SenderRole, ...] | None = None) -> list[ChatMessageResponse]:
        self.ensure_schema()
        with nullcontext(connection) if connection is not None else self.engine.connect() as conn:
            query = select(self.messages).where(self.messages.c.conversation_id == conversation_id)
            if sender_roles is not None:
                query = query.where(self.messages.c.sender_role.in_(sender_roles))
            if before_seq is not None:
                query = query.where(self.messages.c.seq < before_seq)
            if source_message_id:
                source_seq = conn.execute(select(self.messages.c.seq).where(
                    self.messages.c.conversation_id == conversation_id, self.messages.c.id == source_message_id,
                )).scalar_one_or_none()
                if source_seq is None:
                    raise LookupError(source_message_id)
                query = query.where(self.messages.c.seq <= source_seq)
            query = query.order_by(self.messages.c.seq.desc() if limit else self.messages.c.seq.asc())
            if limit:
                query = query.limit(limit)
            rows = conn.execute(query).mappings().all()
            if limit:
                rows.reverse()

        return [
            ChatMessageResponse(
                id=r["id"],
                conversation_id=r["conversation_id"],
                sender_role=SenderRole(r["sender_role"]),
                content=r["content"],
                seq=r["seq"],
                sent_at=r["sent_at"],
            )
            for r in rows
        ]

    # -------------------------------------------------------------
    # Facts & Snapshot (F01)
    # -------------------------------------------------------------
    def save_facts_and_snapshot(
        self,
        customer_id: str,
        facts: list[CustomerFact],
        snapshot: CustomerProfileSnapshot,
        *,
        connection: Connection | None = None,
    ) -> None:
        self.ensure_schema()
        now = datetime.now(UTC)
        if facts and not snapshot.facts:
            snapshot = snapshot.model_copy(update={"facts": list(facts)})
        with nullcontext(connection) if connection is not None else self.engine.begin() as conn:
            conn.execute(delete(self.snapshots).where(self.snapshots.c.customer_id == customer_id))
            conn.execute(
                insert(self.snapshots).values(
                    customer_id=customer_id,
                    snapshot_json=snapshot.model_dump_json(),
                    updated_at=now,
                )
            )

    def get_customer_snapshot(self, customer_id: str) -> dict[str, Any] | None:
        self.ensure_schema()
        with self.engine.connect() as conn:
            row = conn.execute(
                select(self.snapshots).where(self.snapshots.c.customer_id == customer_id)
            ).mappings().first()
            if row:
                return json.loads(row["snapshot_json"])
        return None

    # -------------------------------------------------------------
    # Memory (F02)
    # -------------------------------------------------------------
    def save_memory(
        self,
        conversation_id: str,
        quick_summary: str,
        detailed_summary: str,
        timeline: list[dict[str, Any]],
        pending_items: list[str],
        key_promises: list[str],
        analyzed_through_seq: int | None = None,
        customer_intelligence: dict[str, Any] | None = None,
    ) -> None:
        self.ensure_schema()
        now = datetime.now(UTC)
        with self.engine.begin() as conn:
            row = conn.execute(
                select(self.memories.c.version).where(self.memories.c.conversation_id == conversation_id)
            ).scalar()
            new_version = (row or 0) + 1

            conn.execute(delete(self.memories).where(self.memories.c.conversation_id == conversation_id))
            conn.execute(
                insert(self.memories).values(
                    conversation_id=conversation_id,
                    quick_summary=quick_summary,
                    detailed_summary=detailed_summary,
                    timeline_json=json.dumps(timeline, ensure_ascii=False),
                    pending_items_json=json.dumps(pending_items, ensure_ascii=False),
                    key_promises_json=json.dumps(key_promises, ensure_ascii=False),
                    version=new_version,
                    updated_at=now,
                )
            )
            # update conversation last analyzed time
            conn.execute(
                update(self.conversations)
                .where(self.conversations.c.id == conversation_id)
                .values(last_analyzed_at=now, analysis_version=new_version)
            )
            if analyzed_through_seq is not None or customer_intelligence is not None:
                conn.execute(insert(self.recommendations).values(
                    id=uuid4().hex,
                    conversation_id=conversation_id,
                    type="analysis_context",
                    # The versioned analysis payload is stored atomically with memory.
                    payload_json=json.dumps({"version": new_version, "through_seq": analyzed_through_seq,
                                             "customer_intelligence": customer_intelligence}, ensure_ascii=False),
                    status="generated",
                    created_at=now,
                ))

    def get_memory(self, conversation_id: str) -> dict[str, Any] | None:
        self.ensure_schema()
        context = (
            select(self.recommendations.c.payload_json)
            .where(self.recommendations.c.conversation_id == conversation_id,
                   self.recommendations.c.type == "analysis_context")
            .order_by(self.recommendations.c.created_at.desc(), self.recommendations.c.id.desc())
            .limit(1).scalar_subquery()
        )
        with self.engine.connect() as conn:
            row = conn.execute(
                select(self.memories, context.label("analysis_context"))
                .where(self.memories.c.conversation_id == conversation_id)
            ).mappings().first()
            if row:
                return self._memory_data(row)
        return None

    @staticmethod
    def _memory_data(row) -> dict[str, Any]:
        metadata = json.loads(row["analysis_context"] or "{}")
        return {
            "customer_intelligence": metadata.get("customer_intelligence") if metadata.get("version") == row["version"] else None,
            "analyzed_through_seq": metadata.get("through_seq") if metadata.get("version") == row["version"] else None,
            "stage": metadata.get("stage") if metadata.get("version") == row["version"] else None,
            "quick_summary": row["quick_summary"], "detailed_summary": row["detailed_summary"],
            "timeline": json.loads(row["timeline_json"]), "pending_items": json.loads(row["pending_items_json"]),
            "key_promises": json.loads(row["key_promises_json"]), "version": row["version"],
            "updated_at": row["updated_at"].isoformat() if row["updated_at"] else None,
        }

    # -------------------------------------------------------------
    # Smart Follow-up Tasks (F05)
    # -------------------------------------------------------------
    def save_tasks(self, tasks: list[FollowupTask], *, connection: Connection | None = None) -> None:
        self.ensure_schema()
        now = datetime.now(UTC)
        with nullcontext(connection) if connection is not None else self.engine.begin() as conn:
            # Serialize dedupe checks across concurrent analysis requests on PostgreSQL.
            for conversation_id in sorted({task.conversation_id for task in tasks if task.conversation_id}):
                conn.execute(select(self.conversations.c.id).where(
                    self.conversations.c.id == conversation_id,
                ).with_for_update())
            for t in tasks:
                # check dedupe_key
                if t.dedupe_key:
                    existing = conn.execute(
                        select(self.tasks.c.id).where(self.tasks.c.dedupe_key == t.dedupe_key)
                    ).scalar()
                    if existing:
                        continue  # avoid duplicate task creation

                tid = t.id or uuid4().hex
                conn.execute(
                    insert(self.tasks).values(
                        id=tid,
                        customer_id=t.customer_id,
                        conversation_id=t.conversation_id,
                        owner_sales_id=t.owner_sales_id,
                        task_type=t.task_type,
                        title=t.title,
                        description=t.description,
                        due_at=t.due_at,
                        due_window=t.due_window,
                        starts_at=t.starts_at,
                        ends_at=t.ends_at,
                        item_type=t.item_type,
                        priority=t.priority.value if hasattr(t.priority, "value") else str(t.priority),
                        status=t.status.value if hasattr(t.status, "value") else str(t.status),
                        source_message_ids_json=json.dumps(t.source_message_ids),
                        dedupe_key=t.dedupe_key,
                        created_at=now,
                    )
                )

    def list_tasks_for_customer(self, customer_id: str, *, connection: Connection | None = None,
                                include_booking_key: bool = False) -> list[dict[str, Any]]:
        self.ensure_schema()
        with nullcontext(connection) if connection is not None else self.engine.connect() as conn:
            details = self.intelligence_tables["activity_details"]
            rows = conn.execute(
                select(self.tasks, details.c.location).outerjoin(details, details.c.task_id == self.tasks.c.id)
                .where(self.tasks.c.customer_id == customer_id)
                .order_by(self.tasks.c.created_at.desc())
            ).mappings().all()

        return [
            {
                "id": r["id"],
                "customer_id": r["customer_id"],
                "conversation_id": r["conversation_id"],
                "owner_sales_id": r["owner_sales_id"],
                "task_type": r["task_type"],
                "title": r["title"],
                "description": r["description"],
                "due_at": r["due_at"].isoformat() if r["due_at"] else None,
                "due_window": r["due_window"],
                "starts_at": (r["starts_at"].replace(tzinfo=UTC) if r["starts_at"].tzinfo is None else r["starts_at"]).isoformat() if r["starts_at"] else None,
                "ends_at": (r["ends_at"].replace(tzinfo=UTC) if r["ends_at"].tzinfo is None else r["ends_at"]).isoformat() if r["ends_at"] else None,
                "item_type": r["item_type"],
                "location": r["location"] or "",
                "priority": r["priority"],
                "status": r["status"],
                "source_message_ids": json.loads(r["source_message_ids_json"]),
                "created_at": r["created_at"].isoformat() if r["created_at"] else None,
                **({"dedupe_key": r["dedupe_key"]} if include_booking_key else {}),
            }
            for r in rows
        ]

    def owns_task(self, task_id: str, advisor_id: str) -> bool:
        self.ensure_schema()
        with self.engine.connect() as connection:
            return connection.execute(
                select(self.tasks.c.id).outerjoin(
                    self.customers, self.customers.c.id == self.tasks.c.customer_id,
                ).where(self.tasks.c.id == task_id, (
                    (self.customers.c.advisor_id == advisor_id) |
                    ((self.tasks.c.customer_id.is_(None)) & (self.tasks.c.owner_sales_id == advisor_id))
                ))
            ).scalar_one_or_none() is not None

    def update_task_status(self, task_id: str, status: TaskStatus | str) -> bool:
        self.ensure_schema()
        status_str = status.value if isinstance(status, TaskStatus) else str(status)
        now = datetime.now(UTC)
        completed_at = now if status_str == "completed" else None
        with self.engine.begin() as conn:
            res = conn.execute(
                update(self.tasks)
                .where(self.tasks.c.id == task_id)
                .values(status=status_str, completed_at=completed_at)
            )
            return res.rowcount > 0

    def edit_task(self, task_id: str, changes: dict[str, Any]) -> bool:
        self.ensure_schema()
        with self.engine.begin() as conn:
            return conn.execute(update(self.tasks).where(self.tasks.c.id == task_id).values(**changes)).rowcount > 0

    def save_profile_override(self, conversation_id: str, field: str, value: Any, advisor_id: str) -> None:
        """Serialize field edits and preserve confirmations across future AI analyses."""
        self.ensure_schema()
        with self.engine.begin() as conn:
            self.lock_chat(conn, conversation_id)
            customer_id = self.owned_conversation(conversation_id, advisor_id, connection=conn)["customer_id"]
            previous = conn.execute(select(self.recommendations.c.payload_json).where(
                self.recommendations.c.conversation_id.in_(select(self.conversations.c.id).where(self.conversations.c.customer_id == customer_id)),
                self.recommendations.c.type == "profile_overrides",
            ).order_by(self.recommendations.c.created_at.desc(), self.recommendations.c.id.desc()).limit(1)).scalar_one_or_none()
            overrides = json.loads(previous or "{}")
            overrides[field] = {"value": value, "advisor_id": advisor_id, "updated_at": datetime.now(UTC).isoformat()}
            conn.execute(insert(self.recommendations).values(
                id=uuid4().hex, conversation_id=conversation_id, type="profile_overrides",
                payload_json=json.dumps(overrides, ensure_ascii=False), status="confirmed", created_at=datetime.now(UTC),
            ))
            self.emit_conversation(conn, "crm.changed", conversation_id)

    # -------------------------------------------------------------
    # Lead Classification & Scoring (F06)
    # -------------------------------------------------------------
    def save_lead_score(self, status: LeadStatus) -> None:
        self.ensure_schema()
        now = datetime.now(UTC)
        with self.engine.begin() as conn:
            conn.execute(delete(self.lead_scores).where(self.lead_scores.c.customer_id == status.customer_id))
            conn.execute(
                insert(self.lead_scores).values(
                    customer_id=status.customer_id,
                    stage=status.stage.value if hasattr(status.stage, "value") else str(status.stage),
                    score=0,
                    action_priority="medium",
                    rationale=status.rationale,
                    breakdown_json="[]",
                    updated_at=now,
                )
            )

    def get_lead_score(self, customer_id: str) -> dict[str, Any] | None:
        self.ensure_schema()
        with self.engine.connect() as conn:
            row = conn.execute(
                select(self.lead_scores).where(self.lead_scores.c.customer_id == customer_id)
            ).mappings().first()
            if row:
                return self._lead_data(row)
        return None

    @staticmethod
    def _lead_data(row) -> dict[str, Any]:
        return {
            "customer_id": row["customer_id"], "stage": row["stage"] if row["stage"] in LeadStage._value2member_map_ else None,
            "rationale": row["rationale"],
            "updated_at": row["updated_at"].isoformat() if row["updated_at"] else None,
        }

    # -------------------------------------------------------------
    # Sales Preferences (Feature Flags F03 & F04)
    # -------------------------------------------------------------
    def get_preferences(self, advisor_id: str) -> SalesPreferences:
        self.ensure_schema()
        with self.engine.connect() as conn:
            row = conn.execute(
                select(self.preferences).where(self.preferences.c.advisor_id == advisor_id)
            ).mappings().first()
            if row:
                return SalesPreferences(
                    advisor_id=row["advisor_id"],
                    draft_enabled=row["draft_enabled"],
                    notifications_enabled=row["notifications_enabled"],
                )
        return SalesPreferences(advisor_id=advisor_id, draft_enabled=False, notifications_enabled=True)

    def update_preferences(self, prefs: SalesPreferences) -> SalesPreferences:
        self.ensure_schema()
        now = datetime.now(UTC)
        with self.engine.begin() as conn:
            conn.execute(delete(self.preferences).where(self.preferences.c.advisor_id == prefs.advisor_id))
            conn.execute(
                insert(self.preferences).values(
                    advisor_id=prefs.advisor_id,
                    nba_enabled=False,
                    draft_enabled=prefs.draft_enabled,
                    notifications_enabled=prefs.notifications_enabled,
                    updated_at=now,
                )
            )
        return prefs

    # -------------------------------------------------------------
    # Recommendations & Drafts Cache
    # -------------------------------------------------------------
    def save_recommendation_or_draft(
        self,
        conversation_id: str,
        rec_type: str,
        payload: dict[str, Any],
        *,
        connection: Connection | None = None,
    ) -> str:
        self.ensure_schema()
        now = datetime.now(UTC)
        rid = uuid4().hex
        with nullcontext(connection) if connection is not None else self.engine.begin() as conn:
            customer_id = None
            if rec_type == "lead_stage_override":
                self.lock_chat(conn, conversation_id)
                advisor_id = payload.get("advisor_id")
                if advisor_id:
                    customer_id = self.owned_conversation(conversation_id, advisor_id, connection=conn)["customer_id"]
                    metadata = self.get_conversation_metadata(conversation_id, connection=conn)
                    previous = metadata["override"].get("stage")
                    stage = payload["stage"]
                    reason = payload.get("reason", "")
                    if previous == stage:
                        return rid
                    stages = list(LeadStage)
                    if previous in (LeadStage.WON, LeadStage.LOST):
                        if stage in (None, LeadStage.WON, LeadStage.LOST):
                            raise ValueError("Hãy mở lại cơ hội vào một giai đoạn đang chăm sóc và nhập lý do.")
                        if not reason:
                            raise ValueError("Cần lý do mở lại cơ hội.")
                    elif previous in stages and stage in stages and stages.index(stage) < stages.index(previous) and not reason:
                        raise ValueError("Cần lý do khi đưa cơ hội về giai đoạn trước.")
                    payload = {**payload, "previous_stage": previous}
            conn.execute(
                insert(self.recommendations).values(
                    id=rid,
                    conversation_id=conversation_id,
                    type=rec_type,
                    payload_json=json.dumps(payload, ensure_ascii=False, default=str),
                    status="generated",
                    created_at=now,
                )
            )
            if rec_type == "lead_stage_override":
                if customer_id:
                    self.record_customer_event(conn, customer_id, "lead_stage", advisor_id,
                                               stage=payload["stage"], previous_stage=payload["previous_stage"],
                                               reason=payload.get("reason", ""))
                self.emit_conversation(conn, "crm.changed", conversation_id)
                self.emit(conn, "manager.changed", "manager", role="manager", state="lead")
        return rid

    def get_latest_recommendation(self, conversation_id: str, rec_type: str, *, connection=None) -> dict[str, Any] | None:
        self.ensure_schema()
        with nullcontext(connection) if connection is not None else self.engine.connect() as conn:
            row = conn.execute(
                select(self.recommendations)
                .where(
                    self.recommendations.c.conversation_id == conversation_id,
                    self.recommendations.c.type == rec_type,
                )
                .order_by(self.recommendations.c.created_at.desc())
                .limit(1)
            ).mappings().first()
            if row:
                return json.loads(row["payload_json"])
        return None

    # -------------------------------------------------------------
    # Showroom and availability primitives
    # -------------------------------------------------------------
    def list_active_showrooms(self) -> list[dict[str, Any]]:
        self.ensure_schema()
        with self.engine.connect() as conn:
            return [dict(row) for row in conn.execute(select(self.showrooms).where(self.showrooms.c.status == "active").order_by(self.showrooms.c.name)).mappings()]

    def active_showroom_advisors(self, showroom_id: str) -> set[str]:
        self.ensure_schema()
        membership = self.advisor_showrooms.c
        with self.engine.connect() as conn:
            return set(conn.scalars(select(membership.advisor_id).where(
                membership.showroom_id == showroom_id, membership.active.is_(True),
            )))

    def advisor_is_member(self, advisor_id: str, showroom_id: str) -> bool:
        self.ensure_schema()
        with self.engine.connect() as conn:
            return conn.execute(select(self.advisor_showrooms.c.advisor_id).where(
                self.advisor_showrooms.c.advisor_id == advisor_id,
                self.advisor_showrooms.c.showroom_id == showroom_id,
                self.advisor_showrooms.c.active.is_(True),
            )).first() is not None

    def advisor_has_leave(self, advisor_id: str, starts_at: datetime, ends_at: datetime) -> bool:
        self.ensure_schema()
        with self.engine.connect() as conn:
            return conn.execute(select(self.advisor_leaves.c.id).where(
                self.advisor_leaves.c.advisor_id == advisor_id,
                self.advisor_leaves.c.starts_at < ends_at,
                self.advisor_leaves.c.ends_at > starts_at,
            )).first() is not None

    def lock_assignments(self, connection: Connection) -> None:
        # Selection, capacity settings, queue assignment and handover share this lock.
        self.lock_schedule(connection, "__customer-assignment__")

    def lock_schedule(self, connection: Connection, *advisor_ids: str) -> None:
        if connection.dialect.name == "postgresql":
            for advisor_id in sorted(set(advisor_ids)):
                digest = sha256(f"advisor-schedule:{advisor_id}".encode()).digest()
                connection.execute(text("SELECT pg_advisory_xact_lock(:key)"),
                                   {"key": int.from_bytes(digest[:8], "big", signed=True)})
        elif connection.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN IMMEDIATE")

    @contextmanager
    def appointment_write(self):
        try:
            yield
        except IntegrityError as exc:
            if CONFLICT in str(exc.orig):
                raise AppointmentConflictError("Khung giờ vừa được giữ hoặc đặt. Vui lòng chọn giờ khác.") from exc
            raise

    def release_booking_holds(self, connection, *booking_ids):
        connection.execute(delete(self.appointment_holds).where(self.appointment_holds.c.booking_id.in_(booking_ids)))

    def appointment_blocks(self, connection, advisor_id, start, end, *, exclude_id=None, hold_user_id=None):
        start, end = start.astimezone(UTC), end.astimezone(UTC)
        tasks = self.tasks.c
        appointments = select(tasks.starts_at, tasks.ends_at).where(
            tasks.owner_sales_id == advisor_id, tasks.item_type == "appointment",
            tasks.status.in_(ACTIVE_APPOINTMENTS),
            tasks.starts_at < end, tasks.ends_at > start,
        )
        if exclude_id is not None:
            appointments = appointments.where(tasks.id != exclude_id)
        leaves = self.advisor_leaves.c
        leave = select(leaves.starts_at, leaves.ends_at).where(leaves.advisor_id == advisor_id,
                                                              leaves.starts_at < end, leaves.ends_at > start)
        holds = self.appointment_holds.c
        reserved = select(holds.starts_at, holds.ends_at).where(
            holds.advisor_id == advisor_id, holds.expires_at > datetime.now(UTC),
            holds.starts_at < end, holds.ends_at > start,
        )
        if hold_user_id is not None:
            reserved = reserved.where(holds.auth_user_id != hold_user_id)
        return [(a.replace(tzinfo=a.tzinfo or UTC), b.replace(tzinfo=b.tzinfo or UTC))
                for a, b in connection.execute(appointments.union_all(leave, reserved))]

    def ensure_appointment_slot(self, connection, advisor_id, start, end, *, exclude_id=None, showroom_id=None):
        from backend.app.services.advisor_availability import TZ, alternative_slots, working_windows

        windows = working_windows(self, connection, advisor_id, start.astimezone(TZ).date(), showroom_id=showroom_id)
        outside_hours = windows is not None and not any(a <= start and end <= b for a, b in windows)
        if outside_hours or self.appointment_blocks(connection, advisor_id, start, end, exclude_id=exclude_id):
            message = ("Khung giờ nằm ngoài ca làm việc của tư vấn viên." if outside_hours else
                       "Khung giờ đã có lịch hẹn, đang giữ chỗ hoặc tư vấn viên đang nghỉ.")
            raise AppointmentConflictError(message, alternatives=alternative_slots(
                self, connection, advisor_id, start, end, showroom_id=showroom_id, exclude_id=exclude_id,
            ))

    def advisor_has_conflict(self, advisor_id: str, starts_at: datetime, ends_at: datetime) -> bool:
        self.ensure_schema()
        with self.engine.connect() as conn:
            return bool(self.appointment_blocks(conn, advisor_id, starts_at, ends_at))
