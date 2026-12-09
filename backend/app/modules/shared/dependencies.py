"""Identity dependency shared by every role."""

from __future__ import annotations

from fastapi import Request

from backend.app.models.auth import AuthenticatedUser


async def get_authenticated_identity(request: Request) -> AuthenticatedUser:
    return await request.app.state.current_user(request)
