"""Admin authorization dependencies (manager and showroom-manager scope)."""

from __future__ import annotations

from fastapi import Depends, HTTPException
from sqlalchemy import select

from backend.app.core.permissions import role_value
from backend.app.models.auth import AuthenticatedUser, UserRole
from backend.app.modules.shared.dependencies import get_authenticated_identity


def require_manager(user: AuthenticatedUser) -> None:
    if role_value(user) != "manager":
        raise HTTPException(status_code=403, detail="Chỉ quản lý mới có quyền này.")


def _showroom_manager_scope(repo, manager_id):
    membership = repo.manager_showrooms.c
    rooms = repo.showrooms.c
    return (select(rooms.id).select_from(repo.showrooms.join(repo.manager_showrooms))
            .where(membership.manager_id == manager_id, rooms.status == "active"))


def _require_showroom_manager(user):
    if user.role != UserRole.SHOWROOM_MANAGER:
        raise HTTPException(403, "Chỉ quản lý showroom được sử dụng chức năng này.")


async def require_manager_identity(user: AuthenticatedUser = Depends(get_authenticated_identity)) -> AuthenticatedUser:
    """Router-level guard: every ``/manager/*`` endpoint is manager-only, checked before validation."""
    require_manager(user)
    return user


async def require_showroom_manager_identity(
    user: AuthenticatedUser = Depends(get_authenticated_identity),
) -> AuthenticatedUser:
    """Router-level guard: every ``/showroom-manager/*`` endpoint is showroom-manager-only."""
    _require_showroom_manager(user)
    return user
