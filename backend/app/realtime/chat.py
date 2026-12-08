"""Participant checks, idempotent sends and monotonic delivery/read cursors."""
from contextlib import nullcontext

from sqlalchemy import Column, DateTime, Integer, String, Table, and_, func, insert, select, update

from backend.app.models.sales_copilot import SenderRole
from backend.app.realtime.events import metadata

receipts = Table(
    "live_chat_receipts", metadata,
    Column("conversation_id", String(120), primary_key=True),
    Column("user_id", String(120), primary_key=True),
    Column("delivered_seq", Integer, nullable=False),
    Column("read_seq", Integer, nullable=False),
)
presence = Table(
    "live_advisor_presence", metadata,
    Column("id", String(32), primary_key=True),
    Column("advisor_id", String(120), index=True, nullable=False),
    Column("activity", String(32), nullable=False),
    Column("expires", DateTime(timezone=True), index=True, nullable=False),
)


class ChatAccess:
    def __init__(self, repository, store):
        self.repo = repository
        self.store = store

    def participants(self, conversation_id, connection=None):
        r = self.repo
        with nullcontext(connection) if connection is not None else r.engine.connect() as conn:
            row = conn.execute(select(r.customers.c.id, r.customers.c.advisor_id, r.customers.c.auth_user_id)
                               .join(r.conversations, r.customers.c.id == r.conversations.c.customer_id)
                               .where(r.conversations.c.id == conversation_id)).mappings().first()
        if row is None:
            raise LookupError(conversation_id)
        return row["advisor_id"], row["auth_user_id"], row["id"]

    def require(self, user, conversation_id, connection=None):
        advisor, customer, cid = self.participants(conversation_id, connection)
        actor = {"advisor": advisor, "customer": customer}.get(str(user.role))
        if actor != user.user_id:
            raise LookupError(conversation_id)
        return advisor, customer, cid

    def page(self, user, conversation_id, before_seq):
        role = str(user.role)
        if role not in ("advisor", "customer"):
            raise LookupError(conversation_id)
        with self.repo.conversation_read(conversation_id, user.user_id, customer=role == "customer") as conn:
            return self.repo.list_messages(conversation_id, limit=30, before_seq=before_seq, connection=conn,
                                           sender_roles=(SenderRole.SALES, SenderRole.CUSTOMER))

    def unread_counts(self, user, conversation_ids, connection=None):
        if not conversation_ids:
            return {}
        m = self.repo.messages.c
        read_join = self.repo.messages.outerjoin(receipts, and_(
            m.conversation_id == receipts.c.conversation_id, receipts.c.user_id == user.user_id
        ))
        incoming = "customer" if str(user.role) == "advisor" else "sales"
        with nullcontext(connection) if connection is not None else self.repo.engine.connect() as conn:
            return dict(conn.execute(select(m.conversation_id, func.count()).select_from(read_join).where(
                m.conversation_id.in_(conversation_ids), m.sender_role == incoming,
                m.seq > func.coalesce(receipts.c.read_seq, 0),
            ).group_by(m.conversation_id)).all())

    def receipt_state(self, user, conversation_id):
        advisor, customer, _ = self.require(user, conversation_id)
        members = [actor for actor in (advisor, customer) if actor]
        with self.repo.engine.connect() as conn:
            rows = {row.user_id: {"delivered_seq": row.delivered_seq, "read_seq": row.read_seq}
                    for row in conn.execute(select(receipts).where(
                        receipts.c.conversation_id == conversation_id, receipts.c.user_id.in_(members)))}
            head = conn.scalar(select(func.max(self.repo.messages.c.seq))
                               .where(self.repo.messages.c.conversation_id == conversation_id)) or 0
        empty = {"delivered_seq": 0, "read_seq": 0}
        counterpart = customer if str(user.role) == "advisor" else advisor
        own = rows.get(user.user_id, empty)
        with self.repo.engine.connect() as conn:
            unread = conn.scalar(select(func.count()).select_from(self.repo.messages).where(
                self.repo.messages.c.conversation_id == conversation_id,
                self.repo.messages.c.sender_role == ("customer" if str(user.role) == "advisor" else "sales"),
                self.repo.messages.c.seq > own["read_seq"],
            ))
        return {"self": own, "peer": rows.get(counterpart, empty), "head": head, "unread_count": unread}

    def receive(self, user, cid, seq, read):
        with self.repo.engine.begin() as conn:
            # Serialize receipts and appends under the existing conversation row.
            self.repo.lock_chat(conn, cid)
            advisor, customer, _ = self.require(user, cid, conn)
            head = conn.scalar(select(func.max(self.repo.messages.c.seq))
                               .where(self.repo.messages.c.conversation_id == cid)) or 0
            if seq > head:
                raise ValueError("Unknown message sequence")
            key = (receipts.c.conversation_id == cid, receipts.c.user_id == user.user_id)
            old = conn.execute(select(receipts).where(*key)).first()
            delivered = max(old.delivered_seq if old else 0, seq)
            seen = max(old.read_seq if old else 0, seq if read else 0)
            if old and (delivered, seen) == (old.delivered_seq, old.read_seq):
                return
            if old:
                conn.execute(update(receipts).where(*key).values(delivered_seq=delivered, read_seq=seen))
            else:
                conn.execute(insert(receipts).values(conversation_id=cid, user_id=user.user_id,
                                                     delivered_seq=delivered, read_seq=seen))
            for actor in (advisor, customer):
                if actor:
                    self.store.append(conn, "chat.receipt", "conversation", cid, recipient=actor,
                                      seq=seen if read else delivered, state="read" if read else "delivered")
