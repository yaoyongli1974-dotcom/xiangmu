"""Materials master data, warehouse, stock ledger and material movement models."""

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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.v010_common import ProjectScoped, TenantScoped, tenant_project_fk


class MaterialCategory(UUIDPrimaryKeyMixin, TenantScoped, TimestampMixin, Base):
    __tablename__ = "material_categories"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_material_categories_code"),
        UniqueConstraint("id", "tenant_id", name="uq_material_categories_id_tenant"),
        CheckConstraint("status IN ('active','archived')", name="status_valid"),
    )

    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    sort_no: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class MaterialUnit(UUIDPrimaryKeyMixin, TenantScoped, TimestampMixin, Base):
    __tablename__ = "material_units"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_material_units_code"),
        UniqueConstraint("id", "tenant_id", name="uq_material_units_id_tenant"),
        CheckConstraint("precision >= 0 AND precision <= 4", name="precision_valid"),
    )

    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    precision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="2")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")


class Material(UUIDPrimaryKeyMixin, TenantScoped, TimestampMixin, Base):
    __tablename__ = "materials"
    __table_args__ = (
        UniqueConstraint("tenant_id", "material_code", name="uq_materials_code"),
        UniqueConstraint("id", "tenant_id", name="uq_materials_id_tenant"),
        ForeignKeyConstraint(
            ["base_unit_id", "tenant_id"],
            ["material_units.id", "material_units.tenant_id"],
            name="fk_materials_base_unit_tenant",
        ),
        ForeignKeyConstraint(
            ["category_id", "tenant_id"],
            ["material_categories.id", "material_categories.tenant_id"],
            name="fk_materials_category_tenant",
        ),
        CheckConstraint("status IN ('active','disabled')", name="status_valid"),
    )

    material_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    spec: Mapped[str | None] = mapped_column(String(200), nullable=True)
    brand: Mapped[str | None] = mapped_column(String(100), nullable=True)
    base_unit_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    auxiliary_unit_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    category_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    technical_params: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    remark: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class Warehouse(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "warehouses"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "warehouse_no", name="uq_warehouses_no"),
        UniqueConstraint("id", "tenant_id", name="uq_warehouses_id_tenant"),
        tenant_project_fk("fk_warehouses_project_tenant"),
        CheckConstraint("status IN ('active','disabled')", name="status_valid"),
    )

    warehouse_no: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    location: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")


