"""Labor team, contract, work record, measurement and settlement models."""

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
from app.modules.v010_common import ProjectScoped, TenantScoped, tenant_project_fk


class LaborTeam(UUIDPrimaryKeyMixin, TenantScoped, TimestampMixin, Base):
    __tablename__ = "labor_teams"
    __table_args__ = (
        UniqueConstraint("tenant_id", "team_no", name="uq_labor_teams_no"),
        UniqueConstraint("id", "tenant_id", name="uq_labor_teams_id_tenant"),
        ForeignKeyConstraint(
            ["partner_id", "tenant_id"],
            ["business_partners.id", "business_partners.tenant_id"],
            name="fk_labor_teams_partner_tenant",
        ),
        CheckConstraint("status IN ('active','disabled')", name="status_valid"),
    )

    team_no: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    leader_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    partner_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    remark: Mapped[str | None] = mapped_column(String(1000), nullable=True)


class LaborContract(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "labor_contracts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "labor_contract_no", name="uq_labor_contracts_no"),
        UniqueConstraint("id", "tenant_id", name="uq_labor_contracts_id_tenant"),
        ForeignKeyConstraint(
            ["labor_partner_id", "tenant_id"],
            ["business_partners.id", "business_partners.tenant_id"],
            name="fk_labor_contracts_partner_tenant",
        ),
        ForeignKeyConstraint(
            ["team_id", "tenant_id"],
            ["labor_teams.id", "labor_teams.tenant_id"],
            name="fk_labor_contracts_team_tenant",
        ),
        tenant_project_fk("fk_labor_contracts_project_tenant"),
        CheckConstraint(
            "status IN ('draft','submitted','approved','rejected','cancelled','terminated','closed')",
            name="status_valid",
        ),
        CheckConstraint("contract_amount >= 0", name="amount_non_negative"),
        CheckConstraint("pricing_mode IN ('quantity','daywork','hourly')", name="pricing_mode_valid"),
    )

    labor_contract_no: Mapped[str] = mapped_column(String(64), nullable=False)
    labor_partner_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    team_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    contract_name: Mapped[str] = mapped_column(String(200), nullable=False)
    work_scope: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    pricing_mode: Mapped[str] = mapped_column(String(16), nullable=False, server_default="quantity")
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


class LaborContractItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "labor_contract_items"
    __table_args__ = (
        UniqueConstraint("labor_contract_id", "line_no", name="uq_labor_contract_items_line"),
        UniqueConstraint("id", "tenant_id", name="uq_labor_contract_items_id_tenant"),
        ForeignKeyConstraint(
            ["labor_contract_id", "tenant_id"],
            ["labor_contracts.id", "labor_contracts.tenant_id"],
            name="fk_labor_contract_items_contract_tenant",
        ),
        CheckConstraint("quantity > 0 AND unit_price >= 0", name="values_valid"),
        CheckConstraint("confirmed_quantity >= 0 AND settled_quantity >= 0", name="qty_valid"),
    )

    labor_contract_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    item_name: Mapped[str] = mapped_column(String(200), nullable=False)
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


class LaborContractChange(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "labor_contract_changes"
    __table_args__ = (
        UniqueConstraint("labor_contract_id", "change_no", name="uq_labor_changes_no"),
        UniqueConstraint("id", "tenant_id", name="uq_labor_changes_id_tenant"),
        ForeignKeyConstraint(
            ["labor_contract_id", "tenant_id"],
            ["labor_contracts.id", "labor_contracts.tenant_id"],
            name="fk_labor_changes_contract_tenant",
        ),
        CheckConstraint(
            "status IN ('draft','submitted','approved','rejected','cancelled')",
            name="status_valid",
        ),
    )

    labor_contract_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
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


class LaborWorkRecord(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "labor_work_records"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "record_no", name="uq_labor_work_records_no"),
        UniqueConstraint("id", "tenant_id", name="uq_labor_work_records_id_tenant"),
        ForeignKeyConstraint(
            ["labor_contract_id", "tenant_id"],
            ["labor_contracts.id", "labor_contracts.tenant_id"],
            name="fk_labor_work_records_contract_tenant",
        ),
        ForeignKeyConstraint(
            ["contract_item_id", "tenant_id"],
            ["labor_contract_items.id", "labor_contract_items.tenant_id"],
            name="fk_labor_work_records_item_tenant",
        ),
        CheckConstraint(
            "status IN ('recorded','submitted','confirmed','rejected','cancelled')",
            name="status_valid",
        ),
        CheckConstraint("quantity > 0 AND unit_price >= 0", name="values_valid"),
    )

    labor_contract_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    contract_item_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    team_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    record_no: Mapped[str] = mapped_column(String(64), nullable=False)
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, server_default="")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    quantity_item_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    evidence_document_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="recorded")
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


