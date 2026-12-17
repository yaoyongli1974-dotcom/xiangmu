"""Contract, version, change, payment plan and receipt models."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

CONTRACT_STATUSES = ("draft", "submitted", "active", "rejected", "cancelled", "expired")
CONTRACT_TYPES = (
    "construction",
    "subcontract",
    "labor",
    "equipment_purchase",
    "material_purchase",
    "service",
    "other",
)
CHANGE_STATUSES = ("draft", "submitted", "approved", "rejected", "cancelled")
PLAN_STATUSES = ("pending", "partially_received", "received", "overdue", "cancelled")
RECEIPT_STATUSES = ("active", "reversed")


class Contract(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "contracts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "contract_no", name="uq_contracts_project_no"),
        UniqueConstraint("id", "tenant_id", name="uq_contracts_id_tenant"),
        UniqueConstraint("id", "project_id", "tenant_id", name="uq_contracts_id_project_tenant"),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_contracts_project_tenant",
        ),
        CheckConstraint(
            "status IN ('draft','submitted','active','rejected','cancelled','expired')",
            name="status_valid",
        ),
        CheckConstraint(
            "contract_type IN ('construction','subcontract','labor',"
            "'equipment_purchase','material_purchase','service','other')",
            name="type_valid",
        ),
        CheckConstraint("original_amount >= 0 AND current_amount >= 0", name="amount_non_negative"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    contract_no: Mapped[str] = mapped_column(String(64), nullable=False)
    contract_name: Mapped[str] = mapped_column(String(200), nullable=False)
    contract_type: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="construction"
    )
    counterparty_name: Mapped[str] = mapped_column(String(200), nullable=False)
    counterparty_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    signed_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    expired_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    original_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    current_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, server_default="CNY")
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="draft")
    description: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class ContractVersion(UUIDPrimaryKeyMixin, Base):
    """Append-only snapshot of a contract after creation/activation/change."""

    __tablename__ = "contract_versions"
    __table_args__ = (
        UniqueConstraint("contract_id", "version_no", name="uq_contract_versions_contract_no"),
        UniqueConstraint("id", "tenant_id", name="uq_contract_versions_id_tenant"),
        ForeignKeyConstraint(
            ["contract_id", "tenant_id"],
            ["contracts.id", "contracts.tenant_id"],
            name="fk_contract_versions_contract_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    contract_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    change_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ContractChange(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "contract_changes"
    __table_args__ = (
        UniqueConstraint("contract_id", "change_no", name="uq_contract_changes_contract_no"),
        UniqueConstraint("id", "tenant_id", name="uq_contract_changes_id_tenant"),
        ForeignKeyConstraint(
            ["contract_id", "tenant_id"],
            ["contracts.id", "contracts.tenant_id"],
            name="fk_contract_changes_contract_tenant",
        ),
        CheckConstraint(
            "status IN ('draft','submitted','approved','rejected','cancelled')",
            name="status_valid",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    contract_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    change_no: Mapped[str] = mapped_column(String(64), nullable=False)
    change_type: Mapped[str] = mapped_column(String(32), nullable=False, server_default="amount")
    change_reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    amount_delta: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    proposed_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="draft")
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    effective_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class PaymentPlan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "payment_plans"
    __table_args__ = (
        UniqueConstraint("contract_id", "plan_no", name="uq_payment_plans_contract_no"),
        UniqueConstraint("id", "tenant_id", name="uq_payment_plans_id_tenant"),
        ForeignKeyConstraint(
            ["contract_id", "tenant_id"],
            ["contracts.id", "contracts.tenant_id"],
            name="fk_payment_plans_contract_tenant",
        ),
        CheckConstraint("planned_amount > 0", name="amount_positive"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    contract_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    plan_no: Mapped[str] = mapped_column(String(64), nullable=False)
    installment_name: Mapped[str] = mapped_column(String(200), nullable=False)
    planned_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    planned_date: Mapped[date] = mapped_column(Date, nullable=False)
    condition_description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="pending")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class PaymentReceipt(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "payment_receipts"
    __table_args__ = (
        UniqueConstraint("contract_id", "receipt_no", name="uq_payment_receipts_contract_no"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_payment_receipts_idem"),
        UniqueConstraint("id", "tenant_id", name="uq_payment_receipts_id_tenant"),
        ForeignKeyConstraint(
            ["contract_id", "tenant_id"],
            ["contracts.id", "contracts.tenant_id"],
            name="fk_payment_receipts_contract_tenant",
        ),
        ForeignKeyConstraint(
            ["payment_plan_id", "tenant_id"],
            ["payment_plans.id", "payment_plans.tenant_id"],
            name="fk_payment_receipts_plan_tenant",
        ),
        CheckConstraint("status IN ('active','reversed')", name="status_valid"),
        CheckConstraint("received_amount > 0", name="amount_positive"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    contract_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    payment_plan_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    receipt_no: Mapped[str] = mapped_column(String(64), nullable=False)
    received_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    received_at: Mapped[date] = mapped_column(Date, nullable=False)
    payment_method: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default="transfer"
    )
    reference_no: Mapped[str | None] = mapped_column(String(128), nullable=True)
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="active")
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reversal_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


__all__ = [
    "Boolean",
    "CHANGE_STATUSES",
    "CONTRACT_STATUSES",
    "CONTRACT_TYPES",
    "Contract",
    "ContractChange",
    "ContractVersion",
    "PLAN_STATUSES",
    "PaymentPlan",
    "PaymentReceipt",
    "RECEIPT_STATUSES",
]
