"""Engineering system tree schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field

CODE_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.-]*$"


class SystemCreate(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=64, pattern=CODE_PATTERN)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    parent_id: uuid.UUID | None = None
    category: Annotated[str | None, Field(max_length=64)] = None
    description: Annotated[str | None, Field(max_length=1000)] = None
    sort_no: int = 0


class SystemUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    category: Annotated[str | None, Field(max_length=64)] = None
    description: Annotated[str | None, Field(max_length=1000)] = None
    sort_no: int | None = None


class SystemOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    parent_id: uuid.UUID | None
    code: str
    name: str
    category: str | None
    path: str
    sort_no: int
    description: str | None
    status: str
    created_at: datetime


class SystemTreeNode(SystemOut):
    children: list[SystemTreeNode] = Field(default_factory=list)


SystemTreeNode.model_rebuild()
