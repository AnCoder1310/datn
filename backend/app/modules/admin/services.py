"""Admin use-case helpers."""

from __future__ import annotations

from starlette.concurrency import run_in_threadpool


async def showroom_audit(request, actor):
    audit = getattr(request.app.state, "audit_repository", None)
    if audit is None:
        return None
    await run_in_threadpool(audit.ensure_schema)

    def record(conn, showroom_id, before, after):
        audit.record("SHOWROOM_CHANGED", actor.user_id, "manager", "showroom", showroom_id,
                     "Quản lý cập nhật showroom và phân công nhân sự.",
                     {"before": before, "after": after}, connection=conn)

    return record
