"""RLS policies, tenant immutability triggers and runtime grants

Revision ID: 0003_rls_policies_and_triggers
Revises: 0002_core_tables
Create Date: 2026-12-12
"""

from __future__ import annotations

from alembic import op

revision = "0003_rls_policies_and_triggers"
down_revision = "0002_core_tables"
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


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_current_tenant() RETURNS uuid
        LANGUAGE sql STABLE AS $$
            SELECT nullif(current_setting('app.tenant_id', true), '')::uuid
        $$;
        """
    )
    # SECURITY DEFINER helper used only to let an authenticated user discover
    # the tenants they belong to (auth bootstrap). It returns ids only.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_user_tenant_ids(p_user uuid)
        RETURNS SETOF uuid
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = public, pg_temp AS $$
            SELECT tenant_id
            FROM tenant_memberships
            WHERE user_id = p_user AND status = 'active'
        $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION forbid_tenant_id_change() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id THEN
                RAISE EXCEPTION 'tenant_id is immutable on table %', TG_TABLE_NAME
                    USING ERRCODE = '42501';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )

    op.execute(
        """
        DO $$
        DECLARE t text;
        BEGIN
            FOREACH t IN ARRAY ARRAY[
                'tenant_memberships','sessions','organizations','projects',
                'project_memberships','roles','audit_events','file_objects'
            ] LOOP
                EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
                EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
                EXECUTE format('DROP POLICY IF EXISTS p_%s_tenant_isolation ON %I', t, t);
                EXECUTE format(
                    'CREATE POLICY p_%s_tenant_isolation ON %I '
                    'USING (tenant_id = app_current_tenant()) '
                    'WITH CHECK (tenant_id = app_current_tenant())',
                    t, t
                );
            END LOOP;
        END $$;
        """
    )

    # Tenant self access plus discovery of the caller's own tenants.
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenants FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS p_tenants_tenant_isolation ON tenants")
    op.execute(
        """
        CREATE POLICY p_tenants_tenant_isolation ON tenants
        USING (
            id = app_current_tenant()
            OR id IN (SELECT app_user_tenant_ids(nullif(current_setting('app.user_id', true), '')::uuid))
        )
        WITH CHECK (id = app_current_tenant())
        """
    )

    # Membership bootstrap: a verified user id may read their own memberships
    # before a tenant has been selected (login tenant picker).
    op.execute("DROP POLICY IF EXISTS p_tenant_memberships_self_lookup ON tenant_memberships")
    op.execute(
        """
        CREATE POLICY p_tenant_memberships_self_lookup ON tenant_memberships
        FOR SELECT
        USING (user_id = nullif(current_setting('app.user_id', true), '')::uuid)
        """
    )

    # Session bootstrap / rotation: a verified user id (set only after JWT
    # verification in the auth dependency) may read and repoint *their own*
    # session rows. This is required for explicit tenant switching; it is scoped
    # strictly to ``user_id = app.user_id`` so it cannot expose other users'
    # sessions, and WITH CHECK keeps the target row owned by the same user.
    op.execute("DROP POLICY IF EXISTS p_sessions_self_manage ON sessions")
    op.execute(
        """
        CREATE POLICY p_sessions_self_manage ON sessions
        FOR ALL
        USING (user_id = nullif(current_setting('app.user_id', true), '')::uuid)
        WITH CHECK (user_id = nullif(current_setting('app.user_id', true), '')::uuid)
        """
    )

    op.execute(
        """
        DO $$
        DECLARE t text;
        BEGIN
            -- ``sessions`` is intentionally excluded: an explicit tenant switch
            -- repoints the existing session row to the target tenant after
            -- membership verification, so tenant_id must stay mutable there.
            FOREACH t IN ARRAY ARRAY[
                'tenant_memberships','organizations','projects',
                'project_memberships','roles','audit_events','file_objects'
            ] LOOP
                EXECUTE format('DROP TRIGGER IF EXISTS trg_%s_tenant_immutable ON %I', t, t);
                EXECUTE format(
                    'CREATE TRIGGER trg_%s_tenant_immutable BEFORE UPDATE ON %I '
                    'FOR EACH ROW EXECUTE FUNCTION forbid_tenant_id_change()',
                    t, t
                );
            END LOOP;
        END $$;
        """
    )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_runtime"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_runtime")
    op.execute("GRANT EXECUTE ON FUNCTION app_user_tenant_ids(uuid) TO app_runtime")
    op.execute("GRANT SELECT ON ALL TABLES IN SCHEMA public TO backup_operator")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO restore_operator"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO restore_operator")


def downgrade() -> None:
    for table in TENANT_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_tenant_immutable ON {table}")
        op.execute(f"DROP POLICY IF EXISTS p_{table}_tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP TRIGGER IF EXISTS trg_tenants_tenant_immutable ON tenants")
    op.execute("DROP POLICY IF EXISTS p_tenants_tenant_isolation ON tenants")
    op.execute("ALTER TABLE tenants NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenants DISABLE ROW LEVEL SECURITY")
    op.execute(
        "DROP POLICY IF EXISTS p_tenant_memberships_self_lookup ON tenant_memberships"
    )
    op.execute("DROP POLICY IF EXISTS p_sessions_self_manage ON sessions")
    op.execute("DROP FUNCTION IF EXISTS forbid_tenant_id_change()")
    op.execute("DROP FUNCTION IF EXISTS app_user_tenant_ids(uuid)")
    op.execute("DROP FUNCTION IF EXISTS app_current_tenant()")
