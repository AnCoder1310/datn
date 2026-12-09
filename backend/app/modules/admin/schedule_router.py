"""Showroom scheduling endpoints for the existing manager role."""

from datetime import UTC

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from starlette.concurrency import run_in_threadpool

from backend.app.integrations.sales_copilot_repository import AssignmentQueueConflict
from backend.app.models.auth import UserRole
from backend.app.services.schedule_admin import ScheduleAdmin

router = APIRouter(prefix="/manager/advisors/{advisor_id}/availability")


class ShiftInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    showroom_id: str = Field(min_length=1, max_length=64)
    weekday: int = Field(ge=0, le=6, strict=True)
    starts_at: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    ends_at: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")

    @model_validator(mode="after")
    def validate_interval(self):
        if self.starts_at >= self.ends_at:
            raise ValueError("Giờ kết thúc phải sau giờ bắt đầu trong cùng ngày.")
        return self


class BlockInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    starts_at: AwareDatetime
    ends_at: AwareDatetime
    reason: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def validate_interval(self):
        if self.starts_at >= self.ends_at:
            raise ValueError("Giờ kết thúc phải sau giờ bắt đầu.")
        return self


async def manager(request: Request):
    actor = await request.app.state.current_user(request)
    if actor.role != UserRole.MANAGER:
        raise HTTPException(403, "Chỉ quản lý được quản lý lịch làm việc.")
    return actor


def service(request):
    return ScheduleAdmin(request.app.state.sales_copilot_repository, request.app.state.audit_repository)


@router.get("")
async def read_availability(request: Request, advisor_id: str = Path(min_length=1, max_length=120), _actor=Depends(manager)):
    if not any(account.user_id == advisor_id for account in await request.app.state.auth_service.advisor_accounts()):
        raise HTTPException(404, "Không tìm thấy tư vấn viên.")
    return await run_in_threadpool(lambda: service(request).list(advisor_id))


async def change(request, actor, advisor, item_id, data, handler):
    auth = request.app.state.auth_service

    def operation():
        auth.prepare_assignment_accounts()

        def active_accounts(conn):
            return {row["user_id"] for row in auth.assignment_accounts(conn, lock=True) if row["role"] == UserRole.ADVISOR}

        return getattr(service(request), handler)(actor.user_id, advisor, item_id, data, active_accounts)

    try:
        return await run_in_threadpool(operation)
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy mục hoặc tư vấn viên đang hoạt động.") from exc
    except AssignmentQueueConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/shifts", status_code=201)
async def add_shift(payload: ShiftInput, request: Request, advisor_id: str = Path(min_length=1, max_length=120), actor=Depends(manager)):
    return await change(request, actor, advisor_id, None, payload.model_dump(), "save_shift")


@router.put("/shifts/{shift_id}")
async def edit_shift(payload: ShiftInput, request: Request, advisor_id: str = Path(min_length=1, max_length=120),
                     shift_id: str = Path(min_length=1, max_length=64), actor=Depends(manager)):
    return await change(request, actor, advisor_id, shift_id, payload.model_dump(), "save_shift")


@router.delete("/shifts/{shift_id}", status_code=204)
async def disable_shift(request: Request, advisor_id: str = Path(min_length=1, max_length=120),
                        shift_id: str = Path(min_length=1, max_length=64), actor=Depends(manager)):
    await change(request, actor, advisor_id, shift_id, None, "save_shift")


@router.post("/blocks", status_code=201)
async def add_block(payload: BlockInput, request: Request, advisor_id: str = Path(min_length=1, max_length=120), actor=Depends(manager)):
    values = payload.model_dump()
    values.update(starts_at=payload.starts_at.astimezone(UTC), ends_at=payload.ends_at.astimezone(UTC))
    return await change(request, actor, advisor_id, None, values, "save_block")


@router.delete("/blocks/{block_id}", status_code=204)
async def cancel_block(request: Request, advisor_id: str = Path(min_length=1, max_length=120),
                       block_id: str = Path(min_length=1, max_length=64), actor=Depends(manager)):
    await change(request, actor, advisor_id, block_id, None, "save_block")
