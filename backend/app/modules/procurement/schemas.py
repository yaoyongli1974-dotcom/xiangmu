from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Money = Annotated[Decimal, Field(max_digits=18, decimal_places=2)]
Qty = Annotated[Decimal, Field(max_digits=18, decimal_places=4)]
Price = Annotated[Decimal, Field(max_digits=18, decimal_places=4)]


class RequestItemIn(BaseModel):
    material_id: uuid.UUID | None = None
    description: Annotated[str, Field(min_length=1, max_length=500)]
    unit: Annotated[str, Field(max_length=16)] = ""
    quantity: Qty
    estimated_unit_price: Price = Decimal("0")
    wbs_node_id: uuid.UUID | None = None
    quantity_item_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None


class RequestCreate(BaseModel):
    request_no: Annotated[str | None, Field(min_length=1, max_length=64)] = None
    needed_date: date | None = None
    reason: Annotated[str | None, Field(max_length=1000)] = None
    items: list[RequestItemIn] = Field(min_length=1)


class RequestItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    line_no: int
    material_id: uuid.UUID | None = None
    description: str
    unit: str
    quantity: Decimal
    estimated_unit_price: Decimal
    estimated_amount: Decimal
    ordered_quantity: Decimal


class RequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    request_no: str
    status: str
    needed_date: date | None = None
    reason: str | None = None
    created_at: datetime
    items: list[RequestItemOut] = []


class OrderItemIn(BaseModel):
    material_id: uuid.UUID | None = None
    item_name: Annotated[str, Field(min_length=1, max_length=200)]
    spec: Annotated[str | None, Field(max_length=200)] = None
    unit: Annotated[str, Field(max_length=16)] = ""
    quantity: Qty
    unit_price: Price
    wbs_node_id: uuid.UUID | None = None
    quantity_item_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None


class OrderCreate(BaseModel):
    order_no: Annotated[str | None, Field(min_length=1, max_length=64)] = None
    supplier_partner_id: uuid.UUID
    purchase_request_id: uuid.UUID | None = None
    contract_no: Annotated[str | None, Field(max_length=64)] = None
    contract_name: Annotated[str | None, Field(max_length=200)] = None
    currency: str = "CNY"
    tax_included: bool = True
    order_date: date | None = None
    expected_delivery_date: date | None = None
    payment_terms: Annotated[str | None, Field(max_length=1000)] = None
    items: list[OrderItemIn] = Field(min_length=1)


class OrderUpdate(BaseModel):
    contract_no: str | None = None
    contract_name: str | None = None
    expected_delivery_date: date | None = None
    payment_terms: str | None = None
    items: list[OrderItemIn] | None = None


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    line_no: int
    material_id: uuid.UUID | None = None
    item_name: str
    spec: str | None = None
    unit: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal
    received_quantity: Decimal
    cancelled_quantity: Decimal
    remaining_quantity: Decimal = Decimal("0")


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    order_no: str
    supplier_partner_id: uuid.UUID
    purchase_request_id: uuid.UUID | None = None
    contract_no: str | None = None
    contract_name: str | None = None
    currency: str
    tax_included: bool
    order_amount: Decimal
    status: str
    order_date: date | None = None
    expected_delivery_date: date | None = None
    payment_terms: str | None = None
    change_version: int
    created_at: datetime
    submitted_by: uuid.UUID | None = None
    reviewed_by: uuid.UUID | None = None
    review_comment: str | None = None
    items: list[OrderItemOut] = []


class ChangeItemIn(BaseModel):
    order_item_id: uuid.UUID | None = None
    line_no: int | None = None
    material_id: uuid.UUID | None = None
    item_name: Annotated[str | None, Field(max_length=200)] = None
    unit: Annotated[str | None, Field(max_length=16)] = None
    new_quantity: Qty | None = None
    new_unit_price: Price | None = None


class OrderChangeCreate(BaseModel):
    reason: Annotated[str, Field(min_length=1, max_length=1000)]
    items: list[ChangeItemIn] = Field(min_length=1)


class OrderChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    order_id: uuid.UUID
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


class ReceiptItemIn(BaseModel):
    order_item_id: uuid.UUID
    quantity: Qty


class ReceiptCreate(BaseModel):
    order_id: uuid.UUID
    warehouse_id: uuid.UUID
    received_at: date
    note: Annotated[str | None, Field(max_length=1000)] = None
    items: list[ReceiptItemIn] = Field(min_length=1)


class ReceiptItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    order_item_id: uuid.UUID
    material_id: uuid.UUID | None = None
    quantity: Decimal
    unit: str
    unit_price: Decimal
    amount: Decimal
    returned_quantity: Decimal


class ReceiptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    receipt_no: str
    order_id: uuid.UUID
    supplier_partner_id: uuid.UUID
    warehouse_id: uuid.UUID | None = None
    status: str
    received_at: date
    note: str | None = None
    created_at: datetime
    items: list[ReceiptItemOut] = []


class ReturnCreate(BaseModel):
    receipt_id: uuid.UUID
    receipt_item_id: uuid.UUID
    quantity: Qty
    reason: Annotated[str, Field(min_length=1, max_length=1000)]


class ReturnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    return_no: str
    receipt_id: uuid.UUID
    receipt_item_id: uuid.UUID
    order_id: uuid.UUID
    warehouse_id: uuid.UUID | None = None
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal
    reason: str
    status: str
    created_at: datetime
