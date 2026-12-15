"""Quantity schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

CODE_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.-]*$"
QuantityStatus = Literal["planned", "approved", "archived"]
ProgressStatus = Literal["declared", "confirmed", "rejected", "cancelled"]

UNIT_CODES = frozenset(
    {
        "unit",
        "m",
        "m2",
        "m3",
        "km",
        "kg",
        "t",
        "set",
        "point",
        "pcs",
        "lot",
        "day",
        "hour",
    }
)


class QuantityItemCreate(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=64, pattern=CODE_PATTERN)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    wbs_node_id: uuid.UUID | None = None
    specification: Annotated[str | None, Field(max_length=500)] = None
    unit: Annotated[str, Field(min_length=1, max_length=16)] = "unit"
    planned_quantity: Annotated[Decimal, Field(ge=0)] = Decimal("0")

    @field_validator("unit")
    @classmethod
    def _unit_known(cls, value: str) -> str:
        if value not in UNIT_CODES:
            raise ValueError(f"unit must be one of {sorted(UNIT_CODES)}")
        return value


class QuantityItemUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    wbs_node_id: uuid.UUID | None = None
    specification: Annotated[str | None, Field(max_length=500)] = None
    unit: Annotated[str | None, Field(min_length=1, max_length=16)] = None
    planned_quantity: Annotated[Decimal | None, Field(ge=0)] = None
    reason: Annotated[str, Field(min_length=2, max_length=500)]
    version: Annotated[int, Field(ge=1)]

    @field_validator("unit")
    @classmethod
    def _unit_known(cls, value: str | None) -> str | None:
        if value is not None and value not in UNIT_CODES:
            raise ValueError(f"unit must be one of {sorted(UNIT_CODES)}")
        return value


class QuantityApprove(BaseModel):
    approved_quantity: Annotated[Decimal, Field(ge=0)]
    reason: Annotated[str, Field(min_length=2, max_length=500)]
    version: Annotated[int, Field(ge=1)]


class QuantityItemOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    wbs_node_id: uuid.UUID | None
    code: str
    name: str
    specification: str | None
    unit: str
    planned_quantity: Decimal
    approved_quantity: Decimal
    completed_quantity: Decimal
    completion_rate: float | None
    status: str
    version: int
    created_by_user_id: uuid.UUID | None
    updated_by_user_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class QuantityRevisionOut(BaseModel):
    id: uuid.UUID
    quantity_id: uuid.UUID
    seq: int
    change_kind: str
    reason: str | None
    before: dict[str, object] | None
    after: dict[str, object] | None
    actor_user_id: uuid.UUID | None
    created_at: datetime


class ProgressSubmit(BaseModel):
    quantity: Annotated[Decimal, Field(gt=0)]
    task_id: uuid.UUID | None = None
    evidence_note: Annotated[str | None, Field(max_length=1000)] = None


class ProgressReview(BaseModel):
    note: Annotated[str | None, Field(max_length=1000)] = None
    version: Annotated[int, Field(ge=1)]


class ProgressCancel(BaseModel):
    reason: Annotated[str, Field(min_length=2, max_length=500)]
    version: Annotated[int, Field(ge=1)]


class ProgressEntryOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    quantity_id: uuid.UUID
    task_id: uuid.UUID | None
    entry_no: str
    quantity: Decimal
    unit: str
    evidence_note: str | None
    status: str
    submitted_by_user_id: uuid.UUID | None
    submitted_at: datetime
    reviewed_by_user_id: uuid.UUID | None
    reviewed_at: datetime | None
    review_note: str | None
    cancelled_at: datetime | None
    version: int
    created_at: datetime
    updated_at: datetime


class ProgressHistoryOut(BaseModel):
    id: uuid.UUID
    entry_id: uuid.UUID
    from_status: str | None
    to_status: str
    reason: str | None
    actor_user_id: uuid.UUID | None
    created_at: datetime


class TaskQuantityLinkOut(BaseModel):
    id: uuid.UUID
    task_id: uuid.UUID
    quantity_id: uuid.UUID
    created_at: datetime
