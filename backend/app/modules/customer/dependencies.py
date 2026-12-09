"""Customer authorization dependencies. Customer IDs always come from the session."""

from __future__ import annotations

from fastapi import Depends, HTTPException

from backend.app.core.permissions import role_value
from backend.app.models.auth import AuthenticatedUser
from backend.app.modules.shared.dependencies import get_authenticated_identity
from backend.app.services.customer_portal import CustomerPortal


async def require_customer(user: AuthenticatedUser = Depends(get_authenticated_identity)):
    if role_value(user) != "customer":
        raise HTTPException(403, "Chỉ tài khoản khách hàng có quyền truy cập.")
    return user


def _portal(request):
    state = request.app.state
    return CustomerPortal(state.sales_copilot_repository,
                          customer_is_active=getattr(getattr(state, "auth_service", None), "customer_is_active", None))
