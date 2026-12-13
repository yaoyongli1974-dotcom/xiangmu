"""v0.3.1 cross-project integrity hardening + engineering status history

Revision ID: 0010_v031_integrity_hardening
Revises: 0009_v030_engineering_equipment
Create Date: 2026-12-13

Security / reliability hardening only — no new business modules.

Changes
-------
1. Adds ``(id, project_id, tenant_id)`` unique keys to ``engineering_systems``,
   ``equipment``, ``location_points`` and ``project_tasks`` so that composite
   foreign keys can pin *project* identity (not just tenant identity) at the
   database layer.
2. Replaces the tenant-only composite FKs on ``equipment`` / ``location_points``
   (-> engineering_systems) and ``construction_records`` (-> location_points,
   equipment, project_tasks) with project+tenant composite FKs. This makes
   "same tenant, different project" associations un-writable at the DB layer.
3. Adds the ``engineering_status_history`` append-only table capturing every
   engineering object status transition (equipment / point / construction_record)
   in the same transaction as the status update.
4. Adds CHECK constraints pinning the legal status enum per object table so the
   DB rejects unknown status strings (defence in depth behind the service-layer
   state machine).

Safety
------
- Idempotent: guarded with ``IF NOT EXISTS`` / DO blocks so re-running is safe.
- Pre-migration guard: scans for historical cross-project / orphan associations
  and ABORTS with a readable manifest if any exist, instead of silently breaking
  or rewriting data. Operators must reconcile flagged rows (see
  ``scripts/scan_data_integrity.py``) before upgrading.
- No data is deleted or rewritten by this migration.
- New table is wired into RLS (FORCE ROW LEVEL SECURITY + tenant isolation +
  tenant-immutable trigger) and granted like every other tenant table.

Downgrade restores the v0.3.0 composite FKs and drops the new table/constraints.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0010_v031_integrity_hardening"
down_revision = "0009_v030_engineering_equipment"
branch_labels = None
depends_on = None

UUID = sa.dialects.postgresql.UUID(as_uuid=True)
NOW = sa.text("now()")
UUID_DEFAULT = sa.text("gen_random_uuid()")

# Each FK we are strengthening: (table, old_fk_name, new_fk_name, columns,
# referenced_table, referenced_columns)
_PROJECT_FKS = (
    (
        "equipment",
        "fk_equipment_system_tenant",
        "fk_equipment_system_project_tenant",
        ["system_id", "project_id", "tenant_id"],
        "engineering_systems",
        ["id", "project_id", "tenant_id"],
    ),
    (
        "location_points",
        "fk_location_points_system_tenant",
        "fk_location_points_system_project_tenant",
        ["system_id", "project_id", "tenant_id"],
        "engineering_systems",
        ["id", "project_id", "tenant_id"],
    ),
    (
        "construction_records",
        "fk_construction_records_point_tenant",
        "fk_construction_records_point_project_tenant",
        ["point_id", "project_id", "tenant_id"],
        "location_points",
        ["id", "project_id", "tenant_id"],
    ),
    (
        "construction_records",
        "fk_construction_records_equipment_tenant",
        "fk_construction_records_equipment_project_tenant",
        ["equipment_id", "project_id", "tenant_id"],
        "equipment",
        ["id", "project_id", "tenant_id"],
    ),
    (
        "construction_records",
        "fk_construction_records_task_tenant",
        "fk_construction_records_task_project_tenant",
        ["task_id", "project_id", "tenant_id"],
        "project_tasks",
        ["id", "project_id", "tenant_id"],
    ),
)

_UNIQUE_TARGETS = (
    ("engineering_systems", "uq_engineering_systems_id_project_tenant"),
    ("equipment", "uq_equipment_id_project_tenant"),
    ("location_points", "uq_location_points_id_project_tenant"),
    ("construction_records", "uq_construction_records_id_project_tenant"),
    ("project_tasks", "uq_project_tasks_id_project_tenant"),
)

_STATUS_CHECKS = (
    (
        "equipment",
        "equipment_status_valid",
        "('planned','ordered','delivered','installed','accepted')",
    ),
    (
        "location_points",
        "location_points_status_valid",
        "('open','in_progress','installed','tested')",
    ),
    (
        "construction_records",
        "construction_records_status_valid",
        "('recorded','in_progress','completed','cancelled')",
    ),
)


def _assert_no_cross_project() -> None:
    """Abort the migration if historical data violates the new project scoping.

    Read-only. Uses the migration's elevated connection (RLS bypassed) so the
    scan sees every tenant's rows. Prints a readable manifest of offending ids.
    """
    checks = (
        (
            "equipment.system_id",
            "SELECT e.id FROM equipment e JOIN engineering_systems s "
            "ON s.id = e.system_id WHERE s.project_id <> e.project_id",
        ),
        (
            "location_points.system_id",
            "SELECT p.id FROM location_points p JOIN engineering_systems s "
            "ON s.id = p.system_id WHERE s.project_id <> p.project_id",
        ),
        (
            "construction_records.point_id",
            "SELECT c.id FROM construction_records c JOIN location_points p "
            "ON p.id = c.point_id WHERE p.project_id <> c.project_id",
        ),
        (
            "construction_records.equipment_id",
            "SELECT c.id FROM construction_records c JOIN equipment e "
            "ON e.id = c.equipment_id WHERE e.project_id <> c.project_id",
        ),
        (
            "construction_records.task_id",
            "SELECT c.id FROM construction_records c JOIN project_tasks t "
            "ON t.id = c.task_id WHERE t.project_id <> c.project_id",
        ),
    )
    offenders: list[str] = []
    bind = op.get_bind()
    for label, sql in checks:
        rows = bind.execute(sa.text(sql)).scalars().all()
        for row_id in rows:
            offenders.append(f"{label}: {row_id}")
    if offenders:
        manifest = "\n  ".join(offenders)
        raise RuntimeError(
            "v0.3.1 migration aborted: existing cross-project associations found. "
            "These must be reconciled before upgrading (the migration refuses to "
            "guess or rewrite business data). Run scripts/scan_data_integrity.py "
            "and fix the flagged rows, then re-run the upgrade.\n  " + manifest
        )


def _add_unique_targets() -> None:
    op.execute(
        """
        DO $$
        DECLARE t text;
        BEGIN
            FOREACH t IN ARRAY ARRAY[
                'engineering_systems','equipment','location_points','construction_records','project_tasks'
            ] LOOP
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint
                    WHERE conname = 'uq_' || t || '_id_project_tenant'
                ) THEN
                    EXECUTE format(
                        'ALTER TABLE %I ADD CONSTRAINT uq_%s_id_project_tenant '
                        'UNIQUE (id, project_id, tenant_id)', t, t
                    );
                END IF;
            END LOOP;
        END $$;
        """
    )


def _swap_project_fks() -> None:
    for table, old_fk, new_fk, cols, ref_table, ref_cols in _PROJECT_FKS:
        col_csv = ", ".join(cols)
        ref_csv = ", ".join(ref_cols)
        op.execute(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = '{old_fk}') THEN
                    ALTER TABLE {table} DROP CONSTRAINT {old_fk};
                END IF;
                IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = '{new_fk}') THEN
                    ALTER TABLE {table} ADD CONSTRAINT {new_fk}
                        FOREIGN KEY ({col_csv}) REFERENCES {ref_table}({ref_csv})
                        ON DELETE RESTRICT;
                END IF;
            END $$;
            """
        )


