from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Money = Annotated[Decimal, Field(max_digits=18, decimal_places=2)]


class PayableItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    line_no: int
    source_line_id: uuid.UUID
    description: str
    amount: Decimal
    paid_amount: Decimal
    due_date: date
    status: str


class PayableOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    payable_no: str
    counterparty_id: uuid.UUID
    currency: str
    source_domain: str
    source_id: uuid.UUID
    source_document_no: str | None = None
    cost_category_id: uuid.UUID | None = None
    total_amount: Decimal
    paid_amount: Decimal
    status: str
    due_date: date
    description: str | None = None
    created_at: datetime
    items: list[PayableItemOut] = []


class PayableDetailOut(PayableOut):
    applied_amount: Decimal = Decimal("0.00")
    approved_amount: Decimal = Decimal("0.00")
    unpaid_amount: Decimal = Decimal("0.00")


class ApplicationItemIn(BaseModel):
    payable_item_id: uuid.UUID
    applied_amount: Money


class ApplicationCreate(BaseModel):
    counterparty_id: uuid.UUID
    currency: str = "CNY"
    items: list[ApplicationItemIn] = Field(min_length=1)


class ApplicationItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    line_no: int
    payable_item_id: uuid.UUID
    applied_amount: Decimal
    approved_amount: Decimal | None = None
    paid_amount: Decimal = Decimal("0.00")


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    application_no: str
    counterparty_id: uuid.UUID
    currency: str
    status: str
    total_applied_amount: Decimal
    total_approved_amount: Decimal | None = None
    submitted_by: uuid.UUID | None = None
    submitted_at: datetime | None = None
    reviewed_by: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    review_comment: str | None = None
    created_at: datetime
    items: list[ApplicationItemOut] = []
    paid_amount: Decimal = Decimal("0.00")


class ReviewRequest(BaseModel):
    approve: bool
    comment: Annotated[str | None, Field(max_length=1000)] = None


class PaymentItemIn(BaseModel):
    payable_item_id: uuid.UUID
    amount: Money


class PaymentCreate(BaseModel):
    application_id: uuid.UUID
    paid_at: date
    payment_method: Annotated[str, Field(min_length=1, max_length=64)] = "transfer"
    reference_no: Annotated[str | None, Field(max_length=128)] = None
    voucher_document_id: uuid.UUID | None = None
    items: list[PaymentItemIn] = Field(min_length=1)


class PaymentItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    payable_item_id: uuid.UUID
    amount: Decimal
    reversed_amount: Decimal


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    payment_no: str
    application_id: uuid.UUID
    amount: Decimal
    paid_at: date
    payment_method: str
    reference_no: str | None = None
    voucher_document_id: uuid.UUID | None = None
    reversed_amount: Decimal
    status: str
    created_at: datetime
    items: list[PaymentItemOut] = []


class ReversalItemIn(BaseModel):
    to_verify: bool = False


class ReversalCreate(BaseModel):
    payment_id: uuid.UUID
    reversed_at: date
    amount: Money
    reason: Annotated[str, Field(min_length=1, max_length=1000)]


class ReversalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    reversal_no: str
    payment_id: uuid.UUID
    amount: Decimal
    reason: str
    reversed_at: date
    created_at: datetime


class AgingBucket(BaseModel):
    label: str
    amount: Decimal


class AgingOut(BaseModel):
    project_id: uuid.UUID
    buckets: list[AgingBucket]
    total_unpaid: Decimal


class PayableSummaryOut(BaseModel):
    project_id: uuid.UUID
    total_payable: Decimal
    paid_amount: Decimal
    unpaid_amount: Decimal
    applied_amount: Decimal
    approved_unpaid_amount: Decimal
