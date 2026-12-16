"""v0.8.0 document lifecycle, storage integrity and evidence scope

Revision ID: 0016_v080_document_lifecycle
Revises: 0015_v070_master_data
Create Date: 2026-12-16

Additive migration:

1. ``file_objects.status`` (``active|pending|deleting|deleted|failed|orphaned``)
   — explicit lifecycle state on top of ``deleted_at``. Existing rows are
   backfilled to ``deleted`` when soft-deleted and ``active`` otherwise.
2. ``file_objects.deleted_by`` (nullable actor id) and ``deleted_reason`` for
   deletion auditability; ``deleted_at`` stays the authoritative deletion time.
3. Composite ``(project_id, tenant_id) -> projects(id, tenant_id)`` FK on
   ``file_objects`` (cross-tenant project reference rejected by the database).
   ``project_id`` stays nullable for tenant-public files.
4. ``entity_attachments`` entity-type CHECK widened to the existing 8 types
   plus ``project`` (project-level documents) — widen only, never narrow.
5. ``file_gc_jobs.protected_at`` / ``protected_reason`` — a candidate that
   still has an active reference is marked ``protected`` and never deleted.
6. Partial index for active-reference lookups by (file_id, tenant_id).
7. No permission codes are added; no existing data is removed.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0016_v080_document_lifecycle"
down_revision = "0015_v070_master_data"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)

ENTITY_TYPES = (
    "project",
    "construction_task",
    "construction_record",
    "quality_issue",
    "issue_rectification",
    "issue_reinspection",
    "commissioning_task",
    "commissioning_item",
    "acceptance",
)


def _entity_type_check(types: tuple[str, ...]) -> str:
    return "entity_type IN (" + ",".join("'" + t + "'" for t in types) + ")"


def upgrade() -> None:
    op.execute(
        "ALTER TABLE file_objects ADD COLUMN IF NOT EXISTS status "
        "varchar(32) NOT NULL DEFAULT 'active'"
    )
    op.execute(
        "UPDATE file_objects SET status = 'deleted' "
        "WHERE deleted_at IS NOT NULL AND status = 'active'"
    )
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'file_objects_status_valid'
            ) THEN
                ALTER TABLE file_objects ADD CONSTRAINT file_objects_status_valid
                    CHECK (status IN ('active','pending','deleting','deleted','failed','orphaned'));
            END IF;
        END $$;
        """
    )
    op.execute(
        "ALTER TABLE file_objects ADD COLUMN IF NOT EXISTS deleted_by uuid NULL"
    )
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'fk_file_objects_deleted_by'
            ) THEN
                ALTER TABLE file_objects ADD CONSTRAINT fk_file_objects_deleted_by
                    FOREIGN KEY (deleted_by) REFERENCES users(id);
            END IF;
        END $$;
        """
    )
    op.execute(
        "ALTER TABLE file_objects ADD COLUMN IF NOT EXISTS deleted_reason varchar(64) NULL"
    )

    # Composite project-tenant FK: NULL project_id (public file) is allowed by
    # default MATCH SIMPLE semantics; a non-NULL pair must match a project row.
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'fk_file_objects_project_tenant'
            ) THEN
                ALTER TABLE file_objects
                    ADD CONSTRAINT fk_file_objects_project_tenant
                    FOREIGN KEY (project_id, tenant_id)
                    REFERENCES projects(id, tenant_id);
            END IF;
        END $$;
        """
    )

    # Evidence entity types widened (project-level documents + commissioning/acceptance).
    # 0014 widened ``entity_attachments_entity_type_valid`` but the original
    # v0.4.0 constraint was created under the naming-convention name
    # ``ck_entity_attachments_entity_attachments_entity_type_valid`` and was
    # never dropped — leaving a stale 5-type CHECK that blocked
    # commissioning/acceptance evidence. Remove it permanently.
    op.execute(
        "ALTER TABLE entity_attachments DROP CONSTRAINT IF EXISTS "
        "ck_entity_attachments_entity_attachments_entity_type_valid"
    )
    op.execute(
        "ALTER TABLE entity_attachments DROP CONSTRAINT IF EXISTS "
        "entity_attachments_entity_type_valid"
    )
    op.execute(
        "ALTER TABLE entity_attachments ADD CONSTRAINT "
        "entity_attachments_entity_type_valid CHECK ("
        + _entity_type_check(ENTITY_TYPES)
        + ")"
    )

    op.execute(
        "ALTER TABLE file_gc_jobs ADD COLUMN IF NOT EXISTS protected_at "
        "timestamptz NULL"
    )
    op.execute(
        "ALTER TABLE file_gc_jobs ADD COLUMN IF NOT EXISTS protected_reason "
        "varchar(500) NULL"
    )

    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_entity_attachments_file_active "
        "ON entity_attachments (tenant_id, file_id) WHERE deleted_at IS NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_file_objects_tenant_status "
        "ON file_objects (tenant_id, status)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_file_objects_tenant_status")
    op.execute("DROP INDEX IF EXISTS ix_entity_attachments_file_active")
    op.execute(
        "ALTER TABLE entity_attachments DROP CONSTRAINT IF EXISTS "
        "entity_attachments_entity_type_valid"
    )
    op.execute(
        "ALTER TABLE entity_attachments ADD CONSTRAINT "
        "entity_attachments_entity_type_valid CHECK ("
        + _entity_type_check(ENTITY_TYPES[1:])
        + ")"
    )
    op.execute(
        "ALTER TABLE file_gc_jobs DROP COLUMN IF EXISTS protected_reason"
    )
    op.execute("ALTER TABLE file_gc_jobs DROP COLUMN IF EXISTS protected_at")
    op.execute("ALTER TABLE file_objects DROP CONSTRAINT IF EXISTS fk_file_objects_project_tenant")
    op.execute("ALTER TABLE file_objects DROP COLUMN IF EXISTS deleted_reason")
    op.execute("ALTER TABLE file_objects DROP CONSTRAINT IF EXISTS fk_file_objects_deleted_by")
    op.execute("ALTER TABLE file_objects DROP COLUMN IF EXISTS deleted_by")
    op.execute("ALTER TABLE file_objects DROP CONSTRAINT IF EXISTS file_objects_status_valid")
    op.execute("ALTER TABLE file_objects DROP COLUMN IF EXISTS status")
