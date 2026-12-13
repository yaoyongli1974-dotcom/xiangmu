"""v0.3.0 engineering systems, equipment, points, bindings and construction records

Revision ID: 0009_v030_engineering_equipment
Revises: 0008_v020_core_business
Create Date: 2026-12-13

Adds the v0.3.0 weak-current specialty data foundation:
- engineering: ``engineering_systems`` (configurable per-project tree)
- equipment: ``equipment`` (equipment/material ledger)
- equipment points: ``location_points`` (installation points)
- bindings: ``equipment_point_bindings`` (equipment <-> point relation)
- construction records: ``construction_records`` (installation/test records)

Every new tenant-scoped table is wired into RLS (FORCE ROW LEVEL SECURITY,
tenant isolation policy, tenant immutable trigger) and granted to app_runtime /
backup_operator / restore_operator. The permission catalog and builtin-role
grants are extended idempotently. No existing data is lost.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009_v030_engineering_equipment"
down_revision = "0008_v020_core_business"
branch_labels = None
depends_on = None

UUID = sa.dialects.postgresql.UUID(as_uuid=True)
NOW = sa.text("now()")
UUID_DEFAULT = sa.text("gen_random_uuid()")

TENANT_TABLES = (
    "engineering_systems",
    "equipment",
    "location_points",
    "equipment_point_bindings",
    "construction_records",
)

NEW_PERMISSIONS = (
    ("engineering.system.read", "Read engineering systems", "View the engineering system tree of a project"),
    ("engineering.system.manage", "Manage engineering systems", "Create, update and delete engineering system nodes"),
    ("equipment.read", "Read equipment", "View the equipment ledger"),
    ("equipment.manage", "Manage equipment", "Create and update equipment records"),
    ("equipment.import", "Import equipment", "Bulk import equipment records"),
    ("equipment.point.read", "Read points", "View location points and bindings"),
    ("equipment.point.manage", "Manage points", "Create and update location points and bindings"),
    ("equipment.point.import", "Import points", "Bulk import location points"),
    ("construction.record.read", "Read construction records", "View construction records"),
    ("construction.record.manage", "Manage construction records", "Create and update construction records"),
)

ALL_NEW_CODES = [code for code, _, _ in NEW_PERMISSIONS]

PM_CODES = [
    "engineering.system.read",
    "engineering.system.manage",
    "equipment.read",
    "equipment.manage",
    "equipment.import",
    "equipment.point.read",
    "equipment.point.manage",
    "equipment.point.import",
    "construction.record.read",
    "construction.record.manage",
]


def _array(codes: list[str]) -> str:
    return "ARRAY[" + ",".join("'" + code + "'" for code in codes) + "]"


def _apply_rls() -> None:
    tables_literal = ",".join("'" + t + "'" for t in TENANT_TABLES)
    op.execute(
        f"""
        DO $$
        DECLARE t text;
        BEGIN
            FOREACH t IN ARRAY ARRAY[{tables_literal}] LOOP
                EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
                EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
                EXECUTE format('DROP POLICY IF EXISTS p_%s_tenant_isolation ON %I', t, t);
                EXECUTE format(
                    'CREATE POLICY p_%s_tenant_isolation ON %I '
                    'USING (tenant_id = app_current_tenant()) '
                    'WITH CHECK (tenant_id = app_current_tenant())',
                    t, t
                );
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


def _grants() -> None:
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_runtime"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_runtime")
    op.execute("GRANT SELECT ON ALL TABLES IN SCHEMA public TO backup_operator")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO restore_operator"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO restore_operator")
    # Preserve the append-only audit_events invariant against the broad grant above.
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM app_runtime")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM restore_operator")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM backup_operator")
    op.execute("GRANT SELECT, INSERT ON audit_events TO app_runtime")


def _seed_permissions() -> None:
    op.execute(
        f"""
        INSERT INTO permissions (id, code, name, description)
        VALUES {",".join(
            f"(gen_random_uuid(),'{code}','{name}','{description}')"
            for code, name, description in NEW_PERMISSIONS
        )}
        ON CONFLICT (code) DO UPDATE
          SET name = EXCLUDED.name, description = EXCLUDED.description
        """
    )
    op.execute(
        """
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id
        FROM roles r
        JOIN permissions p ON p.code = ANY("""
        + _array(ALL_NEW_CODES)
        + """)
        WHERE r.is_builtin = true AND r.code IN ('tenant_owner','tenant_admin')
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id
        FROM roles r
        JOIN permissions p ON p.code = ANY("""
        + _array(PM_CODES)
        + """)
        WHERE r.is_builtin = true AND r.code = 'project_manager'
        ON CONFLICT DO NOTHING
        """
    )


