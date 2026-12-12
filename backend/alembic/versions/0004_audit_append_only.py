"""audit append-only enforcement

Revision ID: 0004_audit_append_only
Revises: 0003_rls_policies_and_triggers
Create Date: 2026-12-12
"""

from __future__ import annotations

from alembic import op

revision = "0004_audit_append_only"
down_revision = "0003_rls_policies_and_triggers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION forbid_audit_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_events is append-only'
                USING ERRCODE = '42501';
        END;
        $$;
        """
    )
    op.execute("DROP TRIGGER IF EXISTS trg_audit_append_only ON audit_events")
    op.execute(
        "CREATE TRIGGER trg_audit_append_only "
        "BEFORE UPDATE OR DELETE ON audit_events "
        "FOR EACH ROW EXECUTE FUNCTION forbid_audit_mutation()"
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM app_runtime")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM restore_operator")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM backup_operator")
    op.execute("GRANT SELECT, INSERT ON audit_events TO app_runtime")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_audit_append_only ON audit_events")
    op.execute("DROP FUNCTION IF EXISTS forbid_audit_mutation()")
    op.execute(
        "GRANT UPDATE, DELETE ON audit_events TO app_runtime"
    )