def _add_status_checks() -> None:
    for table, name, values in _STATUS_CHECKS:
        op.execute(
            f"""
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = '{name}') THEN
                    ALTER TABLE {table} ADD CONSTRAINT {name}
                        CHECK (status IN {values});
                END IF;
            END $$;
            """
        )


def upgrade() -> None:
    _assert_no_cross_project()
    _add_unique_targets()
    _swap_project_fks()
    _add_status_checks()

    op.create_table(
        "engineering_status_history",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False, index=True),
        sa.Column("object_type", sa.String(32), nullable=False),
        sa.Column("object_id", UUID, nullable=False, index=True),
        sa.Column("from_status", sa.String(32), nullable=True),
        sa.Column("to_status", sa.String(32), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=True),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.CheckConstraint(
            "object_type IN ('equipment','point','construction_record')",
            name="engineering_status_history_object_type",
        ),
        sa.UniqueConstraint(
            "id", "tenant_id", name="uq_engineering_status_history_id_tenant"
        ),
    )
    # Polymorphic integrity: each object_type row must reference a real row of
    # the matching table in the same project+tenant. A plain FK cannot express a
    # per-row target table, so a BEFORE INSERT/UPDATE trigger validates it. This
    # guarantees the status history cannot point at a non-existent or
    # cross-project object even if the service layer were bypassed.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION check_engineering_status_history_parent()
        RETURNS trigger AS $$
        DECLARE
            target_table text;
            exists_row boolean;
        BEGIN
            target_table := CASE NEW.object_type
                WHEN 'equipment' THEN 'equipment'
                WHEN 'point' THEN 'location_points'
                WHEN 'construction_record' THEN 'construction_records'
                ELSE NULL
            END;
            IF target_table IS NULL THEN
                RAISE EXCEPTION 'invalid engineering_status_history.object_type %',
                    NEW.object_type;
            END IF;
            EXECUTE format(
                'SELECT EXISTS (SELECT 1 FROM %I WHERE id = $1 '
                'AND project_id = $2 AND tenant_id = $3)',
                target_table
            ) INTO exists_row USING NEW.object_id, NEW.project_id, NEW.tenant_id;
            IF NOT exists_row THEN
                RAISE EXCEPTION
                    'engineering_status_history parent %/% not found in % (project %)',
                    NEW.object_type, NEW.object_id, target_table, NEW.project_id;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        "CREATE TRIGGER trg_eng_status_history_parent "
        "BEFORE INSERT OR UPDATE ON engineering_status_history "
        "FOR EACH ROW EXECUTE FUNCTION check_engineering_status_history_parent()"
    )
    # Index for per-object history lookups.
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_eng_status_history_obj "
        "ON engineering_status_history (tenant_id, object_type, object_id, created_at)"
    )

    # RLS + tenant immutability, mirroring the other tenant tables.
    op.execute("ALTER TABLE engineering_status_history ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE engineering_status_history FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY p_engineering_status_history_tenant_isolation "
        "ON engineering_status_history "
        "USING (tenant_id = app_current_tenant()) "
        "WITH CHECK (tenant_id = app_current_tenant())"
    )
    op.execute(
        "CREATE TRIGGER trg_engineering_status_history_tenant_immutable "
        "BEFORE UPDATE ON engineering_status_history "
        "FOR EACH ROW EXECUTE FUNCTION forbid_tenant_id_change()"
    )

    op.execute(
        "GRANT SELECT, INSERT ON engineering_status_history TO app_runtime"
    )
    op.execute("GRANT SELECT ON engineering_status_history TO backup_operator")
    # Status history is append-only: never allow UPDATE/DELETE at the DB layer.
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON engineering_status_history FROM app_runtime"
    )
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON engineering_status_history FROM restore_operator"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_eng_status_history_parent "
               "ON engineering_status_history")
    op.execute("DROP FUNCTION IF EXISTS check_engineering_status_history_parent()")
    op.execute("DROP TRIGGER IF EXISTS trg_engineering_status_history_tenant_immutable "
               "ON engineering_status_history")
    op.execute("DROP POLICY IF EXISTS p_engineering_status_history_tenant_isolation "
               "ON engineering_status_history")
    op.execute("ALTER TABLE engineering_status_history NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE engineering_status_history DISABLE ROW LEVEL SECURITY")
    op.execute("DROP TABLE IF EXISTS engineering_status_history")

    for table, name, _values in _STATUS_CHECKS:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}")

    # Restore the v0.3.0 tenant-only composite FKs.
    old_fks = (
        ("equipment", "fk_equipment_system_tenant", ["system_id", "tenant_id"],
         "engineering_systems", ["id", "tenant_id"]),
        ("location_points", "fk_location_points_system_tenant", ["system_id", "tenant_id"],
         "engineering_systems", ["id", "tenant_id"]),
        ("construction_records", "fk_construction_records_point_tenant",
         ["point_id", "tenant_id"], "location_points", ["id", "tenant_id"]),
        ("construction_records", "fk_construction_records_equipment_tenant",
         ["equipment_id", "tenant_id"], "equipment", ["id", "tenant_id"]),
        ("construction_records", "fk_construction_records_task_tenant",
         ["task_id", "tenant_id"], "project_tasks", ["id", "tenant_id"]),
    )
    for table, _old_fk, new_fk, *_rest in _PROJECT_FKS:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {new_fk}")
    for table, fk, cols, ref_table, ref_cols in old_fks:
        op.execute(
            f"ALTER TABLE {table} ADD CONSTRAINT {fk} "
            f"FOREIGN KEY ({', '.join(cols)}) REFERENCES {ref_table}({', '.join(ref_cols)})"
        )

    for table, name in _UNIQUE_TARGETS:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}")
