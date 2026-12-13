"""Organization schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class OrganizationCreate(BaseModel):
    code: Annotated[
        str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    ]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    parent_id: uuid.UUID | None = None
    node_type: Annotated[str, Field(max_length=32)] = "department"
    sort_no: int = 0


class OrganizationUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    node_type: Annotated[str | None, Field(max_length=32)] = None
    sort_no: int | None = None


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    parent_id: uuid.UUID | None
    code: str
    name: str
    path: str
    node_type: str
    sort_no: int
    created_at: datetime


class OrganizationTreeNode(OrganizationOut):
    children: list[OrganizationTreeNode] = Field(default_factory=list)


class PositionCreate(BaseModel):
    code: Annotated[
        str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    ]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    org_id: uuid.UUID
    description: Annotated[str | None, Field(max_length=500)] = None
    sort_no: int = 0


class PositionUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    description: Annotated[str | None, Field(max_length=500)] = None
    sort_no: int | None = None


class PositionOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    org_id: uuid.UUID
    code: str
    name: str
    description: str | None
    sort_no: int
    status: str
    created_at: datetime


class MemberAdd(BaseModel):
    user_id: uuid.UUID
    org_id: uuid.UUID
    position_id: uuid.UUID | None = None
    employee_no: Annotated[str | None, Field(max_length=64)] = None
    title: Annotated[str | None, Field(max_length=200)] = None
    joined_at: date | None = None


class MemberUpdate(BaseModel):
    org_id: uuid.UUID | None = None
    position_id: uuid.UUID | None = None
    title: Annotated[str | None, Field(max_length=200)] = None
    status: Literal["active", "disabled", "left"] | None = None
    left_at: date | None = None


class MemberOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    org_id: uuid.UUID
    org_name: str | None = None
    position_id: uuid.UUID | None
    position_name: str | None = None
    user_id: uuid.UUID
    email: str | None = None
    full_name: str | None = None
    employee_no: str | None
    title: str | None
    status: str
    joined_at: datetime | None
    left_at: datetime | None
    created_at: datetime

