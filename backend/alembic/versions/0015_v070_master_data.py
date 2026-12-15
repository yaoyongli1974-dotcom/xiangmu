"""v0.7.0 equipment model catalogue and project location tree

Revision ID: 0015_v070_master_data
Revises: 0014_v060_commissioning
Create Date: 2026-12-16

Adds the two v0.7.0 master-data structures deferred from v0.6.0
(GAP-060-002 equipment model definitions, GAP-060-003 location hierarchy):

- ``equipment_models`` — project-scoped *definition* of a product
  (manufacturer / model code / spec / interfaces / capabilities / spec
  version), distinct from the on-site ``equipment`` instances that reference
  it through the new nullable ``equipment.model_id``.
- ``locations`` — project-scoped materialised-path tree (building / floor /
  area / room / equipment room / outdoor) that ``location_points.location_id``
  references; the legacy free-text ``floor``/``area``/``room``/``location``
  columns on ``location_points`` are kept for compatibility.

Both new tables are tenant-scoped: ENABLE + FORCE ROW LEVEL SECURITY, the
standard tenant-isolation policy, the tenant-immutable trigger and the usual
app_runtime / backup_operator / restore_operator grants. Both new foreign
keys are composite ``(child, project_id, tenant_id)`` so a cross-project or
cross-tenant reference is rejected by the database itself.

Scope note: both structures are *project*-scoped master data (like
``engineering_systems`` and ``wbs_nodes``) so that project-scoped builtin
roles introduced in v0.7.0 can manage them through ``project_access``. A
tenant-wide shared model catalogue is deliberately not introduced here —
see ADR-022.

No existing row is modified beyond adding two nullable columns; downgrade
drops only what this revision adds.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0015_v070_master_data"
down_revision = "0014_v060_commissioning"
branch_labels = None
depends_on = None

UUID = sa.dialects.postgresql.UUID(as_uuid=True)
NOW = sa.text("now()")
UUID_DEFAULT = sa.text("gen_random_uuid()")

NEW_TABLES = ("equipment_models", "locations")

NEW_PERMISSIONS = (
    (
        "equipment.model.read",
        "Read equipment models",
        "View the equipment model catalogue of a project",
    ),
    (
        "equipment.model.manage",
        "Manage equipment models",
        "Create, update and archive equipment model definitions",
    ),
    ("location.read", "Read locations", "View the project location tree"),
    (
        "location.manage",
        "Manage locations",
        "Create, update and archive location nodes",
    ),
)

ALL_NEW_CODES = [code for code, _, _ in NEW_PERMISSIONS]

LOCATION_TYPES = ("building", "floor", "area", "room", "equipment_room", "outdoor", "other")


def _array(codes) -> str:
    return "ARRAY[" + ",".join("'" + c + "'" for c in codes) + "]"


def _apply_rls_and_grants(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"DROP POLICY IF EXISTS p_{table}_tenant_isolation ON {table}")
    op.execute(
        f"CREATE POLICY p_{table}_tenant_isolation ON {table} "
        "USING (tenant_id = app_current_tenant()) "
        "WITH CHECK (tenant_id = app_current_tenant())"
    )
    op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_tenant_immutable ON {table}")
    op.execute(
        f"CREATE TRIGGER trg_{table}_tenant_immutable BEFORE UPDATE ON {table} "
        "FOR EACH ROW EXECUTE FUNCTION forbid_tenant_id_change()"
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO app_runtime")
    op.execute(f"GRANT SELECT ON {table} TO backup_operator")


def _seed_permissions() -> None:
    op.execute(
        "INSERT INTO permissions (id, code, name, description) VALUES "
        + ",".join(
            f"(gen_random_uuid(),'{code}','{name}','{description}')"
            for code, name, description in NEW_PERMISSIONS
        )
        + " ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name, "
        "description = EXCLUDED.description"
    )
    # owner / admin hold everything through _all(); project_manager is the
    # project-scoped role that curates this master data inside its projects.
    op.execute(
        f"""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r
        JOIN permissions p ON p.code = ANY({_array(ALL_NEW_CODES)})
        WHERE r.is_builtin = true AND r.code IN ('tenant_owner','tenant_admin','project_manager')
        ON CONFLICT DO NOTHING
        """
    )


def _add_equipment_model_link() -> None:
    op.execute("ALTER TABLE equipment ADD COLUMN IF NOT EXISTS model_id uuid NULL")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_equipment_model_id ON equipment (model_id)"
    )
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'fk_equipment_model_project_tenant'
            ) THEN
                ALTER TABLE equipment
                    ADD CONSTRAINT fk_equipment_model_project_tenant
                    FOREIGN KEY (model_id, project_id, tenant_id)
                    REFERENCES equipment_models(id, project_id, tenant_id);
            END IF;
        END $$;
        """
    )


