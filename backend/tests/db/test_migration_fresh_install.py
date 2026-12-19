"""DB: alembic upgrade head on a brand-new empty database."""

from __future__ import annotations

import uuid

import pytest
from conftest import ADMIN_MAINT_URL, make_alembic_config
from sqlalchemy import create_engine, text

from alembic import command

pytestmark = pytest.mark.db

HEAD = "0023_v011_change_effective_at"


@pytest.fixture
def empty_database():
    name = f"xiangmu_mig_fresh_{uuid.uuid4().hex[:10]}"
    admin = create_engine(ADMIN_MAINT_URL, isolation_level="AUTOCOMMIT", future=True)
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    url = ADMIN_MAINT_URL.rsplit("/", 1)[0] + f"/{name}"
    try:
        yield name, url
    finally:
        with admin.connect() as connection:
            connection.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :name AND pid <> pg_backend_pid()"
                ),
                {"name": name},
            )
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        admin.dispose()


def test_fresh_install_upgrade_head(empty_database):
    name, url = empty_database
    command.upgrade(make_alembic_config(url), "head")

    engine = create_engine(url, future=True)
    with engine.connect() as connection:
        version = connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
        assert version == HEAD

        tables = {
            row[0]
            for row in connection.execute(
                text(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                )
            ).all()
        }
        assert {
            "tenants",
            "users",
            "tenant_memberships",
            "organizations",
            "projects",
            "project_memberships",
            "roles",
            "permissions",
            "role_permissions",
            "membership_roles",
            "audit_events",
            "file_objects",
            "sessions",
            # v0.2.0 business tables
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
            # v0.3.0 engineering/equipment tables
            "engineering_systems",
            "equipment",
            "location_points",
            "equipment_point_bindings",
            "construction_records",
            # v0.4.0 quality loop / evidence tables
            "issue_rectifications",
            "issue_reinspections",
            "entity_attachments",
            # v0.5.0 wbs / quantity / gc tables
            "wbs_nodes",
            "wbs_node_history",
            "quantity_items",
            "quantity_revisions",
            "quantity_progress_entries",
            "quantity_progress_history",
            "task_quantity_links",
            "file_gc_jobs",
            # v0.6.0 commissioning / acceptance tables
            "commissioning_tasks",
            "commissioning_items",
            "commissioning_history",
            "acceptances",
            # v0.7.0 master data tables
            "equipment_models",
            "locations",
            # v0.11.0 alert tables
            "business_alert_rules",
            "business_alert_instances",
            "business_alert_events",
        } <= tables

        permission_count = connection.execute(
            text("SELECT count(*) FROM permissions")
        ).scalar_one()
        assert permission_count == 114

        policy_tables = {
            row[0]
            for row in connection.execute(
                text("SELECT DISTINCT tablename FROM pg_policies WHERE schemaname = 'public'")
            ).all()
        }
        assert {
            "tenants",
            "projects",
            "organizations",
            "tenant_memberships",
            "project_memberships",
            "roles",
            "audit_events",
            "file_objects",
            "sessions",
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
            # v0.3.0 engineering/equipment tables
            "engineering_systems",
            "equipment",
            "location_points",
            "equipment_point_bindings",
            "construction_records",
            # v0.4.0 quality loop / evidence tables
            "issue_rectifications",
            "issue_reinspections",
            "entity_attachments",
            # v0.6.0 commissioning / acceptance tables
            "commissioning_tasks",
            "commissioning_items",
            "commissioning_history",
            "acceptances",
            # v0.7.0 master data tables
            "equipment_models",
            "locations",
            # v0.11.0 alert tables
            "business_alert_rules",
            "business_alert_instances",
            "business_alert_events",
        } <= policy_tables

        trigger_names = {
            row[0]
            for row in connection.execute(
                text(
                    "SELECT tgname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
                    "WHERE NOT t.tgisinternal"
                )
            ).all()
        }
        assert "trg_audit_append_only" in trigger_names

        assert connection.execute(
            text("SELECT has_schema_privilege('app_runtime', 'public', 'USAGE')")
        ).scalar_one() is True
        assert connection.execute(
            text("SELECT has_schema_privilege('app_runtime', 'public', 'CREATE')")
        ).scalar_one() is False
    engine.dispose()