class LaborMeasurement(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "labor_measurements"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "measurement_no", name="uq_labor_measurements_no"),
        UniqueConstraint("id", "tenant_id", name="uq_labor_measurements_id_tenant"),
        ForeignKeyConstraint(
            ["labor_contract_id", "tenant_id"],
            ["labor_contracts.id", "labor_contracts.tenant_id"],
            name="fk_labor_measurements_contract_tenant",
        ),
        CheckConstraint(
            "status IN ('draft','submitted','confirmed','rejected','cancelled')",
            name="status_valid",
        ),
        CheckConstraint("total_amount >= 0", name="amount_non_negative"),
    )

    labor_contract_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    measurement_no: Mapped[str] = mapped_column(String(64), nullable=False)
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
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
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class LaborMeasurementItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "labor_measurement_items"
    __table_args__ = (
        UniqueConstraint("measurement_id", "line_no", name="uq_labor_measurement_items_line"),
        UniqueConstraint("tenant_id", "work_record_id", name="uq_labor_measurement_work_record"),
        UniqueConstraint("id", "tenant_id", name="uq_labor_measurement_items_id_tenant"),
        ForeignKeyConstraint(
            ["measurement_id", "tenant_id"],
            ["labor_measurements.id", "labor_measurements.tenant_id"],
            name="fk_labor_measurement_items_measurement_tenant",
        ),
        ForeignKeyConstraint(
            ["work_record_id", "tenant_id"],
            ["labor_work_records.id", "labor_work_records.tenant_id"],
            name="fk_labor_measurement_items_work_record_tenant",
        ),
        ForeignKeyConstraint(
            ["contract_item_id", "tenant_id"],
            ["labor_contract_items.id", "labor_contract_items.tenant_id"],
            name="fk_labor_measurement_items_item_tenant",
        ),
        CheckConstraint("quantity > 0 AND unit_price >= 0 AND amount >= 0", name="values_valid"),
    )

    measurement_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    work_record_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    contract_item_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)


class LaborSettlement(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "labor_settlements"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "settlement_no", name="uq_labor_settlements_no"),
        UniqueConstraint("id", "tenant_id", name="uq_labor_settlements_id_tenant"),
        ForeignKeyConstraint(
            ["labor_contract_id", "tenant_id"],
            ["labor_contracts.id", "labor_contracts.tenant_id"],
            name="fk_labor_settlements_contract_tenant",
        ),
        CheckConstraint(
            "status IN ('draft','submitted','confirmed','rejected','cancelled')",
            name="status_valid",
        ),
        CheckConstraint("settlement_amount >= 0", name="amount_non_negative"),
    )

    labor_contract_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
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


class LaborSettlementItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "labor_settlement_items"
    __table_args__ = (
        UniqueConstraint("settlement_id", "line_no", name="uq_labor_settlement_items_line"),
        UniqueConstraint("tenant_id", "source_kind", "source_id", name="uq_labor_settlement_source"),
        UniqueConstraint("id", "tenant_id", name="uq_labor_settlement_items_id_tenant"),
        ForeignKeyConstraint(
            ["settlement_id", "tenant_id"],
            ["labor_settlements.id", "labor_settlements.tenant_id"],
            name="fk_labor_settlement_items_settlement_tenant",
        ),
        ForeignKeyConstraint(
            ["contract_item_id", "tenant_id"],
            ["labor_contract_items.id", "labor_contract_items.tenant_id"],
            name="fk_labor_settlement_items_item_tenant",
        ),
        CheckConstraint("source_kind IN ('work_record','measurement_item')", name="source_kind_valid"),
        CheckConstraint("quantity > 0 AND unit_price >= 0 AND amount >= 0", name="values_valid"),
    )

    settlement_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    contract_item_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    source_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
