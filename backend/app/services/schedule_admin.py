"""Manager edits to the same shifts and blocks used by live booking."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select

from backend.app.integrations.appointment_guards import ACTIVE_APPOINTMENTS
from backend.app.integrations.sales_copilot_repository import AssignmentQueueConflict
from backend.app.services.advisor_availability import TZ, working_windows


class ScheduleAdmin:
    def __init__(self, repo, audit):
        self.repo = repo
        self.audit = audit
        repo.ensure_schema()
        audit.ensure_schema()

    def list(self, advisor_id):
        shifts = self.repo.advisor_schedules
        blocks = self.repo.advisor_leaves
        with self.repo.engine.connect() as conn:
            return {
                "shifts": [dict(row) for row in conn.execute(select(shifts).where(
                    shifts.c.advisor_id == advisor_id,
                ).order_by(shifts.c.active.desc(), shifts.c.weekday, shifts.c.starts_at, shifts.c.id)).mappings()],
                "blocks": [self._block(row) for row in conn.execute(select(blocks).where(
                    blocks.c.advisor_id == advisor_id, blocks.c.ends_at > datetime.now(UTC),
                ).order_by(blocks.c.starts_at, blocks.c.id)).mappings()],
            }

    @staticmethod
    def _block(row):
        return dict(row) | {key: row[key].replace(tzinfo=row[key].tzinfo or UTC).isoformat()
                            for key in ("starts_at", "ends_at")}

    def _commitments(self, conn, advisor_id, now):
        tasks = self.repo.tasks.c
        holds = self.repo.appointment_holds.c
        details = self.repo.intelligence_tables["activity_details"]
        rooms = self.repo.showrooms.c
        room_id_for_location = select(rooms.id).where(rooms.name == details.c.location).order_by(rooms.id).limit(1)
        confirmed = select(tasks.starts_at, tasks.ends_at, room_id_for_location.scalar_subquery()).select_from(
            self.repo.tasks.outerjoin(details, details.c.task_id == tasks.id),
        ).where(
            tasks.owner_sales_id == advisor_id, tasks.item_type == "appointment",
            tasks.status.in_(ACTIVE_APPOINTMENTS), tasks.ends_at > now,
        )
        reserved = select(holds.starts_at, holds.ends_at, holds.showroom_id).where(
            holds.advisor_id == advisor_id, holds.expires_at > now,
        )
        return [(start.replace(tzinfo=start.tzinfo or UTC), end.replace(tzinfo=end.tzinfo or UTC), room)
                for start, end, room in conn.execute(confirmed.union_all(reserved))]

    def save_shift(self, actor, advisor_id, shift_id, values, active_accounts):
        repo = self.repo
        table = repo.advisor_schedules
        match = (table.c.id == shift_id) & (table.c.advisor_id == advisor_id)
        with repo.engine.begin() as conn:
            repo.lock_assignments(conn)
            if conn.dialect.name == "postgresql":
                repo.lock_schedule(conn, advisor_id)
            if advisor_id not in active_accounts(conn):
                raise LookupError(advisor_id)
            old = conn.execute(select(table).where(match)).mappings().first() if shift_id else None
            if shift_id and old is None:
                raise LookupError(shift_id)
            if values is None:
                if not old["active"]:
                    return dict(old)
                values = dict(old) | {"active": False}
            else:
                room = repo.showrooms.c
                member = repo.advisor_showrooms.c
                if not conn.scalar(select(room.id).join(repo.advisor_showrooms, member.showroom_id == room.id).where(
                    room.id == values["showroom_id"], room.status == "active",
                    member.advisor_id == advisor_id, member.active.is_(True),
                )):
                    raise ValueError("Tư vấn viên phải thuộc showroom đang hoạt động.")
                overlaps = select(table.c.id).where(
                    table.c.advisor_id == advisor_id, table.c.weekday == values["weekday"],
                    table.c.active.is_(True), table.c.starts_at < values["ends_at"],
                    table.c.ends_at > values["starts_at"],
                )
                if old is not None:
                    overlaps = overlaps.where(table.c.id != shift_id)
                if conn.scalar(overlaps.limit(1)):
                    raise AssignmentQueueConflict("Ca làm việc trùng giờ với ca khác của tư vấn viên.")
                values = values | {"active": True}

            saved = values | {"id": shift_id or uuid4().hex, "advisor_id": advisor_id}
            if old is not None:
                conn.execute(table.update().where(match).values(**saved))
            else:
                conn.execute(table.insert().values(**saved))

            for start, end, room in self._commitments(conn, advisor_id, datetime.now(UTC)):
                windows = working_windows(repo, conn, advisor_id, start.astimezone(TZ).date(), showroom_id=room)
                if windows is not None and not any(first <= start and end <= last for first, last in windows):
                    raise AssignmentQueueConflict("Thay đổi làm mất khung giờ của lịch hẹn hoặc giữ chỗ hiện tại.")
            self._record(conn, actor, advisor_id, "shift", saved["id"], dict(old) if old else None, saved)
            return saved

    def save_block(self, actor, advisor_id, block_id, values, active_accounts):
        repo = self.repo
        table = repo.advisor_leaves
        match = (table.c.id == block_id) & (table.c.advisor_id == advisor_id)
        with repo.engine.begin() as conn:
            repo.lock_assignments(conn)
            if conn.dialect.name == "postgresql":
                repo.lock_schedule(conn, advisor_id)
            if advisor_id not in active_accounts(conn):
                raise LookupError(advisor_id)
            now = datetime.now(UTC)
            if values is None:
                old = conn.execute(select(table).where(match)).mappings().first()
                if old is None:
                    raise LookupError(block_id)
                if old["starts_at"].replace(tzinfo=old["starts_at"].tzinfo or UTC) <= now:
                    raise AssignmentQueueConflict("Chỉ có thể hủy khoảng nghỉ chưa bắt đầu.")
                conn.execute(table.delete().where(match))
                self._record(conn, actor, advisor_id, "block", block_id, self._block(old), None)
                return None
            start, end = values["starts_at"], values["ends_at"]
            if start <= now:
                raise ValueError("Giờ bắt đầu phải ở tương lai.")
            if repo.appointment_blocks(conn, advisor_id, start, end):
                raise AssignmentQueueConflict("Khoảng nghỉ trùng lịch hẹn, giữ chỗ hoặc khoảng nghỉ khác.")
            saved = values | {"id": uuid4().hex, "advisor_id": advisor_id}
            conn.execute(table.insert().values(**saved))
            result = self._block(saved)
            self._record(conn, actor, advisor_id, "block", saved["id"], None, result)
            return result

    def _record(self, conn, actor, advisor_id, kind, item_id, before, after):
        self.audit.record("ADVISOR_SCHEDULE_CHANGED", actor, "manager", kind, item_id,
                          "Quản lý cập nhật lịch làm việc của tư vấn viên.",
                          {"advisor_id": advisor_id, "before": before, "after": after}, connection=conn)
        self.repo.emit(conn, "manager.changed", "manager", role="manager", state="schedule")
