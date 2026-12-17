"""v0.10.0 budget, partner and cost foundation

Revision ID: 0019_v010_budget_partners
Revises: 0018_v091_receipt_fingerprint
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0019_v010_budget_partners"
down_revision = "0018_v091_receipt_fingerprint"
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


def _cols_common():
    return [
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
    ]


def upgrade() -> None:
    op.create_table(
        "business_partners",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("partner_no", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("partner_category", sa.String(32), nullable=False),
        sa.Column("credit_code", sa.String(32)),
        sa.Column("contact_name", sa.String(100)),
        sa.Column("contact_phone", sa.String(50)),
        sa.Column("address", sa.String(500)),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("remark", sa.String(1000)),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "partner_no", name="uq_business_partners_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_business_partners_id_tenant"),
        sa.CheckConstraint("partner_category IN ('supplier','subcontractor','labor','other')", name="partner_category_valid"),
        sa.CheckConstraint("status IN ('active','disabled')", name="status_valid"),
    )
    op.create_index("ix_business_partners_tenant_id", "business_partners", ["tenant_id"])

    op.create_table(
        "project_budgets",
        *_cols_common(),
        sa.Column("currency", sa.String(8), nullable=False, server_default="CNY"),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("effective_version_id", UUID),
        sa.UniqueConstraint("tenant_id", "project_id", name="uq_project_budgets_project"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_project_budgets_id_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_project_budgets_project_tenant"),
        sa.CheckConstraint("status IN ('active','archived')", name="status_valid"),
    )
    op.create_table(
        "project_budget_versions",
        *_cols_common(),
        sa.Column("budget_id", UUID, nullable=False),
        sa.Column("version_no", sa.Integer, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("change_type", sa.String(16), nullable=False, server_default="initial"),
        sa.Column("reason", sa.String(1000)),
        sa.Column("tax_included", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("total_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("submitted_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("reviewed_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("review_comment", sa.String(1000)),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.UniqueConstraint("budget_id", "version_no", name="uq_budget_versions_budget_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_budget_versions_id_tenant"),
        sa.ForeignKeyConstraint(["budget_id", "tenant_id"], ["project_budgets.id", "project_budgets.tenant_id"], name="fk_budget_versions_budget_tenant"),
        sa.CheckConstraint("status IN ('draft','submitted','approved','rejected','superseded','cancelled')", name="status_valid"),
        sa.CheckConstraint("change_type IN ('initial','adjustment')", name="change_type_valid"),
        sa.CheckConstraint("total_amount >= 0", name="total_amount_non_negative"),
    )
    op.create_index("uq_budget_versions_one_approved", "project_budget_versions", ["tenant_id", "budget_id"], unique=True, postgresql_where=sa.text("status = 'approved'"))
    op.create_table(
        "project_budget_items",
        *_cols_common(),
        sa.Column("version_id", UUID, nullable=False),
        sa.Column("line_no", sa.Integer, nullable=False),
        sa.Column("cost_category_id", UUID, nullable=False),
        sa.Column("wbs_node_id", UUID),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("unit", sa.String(16)),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False, server_default="1"),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("tax_included", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("remark", sa.String(500)),
        sa.UniqueConstraint("version_id", "line_no", name="uq_budget_items_version_line"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_budget_items_id_tenant"),
        sa.ForeignKeyConstraint(["version_id", "tenant_id"], ["project_budget_versions.id", "project_budget_versions.tenant_id"], name="fk_budget_items_version_tenant"),
        sa.ForeignKeyConstraint(["cost_category_id", "tenant_id"], ["cost_categories.id", "cost_categories.tenant_id"], name="fk_budget_items_category_tenant"),
        sa.CheckConstraint("quantity >= 0 AND unit_price >= 0 AND amount >= 0", name="amounts_non_negative"),
    )
    op.create_table(
        "project_budget_adjustments",
        *_cols_common(),
        sa.Column("budget_id", UUID, nullable=False),
        sa.Column("adjustment_no", sa.String(64), nullable=False),
        sa.Column("base_version_id", UUID, nullable=False),
        sa.Column("result_version_id", UUID),
        sa.Column("reason", sa.String(1000), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("submitted_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("reviewed_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("review_comment", sa.String(1000)),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.UniqueConstraint("tenant_id", "project_id", "adjustment_no", name="uq_budget_adjustments_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_budget_adjustments_id_tenant"),
        sa.ForeignKeyConstraint(["budget_id", "tenant_id"], ["project_budgets.id", "project_budgets.tenant_id"], name="fk_budget_adjustments_budget_tenant"),
        sa.CheckConstraint("status IN ('draft','submitted','approved','rejected','cancelled')", name="status_valid"),
    )
    op.create_table(
        "project_budget_adjustment_items",
        *_cols_common(),
        sa.Column("adjustment_id", UUID, nullable=False),
        sa.Column("cost_category_id", UUID, nullable=False),
        sa.Column("wbs_node_id", UUID),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("unit", sa.String(16)),
        sa.Column("quantity_delta", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.Column("amount_delta", sa.Numeric(18, 2), nullable=False),
        sa.Column("remark", sa.String(500)),
        sa.UniqueConstraint("id", "tenant_id", name="uq_budget_adjustment_items_id_tenant"),
        sa.ForeignKeyConstraint(["adjustment_id", "tenant_id"], ["project_budget_adjustments.id", "project_budget_adjustments.tenant_id"], name="fk_budget_adjustment_items_adjustment_tenant"),
        sa.ForeignKeyConstraint(["cost_category_id", "tenant_id"], ["cost_categories.id", "cost_categories.tenant_id"], name="fk_budget_adjustment_items_category_tenant"),
    )
    op.create_table(
        "project_budget_approvals",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("version_id", UUID),
        sa.Column("adjustment_id", UUID),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id")),
        sa.Column("actor_membership_id", UUID),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("comment", sa.String(1000)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("id", "tenant_id", name="uq_budget_approvals_id_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_budget_approvals_project_tenant"),
    )

    op.create_table(
        "cost_commitments",
        *_cols_common(),
        sa.Column("source_domain", sa.String(32), nullable=False),
        sa.Column("source_id", UUID, nullable=False),
        sa.Column("source_line_id", UUID, nullable=False),
        sa.Column("source_version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("cost_category_id", UUID, nullable=False),
        sa.Column("wbs_node_id", UUID),
        sa.Column("commitment_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("fulfilled_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(8), nullable=False, server_default="CNY"),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("fulfilled_basis", sa.String(32), nullable=False, server_default="none"),
        sa.UniqueConstraint("tenant_id", "source_domain", "source_id", "source_line_id", name="uq_cost_commitments_source"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_cost_commitments_id_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_cost_commitments_project_tenant"),
        sa.ForeignKeyConstraint(["cost_category_id", "tenant_id"], ["cost_categories.id", "cost_categories.tenant_id"], name="fk_cost_commitments_category_tenant"),
        sa.CheckConstraint("status IN ('active','closed','cancelled')", name="status_valid"),
        sa.CheckConstraint("commitment_amount >= 0 AND fulfilled_amount >= 0 AND fulfilled_amount <= commitment_amount", name="amounts_valid"),
    )
    op.create_table(
        "cost_commitment_history",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("commitment_id", UUID, nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("snapshot", postgresql.JSONB, nullable=False),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("id", "tenant_id", name="uq_cost_commitment_history_id_tenant"),
        sa.ForeignKeyConstraint(["commitment_id", "tenant_id"], ["cost_commitments.id", "cost_commitments.tenant_id"], name="fk_cost_commitment_history_commitment_tenant"),
    )
    op.create_table(
        "cost_entries",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("entry_no", sa.String(64), nullable=False),
        sa.Column("entry_type", sa.String(16), nullable=False, server_default="actual"),
        sa.Column("source_domain", sa.String(32), nullable=False),
        sa.Column("source_id", UUID, nullable=False),
        sa.Column("source_line_id", UUID, nullable=False),
        sa.Column("source_version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("cost_category_id", UUID, nullable=False),
        sa.Column("wbs_node_id", UUID),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("currency", sa.String(8), nullable=False, server_default="CNY"),
        sa.Column("occurred_at", sa.Date, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="posted"),
        sa.Column("reverses_entry_id", UUID, sa.ForeignKey("cost_entries.id")),
        sa.Column("description", sa.String(1000)),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "project_id", "entry_no", name="uq_cost_entries_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_cost_entries_id_tenant"),
        sa.UniqueConstraint("tenant_id", "source_domain", "source_id", "source_line_id", "entry_type", name="uq_cost_entries_source"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_cost_entries_project_tenant"),
        sa.ForeignKeyConstraint(["cost_category_id", "tenant_id"], ["cost_categories.id", "cost_categories.tenant_id"], name="fk_cost_entries_category_tenant"),
        sa.CheckConstraint("entry_type IN ('actual','reversal')", name="entry_type_valid"),
        sa.CheckConstraint("amount > 0", name="amount_positive"),
    )
    op.create_index("uq_cost_entries_reversal", "cost_entries", ["reverses_entry_id"], unique=True, postgresql_where=sa.text("reverses_entry_id IS NOT NULL"))
    op.create_index("ix_cost_entries_project_category", "cost_entries", ["tenant_id", "project_id", "cost_category_id", "occurred_at"])
    op.create_table(
        "cost_reconciliation_runs",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("run_no", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="completed"),
        sa.Column("summary", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("tenant_id", "project_id", "run_no", name="uq_cost_recon_runs_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_cost_recon_runs_id_tenant"),
        sa.ForeignKeyConstraint(["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"], name="fk_cost_recon_runs_project_tenant"),
    )
    op.create_table(
        "cost_reconciliation_issues",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("run_id", UUID, nullable=False),
        sa.Column("check_code", sa.String(64), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False, server_default="error"),
        sa.Column("source_domain", sa.String(32)),
        sa.Column("source_id", UUID),
        sa.Column("expected_amount", sa.Numeric(18, 2)),
        sa.Column("actual_amount", sa.Numeric(18, 2)),
        sa.Column("difference_amount", sa.Numeric(18, 2)),
        sa.Column("details", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("resolution_note", sa.String(1000)),
        sa.Column("resolved_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("id", "tenant_id", name="uq_cost_recon_issues_id_tenant"),
        sa.ForeignKeyConstraint(["run_id", "tenant_id"], ["cost_reconciliation_runs.id", "cost_reconciliation_runs.tenant_id"], name="fk_cost_recon_issues_run_tenant"),
    )

    for t, append in (
        ("business_partners", False),
        ("project_budgets", False),
        ("project_budget_versions", False),
        ("project_budget_items", False),
        ("project_budget_adjustments", False),
        ("project_budget_adjustment_items", False),
        ("project_budget_approvals", True),
        ("cost_commitments", False),
        ("cost_commitment_history", True),
        ("cost_entries", True),
        ("cost_reconciliation_runs", False),
        ("cost_reconciliation_issues", False),
    ):
        _rls(t, append)

    new_perms = (
        ("partners.read", "Read partners", "View business partners"),
        ("partners.manage", "Manage partners", "Create/update business partners"),
        ("budget.read", "Read budgets", "View project budgets and versions"),
        ("budget.manage", "Manage budgets", "Create/edit budget drafts and adjustments"),
        ("budget.submit", "Submit budgets", "Submit budgets and adjustments"),
        ("budget.review", "Review budgets", "Approve/reject budgets and adjustments"),
        ("procurement.read", "Read procurement", "View procurement requests, orders, receipts"),
        ("procurement.manage", "Manage procurement", "Create/edit procurement drafts and changes"),
        ("procurement.submit", "Submit procurement", "Submit procurement documents"),
        ("procurement.review", "Review procurement", "Review procurement and reverse receipts"),
        ("procurement.receive", "Receive procurement", "Post purchase receipts"),
        ("subcontract.read", "Read subcontracts", "View subcontracts, measurements, settlements"),
        ("subcontract.manage", "Manage subcontracts", "Create/edit subcontract drafts"),
        ("subcontract.submit", "Submit subcontracts", "Submit subcontract documents"),
        ("subcontract.review", "Review subcontracts", "Review subcontracts and confirm measurements"),
        ("subcontract.measure", "Measure subcontracts", "Declare subcontract measurements"),
        ("subcontract.settle", "Settle subcontracts", "Create/confirm subcontract settlements"),
        ("materials.read", "Read materials", "View material master and stock"),
        ("materials.manage", "Manage materials", "Maintain material master and warehouses"),
        ("materials.stock_in", "Stock in materials", "Stock-in operations"),
        ("materials.stock_out", "Stock out materials", "Issue and return project materials"),
        ("materials.adjust", "Adjust materials", "Stock adjustments"),
        ("labor.read", "Read labor", "View labor contracts, work, settlements"),
        ("labor.manage", "Manage labor", "Create/edit labor drafts and work records"),
        ("labor.submit", "Submit labor", "Submit labor documents"),
        ("labor.review", "Review labor", "Review labor contracts and confirm work"),
        ("labor.settle", "Settle labor", "Create/confirm labor settlements"),
        ("payables.read", "Read payables", "View payables, applications and payments"),
        ("payables.manage", "Manage payables", "Create/edit payable and application drafts"),
        ("payables.submit", "Submit payables", "Submit payment applications"),
        ("payables.review", "Review payables", "Approve/reject payment applications"),
        ("payables.pay", "Pay suppliers", "Register supplier payments"),
        ("payables.reverse", "Reverse payments", "Reverse supplier payments"),
        ("cost.reconcile", "Reconcile costs", "Run and resolve cost reconciliation"),
    )
    codes = [c for c, _, _ in new_perms]
    values = ",".join(f"(gen_random_uuid(),'{c}','{n}','{d}')" for c, n, d in new_perms)
    op.execute(f"INSERT INTO permissions (id, code, name, description) VALUES {values} ON CONFLICT (code) DO NOTHING")
    arr = "ARRAY[" + ",".join(f"'{c}'" for c in codes) + "]"
    op.execute(
        f"INSERT INTO role_permissions (role_id, permission_id) SELECT r.id, p.id FROM roles r JOIN permissions p ON p.code = ANY({arr}) "
        "WHERE r.is_builtin = true AND r.code IN ('tenant_owner','tenant_admin') ON CONFLICT DO NOTHING"
    )
    pm = [c for c in codes if c not in ("partners.manage", "payables.pay", "payables.reverse")]
    pm_arr = "ARRAY[" + ",".join(f"'{c}'" for c in pm) + "]"
    op.execute(
        f"INSERT INTO role_permissions (role_id, permission_id) SELECT r.id, p.id FROM roles r JOIN permissions p ON p.code = ANY({pm_arr}) "
        "WHERE r.is_builtin = true AND r.code = 'project_manager' ON CONFLICT DO NOTHING"
    )


def downgrade() -> None:
    for t in (
        "cost_reconciliation_issues", "cost_reconciliation_runs", "cost_entries",
        "cost_commitment_history", "cost_commitments", "project_budget_approvals",
        "project_budget_adjustment_items", "project_budget_adjustments",
        "project_budget_items", "project_budget_versions", "project_budgets",
        "business_partners",
    ):
        op.execute(f"DROP TABLE IF EXISTS {t}")
    op.execute("DELETE FROM permissions WHERE code IN ('partners.read','partners.manage','budget.read','budget.manage','budget.submit','budget.review','procurement.read','procurement.manage','procurement.submit','procurement.review','procurement.receive','subcontract.read','subcontract.manage','subcontract.submit','subcontract.review','subcontract.measure','subcontract.settle','materials.read','materials.manage','materials.stock_in','materials.stock_out','materials.adjust','labor.read','labor.manage','labor.submit','labor.review','labor.settle','payables.read','payables.manage','payables.submit','payables.review','payables.pay','payables.reverse','cost.reconcile')")
