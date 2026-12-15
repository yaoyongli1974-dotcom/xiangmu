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

# Statuses that represent work still in flight (used for overdue computation).
OPEN_TASK_STATUSES = ("todo", "in_progress", "blocked")


def can_transition(from_status: str, to_status: str) -> bool:
    return to_status in TASK_TRANSITIONS.get(from_status, set())


class TaskCreate(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=64)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    description: Annotated[str | None, Field(max_length=2000)] = None
    task_type: Literal["general", "install", "commissioning", "quality", "other"] = "general"
    system_id: uuid.UUID | None = None
    point_id: uuid.UUID | None = None
    wbs_node_id: uuid.UUID | None = None
    assignee_user_id: uuid.UUID | None = None
    reviewer_user_id: uuid.UUID | None = None
    priority: Literal["high", "medium", "low"] = "medium"
    start_date: date | None = None
    due_date: date | None = None
    planned_start_at: datetime | None = None
    planned_end_at: datetime | None = None
    parent_task_id: uuid.UUID | None = None
    dependencies: list[uuid.UUID] = Field(default_factory=list)


class TaskUpdate(BaseModel):
    # ``status`` is intentionally absent: status changes must go through the
    # dedicated ``POST /tasks/{id}/transition`` state-machine endpoint.
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    description: Annotated[str | None, Field(max_length=2000)] = None
    task_type: Literal["general", "install", "commissioning", "quality", "other"] | None = None
    system_id: uuid.UUID | None = None
    point_id: uuid.UUID | None = None
    wbs_node_id: uuid.UUID | None = None
    assignee_user_id: uuid.UUID | None = None
    reviewer_user_id: uuid.UUID | None = None
    priority: Literal["high", "medium", "low"] | None = None
    start_date: date | None = None
    due_date: date | None = None
    planned_start_at: datetime | None = None
    planned_end_at: datetime | None = None
    progress: Annotated[int | None, Field(ge=0, le=100)] = None
    blocked_reason: Annotated[str | None, Field(max_length=1000)] = None
    version: Annotated[int | None, Field(ge=1)] = None


class TaskTransitionRequest(BaseModel):
    # Optional optimistic-lock guard for state-machine writes. When supplied
    # and it does not match the current version the transition is rejected 409.
    to_status: TaskStatus
    reason: Annotated[str | None, Field(max_length=1000)] = None
    version: Annotated[int | None, Field(ge=1)] = None


class TaskSubmitRequest(BaseModel):
    # Dedicated submit-for-review payload: no to_status — the target state is
    # implied by the operation. Optional optimistic-lock guard only.
    reason: Annotated[str | None, Field(max_length=1000)] = None
    version: Annotated[int | None, Field(ge=1)] = None


class TaskReviewApproveRequest(BaseModel):
    reason: Annotated[str | None, Field(max_length=1000)] = None
    version: Annotated[int | None, Field(ge=1)] = None


class TaskReviewReturnRequest(BaseModel):
    reason: Annotated[str, Field(min_length=1, max_length=1000)]
    version: Annotated[int | None, Field(ge=1)] = None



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
    task_type: str
    system_id: uuid.UUID | None
    point_id: uuid.UUID | None
    wbs_node_id: uuid.UUID | None
    assignee_user_id: uuid.UUID | None
    reviewer_user_id: uuid.UUID | None
    priority: str
    status: str
    progress: int
    start_date: date | None
    due_date: date | None
    completed_date: date | None
    planned_start_at: datetime | None
    planned_end_at: datetime | None
    actual_start_at: datetime | None
    actual_end_at: datetime | None
    submitted_at: datetime | None
    blocked_reason: str | None
    parent_task_id: uuid.UUID | None
    creator_user_id: uuid.UUID | None
    updated_by_user_id: uuid.UUID | None
    version: int
    is_overdue: bool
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
