"""Role-based access control primitives shared by every role module.

The product has three role areas:

* ADMIN    - ``manager`` (system-wide) and ``showroom_manager`` (scoped to the showrooms they run)
* ADVISOR  - ``advisor``
* CUSTOMER - ``customer``

Authorization is always decided on the server. Each role module declares *which role* may call its
endpoints with a router-level dependency (see ``modules/<role>/dependencies.py``); *which record* a
user may touch (ownership) is checked by the module that owns the record.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request

from backend.app.models.auth import AuthenticatedUser, UserRole
from backend.app.observability import span


def role_value(user: Any) -> str:
    """Normalize enum-backed and string-backed identities at the API boundary."""
    role = getattr(user, "role", None)
    return str(getattr(role, "value", role or "")).casefold()


async def current_copilot_user(request: Request) -> AuthenticatedUser:
    """Advisor-only identity used by Copilot and the advisor CRM."""
    with span("authentication"):
        identity = await request.app.state.current_user(request)
        if identity.role != UserRole.ADVISOR:
            raise HTTPException(status_code=403, detail="Chỉ tư vấn viên được sử dụng Copilot.")
        return identity


async def knowledge_admin(request: Request) -> AuthenticatedUser:
    """Manager-only identity for the knowledge base administration."""
    identity = await request.app.state.current_user(request)
    if identity.role != UserRole.MANAGER:
        raise HTTPException(403, "Chỉ quản trị viên được quản lý kho tri thức.")
    return identity
