"""v0.10.0 procurement, subcontract, materials, labor and payables tables

Revision ID: 0020_v010_business_tables
Revises: 0019_v010_budget_partners
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0020_v010_business_tables"
down_revision = "0019_v010_budget_partners"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
NOW = sa.text("now()")


def _rls(table: str, append_only: bool = False) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"DROP POLICY IF EXISTS p_{table}_tenant_isolation ON {table}")
    op.execute(
        f"CREATE POLICY p_{table}_tenant_isolation ON {table} "
        "USING (tenant_id = app_current_tenant()) WITH CHECK (tenant_id = app_current_tenant())"
    )
    op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_tenant_immutable ON {table}")
    op.execute(
        f"CREATE TRIGGER trg_{table}_tenant_immutable BEFORE UPDATE ON {table} "
        "FOR EACH ROW EXECUTE FUNCTION forbid_tenant_id_change()"
    )
    if append_only:
        op.execute(f"GRANT SELECT, INSERT ON {table} TO app_runtime")
        op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON {table} FROM app_runtime")
        op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON {table} FROM restore_operator")
    else:
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO app_runtime")
        op.execute(f"REVOKE DELETE, TRUNCATE ON {table} FROM app_runtime")
    op.execute(f"GRANT SELECT ON {table} TO backup_operator")


def _base(project: bool = True, timestamps: bool = True):
    cols = [
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
    ]
    if project:
        cols.append(sa.Column("project_id", UUID, nullable=False))
    if timestamps:
        cols += [
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        ]
    return cols


def _approval_cols():
    return [
        sa.Column("submitted_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("reviewed_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("review_comment", sa.String(1000)),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
    ]


def upgrade() -> None:
    tables: list[tuple[str, bool]] = []

    # --- procurement ---
    op.create_table(
        "purchase_requests", *_base(), sa.Column("request_no", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("needed_date", sa.Date), sa.Column("reason", sa.String(1000)),
        *_approval_cols(),
        sa.UniqueConstraint("tenant_id", "project_id", "request_no", name="uq_purchase_requests_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_purchase_requests_id_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_purchase_requests_project_tenant"),
        sa.CheckConstraint("status IN ('draft','submitted','approved','rejected','cancelled')", name="status_valid"),
    ); tables.append(("purchase_requests", False))
    op.create_table(
        "purchase_request_items", *_base(timestamps=False),
        sa.Column("request_id", UUID, nullable=False), sa.Column("line_no", sa.Integer, nullable=False),
        sa.Column("material_id", UUID), sa.Column("description", sa.String(500), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False, server_default=""),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("estimated_unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("estimated_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("wbs_node_id", UUID), sa.Column("quantity_item_id", UUID), sa.Column("task_id", UUID),
        sa.Column("ordered_quantity", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.UniqueConstraint("request_id", "line_no", name="uq_purchase_request_items_line"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_purchase_request_items_id_tenant"),
        sa.ForeignKeyConstraint(["request_id", "tenant_id"], ["purchase_requests.id", "purchase_requests.tenant_id"], name="fk_purchase_request_items_request_tenant"),
        sa.CheckConstraint("quantity > 0 AND estimated_unit_price >= 0 AND estimated_amount >= 0", name="values_valid"),
    ); tables.append(("purchase_request_items", False))
    op.create_table(
        "purchase_orders", *_base(),
        sa.Column("order_no", sa.String(64), nullable=False),
        sa.Column("supplier_partner_id", UUID, nullable=False),
        sa.Column("purchase_request_id", UUID),
        sa.Column("contract_no", sa.String(64)), sa.Column("contract_name", sa.String(200)),
        sa.Column("currency", sa.String(8), nullable=False, server_default="CNY"),
        sa.Column("tax_included", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("order_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("order_date", sa.Date), sa.Column("expected_delivery_date", sa.Date),
        sa.Column("payment_terms", sa.String(1000)),
        sa.Column("change_version", sa.Integer, nullable=False, server_default="1"),
        *_approval_cols(),
        sa.UniqueConstraint("tenant_id", "project_id", "order_no", name="uq_purchase_orders_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_purchase_orders_id_tenant"),
        sa.ForeignKeyConstraint(["supplier_partner_id", "tenant_id"], ["business_partners.id", "business_partners.tenant_id"], name="fk_purchase_orders_supplier_tenant"),
        sa.ForeignKeyConstraint(["purchase_request_id", "tenant_id"], ["purchase_requests.id", "purchase_requests.tenant_id"], name="fk_purchase_orders_request_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_purchase_orders_project_tenant"),
        sa.CheckConstraint("status IN ('draft','submitted','approved','rejected','cancelled','closed')", name="status_valid"),
        sa.CheckConstraint("order_amount >= 0", name="amount_non_negative"),
    ); tables.append(("purchase_orders", False))
    op.create_table(
        "purchase_order_items", *_base(timestamps=False),
        sa.Column("order_id", UUID, nullable=False), sa.Column("line_no", sa.Integer, nullable=False),
        sa.Column("material_id", UUID), sa.Column("item_name", sa.String(200), nullable=False),
        sa.Column("spec", sa.String(200)), sa.Column("unit", sa.String(16), nullable=False, server_default=""),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("wbs_node_id", UUID), sa.Column("quantity_item_id", UUID), sa.Column("task_id", UUID),
        sa.Column("received_quantity", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.Column("cancelled_quantity", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.UniqueConstraint("order_id", "line_no", name="uq_purchase_order_items_line"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_purchase_order_items_id_tenant"),
        sa.ForeignKeyConstraint(["order_id", "tenant_id"], ["purchase_orders.id", "purchase_orders.tenant_id"], name="fk_purchase_order_items_order_tenant"),
        sa.CheckConstraint("quantity > 0 AND unit_price >= 0 AND amount >= 0", name="values_valid"),
        sa.CheckConstraint("received_quantity >= 0 AND cancelled_quantity >= 0", name="received_valid"),
        sa.CheckConstraint("received_quantity + cancelled_quantity <= quantity", name="over_received"),
    ); tables.append(("purchase_order_items", False))
    op.create_table(
        "purchase_order_changes", *_base(),
        sa.Column("order_id", UUID, nullable=False), sa.Column("change_no", sa.String(64), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=False),
        sa.Column("amount_delta", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("before_snapshot", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("after_snapshot", postgresql.JSONB, nullable=False, server_default="{}"),
        *_approval_cols(),
        sa.UniqueConstraint("order_id", "change_no", name="uq_po_changes_order_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_po_changes_id_tenant"),
        sa.ForeignKeyConstraint(["order_id", "tenant_id"], ["purchase_orders.id", "purchase_orders.tenant_id"], name="fk_po_changes_order_tenant"),
        sa.CheckConstraint("status IN ('draft','submitted','approved','rejected','cancelled')", name="status_valid"),
    ); tables.append(("purchase_order_changes", False))
    op.create_table(
        "purchase_receipts", *_base(timestamps=False),
        sa.Column("receipt_no", sa.String(64), nullable=False),
        sa.Column("order_id", UUID, nullable=False),
        sa.Column("supplier_partner_id", UUID, nullable=False),
        sa.Column("warehouse_id", UUID),
        sa.Column("status", sa.String(16), nullable=False, server_default="posted"),
        sa.Column("received_at", sa.Date, nullable=False),
        sa.Column("note", sa.String(1000)),
        sa.Column("idempotency_key", sa.String(128)),
        sa.Column("request_fingerprint", sa.String(128)),
        sa.Column("posted_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("reversed_at", sa.DateTime(timezone=True)),
        sa.Column("reversed_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("reversal_reason", sa.String(1000)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "project_id", "receipt_no", name="uq_purchase_receipts_no"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_purchase_receipts_idem"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_purchase_receipts_id_tenant"),
        sa.ForeignKeyConstraint(["order_id", "tenant_id"], ["purchase_orders.id", "purchase_orders.tenant_id"], name="fk_purchase_receipts_order_tenant"),
        sa.ForeignKeyConstraint(["supplier_partner_id", "tenant_id"], ["business_partners.id", "business_partners.tenant_id"], name="fk_purchase_receipts_supplier_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_purchase_receipts_project_tenant"),
        sa.CheckConstraint("status IN ('posted','reversed')", name="status_valid"),
    ); tables.append(("purchase_receipts", False))
    op.create_table(
        "purchase_receipt_items", *_base(timestamps=False),
        sa.Column("receipt_id", UUID, nullable=False),
        sa.Column("order_item_id", UUID, nullable=False),
        sa.Column("material_id", UUID),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False, server_default=""),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("wbs_node_id", UUID), sa.Column("task_id", UUID),
        sa.Column("returned_quantity", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.UniqueConstraint("receipt_id", "order_item_id", name="uq_purchase_receipt_items_line"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_purchase_receipt_items_id_tenant"),
        sa.ForeignKeyConstraint(["receipt_id", "tenant_id"], ["purchase_receipts.id", "purchase_receipts.tenant_id"], name="fk_purchase_receipt_items_receipt_tenant"),
        sa.ForeignKeyConstraint(["order_item_id", "tenant_id"], ["purchase_order_items.id", "purchase_order_items.tenant_id"], name="fk_purchase_receipt_items_order_item_tenant"),
        sa.CheckConstraint("quantity > 0 AND unit_price >= 0 AND amount >= 0", name="values_valid"),
        sa.CheckConstraint("returned_quantity >= 0 AND returned_quantity <= quantity", name="returned_valid"),
    ); tables.append(("purchase_receipt_items", False))
    op.create_table(
        "purchase_returns", *_base(timestamps=False),
        sa.Column("return_no", sa.String(64), nullable=False),
        sa.Column("receipt_id", UUID, nullable=False),
        sa.Column("receipt_item_id", UUID, nullable=False),
        sa.Column("order_id", UUID, nullable=False),
        sa.Column("warehouse_id", UUID),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="posted"),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "project_id", "return_no", name="uq_purchase_returns_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_purchase_returns_id_tenant"),
        sa.ForeignKeyConstraint(["receipt_id", "tenant_id"], ["purchase_receipts.id", "purchase_receipts.tenant_id"], name="fk_purchase_returns_receipt_tenant"),
        sa.ForeignKeyConstraint(["order_id", "tenant_id"], ["purchase_orders.id", "purchase_orders.tenant_id"], name="fk_purchase_returns_order_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_purchase_returns_project_tenant"),
        sa.CheckConstraint("status IN ('posted','reversed')", name="status_valid"),
    ); tables.append(("purchase_returns", False))

    # --- subcontract ---
    op.create_table(
        "subcontracts", *_base(),
        sa.Column("subcontract_no", sa.String(64), nullable=False),
        sa.Column("subcontractor_partner_id", UUID, nullable=False),
        sa.Column("subcontract_name", sa.String(200), nullable=False),
        sa.Column("scope_description", sa.String(2000)),
        sa.Column("contract_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(8), nullable=False, server_default="CNY"),
        sa.Column("tax_included", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("start_date", sa.Date), sa.Column("end_date", sa.Date),
        sa.Column("payment_terms", sa.String(1000)),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("change_version", sa.Integer, nullable=False, server_default="1"),
        *_approval_cols(),
        sa.UniqueConstraint("tenant_id", "project_id", "subcontract_no", name="uq_subcontracts_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_subcontracts_id_tenant"),
        sa.ForeignKeyConstraint(["subcontractor_partner_id", "tenant_id"], ["business_partners.id", "business_partners.tenant_id"], name="fk_subcontracts_partner_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_subcontracts_project_tenant"),
        sa.CheckConstraint("status IN ('draft','submitted','approved','rejected','cancelled','terminated','closed')", name="status_valid"),
        sa.CheckConstraint("contract_amount >= 0", name="amount_non_negative"),
    ); tables.append(("subcontracts", False))
    op.create_table(
        "subcontract_items", *_base(timestamps=False),
        sa.Column("subcontract_id", UUID, nullable=False), sa.Column("line_no", sa.Integer, nullable=False),
        sa.Column("item_name", sa.String(200), nullable=False), sa.Column("spec", sa.String(200)),
        sa.Column("unit", sa.String(16), nullable=False, server_default=""),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("wbs_node_id", UUID), sa.Column("quantity_item_id", UUID), sa.Column("task_id", UUID),
        sa.Column("confirmed_quantity", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.Column("settled_quantity", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.UniqueConstraint("subcontract_id", "line_no", name="uq_subcontract_items_line"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_subcontract_items_id_tenant"),
        sa.ForeignKeyConstraint(["subcontract_id", "tenant_id"], ["subcontracts.id", "subcontracts.tenant_id"], name="fk_subcontract_items_subcontract_tenant"),
        sa.CheckConstraint("quantity > 0 AND unit_price >= 0 AND amount >= 0", name="values_valid"),
        sa.CheckConstraint("confirmed_quantity >= 0 AND settled_quantity >= 0", name="qty_valid"),
    ); tables.append(("subcontract_items", False))
    op.create_table(
        "subcontract_changes", *_base(),
        sa.Column("subcontract_id", UUID, nullable=False), sa.Column("change_no", sa.String(64), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=False),
        sa.Column("amount_delta", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("before_snapshot", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("after_snapshot", postgresql.JSONB, nullable=False, server_default="{}"),
        *_approval_cols(),
        sa.UniqueConstraint("subcontract_id", "change_no", name="uq_subcontract_changes_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_subcontract_changes_id_tenant"),
        sa.ForeignKeyConstraint(["subcontract_id", "tenant_id"], ["subcontracts.id", "subcontracts.tenant_id"], name="fk_subcontract_changes_subcontract_tenant"),
        sa.CheckConstraint("status IN ('draft','submitted','approved','rejected','cancelled')", name="status_valid"),
    ); tables.append(("subcontract_changes", False))
    op.create_table(
        "subcontract_measurements", *_base(),
        sa.Column("subcontract_id", UUID, nullable=False), sa.Column("measurement_no", sa.String(64), nullable=False),
        sa.Column("period_start", sa.Date), sa.Column("period_end", sa.Date), sa.Column("measured_date", sa.Date),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("total_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("submitted_by", UUID, sa.ForeignKey("users.id")), sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("reviewed_by", UUID, sa.ForeignKey("users.id")), sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("review_comment", sa.String(1000)),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.UniqueConstraint("tenant_id", "project_id", "measurement_no", name="uq_sub_measurements_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_sub_measurements_id_tenant"),
        sa.ForeignKeyConstraint(["subcontract_id", "tenant_id"], ["subcontracts.id", "subcontracts.tenant_id"], name="fk_sub_measurements_subcontract_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_sub_measurements_project_tenant"),
        sa.CheckConstraint("status IN ('draft','submitted','confirmed','rejected','cancelled')", name="status_valid"),
        sa.CheckConstraint("total_amount >= 0", name="amount_non_negative"),
    ); tables.append(("subcontract_measurements", False))
    op.create_table(
        "subcontract_measurement_items", *_base(timestamps=False),
        sa.Column("measurement_id", UUID, nullable=False), sa.Column("line_no", sa.Integer, nullable=False),
        sa.Column("subcontract_item_id", UUID, nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False, server_default=""),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("wbs_node_id", UUID), sa.Column("quantity_item_id", UUID), sa.Column("task_id", UUID),
        sa.Column("evidence_document_id", UUID), sa.Column("description", sa.String(500)),
        sa.Column("settled_quantity", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.UniqueConstraint("measurement_id", "line_no", name="uq_sub_measurement_items_line"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_sub_measurement_items_id_tenant"),
        sa.ForeignKeyConstraint(["measurement_id", "tenant_id"], ["subcontract_measurements.id", "subcontract_measurements.tenant_id"], name="fk_sub_measurement_items_measurement_tenant"),
        sa.ForeignKeyConstraint(["subcontract_item_id", "tenant_id"], ["subcontract_items.id", "subcontract_items.tenant_id"], name="fk_sub_measurement_items_item_tenant"),
        sa.CheckConstraint("quantity > 0 AND unit_price >= 0 AND amount >= 0", name="values_valid"),
        sa.CheckConstraint("settled_quantity >= 0 AND settled_quantity <= quantity", name="settled_valid"),
    ); tables.append(("subcontract_measurement_items", False))
    op.create_table(
        "subcontract_settlements", *_base(),
        sa.Column("subcontract_id", UUID, nullable=False), sa.Column("settlement_no", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("settlement_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("reason", sa.String(1000)), sa.Column("payable_id", UUID),
        *_approval_cols(),
        sa.UniqueConstraint("tenant_id", "project_id", "settlement_no", name="uq_sub_settlements_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_sub_settlements_id_tenant"),
        sa.ForeignKeyConstraint(["subcontract_id", "tenant_id"], ["subcontracts.id", "subcontracts.tenant_id"], name="fk_sub_settlements_subcontract_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_sub_settlements_project_tenant"),
        sa.CheckConstraint("status IN ('draft','submitted','confirmed','rejected','cancelled')", name="status_valid"),
        sa.CheckConstraint("settlement_amount >= 0", name="amount_non_negative"),
    ); tables.append(("subcontract_settlements", False))
    op.create_table(
        "subcontract_settlement_items", *_base(timestamps=False),
        sa.Column("settlement_id", UUID, nullable=False), sa.Column("line_no", sa.Integer, nullable=False),
        sa.Column("subcontract_item_id", UUID, nullable=False),
        sa.Column("measurement_item_id", UUID, nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("wbs_node_id", UUID),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("settlement_id", "line_no", name="uq_sub_settlement_items_line"),
        sa.UniqueConstraint("tenant_id", "measurement_item_id", name="uq_sub_settlement_measurement"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_sub_settlement_items_id_tenant"),
        sa.ForeignKeyConstraint(["settlement_id", "tenant_id"], ["subcontract_settlements.id", "subcontract_settlements.tenant_id"], name="fk_sub_settlement_items_settlement_tenant"),
        sa.ForeignKeyConstraint(["subcontract_item_id", "tenant_id"], ["subcontract_items.id", "subcontract_items.tenant_id"], name="fk_sub_settlement_items_item_tenant"),
        sa.ForeignKeyConstraint(["measurement_item_id", "tenant_id"], ["subcontract_measurement_items.id", "subcontract_measurement_items.tenant_id"], name="fk_sub_settlement_items_measurement_item_tenant"),
        sa.CheckConstraint("quantity > 0 AND unit_price >= 0 AND amount >= 0", name="values_valid"),
    ); tables.append(("subcontract_settlement_items", False))

    # --- materials ---
    op.create_table(
        "material_categories", *_base(project=False),
        sa.Column("code", sa.String(64), nullable=False), sa.Column("name", sa.String(100), nullable=False),
        sa.Column("parent_id", UUID), sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("sort_no", sa.Integer, nullable=False, server_default="0"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_material_categories_code"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_material_categories_id_tenant"),
        sa.CheckConstraint("status IN ('active','archived')", name="status_valid"),
    ); tables.append(("material_categories", False))
    op.create_table(
        "material_units", *_base(project=False),
        sa.Column("code", sa.String(32), nullable=False), sa.Column("name", sa.String(64), nullable=False),
        sa.Column("precision", sa.Integer, nullable=False, server_default="2"),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_material_units_code"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_material_units_id_tenant"),
        sa.CheckConstraint("precision >= 0 AND precision <= 4", name="precision_valid"),
    ); tables.append(("material_units", False))
    op.create_table(
        "materials", *_base(project=False),
        sa.Column("material_code", sa.String(64), nullable=False), sa.Column("name", sa.String(200), nullable=False),
        sa.Column("spec", sa.String(200)), sa.Column("brand", sa.String(100)),
        sa.Column("base_unit_id", UUID, nullable=False), sa.Column("auxiliary_unit_id", UUID),
        sa.Column("category_id", UUID, nullable=False),
        sa.Column("technical_params", postgresql.JSONB),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("remark", sa.String(1000)), sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.UniqueConstraint("tenant_id", "material_code", name="uq_materials_code"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_materials_id_tenant"),
        sa.ForeignKeyConstraint(["base_unit_id", "tenant_id"], ["material_units.id", "material_units.tenant_id"], name="fk_materials_base_unit_tenant"),
        sa.ForeignKeyConstraint(["category_id", "tenant_id"], ["material_categories.id", "material_categories.tenant_id"], name="fk_materials_category_tenant"),
        sa.CheckConstraint("status IN ('active','disabled')", name="status_valid"),
    ); tables.append(("materials", False))
    op.create_table(
        "warehouses", *_base(),
        sa.Column("warehouse_no", sa.String(64), nullable=False), sa.Column("name", sa.String(200), nullable=False),
        sa.Column("location", sa.String(500)), sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.UniqueConstraint("tenant_id", "project_id", "warehouse_no", name="uq_warehouses_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_warehouses_id_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_warehouses_project_tenant"),
        sa.CheckConstraint("status IN ('active','disabled')", name="status_valid"),
    ); tables.append(("warehouses", False))
    op.create_table(
        "material_stock_balances", *_base(timestamps=False),
        sa.Column("warehouse_id", UUID, nullable=False), sa.Column("material_id", UUID, nullable=False),
        sa.Column("unit", sa.String(16), nullable=False, server_default=""),
        sa.Column("quantity_on_hand", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.Column("avg_unit_cost", sa.Numeric(18, 6), nullable=False, server_default="0"),
        sa.Column("total_value", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "warehouse_id", "material_id", name="uq_stock_balances_wh_material"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_stock_balances_id_tenant"),
        sa.ForeignKeyConstraint(["warehouse_id", "tenant_id"], ["warehouses.id", "warehouses.tenant_id"], name="fk_stock_balances_warehouse_tenant"),
        sa.ForeignKeyConstraint(["material_id", "tenant_id"], ["materials.id", "materials.tenant_id"], name="fk_stock_balances_material_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_stock_balances_project_tenant"),
        sa.CheckConstraint("quantity_on_hand >= 0", name="qty_non_negative"),
        sa.CheckConstraint("avg_unit_cost >= 0 AND total_value >= 0", name="value_non_negative"),
    ); tables.append(("material_stock_balances", False))
    op.create_table(
        "material_stock_transactions", *_base(timestamps=False),
        sa.Column("warehouse_id", UUID, nullable=False), sa.Column("material_id", UUID, nullable=False),
        sa.Column("txn_no", sa.String(64), nullable=False), sa.Column("txn_type", sa.String(32), nullable=False),
        sa.Column("direction", sa.String(8), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False, server_default=""),
        sa.Column("unit_cost", sa.Numeric(18, 6), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("balance_quantity_after", sa.Numeric(18, 4), nullable=False),
        sa.Column("balance_value_after", sa.Numeric(18, 2), nullable=False),
        sa.Column("source_domain", sa.String(32), nullable=False),
        sa.Column("source_id", UUID, nullable=False), sa.Column("source_line_id", UUID, nullable=False),
        sa.Column("reverses_txn_id", UUID),
        sa.Column("occurred_at", sa.Date, nullable=False, server_default=sa.text("CURRENT_DATE")),
        sa.Column("idempotency_key", sa.String(128)),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "txn_no", name="uq_stock_transactions_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_stock_transactions_id_tenant"),
        sa.UniqueConstraint("tenant_id", "source_domain", "source_id", "source_line_id", "txn_type", name="uq_stock_transactions_source"),
        sa.ForeignKeyConstraint(["warehouse_id", "tenant_id"], ["warehouses.id", "warehouses.tenant_id"], name="fk_stock_transactions_warehouse_tenant"),
        sa.ForeignKeyConstraint(["material_id", "tenant_id"], ["materials.id", "materials.tenant_id"], name="fk_stock_transactions_material_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_stock_transactions_project_tenant"),
        sa.CheckConstraint("txn_type IN ('purchase_receipt','project_issue','project_return','purchase_return','adjustment_in','adjustment_out','reversal_in','reversal_out')", name="txn_type_valid"),
        sa.CheckConstraint("direction IN ('IN','OUT')", name="direction_valid"),
        sa.CheckConstraint("quantity > 0 AND unit_cost >= 0 AND amount >= 0", name="values_valid"),
        sa.CheckConstraint("balance_quantity_after >= 0", name="balance_non_negative"),
    ); tables.append(("material_stock_transactions", True))
    op.create_table(
        "material_receipts", *_base(timestamps=False),
        sa.Column("receipt_no", sa.String(64), nullable=False),
        sa.Column("purchase_receipt_id", UUID, nullable=False),
        sa.Column("purchase_receipt_item_id", UUID, nullable=False),
        sa.Column("warehouse_id", UUID, nullable=False), sa.Column("material_id", UUID, nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False, server_default=""),
        sa.Column("unit_cost", sa.Numeric(18, 6), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="posted"),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "purchase_receipt_item_id", name="uq_material_receipts_purchase_line"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_material_receipts_id_tenant"),
        sa.ForeignKeyConstraint(["warehouse_id", "tenant_id"], ["warehouses.id", "warehouses.tenant_id"], name="fk_material_receipts_warehouse_tenant"),
        sa.ForeignKeyConstraint(["material_id", "tenant_id"], ["materials.id", "materials.tenant_id"], name="fk_material_receipts_material_tenant"),
        sa.ForeignKeyConstraint(["purchase_receipt_id", "tenant_id"], ["purchase_receipts.id", "purchase_receipts.tenant_id"], name="fk_material_receipts_purchase_tenant"),
        sa.ForeignKeyConstraint(["purchase_receipt_item_id", "tenant_id"], ["purchase_receipt_items.id", "purchase_receipt_items.tenant_id"], name="fk_material_receipts_purchase_line_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_material_receipts_project_tenant"),
        sa.CheckConstraint("quantity > 0 AND unit_cost >= 0 AND amount >= 0", name="values_valid"),
    ); tables.append(("material_receipts", False))
    op.create_table(
        "material_issues", *_base(),
        sa.Column("issue_no", sa.String(64), nullable=False),
        sa.Column("warehouse_id", UUID, nullable=False), sa.Column("issued_at", sa.Date, nullable=False),
        sa.Column("issued_to", sa.String(200)), sa.Column("description", sa.String(1000)),
        sa.Column("status", sa.String(16), nullable=False, server_default="posted"),
        sa.Column("idempotency_key", sa.String(128)), sa.Column("request_fingerprint", sa.String(128)),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.UniqueConstraint("tenant_id", "project_id", "issue_no", name="uq_material_issues_no"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_material_issues_idem"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_material_issues_id_tenant"),
        sa.ForeignKeyConstraint(["warehouse_id", "tenant_id"], ["warehouses.id", "warehouses.tenant_id"], name="fk_material_issues_warehouse_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_material_issues_project_tenant"),
        sa.CheckConstraint("status IN ('posted','reversed')", name="status_valid"),
    ); tables.append(("material_issues", False))
    op.create_table(
        "material_issue_items", *_base(timestamps=False),
        sa.Column("issue_id", UUID, nullable=False), sa.Column("line_no", sa.Integer, nullable=False),
        sa.Column("material_id", UUID, nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False, server_default=""),
        sa.Column("unit_cost", sa.Numeric(18, 6), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("wbs_node_id", UUID), sa.Column("quantity_item_id", UUID), sa.Column("task_id", UUID),
        sa.Column("returned_quantity", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.UniqueConstraint("issue_id", "line_no", name="uq_material_issue_items_line"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_material_issue_items_id_tenant"),
        sa.ForeignKeyConstraint(["issue_id", "tenant_id"], ["material_issues.id", "material_issues.tenant_id"], name="fk_material_issue_items_issue_tenant"),
        sa.ForeignKeyConstraint(["material_id", "tenant_id"], ["materials.id", "materials.tenant_id"], name="fk_material_issue_items_material_tenant"),
        sa.CheckConstraint("quantity > 0 AND unit_cost >= 0 AND amount >= 0", name="values_valid"),
        sa.CheckConstraint("returned_quantity >= 0 AND returned_quantity <= quantity", name="returned_valid"),
    ); tables.append(("material_issue_items", False))
    op.create_table(
        "material_returns", *_base(timestamps=False),
        sa.Column("return_no", sa.String(64), nullable=False),
        sa.Column("issue_id", UUID, nullable=False), sa.Column("warehouse_id", UUID, nullable=False),
        sa.Column("returned_at", sa.Date, nullable=False), sa.Column("reason", sa.String(1000)),
        sa.Column("status", sa.String(16), nullable=False, server_default="posted"),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "project_id", "return_no", name="uq_material_returns_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_material_returns_id_tenant"),
        sa.ForeignKeyConstraint(["issue_id", "tenant_id"], ["material_issues.id", "material_issues.tenant_id"], name="fk_material_returns_issue_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_material_returns_project_tenant"),
        sa.CheckConstraint("status IN ('posted','reversed')", name="status_valid"),
    ); tables.append(("material_returns", False))
    op.create_table(
        "material_return_items", *_base(timestamps=False),
        sa.Column("return_id", UUID, nullable=False), sa.Column("issue_item_id", UUID, nullable=False),
        sa.Column("material_id", UUID, nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False, server_default=""),
        sa.Column("unit_cost", sa.Numeric(18, 6), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("id", "tenant_id", name="uq_material_return_items_id_tenant"),
        sa.ForeignKeyConstraint(["return_id", "tenant_id"], ["material_returns.id", "material_returns.tenant_id"], name="fk_material_return_items_return_tenant"),
        sa.ForeignKeyConstraint(["issue_item_id", "tenant_id"], ["material_issue_items.id", "material_issue_items.tenant_id"], name="fk_material_return_items_issue_item_tenant"),
        sa.CheckConstraint("quantity > 0 AND unit_cost >= 0 AND amount >= 0", name="values_valid"),
    ); tables.append(("material_return_items", False))
    op.create_table(
        "material_adjustments", *_base(timestamps=False),
        sa.Column("adjustment_no", sa.String(64), nullable=False),
        sa.Column("warehouse_id", UUID, nullable=False), sa.Column("material_id", UUID, nullable=False),
        sa.Column("adjustment_type", sa.String(32), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False, server_default=""),
        sa.Column("unit_cost", sa.Numeric(18, 6), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=False),
        sa.Column("occurred_at", sa.Date, nullable=False),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "project_id", "adjustment_no", name="uq_material_adjustments_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_material_adjustments_id_tenant"),
        sa.ForeignKeyConstraint(["warehouse_id", "tenant_id"], ["warehouses.id", "warehouses.tenant_id"], name="fk_material_adjustments_warehouse_tenant"),
        sa.ForeignKeyConstraint(["material_id", "tenant_id"], ["materials.id", "materials.tenant_id"], name="fk_material_adjustments_material_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_material_adjustments_project_tenant"),
        sa.CheckConstraint("adjustment_type IN ('adjustment_in','adjustment_out')", name="type_valid"),
        sa.CheckConstraint("quantity > 0 AND unit_cost >= 0 AND amount >= 0", name="values_valid"),
    ); tables.append(("material_adjustments", False))

    # --- labor ---
    op.create_table(
        "labor_teams", *_base(project=False),
        sa.Column("team_no", sa.String(64), nullable=False), sa.Column("name", sa.String(200), nullable=False),
        sa.Column("leader_name", sa.String(100)), sa.Column("contact_phone", sa.String(50)),
        sa.Column("partner_id", UUID), sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("remark", sa.String(1000)),
        sa.UniqueConstraint("tenant_id", "team_no", name="uq_labor_teams_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_labor_teams_id_tenant"),
        sa.ForeignKeyConstraint(["partner_id", "tenant_id"], ["business_partners.id", "business_partners.tenant_id"], name="fk_labor_teams_partner_tenant"),
        sa.CheckConstraint("status IN ('active','disabled')", name="status_valid"),
    ); tables.append(("labor_teams", False))
    op.create_table(
        "labor_contracts", *_base(),
        sa.Column("labor_contract_no", sa.String(64), nullable=False),
        sa.Column("labor_partner_id", UUID, nullable=False), sa.Column("team_id", UUID),
        sa.Column("contract_name", sa.String(200), nullable=False),
        sa.Column("work_scope", sa.String(2000)),
        sa.Column("pricing_mode", sa.String(16), nullable=False, server_default="quantity"),
        sa.Column("contract_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(8), nullable=False, server_default="CNY"),
        sa.Column("tax_included", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("start_date", sa.Date), sa.Column("end_date", sa.Date),
        sa.Column("payment_terms", sa.String(1000)),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("change_version", sa.Integer, nullable=False, server_default="1"),
        *_approval_cols(),
        sa.UniqueConstraint("tenant_id", "project_id", "labor_contract_no", name="uq_labor_contracts_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_labor_contracts_id_tenant"),
        sa.ForeignKeyConstraint(["labor_partner_id", "tenant_id"], ["business_partners.id", "business_partners.tenant_id"], name="fk_labor_contracts_partner_tenant"),
        sa.ForeignKeyConstraint(["team_id", "tenant_id"], ["labor_teams.id", "labor_teams.tenant_id"], name="fk_labor_contracts_team_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_labor_contracts_project_tenant"),
        sa.CheckConstraint("status IN ('draft','submitted','approved','rejected','cancelled','terminated','closed')", name="status_valid"),
        sa.CheckConstraint("contract_amount >= 0", name="amount_non_negative"),
        sa.CheckConstraint("pricing_mode IN ('quantity','daywork','hourly')", name="pricing_mode_valid"),
    ); tables.append(("labor_contracts", False))
    op.create_table(
        "labor_contract_items", *_base(timestamps=False),
        sa.Column("labor_contract_id", UUID, nullable=False), sa.Column("line_no", sa.Integer, nullable=False),
        sa.Column("item_name", sa.String(200), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False, server_default=""),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("wbs_node_id", UUID), sa.Column("quantity_item_id", UUID), sa.Column("task_id", UUID),
        sa.Column("confirmed_quantity", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.Column("settled_quantity", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.UniqueConstraint("labor_contract_id", "line_no", name="uq_labor_contract_items_line"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_labor_contract_items_id_tenant"),
        sa.ForeignKeyConstraint(["labor_contract_id", "tenant_id"], ["labor_contracts.id", "labor_contracts.tenant_id"], name="fk_labor_contract_items_contract_tenant"),
        sa.CheckConstraint("quantity > 0 AND unit_price >= 0 AND amount >= 0", name="values_valid"),
        sa.CheckConstraint("confirmed_quantity >= 0 AND settled_quantity >= 0", name="qty_valid"),
    ); tables.append(("labor_contract_items", False))
    op.create_table(
        "labor_contract_changes", *_base(),
        sa.Column("labor_contract_id", UUID, nullable=False), sa.Column("change_no", sa.String(64), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=False),
        sa.Column("amount_delta", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("before_snapshot", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("after_snapshot", postgresql.JSONB, nullable=False, server_default="{}"),
        *_approval_cols(),
        sa.UniqueConstraint("labor_contract_id", "change_no", name="uq_labor_changes_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_labor_changes_id_tenant"),
        sa.ForeignKeyConstraint(["labor_contract_id", "tenant_id"], ["labor_contracts.id", "labor_contracts.tenant_id"], name="fk_labor_changes_contract_tenant"),
        sa.CheckConstraint("status IN ('draft','submitted','approved','rejected','cancelled')", name="status_valid"),
    ); tables.append(("labor_contract_changes", False))
    op.create_table(
        "labor_work_records", *_base(),
        sa.Column("labor_contract_id", UUID, nullable=False), sa.Column("contract_item_id", UUID, nullable=False),
        sa.Column("team_id", UUID), sa.Column("record_no", sa.String(64), nullable=False),
        sa.Column("work_date", sa.Date, nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False, server_default=""),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("description", sa.String(1000)),
        sa.Column("wbs_node_id", UUID), sa.Column("quantity_item_id", UUID), sa.Column("task_id", UUID),
        sa.Column("evidence_document_id", UUID),
        sa.Column("status", sa.String(16), nullable=False, server_default="recorded"),
        sa.Column("submitted_by", UUID, sa.ForeignKey("users.id")), sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("reviewed_by", UUID, sa.ForeignKey("users.id")), sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("review_comment", sa.String(1000)),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.UniqueConstraint("tenant_id", "project_id", "record_no", name="uq_labor_work_records_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_labor_work_records_id_tenant"),
        sa.ForeignKeyConstraint(["labor_contract_id", "tenant_id"], ["labor_contracts.id", "labor_contracts.tenant_id"], name="fk_labor_work_records_contract_tenant"),
        sa.ForeignKeyConstraint(["contract_item_id", "tenant_id"], ["labor_contract_items.id", "labor_contract_items.tenant_id"], name="fk_labor_work_records_item_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_labor_work_records_project_tenant"),
        sa.CheckConstraint("status IN ('recorded','submitted','confirmed','rejected','cancelled')", name="status_valid"),
        sa.CheckConstraint("quantity > 0 AND unit_price >= 0", name="values_valid"),
    ); tables.append(("labor_work_records", False))
    op.create_table(
        "labor_measurements", *_base(),
        sa.Column("labor_contract_id", UUID, nullable=False), sa.Column("measurement_no", sa.String(64), nullable=False),
        sa.Column("period_start", sa.Date), sa.Column("period_end", sa.Date),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("total_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("submitted_by", UUID, sa.ForeignKey("users.id")), sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("reviewed_by", UUID, sa.ForeignKey("users.id")), sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("review_comment", sa.String(1000)), sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.UniqueConstraint("tenant_id", "project_id", "measurement_no", name="uq_labor_measurements_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_labor_measurements_id_tenant"),
        sa.ForeignKeyConstraint(["labor_contract_id", "tenant_id"], ["labor_contracts.id", "labor_contracts.tenant_id"], name="fk_labor_measurements_contract_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_labor_measurements_project_tenant"),
        sa.CheckConstraint("status IN ('draft','submitted','confirmed','rejected','cancelled')", name="status_valid"),
        sa.CheckConstraint("total_amount >= 0", name="amount_non_negative"),
    ); tables.append(("labor_measurements", False))
    op.create_table(
        "labor_measurement_items", *_base(timestamps=False),
        sa.Column("measurement_id", UUID, nullable=False), sa.Column("line_no", sa.Integer, nullable=False),
        sa.Column("work_record_id", UUID, nullable=False), sa.Column("contract_item_id", UUID, nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.UniqueConstraint("measurement_id", "line_no", name="uq_labor_measurement_items_line"),
        sa.UniqueConstraint("tenant_id", "work_record_id", name="uq_labor_measurement_work_record"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_labor_measurement_items_id_tenant"),
        sa.ForeignKeyConstraint(["measurement_id", "tenant_id"], ["labor_measurements.id", "labor_measurements.tenant_id"], name="fk_labor_measurement_items_measurement_tenant"),
        sa.ForeignKeyConstraint(["work_record_id", "tenant_id"], ["labor_work_records.id", "labor_work_records.tenant_id"], name="fk_labor_measurement_items_work_record_tenant"),
        sa.ForeignKeyConstraint(["contract_item_id", "tenant_id"], ["labor_contract_items.id", "labor_contract_items.tenant_id"], name="fk_labor_measurement_items_item_tenant"),
        sa.CheckConstraint("quantity > 0 AND unit_price >= 0 AND amount >= 0", name="values_valid"),
    ); tables.append(("labor_measurement_items", False))
    op.create_table(
        "labor_settlements", *_base(),
        sa.Column("labor_contract_id", UUID, nullable=False), sa.Column("settlement_no", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("settlement_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("reason", sa.String(1000)), sa.Column("payable_id", UUID),
        *_approval_cols(),
        sa.UniqueConstraint("tenant_id", "project_id", "settlement_no", name="uq_labor_settlements_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_labor_settlements_id_tenant"),
        sa.ForeignKeyConstraint(["labor_contract_id", "tenant_id"], ["labor_contracts.id", "labor_contracts.tenant_id"], name="fk_labor_settlements_contract_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_labor_settlements_project_tenant"),
        sa.CheckConstraint("status IN ('draft','submitted','confirmed','rejected','cancelled')", name="status_valid"),
        sa.CheckConstraint("settlement_amount >= 0", name="amount_non_negative"),
    ); tables.append(("labor_settlements", False))
    op.create_table(
        "labor_settlement_items", *_base(timestamps=False),
        sa.Column("settlement_id", UUID, nullable=False), sa.Column("line_no", sa.Integer, nullable=False),
        sa.Column("contract_item_id", UUID, nullable=False),
        sa.Column("source_kind", sa.String(32), nullable=False), sa.Column("source_id", UUID, nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("settlement_id", "line_no", name="uq_labor_settlement_items_line"),
        sa.UniqueConstraint("tenant_id", "source_kind", "source_id", name="uq_labor_settlement_source"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_labor_settlement_items_id_tenant"),
        sa.ForeignKeyConstraint(["settlement_id", "tenant_id"], ["labor_settlements.id", "labor_settlements.tenant_id"], name="fk_labor_settlement_items_settlement_tenant"),
        sa.ForeignKeyConstraint(["contract_item_id", "tenant_id"], ["labor_contract_items.id", "labor_contract_items.tenant_id"], name="fk_labor_settlement_items_item_tenant"),
        sa.CheckConstraint("source_kind IN ('work_record','measurement_item')", name="source_kind_valid"),
        sa.CheckConstraint("quantity > 0 AND unit_price >= 0 AND amount >= 0", name="values_valid"),
    ); tables.append(("labor_settlement_items", False))

    # --- payables ---
    op.create_table(
        "accounts_payable", *_base(),
        sa.Column("payable_no", sa.String(64), nullable=False),
        sa.Column("counterparty_id", UUID, nullable=False),
        sa.Column("currency", sa.String(8), nullable=False, server_default="CNY"),
        sa.Column("source_domain", sa.String(32), nullable=False),
        sa.Column("source_id", UUID, nullable=False),
        sa.Column("source_document_no", sa.String(64)),
        sa.Column("cost_category_id", UUID),
        sa.Column("total_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("paid_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("due_date", sa.Date, nullable=False),
        sa.Column("description", sa.String(1000)),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.UniqueConstraint("tenant_id", "project_id", "payable_no", name="uq_accounts_payable_no"),
        sa.UniqueConstraint("tenant_id", "source_domain", "source_id", name="uq_accounts_payable_source"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_accounts_payable_id_tenant"),
        sa.UniqueConstraint("id", "project_id", "tenant_id", name="uq_accounts_payable_id_project_tenant"),
        sa.ForeignKeyConstraint(["counterparty_id", "tenant_id"], ["business_partners.id", "business_partners.tenant_id"], name="fk_accounts_payable_partner_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_accounts_payable_project_tenant"),
        sa.CheckConstraint("status IN ('open','partially_paid','paid','cancelled')", name="status_valid"),
        sa.CheckConstraint("total_amount > 0 AND paid_amount >= 0 AND paid_amount <= total_amount", name="amounts_valid"),
    ); tables.append(("accounts_payable", False))
    op.create_index("ix_accounts_payable_aging", "accounts_payable", ["tenant_id", "project_id", "due_date", "status"])
    op.create_table(
        "payable_items", *_base(timestamps=False),
        sa.Column("payable_id", UUID, nullable=False), sa.Column("line_no", sa.Integer, nullable=False),
        sa.Column("source_line_id", UUID, nullable=False), sa.Column("description", sa.String(500), nullable=False, server_default=""),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("paid_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("due_date", sa.Date, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.UniqueConstraint("payable_id", "line_no", name="uq_payable_items_line"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_payable_items_id_tenant"),
        sa.UniqueConstraint("id", "project_id", "tenant_id", name="uq_payable_items_id_project_tenant"),
        sa.ForeignKeyConstraint(["payable_id", "tenant_id"], ["accounts_payable.id", "accounts_payable.tenant_id"], name="fk_payable_items_payable_tenant"),
        sa.CheckConstraint("amount > 0 AND paid_amount >= 0 AND paid_amount <= amount", name="amounts_valid"),
        sa.CheckConstraint("status IN ('open','partially_paid','paid','cancelled')", name="status_valid"),
    ); tables.append(("payable_items", False))
    op.create_table(
        "payment_applications", *_base(),
        sa.Column("application_no", sa.String(64), nullable=False),
        sa.Column("counterparty_id", UUID, nullable=False),
        sa.Column("currency", sa.String(8), nullable=False, server_default="CNY"),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("total_applied_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("total_approved_amount", sa.Numeric(18, 2)),
        sa.Column("idempotency_key", sa.String(128)), sa.Column("request_fingerprint", sa.String(128)),
        *_approval_cols(),
        sa.UniqueConstraint("tenant_id", "project_id", "application_no", name="uq_paymt_apps_no"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_paymt_apps_idem"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_paymt_apps_id_tenant"),
        sa.ForeignKeyConstraint(["counterparty_id", "tenant_id"], ["business_partners.id", "business_partners.tenant_id"], name="fk_paymt_apps_partner_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_paymt_apps_project_tenant"),
        sa.CheckConstraint("status IN ('draft','submitted','approved','rejected','cancelled')", name="status_valid"),
        sa.CheckConstraint("total_applied_amount > 0", name="amount_positive"),
    ); tables.append(("payment_applications", False))
    op.create_table(
        "payment_application_items", *_base(timestamps=False),
        sa.Column("application_id", UUID, nullable=False), sa.Column("line_no", sa.Integer, nullable=False),
        sa.Column("payable_item_id", UUID, nullable=False),
        sa.Column("applied_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("approved_amount", sa.Numeric(18, 2)),
        sa.UniqueConstraint("application_id", "line_no", name="uq_paymt_apps_items_line"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_paymt_apps_items_id_tenant"),
        sa.ForeignKeyConstraint(["application_id", "tenant_id"], ["payment_applications.id", "payment_applications.tenant_id"], name="fk_paymt_apps_items_app_tenant"),
        sa.ForeignKeyConstraint(["payable_item_id", "tenant_id"], ["payable_items.id", "payable_items.tenant_id"], name="fk_paymt_apps_items_payable_item_tenant"),
        sa.CheckConstraint("applied_amount > 0", name="amount_positive"),
    ); tables.append(("payment_application_items", False))
    op.create_table(
        "supplier_payments", *_base(timestamps=False),
        sa.Column("payment_no", sa.String(64), nullable=False),
        sa.Column("application_id", UUID, nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("paid_at", sa.Date, nullable=False),
        sa.Column("payment_method", sa.String(64), nullable=False, server_default="transfer"),
        sa.Column("reference_no", sa.String(128)), sa.Column("voucher_document_id", UUID),
        sa.Column("reversed_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="posted"),
        sa.Column("idempotency_key", sa.String(128)), sa.Column("request_fingerprint", sa.String(128)),
        sa.Column("recorded_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "project_id", "payment_no", name="uq_supplier_payments_no"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_supplier_payments_idem"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_supplier_payments_id_tenant"),
        sa.ForeignKeyConstraint(["application_id", "tenant_id"], ["payment_applications.id", "payment_applications.tenant_id"], name="fk_supplier_payments_app_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_supplier_payments_project_tenant"),
        sa.CheckConstraint("amount > 0 AND reversed_amount >= 0 AND reversed_amount <= amount", name="amounts_valid"),
    ); tables.append(("supplier_payments", False))
    op.create_table(
        "supplier_payment_items", *_base(timestamps=False),
        sa.Column("payment_id", UUID, nullable=False), sa.Column("payable_item_id", UUID, nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("reversed_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.UniqueConstraint("payment_id", "payable_item_id", name="uq_supplier_payment_items_line"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_supplier_payment_items_id_tenant"),
        sa.ForeignKeyConstraint(["payment_id", "tenant_id"], ["supplier_payments.id", "supplier_payments.tenant_id"], name="fk_supplier_payment_items_payment_tenant"),
        sa.ForeignKeyConstraint(["payable_item_id", "tenant_id"], ["payable_items.id", "payable_items.tenant_id"], name="fk_supplier_payment_items_payable_item_tenant"),
        sa.CheckConstraint("amount > 0 AND reversed_amount >= 0 AND reversed_amount <= amount", name="amounts_valid"),
    ); tables.append(("supplier_payment_items", False))
    op.create_table(
        "payment_reversals", *_base(timestamps=False),
        sa.Column("reversal_no", sa.String(64), nullable=False),
        sa.Column("payment_id", UUID, nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=False),
        sa.Column("reversed_at", sa.Date, nullable=False),
        sa.Column("idempotency_key", sa.String(128)), sa.Column("request_fingerprint", sa.String(128)),
        sa.Column("reversed_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "project_id", "reversal_no", name="uq_payment_reversals_no"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_payment_reversals_idem"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_payment_reversals_id_tenant"),
        sa.ForeignKeyConstraint(["payment_id", "tenant_id"], ["supplier_payments.id", "supplier_payments.tenant_id"], name="fk_payment_reversals_payment_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_payment_reversals_project_tenant"),
        sa.CheckConstraint("amount > 0", name="amount_positive"),
    ); tables.append(("payment_reversals", False))
    op.create_table(
        "payment_reversal_items", *_base(timestamps=False),
        sa.Column("reversal_id", UUID, nullable=False),
        sa.Column("payment_item_id", UUID, nullable=False),
        sa.Column("payable_item_id", UUID, nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.UniqueConstraint("reversal_id", "payment_item_id", name="uq_payment_reversal_items_line"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_payment_reversal_items_id_tenant"),
        sa.ForeignKeyConstraint(["reversal_id", "tenant_id"], ["payment_reversals.id", "payment_reversals.tenant_id"], name="fk_payment_reversal_items_reversal_tenant"),
        sa.ForeignKeyConstraint(["payment_item_id", "tenant_id"], ["supplier_payment_items.id", "supplier_payment_items.tenant_id"], name="fk_payment_reversal_items_payment_item_tenant"),
        sa.ForeignKeyConstraint(["payable_item_id", "tenant_id"], ["payable_items.id", "payable_items.tenant_id"], name="fk_payment_reversal_items_payable_item_tenant"),
        sa.CheckConstraint("amount > 0", name="amount_positive"),
    ); tables.append(("payment_reversal_items", False))

    for name, append in tables:
        _rls(name, append)


def downgrade() -> None:
    for name in (
        "payment_reversal_items", "payment_reversals", "supplier_payment_items",
        "supplier_payments", "payment_application_items", "payment_applications",
        "payable_items", "accounts_payable", "labor_settlement_items",
        "labor_settlements", "labor_measurement_items", "labor_measurements",
        "labor_work_records", "labor_contract_changes", "labor_contract_items",
        "labor_contracts", "labor_teams", "material_adjustments",
        "material_return_items", "material_returns", "material_issue_items",
        "material_issues", "material_receipts", "material_stock_transactions",
        "material_stock_balances", "warehouses", "materials", "material_units",
        "material_categories", "subcontract_settlement_items", "subcontract_settlements",
        "subcontract_measurement_items", "subcontract_measurements",
        "subcontract_changes", "subcontract_items", "subcontracts",
        "purchase_returns", "purchase_receipt_items", "purchase_receipts",
        "purchase_order_changes", "purchase_order_items", "purchase_orders",
        "purchase_request_items", "purchase_requests",
    ):
        op.execute(f"DROP TABLE IF EXISTS {name}")