class MaterialStockBalance(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "material_stock_balances"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "warehouse_id", "material_id", name="uq_stock_balances_wh_material"
        ),
        UniqueConstraint("id", "tenant_id", name="uq_stock_balances_id_tenant"),
        ForeignKeyConstraint(
            ["warehouse_id", "tenant_id"],
            ["warehouses.id", "warehouses.tenant_id"],
            name="fk_stock_balances_warehouse_tenant",
        ),
        ForeignKeyConstraint(
            ["material_id", "tenant_id"],
            ["materials.id", "materials.tenant_id"],
            name="fk_stock_balances_material_tenant",
        ),
        CheckConstraint("quantity_on_hand >= 0", name="qty_non_negative"),
        CheckConstraint("avg_unit_cost >= 0 AND total_value >= 0", name="value_non_negative"),
    )

    warehouse_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    material_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, server_default="")
    quantity_on_hand: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, server_default="0"
    )
    avg_unit_cost: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), nullable=False, server_default="0"
    )
    total_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, server_default="0"
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class MaterialStockTransaction(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "material_stock_transactions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "txn_no", name="uq_stock_transactions_no"),
        UniqueConstraint("id", "tenant_id", name="uq_stock_transactions_id_tenant"),
        ForeignKeyConstraint(
            ["warehouse_id", "tenant_id"],
            ["warehouses.id", "warehouses.tenant_id"],
            name="fk_stock_transactions_warehouse_tenant",
        ),
        ForeignKeyConstraint(
            ["material_id", "tenant_id"],
            ["materials.id", "materials.tenant_id"],
            name="fk_stock_transactions_material_tenant",
        ),
        CheckConstraint("txn_type IN ('purchase_receipt','project_issue','project_return','purchase_return','adjustment_in','adjustment_out','reversal_in','reversal_out')", name="txn_type_valid"),
        CheckConstraint("direction IN ('IN','OUT')", name="direction_valid"),
        CheckConstraint("quantity > 0 AND unit_cost >= 0 AND amount >= 0", name="values_valid"),
        CheckConstraint("balance_quantity_after >= 0", name="balance_non_negative"),
    )

    warehouse_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    material_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    txn_no: Mapped[str] = mapped_column(String(64), nullable=False)
    txn_type: Mapped[str] = mapped_column(String(32), nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, server_default="")
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    balance_quantity_after: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    balance_value_after: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    source_domain: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    source_line_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    reverses_txn_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    occurred_at: Mapped[date] = mapped_column(Date, nullable=False, server_default=func.current_date())
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MaterialReceipt(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    """One row per received purchase receipt item (atomic stock-in fact)."""

    __tablename__ = "material_receipts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "purchase_receipt_item_id", name="uq_material_receipts_purchase_line"),
        UniqueConstraint("id", "tenant_id", name="uq_material_receipts_id_tenant"),
        ForeignKeyConstraint(
            ["warehouse_id", "tenant_id"],
            ["warehouses.id", "warehouses.tenant_id"],
            name="fk_material_receipts_warehouse_tenant",
        ),
        ForeignKeyConstraint(
            ["material_id", "tenant_id"],
            ["materials.id", "materials.tenant_id"],
            name="fk_material_receipts_material_tenant",
        ),
        CheckConstraint("quantity > 0 AND unit_cost >= 0 AND amount >= 0", name="values_valid"),
    )

    receipt_no: Mapped[str] = mapped_column(String(64), nullable=False)
    purchase_receipt_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    purchase_receipt_item_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    material_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, server_default="")
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="posted")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MaterialIssue(UUIDPrimaryKeyMixin, ProjectScoped, TimestampMixin, Base):
    __tablename__ = "material_issues"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "issue_no", name="uq_material_issues_no"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_material_issues_idem"),
        UniqueConstraint("id", "tenant_id", name="uq_material_issues_id_tenant"),
        ForeignKeyConstraint(
            ["warehouse_id", "tenant_id"],
            ["warehouses.id", "warehouses.tenant_id"],
            name="fk_material_issues_warehouse_tenant",
        ),
        tenant_project_fk("fk_material_issues_project_tenant"),
        CheckConstraint("status IN ('posted','reversed')", name="status_valid"),
    )

    issue_no: Mapped[str] = mapped_column(String(64), nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    issued_at: Mapped[date] = mapped_column(Date, nullable=False)
    issued_to: Mapped[str | None] = mapped_column(String(200), nullable=True)
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="posted")
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class MaterialIssueItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "material_issue_items"
    __table_args__ = (
        UniqueConstraint("issue_id", "line_no", name="uq_material_issue_items_line"),
        UniqueConstraint("id", "tenant_id", name="uq_material_issue_items_id_tenant"),
        ForeignKeyConstraint(
            ["issue_id", "tenant_id"],
            ["material_issues.id", "material_issues.tenant_id"],
            name="fk_material_issue_items_issue_tenant",
        ),
        ForeignKeyConstraint(
            ["material_id", "tenant_id"],
            ["materials.id", "materials.tenant_id"],
            name="fk_material_issue_items_material_tenant",
        ),
        CheckConstraint("quantity > 0 AND unit_cost >= 0 AND amount >= 0", name="values_valid"),
        CheckConstraint("returned_quantity >= 0 AND returned_quantity <= quantity", name="returned_valid"),
    )

    issue_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    material_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, server_default="")
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    quantity_item_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    returned_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, server_default="0"
    )


class MaterialReturn(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "material_returns"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "return_no", name="uq_material_returns_no"),
        UniqueConstraint("id", "tenant_id", name="uq_material_returns_id_tenant"),
        ForeignKeyConstraint(
            ["issue_id", "tenant_id"],
            ["material_issues.id", "material_issues.tenant_id"],
            name="fk_material_returns_issue_tenant",
        ),
        CheckConstraint("status IN ('posted','reversed')", name="status_valid"),
    )

    return_no: Mapped[str] = mapped_column(String(64), nullable=False)
    issue_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    returned_at: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="posted")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MaterialReturnItem(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "material_return_items"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_material_return_items_id_tenant"),
        ForeignKeyConstraint(
            ["return_id", "tenant_id"],
            ["material_returns.id", "material_returns.tenant_id"],
            name="fk_material_return_items_return_tenant",
        ),
        ForeignKeyConstraint(
            ["issue_item_id", "tenant_id"],
            ["material_issue_items.id", "material_issue_items.tenant_id"],
            name="fk_material_return_items_issue_item_tenant",
        ),
        CheckConstraint("quantity > 0 AND unit_cost >= 0 AND amount >= 0", name="values_valid"),
    )

    return_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    issue_item_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    material_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, server_default="")
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MaterialAdjustment(UUIDPrimaryKeyMixin, ProjectScoped, Base):
    __tablename__ = "material_adjustments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "adjustment_no", name="uq_material_adjustments_no"),
        UniqueConstraint("id", "tenant_id", name="uq_material_adjustments_id_tenant"),
        ForeignKeyConstraint(
            ["warehouse_id", "tenant_id"],
            ["warehouses.id", "warehouses.tenant_id"],
            name="fk_material_adjustments_warehouse_tenant",
        ),
        ForeignKeyConstraint(
            ["material_id", "tenant_id"],
            ["materials.id", "materials.tenant_id"],
            name="fk_material_adjustments_material_tenant",
        ),
        CheckConstraint("adjustment_type IN ('adjustment_in','adjustment_out')", name="type_valid"),
        CheckConstraint("quantity > 0 AND unit_cost >= 0 AND amount >= 0", name="values_valid"),
    )

    adjustment_no: Mapped[str] = mapped_column(String(64), nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    material_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    adjustment_type: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, server_default="")
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    occurred_at: Mapped[date] = mapped_column(Date, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
