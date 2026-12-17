"""Cost category, project cost record and append-only history models."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

COST_STATUSES = ("draft", "submitted", "confirmed", "reversed")


class CostCategory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "cost_categories"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_cost_categories_tenant_code"),
        UniqueConstraint("id", "tenant_id", name="uq_cost_categories_id_tenant"),
        CheckConstraint("status IN ('active','archived')", name="status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="active")
    sort_no: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class ProjectCostRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "project_cost_records"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "cost_no", name="uq_project_cost_records_no"),
        UniqueConstraint("id", "tenant_id", name="uq_project_cost_records_id_tenant"),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_project_cost_records_project_tenant",
        ),
        ForeignKeyConstraint(
            ["contract_id", "tenant_id"],
            ["contracts.id", "contracts.tenant_id"],
            name="fk_project_cost_records_contract_tenant",
        ),
        ForeignKeyConstraint(
            ["cost_category_id", "tenant_id"],
            ["cost_categories.id", "cost_categories.tenant_id"],
            name="fk_project_cost_records_category_tenant",
        ),
        CheckConstraint(
            "status IN ('draft','submitted','confirmed','reversed')",
            name="status_valid",
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    contract_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    cost_category_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    cost_no: Mapped[str] = mapped_column(String(64), nullable=False)
    cost_name: Mapped[str] = mapped_column(String(200), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, server_default="CNY")
    occurred_at: Mapped[date] = mapped_column(Date, nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, server_default="manual")
    source_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="draft")
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversal_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)


class CostRecordHistory(UUIDPrimaryKeyMixin, Base):
    """Append-only audit trail of cost record state/snapshot changes."""

    __tablename__ = "cost_record_history"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_cost_record_history_id_tenant"),
        ForeignKeyConstraint(
            ["record_id", "tenant_id"],
            ["project_cost_records.id", "project_cost_records.tenant_id"],
            name="fk_cost_record_history_record_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    record_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


# --- v0.10.0 unified cost collection models ---------------------------------


class CostCommitment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "cost_commitments"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "source_domain",
            "source_id",
            "source_line_id",
            name="uq_cost_commitments_source",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_cost_commitments_id_tenant"),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_cost_commitments_project_tenant",
        ),
        ForeignKeyConstraint(
            ["cost_category_id", "tenant_id"],
            ["cost_categories.id", "cost_categories.tenant_id"],
            name="fk_cost_commitments_category_tenant",
        ),
        CheckConstraint("status IN ('active','closed','cancelled')", name="status_valid"),
        CheckConstraint("commitment_amount >= 0", name="amount_non_negative"),
        CheckConstraint("fulfilled_amount >= 0", name="fulfilled_non_negative"),
        CheckConstraint(
            "fulfilled_amount <= commitment_amount", name="fulfilled_lte_commitment"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    source_domain: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    source_line_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    source_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    cost_category_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    commitment_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    fulfilled_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, server_default="0"
    )
    currency: Mapped[str] = mapped_column(String(8), nullable=False, server_default="CNY")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    fulfilled_basis: Mapped[str] = mapped_column(String(32), nullable=False, server_default="none")


class CostCommitmentHistory(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "cost_commitment_history"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_cost_commitment_history_id_tenant"),
        ForeignKeyConstraint(
            ["commitment_id", "tenant_id"],
            ["cost_commitments.id", "cost_commitments.tenant_id"],
            name="fk_cost_commitment_history_commitment_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    commitment_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CostEntry(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "cost_entries"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "entry_no", name="uq_cost_entries_no"),
        UniqueConstraint("id", "tenant_id", name="uq_cost_entries_id_tenant"),
        UniqueConstraint(
            "tenant_id", "source_domain", "source_id", "source_line_id", "entry_type",
            name="uq_cost_entries_source",
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_cost_entries_project_tenant",
        ),
        ForeignKeyConstraint(
            ["cost_category_id", "tenant_id"],
            ["cost_categories.id", "cost_categories.tenant_id"],
            name="fk_cost_entries_category_tenant",
        ),
        CheckConstraint("entry_type IN ('actual','reversal')", name="entry_type_valid"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    entry_no: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default="actual")
    source_domain: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    source_line_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    source_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    cost_category_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, server_default="CNY")
    occurred_at: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="posted")
    reverses_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("cost_entries.id"), nullable=True
    )
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CostReconciliationRun(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "cost_reconciliation_runs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "run_no", name="uq_cost_recon_runs_no"),
        UniqueConstraint("id", "tenant_id", name="uq_cost_recon_runs_id_tenant"),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_cost_recon_runs_project_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    run_no: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="completed")
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CostReconciliationIssue(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "cost_reconciliation_issues"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_cost_recon_issues_id_tenant"),
        ForeignKeyConstraint(
            ["run_id", "tenant_id"],
            ["cost_reconciliation_runs.id", "cost_reconciliation_runs.tenant_id"],
            name="fk_cost_recon_issues_run_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    check_code: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, server_default="error")
    source_domain: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    expected_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    actual_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    difference_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="open")
    resolution_note: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