def upgrade() -> None:
    # --- engineering system tree ----------------------------------------------
    op.create_table(
        "engineering_systems",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False, index=True),
        sa.Column("parent_id", UUID, nullable=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("category", sa.String(64), nullable=True),
        sa.Column("path", sa.String(1000), nullable=False),
        sa.Column("sort_no", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("description", sa.String(1000), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"],
            name="fk_engineering_systems_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["parent_id", "tenant_id"], ["engineering_systems.id", "engineering_systems.tenant_id"],
            name="fk_engineering_systems_parent_tenant",
        ),
        sa.UniqueConstraint("tenant_id", "project_id", "path", name="uq_engineering_systems_proj_path"),
        sa.UniqueConstraint("tenant_id", "project_id", "code", name="uq_engineering_systems_proj_code"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_engineering_systems_id_tenant"),
    )

    # --- equipment ledger -----------------------------------------------------
    op.create_table(
        "equipment",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False, index=True),
        sa.Column("system_id", UUID, nullable=True, index=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("category", sa.String(32), nullable=False, server_default="equipment"),
        sa.Column("spec", sa.String(200), nullable=True),
        sa.Column("model", sa.String(200), nullable=True),
        sa.Column("brand", sa.String(200), nullable=True),
        sa.Column("unit", sa.String(32), nullable=True),
        sa.Column("quantity", sa.Numeric(18, 3), nullable=False, server_default="0"),
        sa.Column("status", sa.String(32), nullable=False, server_default="planned"),
        sa.Column("remark", sa.String(1000), nullable=True),
        sa.Column("creator_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"],
            name="fk_equipment_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["system_id", "tenant_id"], ["engineering_systems.id", "engineering_systems.tenant_id"],
            name="fk_equipment_system_tenant",
        ),
        sa.CheckConstraint("quantity >= 0", name="equipment_quantity_non_negative"),
        sa.UniqueConstraint("tenant_id", "project_id", "code", name="uq_equipment_proj_code"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_equipment_id_tenant"),
    )

    # --- location points ------------------------------------------------------
    op.create_table(
        "location_points",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False, index=True),
        sa.Column("system_id", UUID, nullable=True, index=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("floor", sa.String(64), nullable=True),
        sa.Column("area", sa.String(64), nullable=True),
        sa.Column("room", sa.String(64), nullable=True),
        sa.Column("location", sa.String(200), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="open"),
        sa.Column("remark", sa.String(1000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"],
            name="fk_location_points_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["system_id", "tenant_id"], ["engineering_systems.id", "engineering_systems.tenant_id"],
            name="fk_location_points_system_tenant",
        ),
        sa.UniqueConstraint("tenant_id", "project_id", "code", name="uq_location_points_proj_code"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_location_points_id_tenant"),
    )

    # --- equipment point bindings --------------------------------------------
    op.create_table(
        "equipment_point_bindings",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("equipment_id", UUID, nullable=False, index=True),
        sa.Column("point_id", UUID, nullable=False, index=True),
        sa.Column("quantity", sa.Numeric(18, 3), nullable=False, server_default="1"),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["equipment_id", "tenant_id"], ["equipment.id", "equipment.tenant_id"],
            name="fk_equipment_point_bindings_equipment_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["point_id", "tenant_id"], ["location_points.id", "location_points.tenant_id"],
            name="fk_equipment_point_bindings_point_tenant",
        ),
        sa.CheckConstraint("quantity >= 0", name="equipment_point_bindings_quantity_non_negative"),
        sa.UniqueConstraint("equipment_id", "point_id", name="uq_ep_bindings_equip_point"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_equipment_point_bindings_id_tenant"),
    )

    # --- construction records -------------------------------------------------
    op.create_table(
        "construction_records",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False, index=True),
        sa.Column("point_id", UUID, nullable=True, index=True),
        sa.Column("equipment_id", UUID, nullable=True, index=True),
        sa.Column("task_id", UUID, nullable=True, index=True),
        sa.Column("record_type", sa.String(32), nullable=False, server_default="install"),
        sa.Column("content", sa.String(2000), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(32), nullable=False, server_default="recorded"),
        sa.Column("recorded_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"],
            name="fk_construction_records_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["point_id", "tenant_id"], ["location_points.id", "location_points.tenant_id"],
            name="fk_construction_records_point_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["equipment_id", "tenant_id"], ["equipment.id", "equipment.tenant_id"],
            name="fk_construction_records_equipment_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["task_id", "tenant_id"], ["project_tasks.id", "project_tasks.tenant_id"],
            name="fk_construction_records_task_tenant",
        ),
        sa.CheckConstraint(
            "progress >= 0 AND progress <= 100", name="construction_records_progress_range"
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_construction_records_id_tenant"),
    )

    _apply_rls()
    _grants()
    _seed_permissions()


def downgrade() -> None:
    for table in reversed(TENANT_TABLES):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_tenant_immutable ON {table}")
        op.execute(f"DROP POLICY IF EXISTS p_{table}_tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    tables_in_order = [
        "construction_records",
        "equipment_point_bindings",
        "location_points",
        "equipment",
        "engineering_systems",
    ]
    for table in tables_in_order:
        op.drop_table(table)

    op.execute(
        "DELETE FROM role_permissions WHERE permission_id IN "
        "(SELECT id FROM permissions WHERE code = ANY(" + _array(ALL_NEW_CODES) + "))"
    )
    op.execute(
        "DELETE FROM permissions WHERE code = ANY(" + _array(ALL_NEW_CODES) + ")"
    )
