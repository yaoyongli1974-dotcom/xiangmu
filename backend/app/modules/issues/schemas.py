"""Issue and risk schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

IssueStatus = Literal["open", "in_progress", "resolved", "closed"]

ISSUE_TRANSITIONS: dict[str, set[str]] = {
    "open": {"in_progress", "closed", "resolved"},
    "in_progress": {"resolved", "closed", "open"},
    "resolved": {"closed", "open"},
    "closed": {"open"},
}


def can_transition(from_status: str, to_status: str) -> bool:
    return to_status in ISSUE_TRANSITIONS.get(from_status, set())


class IssueCreate(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=64)]
    title: Annotated[str, Field(min_length=1, max_length=300)]
    description: Annotated[str | None, Field(max_length=2000)] = None
    kind: Literal["issue", "risk"] = "issue"
    category: Annotated[str | None, Field(max_length=64)] = None
    severity: Literal["critical", "high", "medium", "low"] = "medium"
    assignee_user_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    due_date: date | None = None


class IssueUpdate(BaseModel):
    title: Annotated[str | None, Field(min_length=1, max_length=300)] = None
    description: Annotated[str | None, Field(max_length=2000)] = None
    category: Annotated[str | None, Field(max_length=64)] = None
    severity: Literal["critical", "high", "medium", "low"] | None = None
    assignee_user_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    due_date: date | None = None
    solution: Annotated[str | None, Field(max_length=2000)] = None


class IssueTransitionRequest(BaseModel):
    to_status: IssueStatus
    reason: Annotated[str | None, Field(max_length=1000)] = None
    solution: Annotated[str | None, Field(max_length=2000)] = None


class IssueCommentAdd(BaseModel):
    content: Annotated[str, Field(min_length=1, max_length=2000)]


class IssueOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    code: str
    title: str
    description: str | None
    kind: str
    category: str | None
    severity: str
    status: str
    assignee_user_id: uuid.UUID | None
    task_id: uuid.UUID | None
    due_date: date | None
    resolved_date: date | None
    closed_date: date | None
    solution: str | None
    creator_user_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class IssueCommentOut(BaseModel):
    id: uuid.UUID
    issue_id: uuid.UUID
    user_id: uuid.UUID
    content: str
    created_at: datetime


class IssueStatusHistoryOut(BaseModel):
    id: uuid.UUID
    issue_id: uuid.UUID
    from_status: str | None
    to_status: str
    reason: str | None
    actor_user_id: uuid.UUID | None
    created_at: datetime
