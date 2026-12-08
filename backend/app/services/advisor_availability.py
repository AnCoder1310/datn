"""Working hours and free slots in the showroom's local time zone."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def working_windows(repo, conn, advisor_id, day, *, showroom_id=None, require_shift=False):
    shifts = repo.advisor_schedules.c
    rows = conn.execute(select(shifts.weekday, shifts.starts_at, shifts.ends_at, shifts.showroom_id, shifts.active)
        .where(shifts.advisor_id == advisor_id)).all()
    if not rows and not require_shift:
        return None
    return [
        (datetime.combine(day, time.fromisoformat(row.starts_at), TZ),
         datetime.combine(day, time.fromisoformat(row.ends_at), TZ))
        for row in rows if row.active and row.weekday == day.weekday() and (showroom_id is None or row.showroom_id == showroom_id)
    ]


def free_slots(repo, conn, advisor_id, day, *, after, duration, showroom_id=None,
               require_shift=False, exclude_id=None, hold_user_id=None):
    windows = working_windows(repo, conn, advisor_id, day, showroom_id=showroom_id, require_shift=require_shift)
    if windows is None:
        windows = [(datetime.combine(day, time(8), TZ), datetime.combine(day, time(18), TZ))]
    if not windows:
        return []
    midnight = datetime.combine(day, time.min, TZ).astimezone(UTC)
    blocked = repo.appointment_blocks(conn, advisor_id, midnight, midnight + timedelta(days=1),
                                      exclude_id=exclude_id, hold_user_id=hold_user_id)
    slots = set()
    for start, boundary in windows:
        while start + duration <= boundary:
            end = start + duration
            if start > after and not any(start < blocked_end and end > blocked_start for blocked_start, blocked_end in blocked):
                slots.add(start)
            start += timedelta(minutes=30)
    return sorted(slots)


def alternative_slots(repo, conn, advisor_id, start, end, *, showroom_id=None, exclude_id=None):
    now = datetime.now(UTC)
    day = max(start, now).astimezone(TZ).date()
    duration = end - start
    alternatives = []
    for offset in range(8):
        options = free_slots(repo, conn, advisor_id, day + timedelta(days=offset), after=now,
                             duration=duration, showroom_id=showroom_id, exclude_id=exclude_id)
        for option in options:
            alternatives.append({"starts_at": option.isoformat(), "ends_at": (option + duration).isoformat()})
            if len(alternatives) == 3:
                return alternatives
    return alternatives


def check_suggested_appointments(repo, advisor_id, tasks):
    """Keep customer-requested times as evidence and offer only checked alternatives."""
    from backend.app.integrations.sales_copilot_repository import AppointmentConflictError

    now = datetime.now(UTC)
    with repo.engine.connect() as conn:
        for task in tasks:
            if task.get("item_type") != "appointment":
                continue
            if not task.get("starts_at") or not task.get("ends_at"):
                task["schedule_notice"] = "Tin nhắn chưa có giờ hẹn cụ thể. Hãy chọn giờ trước khi lưu."
                continue
            start, end = (datetime.fromisoformat(task[key]) for key in ("starts_at", "ends_at"))
            if start <= now:
                notice = "Giờ được nhắc đến đã qua. Hãy chọn giờ trống khác."
                options = alternative_slots(repo, conn, advisor_id, start, end)
            else:
                try:
                    repo.ensure_appointment_slot(conn, advisor_id, start, end)
                    continue
                except AppointmentConflictError as exc:
                    notice, options = str(exc), exc.alternatives
            task.update(starts_at=None, ends_at=None, schedule_notice=notice, alternatives=options)
    return tasks
