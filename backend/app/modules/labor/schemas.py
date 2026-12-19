from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Money = Annotated[Decimal, Field(max_digits=18, decimal_places=2)]
Qty = Annotated[Decimal, Field(max_digits=18, decimal_places=4)]
Price = Annotated[Decimal, Field(max_digits=18, decimal_places=4)]


class TeamCreate(BaseModel):
    team_no: Annotated[str | None, Field(max_length=64)] = None
    name: Annotated[str, Field(min_length=1, max_length=200)]
    leader_name: Annotated[str | None, Field(max_length=100)] = None
    contact_phone: Annotated[str | None, Field(max_length=50)] = None
    partner_id: uuid.UUID | None = None
    remark: Annotated[str | None, Field(max_length=1000)] = None


class TeamUpdate(BaseModel):
    name: str | None = None
    leader_name: str | None = None
    contact_phone: str | None = None
    status: str | None = None
    remark: str | None = None


class TeamOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    team_no: str
    name: str
    leader_name: str | None = None
    contact_phone: str | None = None
    partner_id: uuid.UUID | None = None
    status: str
    remark: str | None = None
    created_at: datetime


class ContractItemIn(BaseModel):
    item_name: Annotated[str, Field(min_length=1, max_length=200)]
    unit: Annotated[str, Field(max_length=16)] = ""
    quantity: Qty
    unit_price: Price
    wbs_node_id: uuid.UUID | None = None
    quantity_item_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None


class ContractCreate(BaseModel):
    labor_contract_no: Annotated[str | None, Field(max_length=64)] = None
    labor_partner_id: uuid.UUID
    team_id: uuid.UUID | None = None
    contract_name: Annotated[str, Field(min_length=1, max_length=200)]
    work_scope: Annotated[str | None, Field(max_length=2000)] = None
    pricing_mode: str = "quantity"
    start_date: date | None = None
    end_date: date | None = None
    payment_terms: Annotated[str | None, Field(max_length=1000)] = None
    items: list[ContractItemIn] = Field(min_length=1)


class ContractUpdate(BaseModel):
    contract_name: str | None = None
    work_scope: str | None = None
    end_date: date | None = None
    payment_terms: str | None = None


class ContractItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    line_no: int
    item_name: str
    unit: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal
    wbs_node_id: uuid.UUID | None = None
    confirmed_quantity: Decimal
    settled_quantity: Decimal


class ContractOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    labor_contract_no: str
    labor_partner_id: uuid.UUID
    team_id: uuid.UUID | None = None
    contract_name: str
    work_scope: str | None = None
    pricing_mode: str
    contract_amount: Decimal
    currency: str
    status: str
    change_version: int
    start_date: date | None = None
    end_date: date | None = None
    created_at: datetime
    submitted_by: uuid.UUID | None = None
    reviewed_by: uuid.UUID | None = None
    review_comment: str | None = None
    items: list[ContractItemOut] = []


class ContractChangeItemIn(BaseModel):
    contract_item_id: uuid.UUID
    new_quantity: Qty | None = None
    new_unit_price: Price | None = None


class ContractChangeCreate(BaseModel):
    reason: Annotated[str, Field(min_length=1, max_length=1000)]
    items: list[ContractChangeItemIn] = Field(min_length=1)


class ContractChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    labor_contract_id: uuid.UUID
    change_no: str
    reason: str
    amount_delta: Decimal
    status: str
    created_at: datetime
    before_snapshot: dict[str, object]
    after_snapshot: dict[str, object]
    submitted_by: uuid.UUID | None = None
    submitted_at: datetime | None = None
    reviewed_by: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    review_comment: str | None = None
    effective_at: datetime | None = None


class ReviewRequest(BaseModel):
    approve: bool
    comment: Annotated[str | None, Field(max_length=1000)] = None


class WorkRecordCreate(BaseModel):
    labor_contract_id: uuid.UUID
    contract_item_id: uuid.UUID
    team_id: uuid.UUID | None = None
    record_no: Annotated[str | None, Field(max_length=64)] = None
    work_date: date
    quantity: Qty
    unit: Annotated[str, Field(max_length=16)] = ""
    description: Annotated[str | None, Field(max_length=1000)] = None
    wbs_node_id: uuid.UUID | None = None
    quantity_item_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    evidence_document_id: uuid.UUID | None = None


class WorkRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    labor_contract_id: uuid.UUID
    contract_item_id: uuid.UUID
    team_id: uuid.UUID | None = None
    record_no: str
    work_date: date
    quantity: Decimal
    unit: str
    unit_price: Decimal
    description: str | None = None
    status: str
    created_at: datetime
    submitted_by: uuid.UUID | None = None
    reviewed_by: uuid.UUID | None = None
    review_comment: str | None = None


class MeasurementCreate(BaseModel):
    labor_contract_id: uuid.UUID
    period_start: date | None = None
    period_end: date | None = None
    work_record_ids: list[uuid.UUID] = Field(min_length=1)


class MeasurementItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    line_no: int
    work_record_id: uuid.UUID
    contract_item_id: uuid.UUID
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal


class MeasurementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    labor_contract_id: uuid.UUID
    measurement_no: str
    status: str
    total_amount: Decimal
    created_at: datetime
    submitted_by: uuid.UUID | None = None
    reviewed_by: uuid.UUID | None = None
    review_comment: str | None = None
    items: list[MeasurementItemOut] = []


class SettlementItemIn(BaseModel):
    source_kind: str
    source_id: uuid.UUID
    quantity: Qty


class SettlementCreate(BaseModel):
    labor_contract_id: uuid.UUID
    reason: Annotated[str | None, Field(max_length=1000)] = None
    items: list[SettlementItemIn] = Field(min_length=1)


class SettlementItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    line_no: int
    contract_item_id: uuid.UUID
    source_kind: str
    source_id: uuid.UUID
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal


class SettlementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    labor_contract_id: uuid.UUID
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
