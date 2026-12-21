"""v0.11.1 hardening of the business alert scheduler SECURITY DEFINER helper.

Revision ID: 0025_v0111_alert_sched_sec
Revises: 0024_v0111_alert_scheduler

0024 introduced ``app_list_active_tenants()`` with a fixed but schema-relative
search_path (``public, pg_temp``) and unqualified ``tenants`` reference.  This
revision keeps the function's narrow contract unchanged (active, non-deleted
tenant id/code only) while:

* pinning ``search_path`` to ``pg_catalog``;
* schema-qualifying the business table (``public.tenants``);
* making the function owned by ``migration_owner`` explicitly, matching the
  owner-only ``p_tenants_scheduler_lookup`` RLS policy;
* re-asserting the least-privilege EXECUTE grants (no PUBLIC, app_runtime only).

No business table, RLS policy or application role attribute is changed.
"""

from __future__ import annotations

from alembic import op

revision = "0025_v0111_alert_sched_sec"
down_revision = "0024_v0111_alert_scheduler"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.app_list_active_tenants()
        RETURNS TABLE(tenant_id uuid, tenant_code text)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog AS $$
            SELECT t.id, t.code
            FROM public.tenants t
            WHERE t.deleted_at IS NULL AND t.status = 'active'
            ORDER BY t.code
        $$;
        """
    )
    op.execute("ALTER FUNCTION public.app_list_active_tenants() OWNER TO migration_owner")
    # The definer function runs as migration_owner; make the narrow SELECT
    # privilege explicit so the contract holds even when table ownership was
    # established by a different bootstrap role (e.g. test / restore drills).
    op.execute("GRANT SELECT ON public.tenants TO migration_owner")
    op.execute("REVOKE ALL ON FUNCTION public.app_list_active_tenants() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.app_list_active_tenants() TO app_runtime")


def downgrade() -> None:
    # Restore the exact 0024 definition (still revoking PUBLIC and granting only
    # app_runtime).  Owner remains migration_owner, so the owner-only tenant
    # lookup policy continues to match the definer function.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.app_list_active_tenants()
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
    op.execute("ALTER FUNCTION public.app_list_active_tenants() OWNER TO migration_owner")
    # The definer function runs as migration_owner; make the narrow SELECT
    # privilege explicit so the contract holds even when table ownership was
    # established by a different bootstrap role (e.g. test / restore drills).
    op.execute("GRANT SELECT ON public.tenants TO migration_owner")
    op.execute("REVOKE ALL ON FUNCTION public.app_list_active_tenants() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.app_list_active_tenants() TO app_runtime")
