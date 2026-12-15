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

# v0.4 quality-issue closed loop (see docs/reviews/v0.4.0/STATE_MACHINE.md §3).
# Legacy ISSUE_TRANSITIONS above stays intact so kind=risk and pre-existing
# clients keep working. The quality endpoints below enforce the stricter
# quality lifecycle explicitly rather than going through can_transition().
QUALITY_TRANSITIONS: dict[str, set[str]] = {
    "open": {"assigned"},
    "assigned": {"rectifying"},
    "rectifying": {"submitted_for_reinspection"},
    "submitted_for_reinspection": {"accepted", "rejected"},
    "rejected": {"rectifying"},
    "accepted": {"closed"},
    "closed": {"open"},
}

QUALITY_STATUSES = frozenset(
    {
        "open",
        "assigned",
        "rectifying",
        "submitted_for_reinspection",
        "rejected",
        "accepted",
        "closed",
    }
)

ISSUE_TYPES = frozenset(
    {"construction", "installation", "equipment", "document", "other"}
)


def can_transition(from_status: str, to_status: str) -> bool:
    return to_status in ISSUE_TRANSITIONS.get(from_status, set())


def can_quality_transition(from_status: str, to_status: str) -> bool:
    return to_status in QUALITY_TRANSITIONS.get(from_status, set())


IssueType = Literal["construction", "installation", "equipment", "document", "other"]
IssueSeverity = Literal["critical", "high", "medium", "low"]


class IssueCreate(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=64)]
    title: Annotated[str, Field(min_length=1, max_length=300)]
    description: Annotated[str | None, Field(max_length=2000)] = None
    system_id: uuid.UUID | None = None
    point_id: uuid.UUID | None = None
    equipment_id: uuid.UUID | None = None
    kind: Literal["issue", "risk"] = "issue"
    category: Annotated[str | None, Field(max_length=64)] = None
    issue_type: IssueType = "construction"
    severity: IssueSeverity = "medium"
    assignee_user_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    construction_record_id: uuid.UUID | None = None
    location: Annotated[str | None, Field(max_length=200)] = None
    due_date: date | None = None
    rectification_deadline: date | None = None
    discovered_at: datetime | None = None


class IssueUpdate(BaseModel):
    title: Annotated[str | None, Field(min_length=1, max_length=300)] = None
    system_id: uuid.UUID | None = None
    point_id: uuid.UUID | None = None
    equipment_id: uuid.UUID | None = None
    description: Annotated[str | None, Field(max_length=2000)] = None
    category: Annotated[str | None, Field(max_length=64)] = None
    issue_type: IssueType | None = None
    severity: IssueSeverity | None = None
    assignee_user_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    construction_record_id: uuid.UUID | None = None
    location: Annotated[str | None, Field(max_length=200)] = None
    due_date: date | None = None
    rectification_deadline: date | None = None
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
    issue_type: str
    severity: str
    status: str
    location: str | None
    assignee_user_id: uuid.UUID | None
    reported_by_user_id: uuid.UUID | None
    task_id: uuid.UUID | None
    construction_record_id: uuid.UUID | None
    system_id: uuid.UUID | None
    point_id: uuid.UUID | None
    equipment_id: uuid.UUID | None
    discovered_at: datetime | None
    due_date: date | None
    rectification_deadline: date | None
    resolved_date: date | None
    closed_date: date | None
    acceptance_result: str | None
    solution: str | None
    current_rectification_id: uuid.UUID | None
    current_reinspection_id: uuid.UUID | None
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


class IssueAssignRequest(BaseModel):
    assignee_user_id: uuid.UUID
    rectification_deadline: date | None = None
    reason: Annotated[str | None, Field(max_length=1000)] = None


class RectificationSubmit(BaseModel):
    description: Annotated[str, Field(min_length=1, max_length=2000)]
    evidence_note: Annotated[str | None, Field(max_length=1000)] = None
    reason: Annotated[str | None, Field(max_length=1000)] = None


class ReinspectionSubmit(BaseModel):
    result: Literal["passed", "rejected"]
    opinion: Annotated[str | None, Field(max_length=2000)] = None
    reject_reason: Annotated[str | None, Field(max_length=1000)] = None


class IssueAcceptRequest(BaseModel):
    acceptance_result: Annotated[str | None, Field(max_length=2000)] = None
    reason: Annotated[str | None, Field(max_length=1000)] = None


class IssueReopenRequest(BaseModel):
    reason: Annotated[str, Field(min_length=1, max_length=1000)]


class IssueRectificationOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    issue_id: uuid.UUID
    seq: int
    description: str
    evidence_note: str | None
    rectifier_user_id: uuid.UUID | None
    submitted_at: datetime
    created_by_user_id: uuid.UUID | None
    created_at: datetime


class IssueReinspectionOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    issue_id: uuid.UUID
    rectification_id: uuid.UUID
    result: str
    opinion: str | None
    reject_reason: str | None
    inspector_user_id: uuid.UUID | None
    inspected_at: datetime
    created_at: datetime
