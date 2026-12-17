from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Money = Annotated[Decimal, Field(max_digits=18, decimal_places=2)]
Qty = Annotated[Decimal, Field(max_digits=18, decimal_places=4)]
Price = Annotated[Decimal, Field(max_digits=18, decimal_places=4)]


class BudgetItemIn(BaseModel):
    cost_category_id: uuid.UUID
    wbs_node_id: uuid.UUID | None = None
    name: Annotated[str, Field(min_length=1, max_length=200)]
    unit: Annotated[str | None, Field(max_length=16)] = None
    quantity: Qty = Decimal("1")
    unit_price: Price = Decimal("0")
    remark: Annotated[str | None, Field(max_length=500)] = None


class BudgetVersionCreate(BaseModel):
    change_type: str = "initial"
    reason: Annotated[str | None, Field(max_length=1000)] = None
    currency: str = "CNY"
    tax_included: bool = True
    items: list[BudgetItemIn] = Field(min_length=1)


class BudgetVersionUpdate(BaseModel):
    tax_included: bool | None = None
    items: list[BudgetItemIn] | None = None


class BudgetItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    line_no: int
    cost_category_id: uuid.UUID
    wbs_node_id: uuid.UUID | None = None
    name: str
    unit: str | None = None
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal
    tax_included: bool
    remark: str | None = None


class BudgetVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    budget_id: uuid.UUID
    version_no: int
    status: str
    change_type: str
    reason: str | None = None
    tax_included: bool
    total_amount: Decimal
    submitted_by: uuid.UUID | None = None
    submitted_at: datetime | None = None
    reviewed_by: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    review_comment: str | None = None
    created_at: datetime
    updated_at: datetime
    items: list[BudgetItemOut] = []


class BudgetVersionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    version_no: int
    status: str
    change_type: str
    reason: str | None = None
    tax_included: bool
    total_amount: Decimal
    created_at: datetime


class BudgetSummaryOut(BaseModel):
    budget_id: uuid.UUID
    project_id: uuid.UUID
    currency: str
    effective_version_id: uuid.UUID | None = None
    effective_total_amount: Decimal
    versions: list[BudgetVersionSummary] = []


class ReviewRequest(BaseModel):
    approve: bool
    comment: Annotated[str | None, Field(max_length=1000)] = None


class AdjustmentItemIn(BaseModel):
    cost_category_id: uuid.UUID
    wbs_node_id: uuid.UUID | None = None
    name: Annotated[str, Field(min_length=1, max_length=200)]
    unit: Annotated[str | None, Field(max_length=16)] = None
    quantity_delta: Qty = Decimal("0")
    unit_price: Price = Decimal("0")
    amount_delta: Money
    remark: Annotated[str | None, Field(max_length=500)] = None


class AdjustmentCreate(BaseModel):
    base_version_id: uuid.UUID | None = None
    reason: Annotated[str, Field(min_length=1, max_length=1000)]
    items: list[AdjustmentItemIn] = Field(min_length=1)


class AdjustmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    budget_id: uuid.UUID
    adjustment_no: str
    base_version_id: uuid.UUID
    result_version_id: uuid.UUID | None = None
    reason: str
    status: str
    submitted_by: uuid.UUID | None = None
    submitted_at: datetime | None = None
    reviewed_by: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    review_comment: str | None = None
    created_at: datetime


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    version_id: uuid.UUID | None = None
    adjustment_id: uuid.UUID | None = None
    actor_user_id: uuid.UUID | None = None
    decision: str
    comment: str | None = None
    created_at: datetime


class VersionCompareLine(BaseModel):
    cost_category_id: uuid.UUID
    wbs_node_id: uuid.UUID | None = None
    name: str
    from_amount: Decimal
    to_amount: Decimal
    delta: Decimal


class VersionCompareOut(BaseModel):
    from_version_id: uuid.UUID
    to_version_id: uuid.UUID
    lines: list[VersionCompareLine]