def _add_point_location_link() -> None:
    op.execute(
        "ALTER TABLE location_points ADD COLUMN IF NOT EXISTS location_id uuid NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_location_points_location_id "
        "ON location_points (location_id)"
    )
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'fk_location_points_location_project_tenant'
            ) THEN
                ALTER TABLE location_points
                    ADD CONSTRAINT fk_location_points_location_project_tenant
                    FOREIGN KEY (location_id, project_id, tenant_id)
                    REFERENCES locations(id, project_id, tenant_id);
            END IF;
        END $$;
        """
    )


def upgrade() -> None:
    # --- equipment model catalogue ------------------------------------------
    op.create_table(
        "equipment_models",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column(
            "tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True
        ),
        sa.Column("project_id", UUID, nullable=False, index=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("manufacturer", sa.String(200), nullable=True),
        sa.Column("model_code", sa.String(100), nullable=True),
        sa.Column("category", sa.String(32), nullable=False, server_default="equipment"),
        sa.Column("spec", sa.String(1000), nullable=True),
        sa.Column("interfaces", sa.String(1000), nullable=True),
        sa.Column("capabilities", sa.String(1000), nullable=True),
        sa.Column("spec_version", sa.String(32), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("remark", sa.String(1000), nullable=True),
        sa.Column("creator_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_equipment_models_project_tenant",
        ),
        sa.UniqueConstraint(
            "tenant_id", "project_id", "code", name="uq_equipment_models_proj_code"
        ),
        sa.UniqueConstraint(
            "id", "tenant_id", name="uq_equipment_models_id_tenant"
        ),
        sa.UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_equipment_models_id_project_tenant"
        ),
        sa.CheckConstraint(
            "status IN ('active','archived')", name="equipment_models_status_valid"
        ),
        sa.CheckConstraint(
            "length(code) > 0", name="equipment_models_code_non_empty"
        ),
    )

    # --- project location tree ----------------------------------------------
    op.create_table(
        "locations",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column(
            "tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True
        ),
        sa.Column("project_id", UUID, nullable=False, index=True),
        sa.Column("parent_id", UUID, nullable=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("location_type", sa.String(32), nullable=False, server_default="room"),
        sa.Column("path", sa.String(1000), nullable=False),
        sa.Column("sort_no", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("remark", sa.String(1000), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_locations_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["parent_id", "project_id", "tenant_id"],
            ["locations.id", "locations.project_id", "locations.tenant_id"],
            name="fk_locations_parent_project_tenant",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "tenant_id", "project_id", "path", name="uq_locations_proj_path"
        ),
        sa.UniqueConstraint(
            "tenant_id", "project_id", "code", name="uq_locations_proj_code"
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_locations_id_tenant"),
        sa.UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_locations_id_project_tenant"
        ),
        sa.CheckConstraint(
            "parent_id IS NULL OR parent_id <> id", name="locations_no_self_parent"
        ),
        sa.CheckConstraint(
            f"location_type IN ({','.join(chr(39) + t + chr(39) for t in LOCATION_TYPES)})",
            name="locations_location_type_valid",
        ),
        sa.CheckConstraint(
            "status IN ('active','archived')", name="locations_status_valid"
        ),
        sa.CheckConstraint("sort_no >= 0", name="locations_sort_no_non_negative"),
    )
    op.execute(
        "CREATE INDEX ix_locations_project_parent ON locations (project_id, parent_id)"
    )
    op.execute(
        "CREATE INDEX ix_locations_project_type ON locations (project_id, location_type)"
    )

    for table in NEW_TABLES:
        _apply_rls_and_grants(table)

    # --- links from the existing ledgers ------------------------------------
    _add_equipment_model_link()
    _add_point_location_link()

    _seed_permissions()


def downgrade() -> None:
    # 1. permission catalog back to v0.6.0 (64 codes)
    op.execute(
        f"""
        DELETE FROM role_permissions WHERE permission_id IN (
            SELECT id FROM permissions WHERE code = ANY({_array(ALL_NEW_CODES)})
        )
        """
    )
    op.execute(
        f"DELETE FROM permissions WHERE code = ANY({_array(ALL_NEW_CODES)})"
    )

    # 2. drop the two nullable links (rows in the new tables go away next)
    op.execute(
        "ALTER TABLE location_points DROP CONSTRAINT IF EXISTS "
        "fk_location_points_location_project_tenant"
    )
    op.execute("DROP INDEX IF EXISTS ix_location_points_location_id")
    op.execute("ALTER TABLE location_points DROP COLUMN IF EXISTS location_id")

    op.execute(
        "ALTER TABLE equipment DROP CONSTRAINT IF EXISTS fk_equipment_model_project_tenant"
    )
    op.execute("DROP INDEX IF EXISTS ix_equipment_model_id")
    op.execute("ALTER TABLE equipment DROP COLUMN IF EXISTS model_id")

    # 3. drop the new tables (descending dependency order is not required:
    #    locations only references itself)
    for table in reversed(NEW_TABLES):
        op.drop_table(table)
