"""Project schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

ProjectStatus = Literal["active", "paused", "completed", "archived", "cancelled"]


class ProjectCreate(BaseModel):
    code: Annotated[
        str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    ]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    status: ProjectStatus = "active"
    start_date: date | None = None
    end_date: date | None = None


class ProjectUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    status: ProjectStatus | None = None
    start_date: date | None = None
    end_date: date | None = None


class ProjectOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    code: str
    name: str
    status: str
    start_date: date | None
    end_date: date | None
    created_at: datetime
    updated_at: datetime


class ProjectMemberAdd(BaseModel):
    user_id: uuid.UUID
    role_codes: list[str] = Field(default_factory=list)


class ProjectMemberOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    status: str
    roles: list[str]
    created_at: datetime
