"""Authentication contracts shared by API, service, and persistence layers."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator


class UserRole(StrEnum):
    ADVISOR = "advisor"
    MANAGER = "manager"
    SHOWROOM_MANAGER = "showroom_manager"
    CUSTOMER = "customer"


class AccountAlreadyExistsError(ValueError):
    """Insert-only account creation collided with an existing identity."""


class AuthenticatedUser(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1, max_length=120)
    username: str = Field(min_length=1, max_length=120)
    display_name: str = Field(min_length=1, max_length=200)
    role: UserRole
    must_change_password: bool = False


class StoredUser(AuthenticatedUser):
    password_hash: str = Field(min_length=1)
    password_salt: str = Field(min_length=1)
    password_iterations: int = Field(ge=100_000)
    active: bool = True


class AdvisorAccount(AuthenticatedUser):
    active: bool


class AccountStatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    active: bool


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=1024, repr=False)
    remember_me: bool = True

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        normalized = value.strip().casefold()
        if not normalized:
            raise ValueError("username must not be blank")
        return normalized


class CreateAdvisorRequest(BaseModel):
    """Manager-supplied identity; the API assigns the advisor role and ID."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=120)
    display_name: str = Field(min_length=1, max_length=200)
    # Check length in the route so validation errors never echo a password.
    password: str = Field(repr=False)
    # Optional showrooms to join right away; the first one becomes the primary showroom.
    showroom_ids: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        normalized = value.strip().casefold()
        if not normalized:
            raise ValueError("username must not be blank")
        return normalized


class ShowroomManagerScope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    showroom_ids: list[str] = Field(max_length=20)


class CreateShowroomManagerRequest(CreateAdvisorRequest, ShowroomManagerScope):
    showroom_ids: list[str] = Field(min_length=1, max_length=20)


class CreateCustomerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=120)
    display_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=12, max_length=1024, repr=False)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        value = value.strip().casefold()
        if not 3 <= len(value) <= 120:
            raise ValueError("username must contain 3 to 120 characters")
        return value

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("display_name must not be blank")
        return normalized


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: SecretStr = Field(min_length=1, max_length=1024)
    new_password: SecretStr = Field(min_length=12, max_length=1024)


class StoredSession(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token_hash: str = Field(min_length=64, max_length=64)
    user_id: str = Field(min_length=1, max_length=120)
    created_at: datetime
    expires_at: datetime


class UpdateProfileRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    display_name: str = Field(min_length=1, max_length=200)
