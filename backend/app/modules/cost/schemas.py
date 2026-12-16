"""Cost category and project cost record API schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Money = Annotated[Decimal, Field(max_digits=18, decimal_places=2)]


class CostCategoryCreate(BaseModel):
    code: Annotated[
        str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    ]
    name: Annotated[str, Field(min_length=1, max_length=100)]
    description: Annotated[str | None, Field(max_length=500)] = None
    sort_no: int = 0


class CostCategoryUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=100)] = None
    description: Annotated[str | None, Field(max_length=500)] = None
    status: Literal["active", "archived"] | None = None
    sort_no: int | None = None


class CostCategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    code: str
    name: str
    description: str | None = None
    status: str
    sort_no: int
    created_at: datetime
    updated_at: datetime


class CostRecordCreate(BaseModel):
    contract_id: uuid.UUID | None = None
    cost_category_id: uuid.UUID | None = None
    cost_category_code: Annotated[str | None, Field(max_length=64)] = None
    cost_no: Annotated[str | None, Field(min_length=1, max_length=64)] = None
    cost_name: Annotated[str, Field(min_length=1, max_length=200)]
    amount: Annotated[Money, Field(gt=0)]
    currency: Annotated[str, Field(min_length=3, max_length=8)] = "CNY"
    occurred_at: date
    source_type: Annotated[str, Field(min_length=1, max_length=32)] = "manual"
    source_id: Annotated[str | None, Field(max_length=128)] = None
    description: Annotated[str | None, Field(max_length=1000)] = None


class CostRecordUpdate(BaseModel):
    contract_id: uuid.UUID | None = None
    cost_category_id: uuid.UUID | None = None
    cost_name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    amount: Annotated[Money, Field(gt=0)] | None = None
    currency: Annotated[str | None, Field(min_length=3, max_length=8)] = None
    occurred_at: date | None = None
    source_type: Annotated[str | None, Field(min_length=1, max_length=32)] = None
    source_id: Annotated[str | None, Field(max_length=128)] = None
    description: Annotated[str | None, Field(max_length=1000)] = None


class CostRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    contract_id: uuid.UUID | None = None
    cost_category_id: uuid.UUID
    cost_category_name: str | None = None
    cost_no: str
    cost_name: str
    amount: Decimal
    currency: str
    occurred_at: date
    source_type: str
    source_id: str | None = None
    description: str | None = None
    status: str
    recorded_by: uuid.UUID | None = None
    submitted_by: uuid.UUID | None = None
    submitted_at: datetime | None = None
    confirmed_by: uuid.UUID | None = None
    confirmed_at: datetime | None = None
    reversed_by: uuid.UUID | None = None
    reversed_at: datetime | None = None
    reversal_reason: str | None = None
    created_at: datetime
    updated_at: datetime


class CostHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    record_id: uuid.UUID
    action: str
    snapshot: dict[str, object]
    actor_user_id: uuid.UUID | None = None
    created_at: datetime


class CostReversalRequest(BaseModel):
    reason: Annotated[str, Field(min_length=1, max_length=1000)]


class CostCategoryTotal(BaseModel):
    category_id: uuid.UUID
    category_code: str
    category_name: str
    confirmed_amount: Decimal
    unconfirmed_amount: Decimal


class CostSummaryOut(BaseModel):
    project_id: uuid.UUID
    confirmed_cost: Decimal
    unconfirmed_cost: Decimal
    reversed_cost: Decimal
    total_registered_cost: Decimal
    by_category: list[CostCategoryTotal]
    currency: str = "CNY"
