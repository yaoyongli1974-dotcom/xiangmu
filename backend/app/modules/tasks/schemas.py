"""Task schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

TaskStatus = Literal["todo", "in_progress", "blocked", "completed", "cancelled"]

TASK_TRANSITIONS: dict[str, set[str]] = {
    "todo": {"in_progress", "cancelled", "completed"},
    "in_progress": {"blocked", "completed", "cancelled", "todo"},
    "blocked": {"in_progress", "cancelled"},
    "completed": {"todo"},
    "cancelled": {"todo"},
}


def can_transition(from_status: str, to_status: str) -> bool:
    return to_status in TASK_TRANSITIONS.get(from_status, set())


class TaskCreate(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=64)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    description: Annotated[str | None, Field(max_length=2000)] = None
    assignee_user_id: uuid.UUID | None = None
    priority: Literal["high", "medium", "low"] = "medium"
    start_date: date | None = None
    due_date: date | None = None
    parent_task_id: uuid.UUID | None = None
    dependencies: list[uuid.UUID] = Field(default_factory=list)


class TaskUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    description: Annotated[str | None, Field(max_length=2000)] = None
    assignee_user_id: uuid.UUID | None = None
    priority: Literal["high", "medium", "low"] | None = None
    start_date: date | None = None
    due_date: date | None = None
    progress: Annotated[int | None, Field(ge=0, le=100)] = None
    blocked_reason: Annotated[str | None, Field(max_length=1000)] = None


class TaskTransitionRequest(BaseModel):
    to_status: TaskStatus
    reason: Annotated[str | None, Field(max_length=1000)] = None


class TaskAssignmentAdd(BaseModel):
    user_id: uuid.UUID
    role: str = "assignee"


class TaskOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    code: str
    name: str
    description: str | None
    assignee_user_id: uuid.UUID | None
    priority: str
    status: str
    progress: int
    start_date: date | None
    due_date: date | None
    completed_date: date | None
    blocked_reason: str | None
    parent_task_id: uuid.UUID | None
    creator_user_id: uuid.UUID | None
    dependencies: list[uuid.UUID] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class TaskAssignmentOut(BaseModel):
    id: uuid.UUID
    task_id: uuid.UUID
    user_id: uuid.UUID
    role: str
    assigned_by: uuid.UUID | None
    assigned_at: datetime
    status: str


class TaskStatusHistoryOut(BaseModel):
    id: uuid.UUID
    task_id: uuid.UUID
    from_status: str | None
    to_status: str
    reason: str | None
    actor_user_id: uuid.UUID | None
    created_at: datetime
