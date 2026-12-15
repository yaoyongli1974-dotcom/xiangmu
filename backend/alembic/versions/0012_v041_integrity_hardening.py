"""v0.4.1 integrity hardening (P1-05 bindings, P2-02 attachment uniqueness, P2-06 CHECKs)

Revision ID: 0012_v041_integrity_hardening
Revises: 0011_v040_construction_quality
Create Date: 2026-12-15

Additive, forward-only schema hardening on top of v0.4.0. No historical rows
are dropped; every step is guarded by a pre-check that aborts the migration
with a row manifest if existing data would violate the new constraint.

1. ``equipment_point_bindings`` gains ``project_id`` (backfilled from the
   equipment row) and its tenant-only FKs are replaced by project-scoped
   composite FKs ``(equipment_id, project_id, tenant_id)`` and
   ``(point_id, project_id, tenant_id)`` — the database now refuses a binding
   across projects, not only the service layer (P1-05).
2. Partial unique index ``uq_entity_attachments_active`` makes the "one active
   attachment per (tenant, entity_type, entity_id, file_id)" rule a database
   invariant, closing the check-then-insert race (P2-02). Soft-deleted rows
   (``deleted_at IS NOT NULL``) do not participate, so a re-attach after detach
   stays legal.
3. Status/timestamp combination CHECKs for construction records and tasks
   (P2-06): a record in ``submitted`` must carry ``submitted_at``, ``confirmed``
   must carry ``reviewer_user_id`` + ``reviewed_at``, ``draft`` must not carry
   ``submitted_at``; a task carrying ``submitted_at`` must be ``in_progress``
   (the flag marks the current review round, not a separate status).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from sqlalchemy.dialects import postgresql

revision = "0012_v041_integrity_hardening"
down_revision = "0011_v040_construction_quality"
branch_labels = None
depends_on = None


def _bind():
    return op.get_bind()


def _assert_no_binding_mismatch() -> None:
    """Abort if any existing binding joins equipment and point from different projects."""
    rows = _bind().execute(
        sa.text(
            """
            SELECT b.id, b.tenant_id, b.project_id, e.project_id AS equipment_project_id,
                   p.project_id AS point_project_id
            FROM equipment_point_bindings b
            JOIN equipment e ON e.id = b.equipment_id
            JOIN location_points p ON p.id = b.point_id
            WHERE e.project_id <> p.project_id
            """
        )
    ).all()
    if rows:
        manifest = "; ".join(
            f"binding={r.id} tenant={r.tenant_id} equip_project={r.equipment_project_id} "
            f"point_project={r.point_project_id}"
            for r in rows
        )
        raise RuntimeError(
            "equipment_point_bindings has cross-project rows; resolve before migrating: "
            f"{manifest}"
        )


def _assert_no_duplicate_active_attachments() -> None:
    rows = _bind().execute(
        sa.text(
            """
            SELECT tenant_id, entity_type, entity_id, file_id, COUNT(*) AS n
            FROM entity_attachments
            WHERE deleted_at IS NULL
            GROUP BY tenant_id, entity_type, entity_id, file_id
            HAVING COUNT(*) > 1
            """
        )
    ).all()
    if rows:
        manifest = "; ".join(
            f"{r.tenant_id}/{r.entity_type}/{r.entity_id}/{r.file_id} x{r.n}"
            for r in rows
        )
        raise RuntimeError(
            "entity_attachments has duplicate active links; resolve before migrating: "
            f"{manifest}"
        )


def _assert_no_record_status_violation() -> None:
    rows = _bind().execute(
        sa.text(
            """
            SELECT id, status, submitted_at, reviewed_by_user_id, reviewed_at
            FROM construction_records
            WHERE (status = 'submitted' AND submitted_at IS NULL)
               OR (status = 'confirmed' AND (reviewed_by_user_id IS NULL OR reviewed_at IS NULL))
               OR (status = 'draft' AND submitted_at IS NOT NULL)
            """
        )
    ).all()
    if rows:
        manifest = "; ".join(f"record={r.id} status={r.status}" for r in rows)
        raise RuntimeError(
            "construction_records has illegal status/timestamp combinations: " f"{manifest}"
        )


def _assert_no_task_submitted_mismatch() -> None:
    rows = _bind().execute(
        sa.text(
            """
            SELECT id, status
            FROM project_tasks
            WHERE submitted_at IS NOT NULL AND status <> 'in_progress'
            """
        )
    ).all()
    if rows:
        manifest = "; ".join(f"task={r.id} status={r.status}" for r in rows)
        raise RuntimeError(
            "project_tasks has submitted_at on a non-in_progress task: " f"{manifest}"
        )


def upgrade() -> None:
    _assert_no_duplicate_active_attachments()
    _assert_no_record_status_violation()
    _assert_no_task_submitted_mismatch()

    # ---- P1-05: equipment_point_bindings project_id + composite FKs ----------
    op.execute(
        "ALTER TABLE equipment_point_bindings ADD COLUMN IF NOT EXISTS "
        "project_id uuid"
    )
    _assert_no_binding_mismatch()
    op.execute(
        """
        UPDATE equipment_point_bindings b
        SET project_id = e.project_id
        FROM equipment e
        WHERE e.id = b.equipment_id AND b.project_id IS NULL
        """
    )
    null_rows = _bind().execute(
        sa.text(
            "SELECT COUNT(*) FROM equipment_point_bindings WHERE project_id IS NULL"
        )
    ).scalar_one()
    if null_rows:
        raise RuntimeError(
            f"equipment_point_bindings has {null_rows} row(s) with unresolved project_id"
        )
    op.execute(
        "ALTER TABLE equipment_point_bindings ALTER COLUMN project_id SET NOT NULL"
    )
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'fk_equipment_point_bindings_project_tenant'
          ) THEN
            ALTER TABLE equipment_point_bindings
              ADD CONSTRAINT fk_equipment_point_bindings_project_tenant
              FOREIGN KEY (project_id, tenant_id) REFERENCES projects (id, tenant_id)
              ON DELETE RESTRICT;
          END IF;
        END $$;
        """
    )
    op.execute(
        "ALTER TABLE equipment_point_bindings "
        "DROP CONSTRAINT IF EXISTS fk_equipment_point_bindings_equipment_tenant"
    )
    op.execute(
        "ALTER TABLE equipment_point_bindings "
        "DROP CONSTRAINT IF EXISTS fk_equipment_point_bindings_point_tenant"
    )
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'fk_equipment_point_bindings_equipment_project_tenant'
          ) THEN
            ALTER TABLE equipment_point_bindings
              ADD CONSTRAINT fk_equipment_point_bindings_equipment_project_tenant
              FOREIGN KEY (equipment_id, project_id, tenant_id)
              REFERENCES equipment (id, project_id, tenant_id)
              ON DELETE RESTRICT;
          END IF;
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'fk_equipment_point_bindings_point_project_tenant'
          ) THEN
            ALTER TABLE equipment_point_bindings
              ADD CONSTRAINT fk_equipment_point_bindings_point_project_tenant
              FOREIGN KEY (point_id, project_id, tenant_id)
              REFERENCES location_points (id, project_id, tenant_id)
              ON DELETE RESTRICT;
          END IF;
        END $$;
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_equipment_point_bindings_project_tenant "
        "ON equipment_point_bindings (project_id, tenant_id)"
    )

    # ---- P2-02: partial unique index for active attachment links ------------
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_entity_attachments_active
        ON entity_attachments (tenant_id, entity_type, entity_id, file_id)
        WHERE deleted_at IS NULL
        """
    )

    # ---- P2-06: status/timestamp combination CHECKs --------------------------
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'construction_records_status_timestamp'
          ) THEN
            ALTER TABLE construction_records
              ADD CONSTRAINT construction_records_status_timestamp
              CHECK (
                (status <> 'submitted' OR submitted_at IS NOT NULL)
                AND (status <> 'confirmed'
                     OR (reviewed_by_user_id IS NOT NULL AND reviewed_at IS NOT NULL))
                AND (status <> 'draft' OR submitted_at IS NULL)
              );
          END IF;
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'project_tasks_submitted_at_status'
          ) THEN
            ALTER TABLE project_tasks
              ADD CONSTRAINT project_tasks_submitted_at_status
              CHECK (submitted_at IS NULL OR status = 'in_progress');
          END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE project_tasks "
        "DROP CONSTRAINT IF EXISTS project_tasks_submitted_at_status"
    )
    op.execute(
        "ALTER TABLE construction_records "
        "DROP CONSTRAINT IF EXISTS construction_records_status_timestamp"
    )
    op.execute("DROP INDEX IF EXISTS uq_entity_attachments_active")
    op.execute("DROP INDEX IF EXISTS ix_equipment_point_bindings_project_tenant")
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'fk_equipment_point_bindings_equipment_project_tenant'
          ) THEN
            ALTER TABLE equipment_point_bindings
              DROP CONSTRAINT fk_equipment_point_bindings_equipment_project_tenant;
          END IF;
          IF EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'fk_equipment_point_bindings_point_project_tenant'
          ) THEN
            ALTER TABLE equipment_point_bindings
              DROP CONSTRAINT fk_equipment_point_bindings_point_project_tenant;
          END IF;
          IF EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'fk_equipment_point_bindings_project_tenant'
          ) THEN
            ALTER TABLE equipment_point_bindings
              DROP CONSTRAINT fk_equipment_point_bindings_project_tenant;
          END IF;
        END $$;
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'fk_equipment_point_bindings_equipment_tenant'
          ) THEN
            ALTER TABLE equipment_point_bindings
              ADD CONSTRAINT fk_equipment_point_bindings_equipment_tenant
              FOREIGN KEY (equipment_id, tenant_id) REFERENCES equipment (id, tenant_id)
              ON DELETE RESTRICT;
          END IF;
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'fk_equipment_point_bindings_point_tenant'
          ) THEN
            ALTER TABLE equipment_point_bindings
              ADD CONSTRAINT fk_equipment_point_bindings_point_tenant
              FOREIGN KEY (point_id, tenant_id) REFERENCES location_points (id, tenant_id)
              ON DELETE RESTRICT;
          END IF;
        END $$;
        """
    )
    op.execute("ALTER TABLE equipment_point_bindings DROP COLUMN IF EXISTS project_id")
