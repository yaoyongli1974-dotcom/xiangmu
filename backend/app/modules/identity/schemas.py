"""Identity schemas."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TENANT_CODE_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")


def _validate_email(value: str) -> str:
    value = value.strip().lower()
    if not EMAIL_RE.match(value):
        raise ValueError("invalid email address")
    return value


class RegisterRequest(BaseModel):
    email: Annotated[str, Field(min_length=3, max_length=320)]
    password: Annotated[str, Field(min_length=8, max_length=128)]
    full_name: Annotated[str, Field(min_length=1, max_length=200)]
    tenant_name: Annotated[str, Field(min_length=1, max_length=200)]
    tenant_code: Annotated[str | None, Field(max_length=64)] = None
    remember: bool = False

    _email = field_validator("email")(_validate_email)

    @field_validator("tenant_code")
    @classmethod
    def _tenant_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().lower()
        if not TENANT_CODE_RE.match(value):
            raise ValueError("tenant_code must match ^[a-z0-9][a-z0-9-]{1,63}$")
        return value


class LoginRequest(BaseModel):
    email: Annotated[str, Field(min_length=3, max_length=320)]
    password: Annotated[str, Field(min_length=1, max_length=128)]
    tenant_code: str | None = None
    remember: bool = False

    _email = field_validator("email")(_validate_email)


class RefreshRequest(BaseModel):
    # Optional only for backwards compatibility with non-browser clients that
    # still post the token in the body; browsers use the HttpOnly cookie.
    refresh_token: Annotated[str | None, Field(min_length=10)] = None


class TokenResponse(BaseModel):
    # The refresh token is delivered as an HttpOnly cookie, never in the JSON
    # body. It is excluded from the response schema on purpose.
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    membership_id: uuid.UUID


class MeResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    tenant_id: uuid.UUID
    tenant_code: str
    tenant_name: str
    membership_id: uuid.UUID
    roles: list[str]
    permissions: list[str]


class SwitchTenantRequest(BaseModel):
    tenant_id: uuid.UUID


class TenantChoice(BaseModel):
    tenant_id: uuid.UUID
    tenant_code: str
    tenant_name: str
    membership_id: uuid.UUID
    status: str


class MembershipOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    status: str
    roles: list[str]
    created_at: datetime


class InviteMemberRequest(BaseModel):
    email: Annotated[str, Field(min_length=3, max_length=320)]
    full_name: Annotated[str | None, Field(max_length=200)] = None
    role_codes: list[str] = Field(default_factory=lambda: ["member"])

    _email = field_validator("email")(_validate_email)


class UpdateMembershipRequest(BaseModel):
    status: Literal["active", "disabled"] | None = None
    role_codes: list[str] | None = None
