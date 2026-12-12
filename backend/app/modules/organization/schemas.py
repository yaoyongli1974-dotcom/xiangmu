"""Organization schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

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
