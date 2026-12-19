"""v0.11.1 controlled scheduler entry for business alert scanning.

Revision ID: 0024_v0111_alert_scheduler
Revises: 0023_v011_change_effective_at

Adds a narrow SECURITY DEFINER function that lets the non-owner runtime role
list *only* active tenant ids/codes for the background alert scanner. Business
tables remain under FORCE RLS; the tenant table keeps its tenant-isolation
policy and gains a SELECT policy scoped to the function owner (migration_owner)
so the definer function can read the tenant list without a BYPASSRLS role.
"""
from __future__ import annotations

from alembic import op

revision = "0024_v0111_alert_scheduler"
down_revision = "0023_v011_change_effective_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Narrow SELECT policy: only the migration owner (the SECURITY DEFINER
    # function owner) may read the tenant table without a tenant context.
    op.execute("DROP POLICY IF EXISTS p_tenants_scheduler_lookup ON tenants")
    op.execute(
        """
        CREATE POLICY p_tenants_scheduler_lookup ON tenants
        FOR SELECT
        USING (current_user = 'migration_owner')
        """
    )
    # Minimal scheduler metadata: active tenant ids and codes only.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_list_active_tenants()
        RETURNS TABLE(tenant_id uuid, tenant_code text)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = public, pg_temp AS $$
            SELECT id, code
            FROM tenants
            WHERE deleted_at IS NULL AND status = 'active'
            ORDER BY code
        $$;
        """
    )
    op.execute("REVOKE ALL ON FUNCTION app_list_active_tenants() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION app_list_active_tenants() TO app_runtime")


def downgrade() -> None:
    op.execute("REVOKE EXECUTE ON FUNCTION app_list_active_tenants() FROM app_runtime")
    op.execute("DROP FUNCTION IF EXISTS app_list_active_tenants()")
    op.execute("DROP POLICY IF EXISTS p_tenants_scheduler_lookup ON tenants")
