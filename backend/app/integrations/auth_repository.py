"""SQL persistence for local users and opaque authentication sessions."""

from __future__ import annotations

from datetime import datetime
from functools import wraps
from threading import Lock

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    delete,
    insert,
    select,
    update,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from backend.app.integrations.practice_persistence import normalize_database_url
from backend.app.models.auth import (
    AccountAlreadyExistsError,
    AdvisorAccount,
    AuthenticatedUser,
    StoredSession,
    StoredUser,
    UserRole,
)


def _offload_sql(function):
    """Keep each synchronous SQL transaction in one worker, outside the event loop."""
    @wraps(function)
    async def run(*args, **kwargs):
        return await run_in_threadpool(function, *args, **kwargs)
    return run


class SQLAuthRepository:
    live_events = None

    def __init__(self, database_url: str, *, engine: Engine | None = None) -> None:
        self._engine = engine or create_engine(normalize_database_url(database_url), pool_pre_ping=True)
        metadata = MetaData()
        self._users = Table(
            "users",
            metadata,
            Column("user_id", String(120), primary_key=True),
            Column("username", String(120), nullable=False, unique=True, index=True),
            Column("display_name", String(200), nullable=False),
            Column("role", String(20), nullable=False),
            Column("password_hash", String(256), nullable=False),
            Column("password_salt", String(256), nullable=False),
            Column("password_iterations", Integer, nullable=False),
            Column("active", Boolean, nullable=False, default=True),
        )
        self._sessions = Table(
            "auth_sessions",
            metadata,
            Column("token_hash", String(64), primary_key=True),
            Column("user_id", String(120), nullable=False, index=True),
            Column("created_at", DateTime(timezone=True), nullable=False),
            Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
        )
        self._password_change_required = Table(
            "password_change_required",
            metadata,
            Column("user_id", String(120), primary_key=True),
        )
        self._metadata = metadata
        self._schema_ready = False
        self._schema_lock = Lock()

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._schema_lock:
            if not self._schema_ready:
                self._metadata.create_all(self._engine)
                self._schema_ready = True

    @_offload_sql
    def upsert_user(self, user: StoredUser) -> None:
        """Create or replace one explicitly seeded local user."""
        self._ensure_schema()
        values = user.model_dump(mode="json", exclude={"must_change_password"})
        with self._engine.begin() as connection:
            connection.execute(delete(self._sessions).where(self._sessions.c.user_id == user.user_id))
            connection.execute(delete(self._users).where(self._users.c.user_id == user.user_id))
            # A renamed seeded user must not collide with another account.
            connection.execute(delete(self._users).where(self._users.c.username == user.username))
            connection.execute(insert(self._users).values(**values))

    @_offload_sql
    def create_user(self, user: StoredUser, *, require_password_change: bool = False, provision=None, record=None) -> None:
        """Insert without replacing an account or invalidating its sessions."""
        self._ensure_schema()
        try:
            with self._engine.begin() as connection:
                if provision is not None:
                    provision(user.user_id, connection)
                connection.execute(
                    insert(self._users).values(**user.model_dump(mode="json", exclude={"must_change_password"}))
                )
                if require_password_change:
                    connection.execute(insert(self._password_change_required).values(user_id=user.user_id))
                if record is not None:
                    record(connection, user)
                if self.live_events is not None and user.role == "advisor":
                    self.live_events.append(connection, "manager.changed", "manager", role="manager", state="account")
        except IntegrityError as exc:
            raise AccountAlreadyExistsError("username already exists") from exc

    @_offload_sql
    def user_by_username(self, username: str) -> StoredUser | None:
        self._ensure_schema()
        query = select(self._users).where(self._users.c.username == username)
        with self._engine.connect() as connection:
            row = connection.execute(query).mappings().first()
        return StoredUser.model_validate(dict(row)) if row else None

    @_offload_sql
    def manager_exists(self) -> bool:
        self._ensure_schema()
        with self._engine.connect() as connection:
            row = connection.execute(
                select(self._users.c.user_id).where(self._users.c.role == UserRole.MANAGER.value).limit(1)
            ).first()
        return row is not None

    @_offload_sql
    def requires_password_change(self, user_id: str) -> bool:
        self._ensure_schema()
        with self._engine.connect() as connection:
            row = connection.execute(
                select(self._password_change_required.c.user_id).where(
                    self._password_change_required.c.user_id == user_id
                )
            ).first()
        return row is not None

    @_offload_sql
    def update_password(self, user_id: str, password_hash: str, password_salt: str, iterations: int, *,
                        expected_hash: str) -> bool:
        self._ensure_schema()
        with self._engine.begin() as connection:
            users = self._users.c
            result = connection.execute(
                update(self._users)
                .where(users.user_id == user_id, users.active.is_(True), users.password_hash == expected_hash)
                .values(
                    password_hash=password_hash,
                    password_salt=password_salt,
                    password_iterations=iterations,
                )
            )
            if not result.rowcount:
                return False
            connection.execute(
                delete(self._password_change_required).where(self._password_change_required.c.user_id == user_id)
            )
            connection.execute(delete(self._sessions).where(self._sessions.c.user_id == user_id))
            return True

    @_offload_sql
    def update_display_name(self, user_id: str, display_name: str) -> None:
        self._ensure_schema()
        with self._engine.begin() as connection:
            connection.execute(
                update(self._users)
                .where(self._users.c.user_id == user_id)
                .values(display_name=display_name)
            )

    @_offload_sql
    def rename_advisor(self, advisor_id: str, display_name: str, *, record=None) -> AuthenticatedUser | None:
        self._ensure_schema()
        users = self._users.c
        with self._engine.begin() as conn:
            target = (users.user_id == advisor_id) & (users.role == UserRole.ADVISOR.value) & users.active.is_(True)
            previous = None
            if record is not None:
                if conn.dialect.name == "sqlite":
                    conn.exec_driver_sql("BEGIN IMMEDIATE")
                previous = conn.scalar(select(users.display_name).where(target).with_for_update())
            row = conn.execute(update(self._users).where(
                target,
            ).values(display_name=display_name).returning(
                users.user_id, users.username, users.display_name, users.role,
            )).mappings().first()
            if row is None:
                return None
            if record is not None and previous != display_name:
                record(conn, advisor_id, previous, display_name)
            must_change = bool(conn.scalar(select(self._password_change_required.c.user_id)
                                           .where(self._password_change_required.c.user_id == advisor_id)))
            if self.live_events is not None:
                self.live_events.append(conn, "manager.changed", "manager", role="manager", state="account")
            return AuthenticatedUser.model_validate(dict(row) | {"must_change_password": must_change})

    @_offload_sql
    def active_advisors(self) -> list[AuthenticatedUser]:
        """Return public identities only; never expose password fields."""
        self._ensure_schema()
        query = (
            select(self._users.c.user_id, self._users.c.username, self._users.c.display_name, self._users.c.role,
                   self._password_change_required_for(self._users.c.user_id))
            .where(self._users.c.role == UserRole.ADVISOR.value, self._users.c.active.is_(True))
            .order_by(self._users.c.display_name, self._users.c.user_id)
        )
        with self._engine.connect() as connection:
            return [AuthenticatedUser.model_validate(dict(row)) for row in connection.execute(query).mappings()]

    def _password_change_required_for(self, user_id):
        pending = self._password_change_required.c.user_id
        return select(pending).where(pending == user_id).exists().label("must_change_password")

    @_offload_sql
    def staff_accounts(self, role: UserRole) -> list[AdvisorAccount]:
        self._ensure_schema()
        users = self._users.c
        query = select(users.user_id, users.username, users.display_name, users.role, users.active,
                       self._password_change_required_for(users.user_id)).where(
            users.role == role,
        ).order_by(users.display_name, users.user_id)
        with self._engine.connect() as connection:
            return [AdvisorAccount.model_validate(dict(row)) for row in connection.execute(query).mappings()]

    def account_has_role(self, conn, user_id, role):
        users = self._users.c
        return conn.scalar(select(users.user_id).where(users.user_id == user_id, users.role == role)) is not None

    @_offload_sql
    def customer_statuses(self, user_ids):
        if not user_ids:
            return {}
        self._ensure_schema()
        users = self._users.c
        with self._engine.connect() as conn:
            return dict(conn.execute(select(users.user_id, users.active).where(
                users.user_id.in_(user_ids), users.role == UserRole.CUSTOMER,
            )).tuples().all())

    def customer_is_active(self, conn, user_id):
        users = self._users.c
        return conn.scalar(select(users.active).where(
            users.user_id == user_id, users.role == UserRole.CUSTOMER,
        )) is True

    @_offload_sql
    def set_account_active(self, resource_id, active, *, role, lock, guard, record, resolve=None):
        self._ensure_schema()
        users = self._users.c
        with self._engine.begin() as conn:
            lock(conn)
            user_id = resolve(conn, resource_id) if resolve is not None else resource_id
            target = (users.user_id == user_id) & (users.role == role)
            changed = conn.execute(update(self._users).where(target, users.active != active).values(active=active))
            if not changed.rowcount:
                if conn.scalar(select(users.user_id).where(target)) is None:
                    raise LookupError(resource_id)
                return
            if not active:
                guard(conn, resource_id, user_id)
                conn.execute(delete(self._sessions).where(self._sessions.c.user_id == user_id))
            record(conn, resource_id, active)
            if self.live_events is not None:
                self.live_events.append(conn, "manager.changed", "manager", role="manager", state="account")

    def assignment_accounts(self, connection, *, lock=False):
        users = self._users.c
        query = select(users.user_id, users.display_name, users.role, self._password_change_required_for(users.user_id)).where(
            users.active.is_(True), users.role.in_((UserRole.ADVISOR.value, UserRole.MANAGER.value)),
        ).order_by(users.user_id)
        if lock and connection.dialect.name == "postgresql":
            query = query.with_for_update(read=True, of=self._users)
        return list(connection.execute(query).mappings())

    @_offload_sql
    def active_advisor(self, user_id: str) -> AuthenticatedUser | None:
        self._ensure_schema()
        query = select(
            self._users.c.user_id, self._users.c.username, self._users.c.display_name, self._users.c.role,
            self._password_change_required_for(self._users.c.user_id),
        ).where(
            self._users.c.user_id == user_id,
            self._users.c.role == UserRole.ADVISOR.value,
            self._users.c.active.is_(True),
        )
        with self._engine.connect() as connection:
            row = connection.execute(query).mappings().first()
        return AuthenticatedUser.model_validate(dict(row)) if row else None

    @_offload_sql
    def create_session(self, session: StoredSession, *, expected_hash: str | None = None) -> bool:
        self._ensure_schema()
        with self._engine.begin() as connection:
            if expected_hash is not None:
                users = self._users.c
                # Serialize session issuance with credential changes and deactivation.
                result = connection.execute(update(self._users).where(
                    users.user_id == session.user_id, users.active.is_(True),
                    users.password_hash == expected_hash,
                ).values(active=users.active))
                if not result.rowcount:
                    return False
            # Reclaim expired rows on login, never on the authenticated read path.
            connection.execute(delete(self._sessions).where(self._sessions.c.expires_at <= session.created_at))
            connection.execute(insert(self._sessions).values(**session.model_dump()))
            return True

    @_offload_sql
    def user_for_session(self, token_hash: str, now: datetime) -> AuthenticatedUser | None:
        self._ensure_schema()
        query = (
            select(
                self._users.c.user_id,
                self._users.c.username,
                self._users.c.display_name,
                self._users.c.role,
                select(self._password_change_required.c.user_id)
                .where(self._password_change_required.c.user_id == self._users.c.user_id)
                .exists().label("must_change_password"),
            )
            .select_from(self._sessions.join(self._users, self._sessions.c.user_id == self._users.c.user_id))
            .where(self._sessions.c.token_hash == token_hash)
            .where(self._sessions.c.expires_at > now)
            .where(self._users.c.active.is_(True))
        )
        with self._engine.connect() as connection:
            row = connection.execute(query).mappings().first()
        if row is None:
            return None
        return AuthenticatedUser(
            user_id=row.user_id,
            username=row.username,
            display_name=row.display_name,
            role=UserRole(row.role),
            must_change_password=row.must_change_password,
        )

    @_offload_sql
    def delete_session(self, token_hash: str) -> None:
        self._ensure_schema()
        with self._engine.begin() as connection:
            connection.execute(delete(self._sessions).where(self._sessions.c.token_hash == token_hash))
