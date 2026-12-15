"""WBS schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

CODE_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.-]*$"
NodeType = Literal["phase", "building", "floor", "area", "work_package", "other"]


class WBSNodeCreate(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=64, pattern=CODE_PATTERN)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    parent_id: uuid.UUID | None = None
    node_type: NodeType = "work_package"
    description: Annotated[str | None, Field(max_length=2000)] = None
    sort_order: Annotated[int, Field(ge=0)] = 0


class WBSNodeUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    node_type: NodeType | None = None
    description: Annotated[str | None, Field(max_length=2000)] = None
    sort_order: Annotated[int | None, Field(ge=0)] = None
    version: Annotated[int | None, Field(ge=1)] = None


class WBSNodeMove(BaseModel):
    parent_id: uuid.UUID | None = None
    sort_order: Annotated[int | None, Field(ge=0)] = None
    reason: Annotated[str, Field(min_length=2, max_length=500)]
    version: Annotated[int | None, Field(ge=1)] = None


class WBSArchiveRequest(BaseModel):
    reason: Annotated[str, Field(min_length=2, max_length=500)]


class WBSNodeOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    parent_id: uuid.UUID | None
    code: str
    name: str
    node_type: str
    description: str | None
    sort_order: int
    status: str
    version: int
    created_by_user_id: uuid.UUID | None
    updated_by_user_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    depth: int = 0
    children: list[WBSNodeOut] = Field(default_factory=list)


WBSNodeOut.model_rebuild()


class WBSHistoryOut(BaseModel):
    id: uuid.UUID
    node_id: uuid.UUID
    action: str
    reason: str | None
    before: dict[str, object] | None
    after: dict[str, object] | None
    actor_user_id: uuid.UUID | None
    created_at: datetime
