"""Request schemas for customer endpoints."""

from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class PublicEnquiryRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=8, max_length=20)
    model: str | None = Field(default=None, min_length=1, max_length=50)
    location: str | None = Field(default="Showroom VinFast", max_length=120)
    showroom_id: str | None = Field(default=None, min_length=1, max_length=64)
    notes: str | None = Field(default="", max_length=500)
    preferred_date: str | None = Field(default=None, max_length=100)


class PublicTestDriveRequest(PublicEnquiryRequest):
    model: str = Field(default="VF 7", min_length=1, max_length=50)


# Authenticated Customer Portal. All IDs are resolved from the session.
PortalModel = Literal["VF 3", "VF 5", "VF 6", "VF 7", "VF 8", "VF 9", "VF Wild"]


class PortalContact(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    email: str | None = Field(default=None, max_length=120, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    phone: str | None = Field(default=None, pattern=r"^0[0-9]{9,10}$")
    purchase_needs: str | None = Field(default=None, max_length=500)
    address: str | None = Field(default=None, max_length=255)


class PortalBookingRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    kind: Literal["test_drive", "consultation"]
    model: PortalModel | None = None
    showroom_id: str = Field(min_length=1, max_length=64)
    advisor_id: str | None = Field(default=None, min_length=1, max_length=120)
    starts_at: AwareDatetime | None = None
    hold_id: str | None = Field(default=None, min_length=1, max_length=64)
    request_id: UUID
    preferred_day: date | None = None
    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(pattern=r"^0[0-9]{9,10}$")
    notes: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def check_selection(self):
        if self.kind == "test_drive" and not self.model:
            raise ValueError("Chọn dòng xe để đăng ký lái thử.")
        if self.hold_id and not self.starts_at:
            raise ValueError("Giữ chỗ cần khung giờ cụ thể.")
        return self


class PortalSlot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    showroom_id: str = Field(min_length=1, max_length=64)
    starts_at: AwareDatetime


class PortalReschedule(PortalSlot):
    hold_id: str | None = Field(default=None, min_length=1, max_length=64)


class PortalHold(PortalSlot):
    advisor_id: str | None = Field(default=None, min_length=1, max_length=120)
    task_id: str | None = Field(default=None, min_length=1, max_length=64)
