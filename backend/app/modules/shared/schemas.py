"""Schemas shared by every role."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

NotificationType = Literal[
    "appointment", "assignment", "advisor_changed", "chat_message", "lead_transferred",
    "lead_unassigned", "manager_notice", "public_consultation", "public_test_drive", "roleplay_result", "showroom_changed",
]


class NotificationPreference(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool
