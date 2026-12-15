"""Commissioning (调试测试) schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

CODE_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.-]*$"

TaskStatus = Literal[
    "planned", "executed", "passed", "failed", "blocked", "cancelled"
]
#: Item vocabulary — the only place a ``not_applicable`` outcome may appear.
ItemResult = Literal["pass", "fail", "blocked", "not_applicable"]


class CommissioningItemCreate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=200)]
    required: bool = False
    note: Annotated[str | None, Field(max_length=1000)] = None


class CommissioningTaskCreate(BaseModel):
    task_code: Annotated[str, Field(min_length=1, max_length=64, pattern=CODE_PATTERN)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    description: Annotated[str | None, Field(max_length=2000)] = None
    system_id: uuid.UUID | None = None
    point_id: uuid.UUID | None = None
    equipment_id: uuid.UUID | None = None
    wbs_node_id: uuid.UUID | None = None
    construction_task_id: uuid.UUID | None = None
    planned_date: date | None = None
    items: list[CommissioningItemCreate] = Field(default_factory=list)

    @model_validator(mode="after")
    def _at_least_one_target(self) -> CommissioningTaskCreate:
        # A test is always executed *against* something. System-level testing
        # stays supported, and a point test normally also names its system —
        # so the requirement is "at least one", not "exactly one".
        targets = [
            name
            for name in ("system_id", "point_id", "equipment_id")
            if getattr(self, name) is not None
        ]
        if not targets:
            raise ValueError(
                "a commissioning task must reference at least one of "
                "system_id, point_id or equipment_id"
            )
        return self


class CommissioningTaskUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    description: Annotated[str | None, Field(max_length=2000)] = None
    system_id: uuid.UUID | None = None
    point_id: uuid.UUID | None = None
    equipment_id: uuid.UUID | None = None
    wbs_node_id: uuid.UUID | None = None
    construction_task_id: uuid.UUID | None = None
    planned_date: date | None = None
    version: Annotated[int, Field(ge=1)]


class CommissioningItemResultInput(BaseModel):
    item_id: uuid.UUID
    result: ItemResult
    note: Annotated[str | None, Field(max_length=1000)] = None


class CommissioningIssueInput(BaseModel):
    """Reference to an existing issue, or the data to register a new one."""

    issue_id: uuid.UUID | None = None
    issue_code: Annotated[
        str | None, Field(min_length=1, max_length=64, pattern=CODE_PATTERN)
    ] = None
    issue_title: Annotated[str | None, Field(min_length=1, max_length=300)] = None
    issue_description: Annotated[str | None, Field(max_length=2000)] = None
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    rectification_deadline: date | None = None

    @model_validator(mode="after")
    def _reference_or_new(self) -> CommissioningIssueInput:
        if self.issue_id is None and not (self.issue_code and self.issue_title):
            raise ValueError(
                "a failing commissioning result needs issue_id or "
                "(issue_code + issue_title)"
            )
        return self


class CommissioningExecute(BaseModel):
    """Submit the execution outcome of a planned commissioning task.

    ``items`` carry the per-check results; when the task has no check items the
    caller must give the task-level ``result`` directly. With check items the
    task-level result is derived server-side and may not contradict them.
    """

    items: list[CommissioningItemResultInput] = Field(default_factory=list)
    result: ItemResult | None = None
    result_note: Annotated[str | None, Field(max_length=2000)] = None
    issue: CommissioningIssueInput | None = None

    @model_validator(mode="after")
    def _rules(self) -> CommissioningExecute:
        if self.result == "not_applicable":
            raise ValueError("a task-level result cannot be not_applicable")
        if not self.items and self.result is None:
            raise ValueError("result is required when the task has no check items")
        results = [item.result for item in self.items]
        if "fail" in results and self.issue is None:
            raise ValueError(
                "a failing check item requires an issue reference or issue data"
            )
        if self.result == "fail" and self.issue is None:
            raise ValueError(
                "a failing task result requires an issue reference or issue data"
            )
        return self


class CommissioningCancel(BaseModel):
    reason: Annotated[str, Field(min_length=2, max_length=1000)]


class CommissioningRetestCreate(BaseModel):
    """Create the follow-up task for a retest (original result is preserved)."""

    task_code: Annotated[str, Field(min_length=1, max_length=64, pattern=CODE_PATTERN)]
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    reason: Annotated[str, Field(min_length=2, max_length=1000)]
    planned_date: date | None = None


class CommissioningItemOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    task_id: uuid.UUID
    seq: int
    name: str
    required: bool
    result: str | None
    executed_at: datetime | None
    note: str | None


class CommissioningTaskOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    system_id: uuid.UUID | None
    point_id: uuid.UUID | None
    equipment_id: uuid.UUID | None
    wbs_node_id: uuid.UUID | None
    construction_task_id: uuid.UUID | None
    task_code: str
    name: str
    description: str | None
    planned_date: date | None
    executed_by_user_id: uuid.UUID | None
    executed_at: datetime | None
    status: str
    result: str | None
    issue_id: uuid.UUID | None
    result_note: str | None
    version: int
    created_by_user_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    items: list[CommissioningItemOut] = Field(default_factory=list)


class CommissioningHistoryOut(BaseModel):
    id: uuid.UUID
    task_id: uuid.UUID
    from_status: str | None
    to_status: str
    from_result: str | None
    to_result: str | None
    reason: str | None
    actor_user_id: uuid.UUID | None
    request_id: str | None
    created_at: datetime


class CommissioningSystemCount(BaseModel):
    system_id: uuid.UUID
    system_code: str
    system_name: str
    points_total: int = 0
    points_tested: int = 0
    points_failed: int = 0
    points_pending: int = 0
    devices_total: int = 0
    devices_tested: int = 0
    devices_failed: int = 0
    tasks_total: int = 0
    tasks_passed: int = 0
    tasks_failed: int = 0
    tasks_open: int = 0
    issues_open: int = 0
    tests_total: int = 0
    tests_passed: int = 0
    tests_failed: int = 0
    tests_blocked: int = 0


class ProjectComplianceOut(BaseModel):
    """Per-system professional fulfilment summary.

    The four ratios are computed from *independent* measures and are never
    blended: a passed test is not a passed task, and neither is an acceptance.
    """

    project_id: uuid.UUID
    generated_at: datetime
    points_total: int
    points_tested: int
    points_failed: int
    devices_total: int
    devices_tested: int
    devices_failed: int
    construction_records_total: int
    construction_records_confirmed: int
    tasks_total: int
    tasks_completed: int
    task_completion_rate: float | None
    commissioning_tasks_total: int
    commissioning_tasks_passed: int
    commissioning_tasks_failed: int
    commissioning_tasks_open: int
    commissioning_test_pass_rate: float | None
    issues_total: int
    issues_open: int
    issues_closed: int
    issue_closure_rate: float | None
    acceptances_total: int
    acceptances_passed: int
    acceptance_pass_rate: float | None
    systems: list[CommissioningSystemCount] = Field(default_factory=list)


class AcceptanceCreate(BaseModel):
    """Create a draft acceptance record for a project object."""

    acceptance_code: Annotated[str, Field(min_length=1, max_length=64, pattern=CODE_PATTERN)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    system_id: uuid.UUID | None = None
    point_id: uuid.UUID | None = None
    equipment_id: uuid.UUID | None = None
    wbs_node_id: uuid.UUID | None = None
    scope_note: Annotated[str | None, Field(max_length=2000)] = None
    acceptance_date: date | None = None

    @model_validator(mode="after")
    def _exactly_one_object(self) -> AcceptanceCreate:
        targets = [
            name
            for name in ("system_id", "point_id", "equipment_id")
            if getattr(self, name) is not None
        ]
        if len(targets) != 1:
            raise ValueError(
                "an acceptance must reference exactly one of system_id, "
                "point_id or equipment_id"
            )
        return self


class AcceptanceUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    scope_note: Annotated[str | None, Field(max_length=2000)] = None
    acceptance_date: date | None = None
    version: Annotated[int, Field(ge=1)]


class AcceptanceDecision(BaseModel):
    decision: Literal["accepted", "rejected"]
    conclusion: Annotated[str | None, Field(max_length=2000)] = None
    reject_reason: Annotated[str | None, Field(max_length=1000)] = None
    version: Annotated[int, Field(ge=1)]

    @model_validator(mode="after")
    def _reason_for_reject(self) -> AcceptanceDecision:
        if self.decision == "rejected" and not (self.reject_reason or "").strip():
            raise ValueError("reject_reason is required when the acceptance fails")
        if self.decision == "accepted" and self.conclusion is None:
            raise ValueError("conclusion is required when the acceptance passes")
        return self


class AcceptanceOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    acceptance_code: str
    name: str
    system_id: uuid.UUID | None
    point_id: uuid.UUID | None
    equipment_id: uuid.UUID | None
    wbs_node_id: uuid.UUID | None
    scope_note: str | None
    status: str
    conclusion: str | None
    reject_reason: str | None
    acceptance_date: date | None
    submitted_by_user_id: uuid.UUID | None
    submitted_at: datetime | None
    decided_by_user_id: uuid.UUID | None
    decided_at: datetime | None
    version: int
    created_at: datetime
    updated_at: datetime


class AcceptancePreconditionFailure(BaseModel):
    code: str
    message: str
    object_type: str
    object_id: uuid.UUID | None = None
    detail: str | None = None
