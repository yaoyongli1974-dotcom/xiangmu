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

# ``sessions.tenant_id`` must stay mutable: an explicit tenant switch repoints
# the caller's existing session to the verified target tenant.
TENANT_IMMUTABLE_TABLES = tuple(t for t in TENANT_TABLES if t != "sessions")


def test_every_tenant_table_has_forced_rls_and_policy(admin_engine):
    with admin_engine.connect() as connection:
        for table in TENANT_TABLES:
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
