"""Request schemas for admin endpoints."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ShowroomSettings(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=160)
    address: str = Field(min_length=1, max_length=255)
    city: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=30)
    status: Literal["active", "inactive"] = "active"
    advisor_ids: list[str] = Field(default_factory=list, max_length=200)


class AdvisorIntakeSettings(BaseModel):
    capacity: int | None = Field(default=None, ge=1, le=10000)
    accepting: bool = True


class QueueAssignmentRequest(BaseModel):
    advisor_id: str | None = Field(default=None, min_length=1, max_length=120)


class QueueShowroomRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    showroom_id: str = Field(min_length=1, max_length=64)


class ManagerCustomerContact(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, min_length=6, max_length=30, pattern=r"^\+?[0-9][0-9 ().-]*$")


class ManagerCustomerCreate(ManagerCustomerContact):
    showroom_id: str = Field(min_length=1, max_length=64)
    advisor_id: str = Field(min_length=1, max_length=120)
