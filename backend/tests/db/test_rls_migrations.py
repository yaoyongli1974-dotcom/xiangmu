"""DB: inspect the applied RLS policies, triggers and grants."""

from __future__ import annotations

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.db

TENANT_TABLES = (
    "tenant_memberships",
    "sessions",
    "organizations",
    "projects",
    "project_memberships",
    "roles",
    "audit_events",
    "file_objects",
    # v0.2.0 additions
    "organization_positions",
    "organization_memberships",
    "project_status_history",
    "project_participants",
    "project_milestones",
    "project_tasks",
    "task_assignments",
    "task_dependencies",
    "task_status_history",
    "project_issues",
    "issue_comments",
    "issue_status_history",
    # v0.3.0 additions
    "engineering_systems",
    "equipment",
    "location_points",
    "equipment_point_bindings",
    "construction_records",
    # v0.3.1 additions
    "engineering_status_history",
    # v0.4.0 additions
    "issue_rectifications",
    "issue_reinspections",
    "entity_attachments",
    # v0.5.0 additions
    "wbs_nodes",
    "wbs_node_history",
    "quantity_items",
    "quantity_revisions",
    "quantity_progress_entries",
    "quantity_progress_history",
    "task_quantity_links",
    "file_gc_jobs",
    # v0.6.0 additions
    "commissioning_tasks",
    "commissioning_items",
    "commissioning_history",
    "acceptances",
    # v0.7.0 additions
    "equipment_models",
    "locations",
    # v0.9.0 additions
    "contracts",
    "contract_versions",
    "contract_changes",
    "payment_plans",
    "payment_receipts",
    "cost_categories",
    "project_cost_records",
    "cost_record_history",
)

# v0.10.0 additions (tables with tenant_id and RLS)
V010_TENANT_TABLES = (
    "business_partners",
    "project_budgets", "project_budget_versions", "project_budget_items",
    "project_budget_adjustments", "project_budget_adjustment_items",
    "project_budget_approvals",
    "cost_commitments", "cost_commitment_history", "cost_entries",
    "cost_reconciliation_runs", "cost_reconciliation_issues",
    "purchase_requests", "purchase_request_items", "purchase_orders",
    "purchase_order_items", "purchase_order_changes", "purchase_receipts",
    "purchase_receipt_items", "purchase_returns",
    "subcontracts", "subcontract_items", "subcontract_changes",
    "subcontract_measurements", "subcontract_measurement_items",
    "subcontract_settlements", "subcontract_settlement_items",
    "material_categories", "material_units", "materials", "warehouses",
    "material_stock_balances", "material_stock_transactions",
    "material_receipts", "material_issues", "material_issue_items",
    "material_returns", "material_return_items", "material_adjustments",
    "labor_teams", "labor_contracts", "labor_contract_items",
    "labor_contract_changes", "labor_work_records", "labor_measurements",
    "labor_measurement_items", "labor_settlements", "labor_settlement_items",
    "accounts_payable", "payable_items", "payment_applications",
    "payment_application_items", "supplier_payments", "supplier_payment_items",
    "payment_reversals", "payment_reversal_items",
    # v0.11.0 alert tables
    "business_alert_rules", "business_alert_instances", "business_alert_events",
)

# ``sessions.tenant_id`` must stay mutable: an explicit tenant switch repoints
# the caller's existing session to the verified target tenant.
TENANT_IMMUTABLE_TABLES = tuple(t for t in (*TENANT_TABLES, *V010_TENANT_TABLES) if t != "sessions")


def test_every_tenant_table_has_forced_rls_and_policy(admin_engine):
    with admin_engine.connect() as connection:
        for table in (*TENANT_TABLES, *V010_TENANT_TABLES):
            row = connection.execute(
                text(
                    "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                    "WHERE relname = :table"
                ),
                {"table": table},
            ).one()
            assert row[0] is True
            assert row[1] is True

            policy = connection.execute(
                text(
                    "SELECT qual, with_check FROM pg_policies "
                    "WHERE schemaname = 'public' AND tablename = :table "
                    "AND policyname = :policy"
                ),
                {"table": table, "policy": f"p_{table}_tenant_isolation"},
            ).one_or_none()
            assert policy is not None, table
            assert "app_current_tenant()" in policy[0]
            assert "app_current_tenant()" in policy[1]


def test_tenants_and_membership_bootstrap_policies(admin_engine):
    with admin_engine.connect() as connection:
        tenants_policy = connection.execute(
            text(
                "SELECT qual FROM pg_policies WHERE tablename = 'tenants' "
                "AND policyname = 'p_tenants_tenant_isolation'"
            )
        ).scalar_one()
        assert "app_current_tenant()" in tenants_policy
        assert "app_user_tenant_ids" in tenants_policy

        self_lookup = connection.execute(
            text(
                "SELECT qual FROM pg_policies WHERE tablename = 'tenant_memberships' "
                "AND policyname = 'p_tenant_memberships_self_lookup'"
            )
        ).scalar_one()
        assert "app.user_id" in self_lookup


def test_tenant_immutability_and_audit_triggers(admin_engine):
    with admin_engine.connect() as connection:
        immutable = connection.execute(
            text(
                "SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
                "WHERE NOT t.tgisinternal AND t.tgname LIKE '%_tenant_immutable'"
            )
        ).scalar_one()
        assert immutable == len(TENANT_IMMUTABLE_TABLES)

        audit_trigger = connection.execute(
            text(
                "SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
                "WHERE c.relname = 'audit_events' AND t.tgname = 'trg_audit_append_only'"
            )
        ).scalar_one()
        assert audit_trigger == 1


def test_composite_project_foreign_key(admin_engine):
    with admin_engine.connect() as connection:
        definition = connection.execute(
            text(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conname = 'fk_project_memberships_project_tenant'"
            )
        ).scalar_one_or_none()
        assert definition is not None
        assert "FOREIGN KEY (project_id, tenant_id)" in definition
        assert "projects(id, tenant_id)" in definition


def test_runtime_grants_and_audit_append_only(admin_engine, runtime_engine):
    with admin_engine.connect() as connection:
        grants = connection.execute(
            text(
                "SELECT has_table_privilege('app_runtime','audit_events','SELECT'), "
                "has_table_privilege('app_runtime','audit_events','INSERT'), "
                "has_table_privilege('app_runtime','audit_events','UPDATE'), "
                "has_table_privilege('app_runtime','audit_events','DELETE'), "
                "has_table_privilege('app_runtime','projects','SELECT'), "
                "has_table_privilege('app_runtime','projects','INSERT')"
            )
        ).one()
        assert grants[0] is True
        assert grants[1] is True
        assert grants[2] is False
        assert grants[3] is False
        assert grants[4] is True
        assert grants[5] is True

        role = connection.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'app_runtime'")
        ).one()
        assert role[0] is False
        assert role[1] is False

        for operator in ("backup_operator", "restore_operator", "migration_owner"):
            assert connection.execute(
                text("SELECT count(*) FROM pg_roles WHERE rolname = :name"),
                {"name": operator},
            ).scalar_one() == 1

    with runtime_engine.connect() as connection:
        assert connection.execute(text("SELECT current_user")).scalar_one() == "app_runtime"
