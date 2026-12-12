"""Tenancy schemas: tenants, roles, permissions."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.identity.schemas import TENANT_CODE_RE


class TenantCreate(BaseModel):
    code: Annotated[str, Field(min_length=2, max_length=64)]
    name: Annotated[str, Field(min_length=1, max_length=200)]

    @field_validator("code")
    @classmethod
    def _code(cls, value: str) -> str:
        value = value.strip().lower()
        if not TENANT_CODE_RE.match(value):
            raise ValueError("code must match ^[a-z0-9][a-z0-9-]{1,63}$")
        return value


class TenantUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    status: Literal["active", "suspended", "disabled"] | None = None


class TenantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    status: str
    created_at: datetime


class RoleCreate(BaseModel):
    code: Annotated[str, Field(min_length=2, max_length=64, pattern=r"^[a-z][a-z0-9_.-]*$")]
    name: Annotated[str, Field(min_length=1, max_length=120)]
    scope: Literal["tenant", "project"] = "tenant"
    permission_codes: list[str] = Field(default_factory=list)


class RoleUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=120)] = None
    permission_codes: list[str] | None = None


class RoleOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    code: str
    name: str
    scope: str
    is_builtin: bool
    permissions: list[str]


class PermissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    description: str | None
