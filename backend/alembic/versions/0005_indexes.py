"""indexes

Revision ID: 0005_indexes
Revises: 0004_audit_append_only
Create Date: 2026-12-12
"""

from __future__ import annotations

from alembic import op

revision = "0005_indexes"
down_revision = "0004_audit_append_only"
branch_labels = None
depends_on = None

TENANT_TABLES = (
    "tenant_memberships",
    "sessions",
    "organizations",
    "projects",
    "project_memberships",
    "roles",
    "audit_events",
    "file_objects",
)

EXTRA_INDEXES = (
    ("ix_projects_tenant_status", "CREATE INDEX IF NOT EXISTS ix_projects_tenant_status "
     "ON projects (tenant_id, status) WHERE deleted_at IS NULL"),
    ("ix_organizations_tenant_parent", "CREATE INDEX IF NOT EXISTS ix_organizations_tenant_parent "
     "ON organizations (tenant_id, parent_id) WHERE deleted_at IS NULL"),
    ("ix_memberships_tenant_user", "CREATE INDEX IF NOT EXISTS ix_memberships_tenant_user "
     "ON tenant_memberships (tenant_id, user_id)"),
    ("ix_sessions_tenant_user", "CREATE INDEX IF NOT EXISTS ix_sessions_tenant_user "
     "ON sessions (tenant_id, user_id)"),
    ("ix_project_memberships_tenant_user",
     "CREATE INDEX IF NOT EXISTS ix_project_memberships_tenant_user "
     "ON project_memberships (tenant_id, user_id)"),
    ("ix_file_objects_tenant_project", "CREATE INDEX IF NOT EXISTS ix_file_objects_tenant_project "
     "ON file_objects (tenant_id, project_id) WHERE deleted_at IS NULL"),
)


def upgrade() -> None:
    for table in TENANT_TABLES:
        op.execute(
            f"CREATE INDEX IF NOT EXISTS ix_{table}_tenant_id ON {table} (tenant_id, id)"
        )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_audit_events_tenant_occurred "
        "ON audit_events (tenant_id, occurred_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_role_permissions_permission "
        "ON role_permissions (permission_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_membership_roles_role ON membership_roles (role_id)"
    )
    for _name, statement in EXTRA_INDEXES:
        op.execute(statement)


def downgrade() -> None:
    for _name, statement in EXTRA_INDEXES:
        index_name = statement.split("IF NOT EXISTS ")[1].split(" ")[0]
        op.execute(f"DROP INDEX IF EXISTS {index_name}")
    op.execute("DROP INDEX IF EXISTS ix_membership_roles_role")
    op.execute("DROP INDEX IF EXISTS ix_role_permissions_permission")
    op.execute("DROP INDEX IF EXISTS ix_audit_events_tenant_occurred")
    for table in TENANT_TABLES:
        op.execute(f"DROP INDEX IF EXISTS ix_{table}_tenant_id")
