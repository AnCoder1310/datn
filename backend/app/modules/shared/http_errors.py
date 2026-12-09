"""HTTP error mapping shared by role routers."""

from __future__ import annotations

from fastapi import HTTPException


def appointment_conflict(exc):
    return HTTPException(409, {"code": "appointment_conflict", "message": str(exc), "alternatives": exc.alternatives})
