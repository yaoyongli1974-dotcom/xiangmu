"""Project budget, version, item, adjustment and approval models."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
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
from app.modules.v010_common import ProjectScoped, TenantScoped, tenant_project_fk


class ProjectBudget(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "project_budgets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", name="uq_project_budgets_project"),
        UniqueConstraint("id", "tenant_id", name="uq_project_budgets_id_tenant"),
        tenant_project_fk("fk_project_budgets_project_tenant"),
        CheckConstraint("status IN ('active','archived')", name="status_valid"),
    )

    currency: Mapped[str] = mapped_column(String(8), nullable=False, server_default="CNY")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    effective_version_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)


class ProjectBudgetVersion(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "project_budget_versions"
    __table_args__ = (
        UniqueConstraint("budget_id", "version_no", name="uq_budget_versions_budget_no"),
        UniqueConstraint("id", "tenant_id", name="uq_budget_versions_id_tenant"),
        ForeignKeyConstraint(
            ["budget_id", "tenant_id"],
            ["project_budgets.id", "project_budgets.tenant_id"],
            name="fk_budget_versions_budget_tenant",
        ),
        CheckConstraint(
            "status IN ('draft','submitted','approved','rejected','superseded','cancelled')",
            name="status_valid",
        ),
        CheckConstraint("change_type IN ('initial','adjustment')", name="change_type_valid"),
        CheckConstraint("total_amount >= 0", name="total_amount_non_negative"),
    )

    budget_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
    change_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default="initial")
    reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    tax_included: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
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


class ProjectBudgetItem(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "project_budget_items"
    __table_args__ = (
        UniqueConstraint("version_id", "line_no", name="uq_budget_items_version_line"),
        UniqueConstraint("id", "tenant_id", name="uq_budget_items_id_tenant"),
        ForeignKeyConstraint(
            ["version_id", "tenant_id"],
            ["project_budget_versions.id", "project_budget_versions.tenant_id"],
            name="fk_budget_items_version_tenant",
        ),
        ForeignKeyConstraint(
            ["cost_category_id", "tenant_id"],
            ["cost_categories.id", "cost_categories.tenant_id"],
            name="fk_budget_items_category_tenant",
        ),
        CheckConstraint("quantity >= 0 AND unit_price >= 0 AND amount >= 0", name="amounts_non_negative"),
    )

    version_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_category_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(16), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, server_default="1")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, server_default="0")
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    tax_included: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    remark: Mapped[str | None] = mapped_column(String(500), nullable=True)


class ProjectBudgetAdjustment(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "project_budget_adjustments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "adjustment_no", name="uq_budget_adjustments_no"),
        UniqueConstraint("id", "tenant_id", name="uq_budget_adjustments_id_tenant"),
        ForeignKeyConstraint(
            ["budget_id", "tenant_id"],
            ["project_budgets.id", "project_budgets.tenant_id"],
            name="fk_budget_adjustments_budget_tenant",
        ),
        CheckConstraint(
            "status IN ('draft','submitted','approved','rejected','cancelled')",
            name="status_valid",
        ),
    )

    budget_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    adjustment_no: Mapped[str] = mapped_column(String(64), nullable=False)
    base_version_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    result_version_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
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


class ProjectBudgetAdjustmentItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "project_budget_adjustment_items"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_budget_adjustment_items_id_tenant"),
        ForeignKeyConstraint(
            ["adjustment_id", "tenant_id"],
            ["project_budget_adjustments.id", "project_budget_adjustments.tenant_id"],
            name="fk_budget_adjustment_items_adjustment_tenant",
        ),
        ForeignKeyConstraint(
            ["cost_category_id", "tenant_id"],
            ["cost_categories.id", "cost_categories.tenant_id"],
            name="fk_budget_adjustment_items_category_tenant",
        ),
    )

    adjustment_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    cost_category_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(16), nullable=True)
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, server_default="0")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, server_default="0")
    amount_delta: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    remark: Mapped[str | None] = mapped_column(String(500), nullable=True)


class ProjectBudgetApproval(UUIDPrimaryKeyMixin, TenantScoped, Base):
    __tablename__ = "project_budget_approvals"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_budget_approvals_id_tenant"),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_budget_approvals_project_tenant",
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    version_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    adjustment_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    actor_membership_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    comment: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
