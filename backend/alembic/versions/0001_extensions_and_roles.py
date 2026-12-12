"""extensions and database roles

Revision ID: 0001_extensions_and_roles
Revises:
Create Date: 2026-12-12

Cluster roles are provisioned by the deployment layer (deploy/postgres/init), not
by schema migrations: CREATE/ALTER ROLE requires SUPERUSER on PostgreSQL 17,
which migration_owner must not have. This revision therefore only:
  * creates the trusted extensions,
  * asserts the four roles exist with the mandated attributes (fails fast instead
    of silently continuing with a wrongly configured runtime), and
  * grants schema/database privileges to those pre-existing roles.
"""

from __future__ import annotations

from alembic import op

revision = "0001_extensions_and_roles"
down_revision = None
branch_labels = None
depends_on = None

# name, must_be_super, must_bypass_rls, must_createdb
REQUIRED_ROLES = (
    ("migration_owner", False, False, False),
    ("app_runtime", False, False, False),
    ("backup_operator", False, True, False),
    ("restore_operator", False, False, True),
)

ASSERT_ROLES = "\n".join(
    f"""
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
     WHERE rolname = '{name}'
       AND rolsuper = {str(super_).lower()}
       AND rolbypassrls = {str(bypass).lower()}
       AND rolcreatedb = {str(createdb).lower()}
  ) THEN
    RAISE EXCEPTION
      'role {name} missing or misconfigured: expected superuser={str(super_).lower()} '
      'bypassrls={str(bypass).lower()} createdb={str(createdb).lower()}';
  END IF;"""
    for name, super_, bypass, createdb in REQUIRED_ROLES
)

ROLE_ASSERTION = f"""
DO $$
BEGIN
{ASSERT_ROLES}
END $$;
"""


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute(ROLE_ASSERTION)
    op.execute(
        """
        DO $$
        BEGIN
          EXECUTE format(
            'GRANT CONNECT ON DATABASE %I TO migration_owner, app_runtime, backup_operator, restore_operator',
            current_database()
          );
        END $$;
        """
    )
    op.execute("GRANT USAGE ON SCHEMA public TO app_runtime, backup_operator, restore_operator")
    # Only the migration owner may create DDL objects in the application schema.
    op.execute("GRANT USAGE, CREATE ON SCHEMA public TO migration_owner")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_runtime"
    )
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT USAGE, SELECT ON SEQUENCES TO app_runtime"
    )
    # backup_operator keeps BYPASSRLS (asserted above) and only needs read access;
    # it is set up by the deployment initialiser, not by this schema migration.
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT SELECT ON TABLES TO backup_operator"
    )
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT USAGE, SELECT ON SEQUENCES TO backup_operator"
    )


def downgrade() -> None:
    # Extensions are cluster-scoped and may be shared with other databases in the
    # same cluster; do not drop them implicitly. Migrate down to the previous
    # schema revision; roles and extensions are managed by the deployment layer.
    pass
