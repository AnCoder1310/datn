"""Request schemas for advisor endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from backend.app.models.copilot import QueryText
from backend.app.models.sales_copilot import CustomerProfileSnapshot, LeadStage
from backend.app.services.sales_agenda_service import validate_interval


class AnalyzeRequest(BaseModel):
    pass


class SalesChatRequest(BaseModel):
    query: QueryText


class HistoryChatRequest(SalesChatRequest):
    analysis_id: str | None = Field(default=None, min_length=1, max_length=64)


class ProposalChanges(BaseModel):
    model_config = {"extra": "forbid"}
    confirm_overlap: bool = False
    title: str | None = Field(default=None, min_length=1, max_length=200, pattern=r"\S")
    priority: Literal["low", "medium", "high"] | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    location: str | None = Field(default=None, max_length=1000)
    description: str | None = Field(default=None, max_length=4000)
    item_type: Literal["task", "appointment"] | None = None

    @model_validator(mode="after")
    def no_empty_values(self):
        if any(getattr(self, f) is None for f in self.model_fields_set - {"starts_at", "ends_at"}):
            raise ValueError("Thay đổi cần có giá trị hợp lệ.")
        return self


class ProposalReviewRequest(BaseModel):
    approve: bool
    changes: ProposalChanges = Field(default_factory=ProposalChanges)


class MilestoneConfirmation(BaseModel):
    revoke: bool = False


class UpdateTaskStatusRequest(BaseModel):
    status: Literal["pending", "in_progress", "completed", "cancelled", "needs_review"] | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200, pattern=r"\S")
    priority: Literal["low", "medium", "high"] | None = None
    due_at: datetime | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    location: str | None = Field(default=None, max_length=1000)
    item_type: Literal["task", "appointment"] | None = None
    description: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def validate_edit(self):
        if not self.model_fields_set or any(getattr(self, field) is None for field in self.model_fields_set - {"due_at", "starts_at", "ends_at"}):
            raise ValueError("Cần ít nhất một thay đổi hợp lệ.")
        return self


class ProfileFactRequest(BaseModel):
    field: Literal["interested_models", "budget_vnd", "usage_purpose", "payment_method", "down_payment_vnd", "purchase_timeline", "charging_condition"]
    value: Any

    @model_validator(mode="after")
    def validate_value(self):
        profile = CustomerProfileSnapshot.model_validate({self.field: self.value})
        self.value = getattr(profile, self.field)
        if len(str(self.value)) > 2000:
            raise ValueError("Dữ kiện quá dài.")
        if self.field in {"budget_vnd", "down_payment_vnd"} and self.value is not None and self.value < 0:
            raise ValueError("Số tiền phải không âm.")
        return self


class CreateFollowupTaskRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200, pattern=r"\S")
    priority: Literal["low", "medium", "high"] = "medium"
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    location: str = Field(default="", max_length=1000)
    item_type: Literal["task", "appointment"] = "task"
    description: str = Field(default="", max_length=4000)
    source_message_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_schedule(self):
        validate_interval(self.starts_at, self.ends_at, required=self.item_type == "appointment")
        if self.item_type == "appointment" and not self.location.strip():
            raise ValueError("Lịch hẹn cần địa điểm.")
        return self


class CreatePersonalTaskRequest(CreateFollowupTaskRequest):
    customer_id: str | None = Field(default=None, min_length=1, max_length=64)


class CustomerNoteRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    content: str = Field(min_length=1, max_length=2000)


class UpdateLeadStageRequest(BaseModel):
    stage: LeadStage | None
    reason: str = Field(default="", max_length=400)


class TransferCustomerRequest(BaseModel):
    advisor_id: str = Field(min_length=1, max_length=120)
    expected_advisor_id: str | None = Field(default=None, min_length=1, max_length=120)
    reason: str = Field(default="", max_length=400)


class RescheduleAppointmentRequest(BaseModel):
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    location: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_range(self):
        validate_interval(self.starts_at, self.ends_at, required=True)
        return self
