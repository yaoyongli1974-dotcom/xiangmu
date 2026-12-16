"""v0.9.0 contract, payment, cost and enterprise business foundation

Revision ID: 0017_v090_business
Revises: 0016_v080_document_lifecycle
Create Date: 2026-12-16

Additive migration: contracts, contract_versions, contract_changes,
payment_plans, payment_receipts, cost_categories, project_cost_records,
cost_record_history, RLS/grants and v0.9.0 permission seeds.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0017_v090_business"
down_revision = "0016_v080_document_lifecycle"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
NOW = sa.text("now()")

NEW_TABLES = (
    "contracts",
    "contract_versions",
    "contract_changes",
    "payment_plans",
    "payment_receipts",
    "cost_categories",
    "project_cost_records",
    "cost_record_history",
)
APPEND_ONLY_TABLES = ("contract_versions", "cost_record_history")

NEW_PERMISSIONS = (
    ("contract.read", "Read contracts", "View contracts, versions, changes and payment data"),
    ("contract.manage", "Manage contracts", "Create/edit draft contracts, changes, payment plans and receipts"),
    ("contract.review", "Review contracts", "Review and approve or reject contracts and contract changes"),
    ("payment.read", "Read payments", "View payment plans and receipts"),
    ("payment.manage", "Manage payments", "Create/update payment plans, register and reverse receipts"),
    ("cost.read", "Read costs", "View cost categories, records and summaries"),
    ("cost.manage", "Manage costs", "Maintain cost categories and register/edit/submit cost records"),
    ("cost.confirm", "Confirm costs", "Confirm or reverse submitted cost records"),
    ("business.read", "Read enterprise business", "View the enterprise business workbench"),
)
ALL_NEW_CODES = [code for code, _, _ in NEW_PERMISSIONS]


def _array(codes: list[str]) -> str:
    return "ARRAY[" + ",".join("'" + c + "'" for c in codes) + "]"


def _apply_rls_and_grants(table: str, *, append_only: bool = False) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"DROP POLICY IF EXISTS p_{table}_tenant_isolation ON {table}")
    op.execute(
        f"CREATE POLICY p_{table}_tenant_isolation ON {table} "
        "USING (tenant_id = app_current_tenant()) "
        "WITH CHECK (tenant_id = app_current_tenant())"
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
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO app_runtime")
    op.execute(f"GRANT SELECT ON {table} TO backup_operator")


def _create_tables() -> None:
    op.create_table(
        "contracts",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("contract_no", sa.String(64), nullable=False),
        sa.Column("contract_name", sa.String(200), nullable=False),
        sa.Column("contract_type", sa.String(32), nullable=False, server_default="construction"),
        sa.Column("counterparty_name", sa.String(200), nullable=False),
        sa.Column("counterparty_type", sa.String(64), nullable=True),
        sa.Column("signed_at", sa.Date(), nullable=True),
        sa.Column("effective_at", sa.Date(), nullable=True),
        sa.Column("expired_at", sa.Date(), nullable=True),
        sa.Column("original_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("current_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("currency", sa.String(8), nullable=False, server_default="CNY"),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("description", sa.String(2000), nullable=True),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "project_id", "contract_no", name="uq_contracts_project_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_contracts_id_tenant"),
        sa.UniqueConstraint("id", "project_id", "tenant_id", name="uq_contracts_id_project_tenant"),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_contracts_project_tenant",
        ),
        sa.CheckConstraint(
            "status IN ('draft','submitted','active','rejected','cancelled','expired')",
            name="contracts_status_valid",
        ),
        sa.CheckConstraint(
            "contract_type IN ('construction','subcontract','labor',"
            "'equipment_purchase','material_purchase','service','other')",
            name="contracts_type_valid",
        ),
        sa.CheckConstraint(
            "original_amount >= 0 AND current_amount >= 0", name="contracts_amount_non_negative"
        ),
    )
    op.create_index("ix_contracts_tenant_id", "contracts", ["tenant_id"])
    op.create_index("ix_contracts_project_id", "contracts", ["project_id"])
    op.create_index("ix_contracts_tenant_status", "contracts", ["tenant_id", "status"])

    op.create_table(
        "contract_versions",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("contract_id", UUID, nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("change_summary", sa.String(500), nullable=True),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("contract_id", "version_no", name="uq_contract_versions_contract_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_contract_versions_id_tenant"),
        sa.ForeignKeyConstraint(
            ["contract_id", "tenant_id"],
            ["contracts.id", "contracts.tenant_id"],
            name="fk_contract_versions_contract_tenant",
        ),
    )
    op.create_index("ix_contract_versions_tenant_id", "contract_versions", ["tenant_id"])
    op.create_index("ix_contract_versions_contract_id", "contract_versions", ["contract_id"])

    op.create_table(
        "contract_changes",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("contract_id", UUID, nullable=False),
        sa.Column("change_no", sa.String(64), nullable=False),
        sa.Column("change_type", sa.String(32), nullable=False, server_default="amount"),
        sa.Column("change_reason", sa.String(1000), nullable=False),
        sa.Column("amount_delta", sa.Numeric(18, 2), nullable=False),
        sa.Column("proposed_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("submitted_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_comment", sa.String(1000), nullable=True),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("contract_id", "change_no", name="uq_contract_changes_contract_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_contract_changes_id_tenant"),
        sa.ForeignKeyConstraint(
            ["contract_id", "tenant_id"],
            ["contracts.id", "contracts.tenant_id"],
            name="fk_contract_changes_contract_tenant",
        ),
        sa.CheckConstraint(
            "status IN ('draft','submitted','approved','rejected','cancelled')",
            name="contract_changes_status_valid",
        ),
    )
    op.create_index("ix_contract_changes_tenant_id", "contract_changes", ["tenant_id"])
    op.create_index("ix_contract_changes_contract_id", "contract_changes", ["contract_id"])
    op.create_index(
        "ix_contract_changes_tenant_status", "contract_changes", ["tenant_id", "status"]
    )

    op.create_table(
        "payment_plans",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("contract_id", UUID, nullable=False),
        sa.Column("plan_no", sa.String(64), nullable=False),
        sa.Column("installment_name", sa.String(200), nullable=False),
        sa.Column("planned_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("planned_date", sa.Date(), nullable=False),
        sa.Column("condition_description", sa.String(1000), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("contract_id", "plan_no", name="uq_payment_plans_contract_no"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_payment_plans_id_tenant"),
        sa.ForeignKeyConstraint(
            ["contract_id", "tenant_id"],
            ["contracts.id", "contracts.tenant_id"],
            name="fk_payment_plans_contract_tenant",
        ),
        sa.CheckConstraint("planned_amount > 0", name="payment_plans_amount_positive"),
    )
    op.create_index("ix_payment_plans_tenant_id", "payment_plans", ["tenant_id"])
    op.create_index("ix_payment_plans_contract_id", "payment_plans", ["contract_id"])

    op.create_table(
        "payment_receipts",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("contract_id", UUID, nullable=False),
        sa.Column("payment_plan_id", UUID, nullable=True),
        sa.Column("receipt_no", sa.String(64), nullable=False),
        sa.Column("received_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("received_at", sa.Date(), nullable=False),
        sa.Column("payment_method", sa.String(64), nullable=False, server_default="transfer"),
        sa.Column("reference_no", sa.String(128), nullable=True),
        sa.Column("description", sa.String(1000), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversed_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reversal_reason", sa.String(1000), nullable=True),
        sa.Column("recorded_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("contract_id", "receipt_no", name="uq_payment_receipts_contract_no"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_payment_receipts_idem"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_payment_receipts_id_tenant"),
        sa.ForeignKeyConstraint(
            ["contract_id", "tenant_id"],
            ["contracts.id", "contracts.tenant_id"],
            name="fk_payment_receipts_contract_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["payment_plan_id", "tenant_id"],
            ["payment_plans.id", "payment_plans.tenant_id"],
            name="fk_payment_receipts_plan_tenant",
        ),
        sa.CheckConstraint("status IN ('active','reversed')", name="payment_receipts_status_valid"),
        sa.CheckConstraint("received_amount > 0", name="payment_receipts_amount_positive"),
    )
    op.create_index("ix_payment_receipts_tenant_id", "payment_receipts", ["tenant_id"])
    op.create_index("ix_payment_receipts_contract_id", "payment_receipts", ["contract_id"])
    op.create_index("ix_payment_receipts_payment_plan_id", "payment_receipts", ["payment_plan_id"])

    op.create_table(
        "cost_categories",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("sort_no", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "code", name="uq_cost_categories_tenant_code"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_cost_categories_id_tenant"),
        sa.CheckConstraint("status IN ('active','archived')", name="cost_categories_status_valid"),
    )
    op.create_index("ix_cost_categories_tenant_id", "cost_categories", ["tenant_id"])

    op.create_table(
        "project_cost_records",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("contract_id", UUID, nullable=True),
        sa.Column("cost_category_id", UUID, nullable=False),
        sa.Column("cost_no", sa.String(64), nullable=False),
        sa.Column("cost_name", sa.String(200), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("currency", sa.String(8), nullable=False, server_default="CNY"),
        sa.Column("occurred_at", sa.Date(), nullable=False),
        sa.Column("source_type", sa.String(32), nullable=False, server_default="manual"),
        sa.Column("source_id", sa.String(128), nullable=True),
        sa.Column("description", sa.String(1000), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("recorded_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("submitted_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversed_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversal_reason", sa.String(1000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint(
            "tenant_id", "project_id", "cost_no", name="uq_project_cost_records_no"
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_project_cost_records_id_tenant"),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_project_cost_records_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["contract_id", "tenant_id"],
            ["contracts.id", "contracts.tenant_id"],
            name="fk_project_cost_records_contract_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["cost_category_id", "tenant_id"],
            ["cost_categories.id", "cost_categories.tenant_id"],
            name="fk_project_cost_records_category_tenant",
        ),
        sa.CheckConstraint(
            "status IN ('draft','submitted','confirmed','reversed')",
            name="project_cost_records_status_valid",
        ),
        sa.CheckConstraint("amount > 0", name="project_cost_records_amount_positive"),
    )
    op.create_index("ix_project_cost_records_tenant_id", "project_cost_records", ["tenant_id"])
    op.create_index("ix_project_cost_records_project_id", "project_cost_records", ["project_id"])
    op.create_index(
        "ix_project_cost_records_contract_id", "project_cost_records", ["contract_id"]
    )
    op.create_index(
        "ix_project_cost_records_category_id", "project_cost_records", ["cost_category_id"]
    )
    op.create_index(
        "ix_project_cost_records_tenant_status", "project_cost_records", ["tenant_id", "status"]
    )

    op.create_table(
        "cost_record_history",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("record_id", UUID, nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("id", "tenant_id", name="uq_cost_record_history_id_tenant"),
        sa.ForeignKeyConstraint(
            ["record_id", "tenant_id"],
            ["project_cost_records.id", "project_cost_records.tenant_id"],
            name="fk_cost_record_history_record_tenant",
        ),
    )
    op.create_index("ix_cost_record_history_tenant_id", "cost_record_history", ["tenant_id"])
    op.create_index("ix_cost_record_history_record_id", "cost_record_history", ["record_id"])


def _seed_permissions() -> None:
    op.execute(
        "INSERT INTO permissions (id, code, name, description) VALUES "
        + ",".join(
            f"(gen_random_uuid(),'{code}','{name}','{description}')"
            for code, name, description in NEW_PERMISSIONS
        )
        + " ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name, "
        "description = EXCLUDED.description"
    )
    # Tenant owners/admins receive all new permissions; project roles receive
    # the project/business grants that match the catalog.
    op.execute(
        f"""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r
        JOIN permissions p ON p.code = ANY({_array(ALL_NEW_CODES)})
        WHERE r.is_builtin = true AND r.code IN ('tenant_owner','tenant_admin')
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        f"""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r
        JOIN permissions p ON p.code = ANY({_array(ALL_NEW_CODES)})
        WHERE r.is_builtin = true AND r.code = 'project_manager'
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        f"""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r
        JOIN permissions p ON p.code = ANY(ARRAY['contract.read','payment.read','cost.read'])
        WHERE r.is_builtin = true
          AND r.code IN ('member','viewer','quality_inspector')
        ON CONFLICT DO NOTHING
        """
    )


def upgrade() -> None:
    _create_tables()
    for table in NEW_TABLES:
        _apply_rls_and_grants(table, append_only=table in APPEND_ONLY_TABLES)
    _seed_permissions()


def downgrade() -> None:
    op.execute(
        "DELETE FROM role_permissions WHERE permission_id IN "
        "(SELECT id FROM permissions WHERE code = ANY(" + _array(ALL_NEW_CODES) + "))"
    )
    op.execute(
        "DELETE FROM permissions WHERE code = ANY(" + _array(ALL_NEW_CODES) + ")"
    )
    for table in reversed(NEW_TABLES):
        op.execute(f"DROP TABLE IF EXISTS {table}")
