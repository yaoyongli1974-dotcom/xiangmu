"""Subcontract, change, measurement and settlement models."""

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


class Subcontract(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "subcontracts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "subcontract_no", name="uq_subcontracts_no"),
        UniqueConstraint("id", "tenant_id", name="uq_subcontracts_id_tenant"),
        ForeignKeyConstraint(
            ["subcontractor_partner_id", "tenant_id"],
            ["business_partners.id", "business_partners.tenant_id"],
            name="fk_subcontracts_partner_tenant",
        ),
        tenant_project_fk("fk_subcontracts_project_tenant"),
        CheckConstraint(
            "status IN ('draft','submitted','approved','rejected','cancelled','terminated','closed')",
            name="status_valid",
        ),
        CheckConstraint("contract_amount >= 0", name="amount_non_negative"),
    )

    subcontract_no: Mapped[str] = mapped_column(String(64), nullable=False)
    subcontractor_partner_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    subcontract_name: Mapped[str] = mapped_column(String(200), nullable=False)
    scope_description: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    contract_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default="0")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, server_default="CNY")
    tax_included: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    payment_terms: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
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


class SubcontractItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "subcontract_items"
    __table_args__ = (
        UniqueConstraint("subcontract_id", "line_no", name="uq_subcontract_items_line"),
        UniqueConstraint("id", "tenant_id", name="uq_subcontract_items_id_tenant"),
        ForeignKeyConstraint(
            ["subcontract_id", "tenant_id"],
            ["subcontracts.id", "subcontracts.tenant_id"],
            name="fk_subcontract_items_subcontract_tenant",
        ),
        CheckConstraint("quantity > 0 AND unit_price >= 0", name="values_valid"),
        CheckConstraint("confirmed_quantity >= 0 AND settled_quantity >= 0", name="qty_valid"),
    )

    subcontract_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    item_name: Mapped[str] = mapped_column(String(200), nullable=False)
    spec: Mapped[str | None] = mapped_column(String(200), nullable=True)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, server_default="")
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    quantity_item_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    confirmed_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, server_default="0"
    )
    settled_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, server_default="0"
    )


class SubcontractChange(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "subcontract_changes"
    __table_args__ = (
        UniqueConstraint("subcontract_id", "change_no", name="uq_subcontract_changes_no"),
        UniqueConstraint("id", "tenant_id", name="uq_subcontract_changes_id_tenant"),
        ForeignKeyConstraint(
            ["subcontract_id", "tenant_id"],
            ["subcontracts.id", "subcontracts.tenant_id"],
            name="fk_subcontract_changes_subcontract_tenant",
        ),
        CheckConstraint(
            "status IN ('draft','submitted','approved','rejected','cancelled')",
            name="status_valid",
        ),
    )

    subcontract_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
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
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    effective_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SubcontractMeasurement(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "subcontract_measurements"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "measurement_no", name="uq_sub_measurements_no"),
        UniqueConstraint("id", "tenant_id", name="uq_sub_measurements_id_tenant"),
        ForeignKeyConstraint(
            ["subcontract_id", "tenant_id"],
            ["subcontracts.id", "subcontracts.tenant_id"],
            name="fk_sub_measurements_subcontract_tenant",
        ),
        CheckConstraint(
            "status IN ('draft','submitted','confirmed','rejected','cancelled')",
            name="status_valid",
        ),
        CheckConstraint("total_amount >= 0", name="amount_non_negative"),
    )

    subcontract_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    measurement_no: Mapped[str] = mapped_column(String(64), nullable=False)
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    measured_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default="0")
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class SubcontractMeasurementItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "subcontract_measurement_items"
    __table_args__ = (
        UniqueConstraint("measurement_id", "line_no", name="uq_sub_measurement_items_line"),
        UniqueConstraint("id", "tenant_id", name="uq_sub_measurement_items_id_tenant"),
        ForeignKeyConstraint(
            ["measurement_id", "tenant_id"],
            ["subcontract_measurements.id", "subcontract_measurements.tenant_id"],
            name="fk_sub_measurement_items_measurement_tenant",
        ),
        ForeignKeyConstraint(
            ["subcontract_item_id", "tenant_id"],
            ["subcontract_items.id", "subcontract_items.tenant_id"],
            name="fk_sub_measurement_items_item_tenant",
        ),
        CheckConstraint("quantity > 0 AND unit_price >= 0 AND amount >= 0", name="values_valid"),
        CheckConstraint("settled_quantity >= 0 AND settled_quantity <= quantity", name="settled_valid"),
    )

    measurement_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    subcontract_item_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, server_default="")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    quantity_item_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    evidence_document_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    settled_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, server_default="0"
    )


class SubcontractSettlement(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "subcontract_settlements"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "settlement_no", name="uq_sub_settlements_no"),
        UniqueConstraint("id", "tenant_id", name="uq_sub_settlements_id_tenant"),
        ForeignKeyConstraint(
            ["subcontract_id", "tenant_id"],
            ["subcontracts.id", "subcontracts.tenant_id"],
            name="fk_sub_settlements_subcontract_tenant",
        ),
        CheckConstraint(
            "status IN ('draft','submitted','confirmed','rejected','cancelled')",
            name="status_valid",
        ),
        CheckConstraint("settlement_amount >= 0", name="amount_non_negative"),
    )

    subcontract_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    settlement_no: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
    settlement_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default="0")
    reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    payable_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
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


class SubcontractSettlementItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "subcontract_settlement_items"
    __table_args__ = (
        UniqueConstraint("settlement_id", "line_no", name="uq_sub_settlement_items_line"),
        UniqueConstraint("tenant_id", "measurement_item_id", name="uq_sub_settlement_measurement"),
        UniqueConstraint("id", "tenant_id", name="uq_sub_settlement_items_id_tenant"),
        ForeignKeyConstraint(
            ["settlement_id", "tenant_id"],
            ["subcontract_settlements.id", "subcontract_settlements.tenant_id"],
            name="fk_sub_settlement_items_settlement_tenant",
        ),
        ForeignKeyConstraint(
            ["subcontract_item_id", "tenant_id"],
            ["subcontract_items.id", "subcontract_items.tenant_id"],
            name="fk_sub_settlement_items_item_tenant",
        ),
        ForeignKeyConstraint(
            ["measurement_item_id", "tenant_id"],
            ["subcontract_measurement_items.id", "subcontract_measurement_items.tenant_id"],
            name="fk_sub_settlement_items_measurement_item_tenant",
        ),
        CheckConstraint("quantity > 0 AND unit_price >= 0", name="values_valid"),
    )

    settlement_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    subcontract_item_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    measurement_item_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
