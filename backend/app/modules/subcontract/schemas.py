from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Money = Annotated[Decimal, Field(max_digits=18, decimal_places=2)]
Qty = Annotated[Decimal, Field(max_digits=18, decimal_places=4)]
Price = Annotated[Decimal, Field(max_digits=18, decimal_places=4)]


class SubItemIn(BaseModel):
    item_name: Annotated[str, Field(min_length=1, max_length=200)]
    spec: Annotated[str | None, Field(max_length=200)] = None
    unit: Annotated[str, Field(max_length=16)] = ""
    quantity: Qty
    unit_price: Price
    wbs_node_id: uuid.UUID | None = None
    quantity_item_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None


class SubCreate(BaseModel):
    subcontract_no: Annotated[str | None, Field(max_length=64)] = None
    subcontractor_partner_id: uuid.UUID
    subcontract_name: Annotated[str, Field(min_length=1, max_length=200)]
    scope_description: Annotated[str | None, Field(max_length=2000)] = None
    currency: str = "CNY"
    tax_included: bool = True
    start_date: date | None = None
    end_date: date | None = None
    payment_terms: Annotated[str | None, Field(max_length=1000)] = None
    items: list[SubItemIn] = Field(min_length=1)


class SubUpdate(BaseModel):
    subcontract_name: str | None = None
    scope_description: str | None = None
    end_date: date | None = None
    payment_terms: str | None = None
    items: list[SubItemIn] | None = None


class SubItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    line_no: int
    item_name: str
    spec: str | None = None
    unit: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal
    wbs_node_id: uuid.UUID | None = None
    confirmed_quantity: Decimal
    settled_quantity: Decimal


class SubOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    subcontract_no: str
    subcontractor_partner_id: uuid.UUID
    subcontract_name: str
    scope_description: str | None = None
    contract_amount: Decimal
    currency: str
    tax_included: bool
    start_date: date | None = None
    end_date: date | None = None
    payment_terms: str | None = None
    status: str
    change_version: int
    created_at: datetime
    submitted_by: uuid.UUID | None = None
    reviewed_by: uuid.UUID | None = None
    review_comment: str | None = None
    items: list[SubItemOut] = []


class ChangeItemIn(BaseModel):
    subcontract_item_id: uuid.UUID
    new_quantity: Qty | None = None
    new_unit_price: Price | None = None


class ChangeCreate(BaseModel):
    reason: Annotated[str, Field(min_length=1, max_length=1000)]
    items: list[ChangeItemIn] = Field(min_length=1)


class ChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    subcontract_id: uuid.UUID
    change_no: str
    reason: str
    amount_delta: Decimal
    status: str
    before_snapshot: dict[str, object]
    after_snapshot: dict[str, object]
    created_at: datetime
    submitted_by: uuid.UUID | None = None
    submitted_at: datetime | None = None
    reviewed_by: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    review_comment: str | None = None
    effective_at: datetime | None = None


class ReviewRequest(BaseModel):
    approve: bool
    comment: Annotated[str | None, Field(max_length=1000)] = None


class MeasurementItemIn(BaseModel):
    subcontract_item_id: uuid.UUID
    quantity: Qty
    wbs_node_id: uuid.UUID | None = None
    quantity_item_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    evidence_document_id: uuid.UUID | None = None
    description: Annotated[str | None, Field(max_length=500)] = None


class MeasurementCreate(BaseModel):
    subcontract_id: uuid.UUID
    measured_date: date | None = None
    period_start: date | None = None
    period_end: date | None = None
    items: list[MeasurementItemIn] = Field(min_length=1)


class MeasurementItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    line_no: int
    subcontract_item_id: uuid.UUID
    quantity: Decimal
    unit: str
    unit_price: Decimal
    amount: Decimal
    wbs_node_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    evidence_document_id: uuid.UUID | None = None
    settled_quantity: Decimal


class MeasurementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    subcontract_id: uuid.UUID
    measurement_no: str
    measured_date: date | None = None
    period_start: date | None = None
    period_end: date | None = None
    status: str
    total_amount: Decimal
    created_at: datetime
    submitted_by: uuid.UUID | None = None
    reviewed_by: uuid.UUID | None = None
    review_comment: str | None = None
    items: list[MeasurementItemOut] = []


class SettlementItemIn(BaseModel):
    measurement_item_id: uuid.UUID
    quantity: Qty


class SettlementCreate(BaseModel):
    subcontract_id: uuid.UUID
    reason: Annotated[str | None, Field(max_length=1000)] = None
    items: list[SettlementItemIn] = Field(min_length=1)


class SettlementItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    line_no: int
    subcontract_item_id: uuid.UUID
    measurement_item_id: uuid.UUID
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal


class SettlementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    subcontract_id: uuid.UUID
    settlement_no: str
    status: str
    settlement_amount: Decimal
    reason: str | None = None
    payable_id: uuid.UUID | None = None
    created_at: datetime
    submitted_by: uuid.UUID | None = None
    reviewed_by: uuid.UUID | None = None
    review_comment: str | None = None
    items: list[SettlementItemOut] = []
