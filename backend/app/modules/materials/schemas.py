from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Qty = Annotated[Decimal, Field(max_digits=18, decimal_places=4)]
Money = Annotated[Decimal, Field(max_digits=18, decimal_places=2)]


class CategoryIn(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=64)]
    name: Annotated[str, Field(min_length=1, max_length=100)]
    parent_id: uuid.UUID | None = None
    sort_no: int = 0


class UnitIn(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=32)]
    name: Annotated[str, Field(min_length=1, max_length=64)]
    precision: int = Field(default=2, ge=0, le=4)


class MaterialCreate(BaseModel):
    material_code: Annotated[str, Field(min_length=1, max_length=64)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    spec: Annotated[str | None, Field(max_length=200)] = None
    brand: Annotated[str | None, Field(max_length=100)] = None
    base_unit_id: uuid.UUID
    auxiliary_unit_id: uuid.UUID | None = None
    category_id: uuid.UUID
    technical_params: dict[str, object] | None = None
    remark: Annotated[str | None, Field(max_length=1000)] = None


class MaterialUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    spec: Annotated[str | None, Field(max_length=200)] = None
    brand: Annotated[str | None, Field(max_length=100)] = None
    category_id: uuid.UUID | None = None
    status: Literal["active", "disabled"] | None = None
    remark: Annotated[str | None, Field(max_length=1000)] = None


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    parent_id: uuid.UUID | None = None
    status: str
    sort_no: int


class UnitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    precision: int
    status: str


class MaterialOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    material_code: str
    name: str
    spec: str | None = None
    brand: str | None = None
    base_unit_id: uuid.UUID
    auxiliary_unit_id: uuid.UUID | None = None
    category_id: uuid.UUID
    technical_params: dict[str, object] | None = None
    status: str
    remark: str | None = None
    created_at: datetime
    updated_at: datetime


class WarehouseCreate(BaseModel):
    warehouse_no: Annotated[str, Field(min_length=1, max_length=64)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    location: Annotated[str | None, Field(max_length=500)] = None


class WarehouseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    warehouse_no: str
    name: str
    location: str | None = None
    status: str
    created_at: datetime


class StockBalanceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    warehouse_id: uuid.UUID
    material_id: uuid.UUID
    unit: str
    quantity_on_hand: Decimal
    avg_unit_cost: Decimal
    total_value: Decimal
    version: int
    updated_at: datetime


class StockTxnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    warehouse_id: uuid.UUID
    material_id: uuid.UUID
    txn_no: str
    txn_type: str
    direction: str
    quantity: Decimal
    unit: str
    unit_cost: Decimal
    amount: Decimal
    balance_quantity_after: Decimal
    balance_value_after: Decimal
    source_domain: str
    source_id: uuid.UUID
    source_line_id: uuid.UUID
    occurred_at: date
    created_at: datetime


class IssueItemIn(BaseModel):
    material_id: uuid.UUID
    quantity: Qty
    wbs_node_id: uuid.UUID | None = None
    quantity_item_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None


class IssueCreate(BaseModel):
    warehouse_id: uuid.UUID
    issued_at: date
    issued_to: Annotated[str | None, Field(max_length=200)] = None
    description: Annotated[str | None, Field(max_length=1000)] = None
    items: list[IssueItemIn] = Field(min_length=1)


class IssueItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    line_no: int
    material_id: uuid.UUID
    quantity: Decimal
    unit: str
    unit_cost: Decimal
    amount: Decimal
    wbs_node_id: uuid.UUID | None = None
    returned_quantity: Decimal


class IssueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    issue_no: str
    warehouse_id: uuid.UUID
    issued_at: date
    issued_to: str | None = None
    description: str | None = None
    status: str
    created_at: datetime
    items: list[IssueItemOut] = []


class ReturnItemIn(BaseModel):
    issue_item_id: uuid.UUID
    quantity: Qty


class ReturnCreate(BaseModel):
    issue_id: uuid.UUID
    returned_at: date
    reason: Annotated[str | None, Field(max_length=1000)] = None
    items: list[ReturnItemIn] = Field(min_length=1)


class ReturnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    return_no: str
    issue_id: uuid.UUID
    warehouse_id: uuid.UUID
    returned_at: date
    reason: str | None = None
    status: str
    created_at: datetime


class AdjustmentCreate(BaseModel):
    warehouse_id: uuid.UUID
    material_id: uuid.UUID
    adjustment_type: Literal["adjustment_in", "adjustment_out"]
    quantity: Qty
    unit_cost: Annotated[Decimal, Field(max_digits=18, decimal_places=6)] = Decimal("0")
    reason: Annotated[str, Field(min_length=1, max_length=1000)]
    occurred_at: date


class AdjustmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    adjustment_no: str
    warehouse_id: uuid.UUID
    material_id: uuid.UUID
    adjustment_type: str
    quantity: Decimal
    unit: str
    unit_cost: Decimal
    amount: Decimal
    reason: str
    occurred_at: date
    created_at: datetime
