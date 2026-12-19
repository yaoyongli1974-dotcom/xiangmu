"""Procurement request, order, change, receipt and return models."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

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
from app.modules.v010_common import ProjectScoped, tenant_project_fk


class PurchaseRequest(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "purchase_requests"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "request_no", name="uq_purchase_requests_no"),
        UniqueConstraint("id", "tenant_id", name="uq_purchase_requests_id_tenant"),
        tenant_project_fk("fk_purchase_requests_project_tenant"),
        CheckConstraint(
            "status IN ('draft','submitted','approved','rejected','cancelled')",
            name="status_valid",
        ),
    )

    request_no: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
    needed_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class PurchaseRequestItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "purchase_request_items"
    __table_args__ = (
        UniqueConstraint("request_id", "line_no", name="uq_purchase_request_items_line"),
        UniqueConstraint("id", "tenant_id", name="uq_purchase_request_items_id_tenant"),
        ForeignKeyConstraint(
            ["request_id", "tenant_id"],
            ["purchase_requests.id", "purchase_requests.tenant_id"],
            name="fk_purchase_request_items_request_tenant",
        ),
        CheckConstraint("quantity > 0 AND estimated_unit_price >= 0", name="values_valid"),
        CheckConstraint("estimated_amount >= 0", name="amount_non_negative"),
    )

    request_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    material_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, server_default="")
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    estimated_unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    estimated_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    quantity_item_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    ordered_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, server_default="0"
    )


class PurchaseOrder(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "order_no", name="uq_purchase_orders_no"),
        UniqueConstraint("id", "tenant_id", name="uq_purchase_orders_id_tenant"),
        ForeignKeyConstraint(
            ["supplier_partner_id", "tenant_id"],
            ["business_partners.id", "business_partners.tenant_id"],
            name="fk_purchase_orders_supplier_tenant",
        ),
        ForeignKeyConstraint(
            ["purchase_request_id", "tenant_id"],
            ["purchase_requests.id", "purchase_requests.tenant_id"],
            name="fk_purchase_orders_request_tenant",
        ),
        CheckConstraint(
            "status IN ('draft','submitted','approved','rejected','cancelled','closed')",
            name="status_valid",
        ),
        CheckConstraint("order_amount >= 0", name="amount_non_negative"),
    )

    order_no: Mapped[str] = mapped_column(String(64), nullable=False)
    supplier_partner_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    purchase_request_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True
    )
    contract_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    contract_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, server_default="CNY")
    tax_included: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    order_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
    order_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expected_delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    payment_terms: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    change_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class PurchaseOrderItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "purchase_order_items"
    __table_args__ = (
        UniqueConstraint("order_id", "line_no", name="uq_purchase_order_items_line"),
        UniqueConstraint("id", "tenant_id", name="uq_purchase_order_items_id_tenant"),
        ForeignKeyConstraint(
            ["order_id", "tenant_id"],
            ["purchase_orders.id", "purchase_orders.tenant_id"],
            name="fk_purchase_order_items_order_tenant",
        ),
        CheckConstraint("quantity > 0 AND unit_price >= 0", name="values_valid"),
        CheckConstraint("received_quantity >= 0 AND cancelled_quantity >= 0", name="received_valid"),
        CheckConstraint("received_quantity + cancelled_quantity <= quantity", name="over_received"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    material_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    item_name: Mapped[str] = mapped_column(String(200), nullable=False)
    spec: Mapped[str | None] = mapped_column(String(200), nullable=True)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, server_default="")
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    quantity_item_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    received_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, server_default="0"
    )
    cancelled_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, server_default="0"
    )


class PurchaseOrderChange(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "purchase_order_changes"
    __table_args__ = (
        UniqueConstraint("order_id", "change_no", name="uq_po_changes_order_no"),
        UniqueConstraint("id", "tenant_id", name="uq_po_changes_id_tenant"),
        ForeignKeyConstraint(
            ["order_id", "tenant_id"],
            ["purchase_orders.id", "purchase_orders.tenant_id"],
            name="fk_po_changes_order_tenant",
        ),
        CheckConstraint(
            "status IN ('draft','submitted','approved','rejected','cancelled')",
            name="status_valid",
        ),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    change_no: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    amount_delta: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
    before_snapshot: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, server_default="{}")
    after_snapshot: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, server_default="{}")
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


class PurchaseReceipt(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "purchase_receipts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "receipt_no", name="uq_purchase_receipts_no"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_purchase_receipts_idem"),
        UniqueConstraint("id", "tenant_id", name="uq_purchase_receipts_id_tenant"),
        ForeignKeyConstraint(
            ["order_id", "tenant_id"],
            ["purchase_orders.id", "purchase_orders.tenant_id"],
            name="fk_purchase_receipts_order_tenant",
        ),
        ForeignKeyConstraint(
            ["supplier_partner_id", "tenant_id"],
            ["business_partners.id", "business_partners.tenant_id"],
            name="fk_purchase_receipts_supplier_tenant",
        ),
        CheckConstraint("status IN ('posted','reversed')", name="status_valid"),
    )

    receipt_no: Mapped[str] = mapped_column(String(64), nullable=False)
    order_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    supplier_partner_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="posted")
    received_at: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(128), nullable=True)
    posted_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reversal_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PurchaseReceiptItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "purchase_receipt_items"
    __table_args__ = (
        UniqueConstraint("receipt_id", "order_item_id", name="uq_purchase_receipt_items_line"),
        UniqueConstraint("id", "tenant_id", name="uq_purchase_receipt_items_id_tenant"),
        ForeignKeyConstraint(
            ["receipt_id", "tenant_id"],
            ["purchase_receipts.id", "purchase_receipts.tenant_id"],
            name="fk_purchase_receipt_items_receipt_tenant",
        ),
        ForeignKeyConstraint(
            ["order_item_id", "tenant_id"],
            ["purchase_order_items.id", "purchase_order_items.tenant_id"],
            name="fk_purchase_receipt_items_order_item_tenant",
        ),
        CheckConstraint("quantity > 0 AND unit_price >= 0", name="values_valid"),
        CheckConstraint("returned_quantity >= 0 AND returned_quantity <= quantity", name="returned_valid"),
    )

    receipt_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    order_item_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    material_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, server_default="")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    returned_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, server_default="0"
    )


class PurchaseReturn(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "purchase_returns"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "return_no", name="uq_purchase_returns_no"),
        UniqueConstraint("id", "tenant_id", name="uq_purchase_returns_id_tenant"),
        ForeignKeyConstraint(
            ["receipt_id", "tenant_id"],
            ["purchase_receipts.id", "purchase_receipts.tenant_id"],
            name="fk_purchase_returns_receipt_tenant",
        ),
        ForeignKeyConstraint(
            ["order_id", "tenant_id"],
            ["purchase_orders.id", "purchase_orders.tenant_id"],
            name="fk_purchase_returns_order_tenant",
        ),
        CheckConstraint("status IN ('posted','reversed')", name="status_valid"),
    )

    return_no: Mapped[str] = mapped_column(String(64), nullable=False)
    receipt_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    receipt_item_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    order_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="posted")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
