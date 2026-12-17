"""Unified accounts payable, payment application, payment and reversal models."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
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
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.v010_common import ProjectScoped, tenant_project_fk


class AccountPayable(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "accounts_payable"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "payable_no", name="uq_accounts_payable_no"),
        UniqueConstraint("tenant_id", "source_domain", "source_id", name="uq_accounts_payable_source"),
        UniqueConstraint("id", "tenant_id", name="uq_accounts_payable_id_tenant"),
        UniqueConstraint("id", "project_id", "tenant_id", name="uq_accounts_payable_id_project_tenant"),
        ForeignKeyConstraint(["counterparty_id", "tenant_id"], ["business_partners.id", "business_partners.tenant_id"], name="fk_accounts_payable_partner_tenant"),
        tenant_project_fk("fk_accounts_payable_project_tenant"),
        CheckConstraint("status IN ('open','partially_paid','paid','cancelled')", name="status_valid"),
        CheckConstraint("total_amount > 0 AND paid_amount >= 0 AND paid_amount <= total_amount", name="amounts_valid"),
    )

    payable_no: Mapped[str] = mapped_column(String(64), nullable=False)
    counterparty_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, server_default="CNY")
    source_domain: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    source_document_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cost_category_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="open")
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)


class PayableItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "payable_items"
    __table_args__ = (
        UniqueConstraint("payable_id", "line_no", name="uq_payable_items_line"),
        UniqueConstraint("id", "tenant_id", name="uq_payable_items_id_tenant"),
        UniqueConstraint("id", "project_id", "tenant_id", name="uq_payable_items_id_project_tenant"),
        ForeignKeyConstraint(["payable_id", "tenant_id"], ["accounts_payable.id", "accounts_payable.tenant_id"], name="fk_payable_items_payable_tenant"),
        CheckConstraint("amount > 0 AND paid_amount >= 0 AND paid_amount <= amount", name="amounts_valid"),
        CheckConstraint("status IN ('open','partially_paid','paid','cancelled')", name="status_valid"),
    )

    payable_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    source_line_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default="0")
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="open")


class PaymentApplication(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "payment_applications"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "application_no", name="uq_paymt_apps_no"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_paymt_apps_idem"),
        UniqueConstraint("id", "tenant_id", name="uq_paymt_apps_id_tenant"),
        ForeignKeyConstraint(["counterparty_id", "tenant_id"], ["business_partners.id", "business_partners.tenant_id"], name="fk_paymt_apps_partner_tenant"),
        tenant_project_fk("fk_paymt_apps_project_tenant"),
        CheckConstraint("status IN ('draft','submitted','approved','rejected','cancelled')", name="status_valid"),
        CheckConstraint("total_applied_amount > 0", name="amount_positive"),
    )

    application_no: Mapped[str] = mapped_column(String(64), nullable=False)
    counterparty_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, server_default="CNY")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
    total_applied_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default="0")
    total_approved_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(128), nullable=True)
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)


class PaymentApplicationItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "payment_application_items"
    __table_args__ = (
        UniqueConstraint("application_id", "line_no", name="uq_paymt_apps_items_line"),
        UniqueConstraint("id", "tenant_id", name="uq_paymt_apps_items_id_tenant"),
        ForeignKeyConstraint(["application_id", "tenant_id"], ["payment_applications.id", "payment_applications.tenant_id"], name="fk_paymt_apps_items_app_tenant"),
        ForeignKeyConstraint(["payable_item_id", "tenant_id"], ["payable_items.id", "payable_items.tenant_id"], name="fk_paymt_apps_items_payable_item_tenant"),
        CheckConstraint("applied_amount > 0", name="amount_positive"),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    payable_item_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    applied_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    approved_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)


class SupplierPayment(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "supplier_payments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "payment_no", name="uq_supplier_payments_no"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_supplier_payments_idem"),
        UniqueConstraint("id", "tenant_id", name="uq_supplier_payments_id_tenant"),
        ForeignKeyConstraint(["application_id", "tenant_id"], ["payment_applications.id", "payment_applications.tenant_id"], name="fk_supplier_payments_app_tenant"),
        CheckConstraint("amount > 0 AND reversed_amount >= 0 AND reversed_amount <= amount", name="amounts_valid"),
    )

    payment_no: Mapped[str] = mapped_column(String(64), nullable=False)
    application_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    paid_at: Mapped[date] = mapped_column(Date, nullable=False)
    payment_method: Mapped[str] = mapped_column(String(64), nullable=False, server_default="transfer")
    reference_no: Mapped[str | None] = mapped_column(String(128), nullable=True)
    voucher_document_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    reversed_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="posted")
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(128), nullable=True)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SupplierPaymentItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "supplier_payment_items"
    __table_args__ = (
        UniqueConstraint("payment_id", "payable_item_id", name="uq_supplier_payment_items_line"),
        UniqueConstraint("id", "tenant_id", name="uq_supplier_payment_items_id_tenant"),
        ForeignKeyConstraint(["payment_id", "tenant_id"], ["supplier_payments.id", "supplier_payments.tenant_id"], name="fk_supplier_payment_items_payment_tenant"),
        ForeignKeyConstraint(["payable_item_id", "tenant_id"], ["payable_items.id", "payable_items.tenant_id"], name="fk_supplier_payment_items_payable_item_tenant"),
        CheckConstraint("amount > 0 AND reversed_amount >= 0 AND reversed_amount <= amount", name="amounts_valid"),
    )

    payment_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    payable_item_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    reversed_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default="0")


class PaymentReversal(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "payment_reversals"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "reversal_no", name="uq_payment_reversals_no"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_payment_reversals_idem"),
        UniqueConstraint("id", "tenant_id", name="uq_payment_reversals_id_tenant"),
        ForeignKeyConstraint(["payment_id", "tenant_id"], ["supplier_payments.id", "supplier_payments.tenant_id"], name="fk_payment_reversals_payment_tenant"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    reversal_no: Mapped[str] = mapped_column(String(64), nullable=False)
    payment_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    reversed_at: Mapped[date] = mapped_column(Date, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reversed_by: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class PaymentReversalItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "payment_reversal_items"
    __table_args__ = (
        UniqueConstraint("reversal_id", "payment_item_id", name="uq_payment_reversal_items_line"),
        UniqueConstraint("id", "tenant_id", name="uq_payment_reversal_items_id_tenant"),
        ForeignKeyConstraint(["reversal_id", "tenant_id"], ["payment_reversals.id", "payment_reversals.tenant_id"], name="fk_payment_reversal_items_reversal_tenant"),
        ForeignKeyConstraint(["payment_item_id", "tenant_id"], ["supplier_payment_items.id", "supplier_payment_items.tenant_id"], name="fk_payment_reversal_items_payment_item_tenant"),
        ForeignKeyConstraint(["payable_item_id", "tenant_id"], ["payable_items.id", "payable_items.tenant_id"], name="fk_payment_reversal_items_payable_item_tenant"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    reversal_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    payment_item_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    payable_item_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
