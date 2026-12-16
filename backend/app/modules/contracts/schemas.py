"""Contract, change, payment plan and receipt API schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Money = Annotated[Decimal, Field(max_digits=18, decimal_places=2)]
ContractType = Literal[
    "construction",
    "subcontract",
    "labor",
    "equipment_purchase",
    "material_purchase",
    "service",
    "other",
]
ContractStatus = Literal["draft", "submitted", "active", "rejected", "cancelled", "expired"]


class ContractCreate(BaseModel):
    contract_no: Annotated[str, Field(min_length=1, max_length=64)]
    contract_name: Annotated[str, Field(min_length=1, max_length=200)]
    contract_type: ContractType = "construction"
    counterparty_name: Annotated[str, Field(min_length=1, max_length=200)]
    counterparty_type: Annotated[str | None, Field(max_length=64)] = None
    signed_at: date | None = None
    effective_at: date | None = None
    expired_at: date | None = None
    original_amount: Annotated[Money, Field(ge=0)]
    currency: Annotated[str, Field(min_length=3, max_length=8)] = "CNY"
    description: Annotated[str | None, Field(max_length=2000)] = None

    @model_validator(mode="after")
    def _dates(self) -> ContractCreate:
        if self.effective_at and self.expired_at and self.effective_at > self.expired_at:
            raise ValueError("effective_at must not be after expired_at")
        return self


class ContractUpdate(BaseModel):
    contract_name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    contract_type: ContractType | None = None
    counterparty_name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    counterparty_type: Annotated[str | None, Field(max_length=64)] = None
    signed_at: date | None = None
    effective_at: date | None = None
    expired_at: date | None = None
    original_amount: Annotated[Money, Field(ge=0)] | None = None
    currency: Annotated[str | None, Field(min_length=3, max_length=8)] = None
    description: Annotated[str | None, Field(max_length=2000)] = None


class ContractReview(BaseModel):
    approve: bool
    comment: Annotated[str | None, Field(max_length=1000)] = None


class ContractOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    contract_no: str
    contract_name: str
    contract_type: str
    counterparty_name: str
    counterparty_type: str | None = None
    signed_at: date | None = None
    effective_at: date | None = None
    expired_at: date | None = None
    original_amount: Decimal
    current_amount: Decimal
    change_amount: Decimal = Decimal("0.00")
    currency: str
    status: str
    description: str | None = None
    created_by: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime
    received_amount: Decimal = Decimal("0.00")
    outstanding_amount: Decimal = Decimal("0.00")


class ContractVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    contract_id: uuid.UUID
    version_no: int
    change_summary: str | None = None
    snapshot: dict[str, object]
    created_by: uuid.UUID | None = None
    created_at: datetime


class ContractChangeCreate(BaseModel):
    change_no: Annotated[str | None, Field(min_length=1, max_length=64)] = None
    change_type: Annotated[str, Field(min_length=1, max_length=32)] = "amount"
    change_reason: Annotated[str, Field(min_length=1, max_length=1000)]
    amount_delta: Money


class ContractChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    contract_id: uuid.UUID
    change_no: str
    change_type: str
    change_reason: str
    amount_delta: Decimal
    proposed_amount: Decimal
    status: str
    submitted_by: uuid.UUID | None = None
    submitted_at: datetime | None = None
    reviewed_by: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    review_comment: str | None = None
    effective_at: datetime | None = None
    created_by: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class PaymentPlanCreate(BaseModel):
    plan_no: Annotated[str | None, Field(min_length=1, max_length=64)] = None
    installment_name: Annotated[str, Field(min_length=1, max_length=200)]
    planned_amount: Annotated[Money, Field(gt=0)]
    planned_date: date
    condition_description: Annotated[str | None, Field(max_length=1000)] = None


class PaymentPlanUpdate(BaseModel):
    installment_name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    planned_amount: Annotated[Money, Field(gt=0)] | None = None
    planned_date: date | None = None
    condition_description: Annotated[str | None, Field(max_length=1000)] = None
    cancelled: bool | None = None


class PaymentPlanOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    contract_id: uuid.UUID
    plan_no: str
    installment_name: str
    planned_amount: Decimal
    planned_date: date
    condition_description: str | None = None
    status: str
    received_amount: Decimal = Decimal("0.00")
    remaining_amount: Decimal = Decimal("0.00")
    created_at: datetime
    updated_at: datetime


class PaymentReceiptCreate(BaseModel):
    receipt_no: Annotated[str, Field(min_length=1, max_length=64)]
    payment_plan_id: uuid.UUID | None = None
    received_amount: Annotated[Money, Field(gt=0)]
    received_at: date
    payment_method: Annotated[str, Field(min_length=1, max_length=64)] = "transfer"
    reference_no: Annotated[str | None, Field(max_length=128)] = None
    description: Annotated[str | None, Field(max_length=1000)] = None


class PaymentReceiptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    contract_id: uuid.UUID
    payment_plan_id: uuid.UUID | None = None
    receipt_no: str
    received_amount: Decimal
    received_at: date
    payment_method: str
    reference_no: str | None = None
    description: str | None = None
    status: str
    reversed_at: datetime | None = None
    reversed_by: uuid.UUID | None = None
    reversal_reason: str | None = None
    recorded_by: uuid.UUID | None = None
    created_at: datetime


class ReceiptReversalRequest(BaseModel):
    reason: Annotated[str, Field(min_length=1, max_length=1000)]


class ContractPaymentSummary(BaseModel):
    contract_id: uuid.UUID
    current_amount: Decimal
    planned_amount: Decimal
    received_amount: Decimal
    outstanding_amount: Decimal
    currency: str
