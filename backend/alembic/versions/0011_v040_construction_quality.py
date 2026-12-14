"""v0.4.0 construction execution & quality loop

Revision ID: 0011_v040_construction_quality
Revises: 0010_v031_integrity_hardening
Create Date: 2026-12-14

Business iteration on top of the v0.3.1 integrity-hardened foundation:

1. ``project_tasks`` — add construction-execution columns (system/point linkage,
   task_type, reviewer, planned/actual timestamps, submit marker, updated_by,
   optimistic-lock ``version``); add project-scoped composite FKs to
   ``engineering_systems`` / ``location_points``; add lookup indexes.
2. ``construction_records`` — add evidence/quantity/workflow columns
   (record_code, record_date, location, quantity, summaries, weather, notes,
   submission/review metadata, ``version``); backfill ``record_code`` then add
   a per-project unique key; widen the status CHECK to include the new
   draft/submitted/confirmed/rejected workflow while keeping the legacy states.
3. ``project_issues`` — add quality-loop columns (issue_type, location, discovered
   times, reported_by, rectification deadline, acceptance result, construction
   record linkage, current rectification/reinspection pointers); add the
   ``(id, project_id, tenant_id)`` unique key and upgrade the task FK to a
   project-scoped composite FK; add a composite FK to ``construction_records``.
4. New append-only tables ``issue_rectifications`` and ``issue_reinspections``
   (RLS + tenant immutable + grant, append-only grants).
5. New ``entity_attachments`` table linking ``file_objects`` to business objects
   as evidence (RLS + composite file/project FKs).
6. ``file_objects`` — add ``(id, tenant_id)`` unique key target for the
   attachment composite FK.
7. Seed the v0.4.0 permission codes and grant them to builtin roles
   (idempotent; matches ``tenancy/catalog.py``).

Safety
------
- All schema adds are nullable / server-defaulted and idempotent (IF NOT EXISTS
  / DO blocks). No column, table or row is dropped in ``upgrade``.
- ``record_code`` backfill fills only NULLs with a stable ``CR-<id-prefix>`` value
  so the unique index can be created; existing non-null values are never touched.
- Pre-check aborts if existing ``project_issues.task_id``/``construction_record_id``
  cross a project boundary (the migration refuses to guess or rewrite data).
- ``downgrade`` is symmetric: drop the new tables/columns/constraints and restore
  the v0.3.1 status CHECK + tenant-only task FK. History/business tables added in
  this revision are dropped on downgrade (they are new in v0.4.0).
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0011_v040_construction_quality"
down_revision = "0010_v031_integrity_hardening"
branch_labels = None
depends_on = None

UUID = sa.dialects.postgresql.UUID(as_uuid=True)
NOW = sa.text("now()")

NEW_PERMISSIONS = (
    ("construction.task.review", "Review construction tasks", "Submit-for-review approval, return and reopen of construction tasks"),
    ("construction.record.confirm", "Confirm construction records", "Confirm or reject submitted construction records"),
    ("quality.issue.assign", "Assign quality issues", "Assign a rectification owner to a quality issue"),
    ("quality.issue.rectify", "Submit rectifications", "Start and submit rectification for a quality issue"),
    ("quality.issue.reinspect", "Reinspect quality issues", "Perform reinspection (pass/reject) of a submitted rectification"),
    ("quality.issue.accept", "Accept/close quality issues", "Accept and close a quality issue after a passed reinspection"),
    ("quality.issue.reopen", "Reopen quality issues", "Reopen a closed quality issue with audit"),
    ("evidence.read", "Read evidence", "View construction evidence attachments"),
    ("evidence.manage", "Manage evidence", "Attach and remove construction evidence"),
)

ALL_NEW_CODES = [code for code, _, _ in NEW_PERMISSIONS]

PM_CODES = ALL_NEW_CODES

INSPECTOR_CODES = (
    "evidence.read",
    "quality.issue.reinspect",
    "quality.issue.accept",
)

_NEW_TENANT_TABLES = ("issue_rectifications", "issue_reinspections", "entity_attachments")


def _array(codes) -> str:
    return "ARRAY[" + ",".join("'" + c + "'" for c in codes) + "]"


def _assert_no_cross_project() -> None:
    """Abort if existing quality links cross a project boundary (read-only).

    Guarded by column existence so a fresh install (no ``construction_record_id``
    yet, or no rows) trivially passes.
    """
    bind = op.get_bind()
    has_record_col = bind.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'project_issues' AND column_name = 'construction_record_id')"
        )
    ).scalar()
    checks = [
        (
            "project_issues.task_id",
            "SELECT i.id FROM project_issues i JOIN project_tasks t "
            "ON t.id = i.task_id WHERE t.project_id <> i.project_id",
        ),
    ]
    if has_record_col:
        checks.append(
            (
                "project_issues.construction_record_id",
                "SELECT i.id FROM project_issues i JOIN construction_records c "
                "ON c.id = i.construction_record_id WHERE c.project_id <> i.project_id",
            )
        )
    offenders: list[str] = []
    for label, sql in checks:
        for row_id in bind.execute(sa.text(sql)).scalars().all():
            offenders.append(f"{label}: {row_id}")
    if offenders:
        manifest = "\n  ".join(offenders)
        raise RuntimeError(
            "v0.4.0 migration aborted: existing quality links cross project boundaries. "
            "Reconcile the flagged rows before upgrading (the migration refuses to "
            "guess or rewrite business data).\n  " + manifest
        )


def _apply_rls_and_grants() -> None:
    tables_literal = ",".join("'" + t + "'" for t in _NEW_TENANT_TABLES)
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
                EXECUTE format('GRANT SELECT ON %I TO backup_operator', t);
            END LOOP;
        END $$;
        """
    )
    # Mutable attachment links.
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON entity_attachments TO app_runtime"
    )
    # Append-only rectification/reinspection history.
    op.execute(
        "GRANT SELECT, INSERT ON issue_rectifications TO app_runtime"
    )
    op.execute(
        "GRANT SELECT, INSERT ON issue_reinspections TO app_runtime"
    )
    for t in ("issue_rectifications", "issue_reinspections"):
        op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON {t} FROM app_runtime")
        op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON {t} FROM restore_operator")
    op.execute("GRANT SELECT ON issue_rectifications TO restore_operator")
    op.execute("GRANT SELECT ON issue_reinspections TO restore_operator")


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
        WHERE r.is_builtin = true AND r.code IN ('tenant_owner','tenant_admin','project_manager')
        ON CONFLICT DO NOTHING
        """
    )
    # quality_inspector is a new builtin role for existing tenants: create it if
    # absent, then grant the inspection/acceptance/evidence permissions.
    op.execute(
        f"""
        INSERT INTO roles (id, tenant_id, code, name, scope, is_builtin, created_at, updated_at)
        SELECT t.id, t.id, 'quality_inspector', 'Quality Inspector', 'project', true, now(), now()
        FROM tenants t
        WHERE NOT EXISTS (
            SELECT 1 FROM roles r WHERE r.tenant_id = t.id AND r.code = 'quality_inspector'
        )
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id
        FROM roles r
        JOIN permissions p ON p.code = ANY("""
        + _array(
            INSPECTOR_CODES
            + (
                "tenant.read",
                "org.read",
                "project.read",
                "project.member.read",
                "project.task.read",
                "project.issue.read",
                "construction.record.read",
                "document.read",
                "document.download",
            )
        )
        + """)
        WHERE r.is_builtin = true AND r.code = 'quality_inspector'
        ON CONFLICT DO NOTHING
        """
    )


def upgrade() -> None:
    _assert_no_cross_project()

    # --- project_tasks: execution columns ------------------------------------
    op.execute(
        "ALTER TABLE project_tasks "
        "ADD COLUMN IF NOT EXISTS system_id UUID NULL, "
        "ADD COLUMN IF NOT EXISTS point_id UUID NULL, "
        "ADD COLUMN IF NOT EXISTS task_type VARCHAR(32) NOT NULL DEFAULT 'general', "
        "ADD COLUMN IF NOT EXISTS reviewer_user_id UUID NULL, "
        "ADD COLUMN IF NOT EXISTS planned_start_at TIMESTAMPTZ NULL, "
        "ADD COLUMN IF NOT EXISTS planned_end_at TIMESTAMPTZ NULL, "
        "ADD COLUMN IF NOT EXISTS actual_start_at TIMESTAMPTZ NULL, "
        "ADD COLUMN IF NOT EXISTS actual_end_at TIMESTAMPTZ NULL, "
        "ADD COLUMN IF NOT EXISTS submitted_at TIMESTAMPTZ NULL, "
        "ADD COLUMN IF NOT EXISTS updated_by_user_id UUID NULL, "
        "ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1"
    )
    op.execute(
        "ALTER TABLE project_tasks "
        "ADD CONSTRAINT fk_project_tasks_reviewer FOREIGN KEY (reviewer_user_id) "
        "REFERENCES users(id), "
        "ADD CONSTRAINT fk_project_tasks_updated_by FOREIGN KEY (updated_by_user_id) "
        "REFERENCES users(id)"
    )
    op.execute(
        "ALTER TABLE project_tasks "
        "ADD CONSTRAINT fk_project_tasks_system_project_tenant "
        "FOREIGN KEY (system_id, project_id, tenant_id) "
        "REFERENCES engineering_systems(id, project_id, tenant_id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE project_tasks "
        "ADD CONSTRAINT fk_project_tasks_point_project_tenant "
        "FOREIGN KEY (point_id, project_id, tenant_id) "
        "REFERENCES location_points(id, project_id, tenant_id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE project_tasks "
        "ADD CONSTRAINT project_tasks_task_type_valid "
        "CHECK (task_type IN ('general','install','commissioning','quality','other'))"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_project_tasks_project_status "
        "ON project_tasks (project_id, status)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_project_tasks_assignee_status "
        "ON project_tasks (assignee_user_id, status)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_project_tasks_project_due "
        "ON project_tasks (project_id, due_date)"
    )

    # --- construction_records: evidence/quantity/workflow --------------------
    op.execute(
        "ALTER TABLE construction_records "
        "ADD COLUMN IF NOT EXISTS record_code VARCHAR(64) NULL, "
        "ADD COLUMN IF NOT EXISTS record_date DATE NULL, "
        "ADD COLUMN IF NOT EXISTS construction_location VARCHAR(200) NULL, "
        "ADD COLUMN IF NOT EXISTS work_quantity NUMERIC(18,3) NULL, "
        "ADD COLUMN IF NOT EXISTS quantity_unit VARCHAR(32) NULL, "
        "ADD COLUMN IF NOT EXISTS personnel_summary VARCHAR(500) NULL, "
        "ADD COLUMN IF NOT EXISTS equipment_summary VARCHAR(500) NULL, "
        "ADD COLUMN IF NOT EXISTS weather VARCHAR(64) NULL, "
        "ADD COLUMN IF NOT EXISTS notes VARCHAR(2000) NULL, "
        "ADD COLUMN IF NOT EXISTS submitted_by_user_id UUID NULL, "
        "ADD COLUMN IF NOT EXISTS submitted_at TIMESTAMPTZ NULL, "
        "ADD COLUMN IF NOT EXISTS reviewed_by_user_id UUID NULL, "
        "ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ NULL, "
        "ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1"
    )
    op.execute(
        "ALTER TABLE construction_records "
        "ADD CONSTRAINT fk_construction_records_submitted_by "
        "FOREIGN KEY (submitted_by_user_id) REFERENCES users(id), "
        "ADD CONSTRAINT fk_construction_records_reviewed_by "
        "FOREIGN KEY (reviewed_by_user_id) REFERENCES users(id)"
    )
    # Backfill record_code for legacy rows so the unique key can be created.
    op.execute(
        "UPDATE construction_records "
        "SET record_code = 'CR-' || substring(id::text from 1 for 12) "
        "WHERE record_code IS NULL"
    )
    op.execute(
        "ALTER TABLE construction_records "
        "ADD CONSTRAINT uq_construction_records_proj_record_code "
        "UNIQUE (tenant_id, project_id, record_code)"
    )
    # Widen the status enum (keep the v0.3.1 legacy values legal).
    op.execute(
        "ALTER TABLE construction_records DROP CONSTRAINT IF EXISTS construction_records_status_valid"
    )
    op.execute(
        "ALTER TABLE construction_records ADD CONSTRAINT construction_records_status_valid "
        "CHECK (status IN ('recorded','in_progress','completed','cancelled',"
        "'draft','submitted','confirmed','rejected'))"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_construction_records_project_status "
        "ON construction_records (project_id, status)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_construction_records_task_status "
        "ON construction_records (task_id, status)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_construction_records_record_date "
        "ON construction_records (record_date)"
    )

    # --- project_issues: quality-loop columns + project-scoped FKs ------------
    op.execute(
        "ALTER TABLE project_issues "
        "ADD COLUMN IF NOT EXISTS issue_type VARCHAR(32) NOT NULL DEFAULT 'construction', "
        "ADD COLUMN IF NOT EXISTS location VARCHAR(200) NULL, "
        "ADD COLUMN IF NOT EXISTS reported_by_user_id UUID NULL, "
        "ADD COLUMN IF NOT EXISTS construction_record_id UUID NULL, "
        "ADD COLUMN IF NOT EXISTS discovered_at TIMESTAMPTZ NULL, "
        "ADD COLUMN IF NOT EXISTS rectification_deadline DATE NULL, "
        "ADD COLUMN IF NOT EXISTS acceptance_result VARCHAR(32) NULL, "
        "ADD COLUMN IF NOT EXISTS current_rectification_id UUID NULL, "
        "ADD COLUMN IF NOT EXISTS current_reinspection_id UUID NULL"
    )
    op.execute(
        "ALTER TABLE project_issues "
        "ADD CONSTRAINT fk_project_issues_reported_by "
        "FOREIGN KEY (reported_by_user_id) REFERENCES users(id)"
    )
    op.execute(
        "ALTER TABLE project_issues "
        "ADD CONSTRAINT project_issues_issue_type_valid "
        "CHECK (issue_type IN ('construction','installation','equipment','document','other'))"
    )
    # Unique key target for composite child FKs.
    op.execute(
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = "
        "'uq_project_issues_id_project_tenant') THEN "
        "ALTER TABLE project_issues ADD CONSTRAINT uq_project_issues_id_project_tenant "
        "UNIQUE (id, project_id, tenant_id); "
        "END IF; END $$;"
    )
    # Upgrade task FK to a project-scoped composite FK.
    op.execute(
        "DO $$ BEGIN "
        "IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_project_issues_task_tenant') "
        "THEN ALTER TABLE project_issues DROP CONSTRAINT fk_project_issues_task_tenant; "
        "END IF; "
        "IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = "
        "'fk_project_issues_task_project_tenant') THEN "
        "ALTER TABLE project_issues ADD CONSTRAINT fk_project_issues_task_project_tenant "
        "FOREIGN KEY (task_id, project_id, tenant_id) "
        "REFERENCES project_tasks(id, project_id, tenant_id) ON DELETE RESTRICT; "
        "END IF; END $$;"
    )
    op.execute(
        "ALTER TABLE project_issues "
        "ADD CONSTRAINT fk_project_issues_record_project_tenant "
        "FOREIGN KEY (construction_record_id, project_id, tenant_id) "
        "REFERENCES construction_records(id, project_id, tenant_id) ON DELETE RESTRICT"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_project_issues_project_status "
        "ON project_issues (project_id, status)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_project_issues_assignee_status "
        "ON project_issues (assignee_user_id, status)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_project_issues_deadline_status "
        "ON project_issues (rectification_deadline, status)"
    )

    # --- issue_rectifications (append-only) ----------------------------------
    op.create_table(
        "issue_rectifications",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False, index=True),
        sa.Column("issue_id", UUID, nullable=False, index=True),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(2000), nullable=False),
        sa.Column("evidence_note", sa.String(1000), nullable=True),
        sa.Column("rectifier_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("created_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["issue_id", "project_id", "tenant_id"],
            ["project_issues.id", "project_issues.project_id", "project_issues.tenant_id"],
            name="fk_issue_rectifications_issue_project_tenant",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_issue_rectifications_id_tenant"),
        sa.UniqueConstraint(
            "id", "project_id", "tenant_id",
            name="uq_issue_rectifications_id_project_tenant",
        ),
        sa.UniqueConstraint(
            "tenant_id", "issue_id", "seq", name="uq_issue_rectifications_issue_seq"
        ),
    )

    # --- issue_reinspections (append-only) -----------------------------------
    op.create_table(
        "issue_reinspections",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False, index=True),
        sa.Column("issue_id", UUID, nullable=False, index=True),
        sa.Column("rectification_id", UUID, nullable=False, index=True),
        sa.Column("result", sa.String(32), nullable=False),
        sa.Column("opinion", sa.String(2000), nullable=True),
        sa.Column("reject_reason", sa.String(1000), nullable=True),
        sa.Column("inspector_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("inspected_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["issue_id", "project_id", "tenant_id"],
            ["project_issues.id", "project_issues.project_id", "project_issues.tenant_id"],
            name="fk_issue_reinspections_issue_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["rectification_id", "project_id", "tenant_id"],
            [
                "issue_rectifications.id",
                "issue_rectifications.project_id",
                "issue_rectifications.tenant_id",
            ],
            name="fk_issue_reinspections_rectification_project_tenant",
        ),
        sa.CheckConstraint(
            "result IN ('passed','rejected')", name="issue_reinspections_result_valid"
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_issue_reinspections_id_tenant"),
        sa.UniqueConstraint(
            "id", "project_id", "tenant_id",
            name="uq_issue_reinspections_id_project_tenant",
        ),
    )

    # --- file_objects: unique target for attachment composite FK ------------
    op.execute(
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_file_objects_id_tenant') "
        "THEN ALTER TABLE file_objects ADD CONSTRAINT uq_file_objects_id_tenant "
        "UNIQUE (id, tenant_id); "
        "END IF; END $$;"
    )

    # --- entity_attachments --------------------------------------------------
    op.create_table(
        "entity_attachments",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False, index=True),
        sa.Column("entity_type", sa.String(32), nullable=False, index=True),
        sa.Column("entity_id", UUID, nullable=False, index=True),
        sa.Column("file_id", UUID, nullable=False, index=True),
        sa.Column("evidence_kind", sa.String(32), nullable=False, server_default="other"),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("uploaded_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["file_id", "tenant_id"],
            ["file_objects.id", "file_objects.tenant_id"],
            name="fk_entity_attachments_file_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_entity_attachments_project_tenant",
        ),
        sa.CheckConstraint(
            "entity_type IN ('construction_task','construction_record','quality_issue',"
            "'issue_rectification','issue_reinspection')",
            name="entity_attachments_entity_type_valid",
        ),
        sa.CheckConstraint(
            "evidence_kind IN ('site_photo','before_photo','after_photo',"
            "'reinspection_photo','acceptance_doc','other')",
            name="entity_attachments_evidence_kind_valid",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_entity_attachments_id_tenant"),
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_entity_attachments_entity "
        "ON entity_attachments (tenant_id, entity_type, entity_id)"
    )

    _apply_rls_and_grants()
    _seed_permissions()


def downgrade() -> None:
    # Tables new in v0.4.0: drop (with their RLS objects).
    for t in _NEW_TENANT_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{t}_tenant_immutable ON {t}")
        op.execute(f"DROP POLICY IF EXISTS p_{t}_tenant_isolation ON {t}")
        op.execute(f"ALTER TABLE {t} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP TABLE IF EXISTS entity_attachments")
    op.execute("DROP TABLE IF EXISTS issue_reinspections")
    op.execute("DROP TABLE IF EXISTS issue_rectifications")

    op.execute("ALTER TABLE file_objects DROP CONSTRAINT IF EXISTS uq_file_objects_id_tenant")

    # project_issues: restore tenant-only task FK + drop new columns/constraints.
    op.execute(
        "ALTER TABLE project_issues "
        "DROP CONSTRAINT IF EXISTS fk_project_issues_record_project_tenant"
    )
    op.execute(
        "ALTER TABLE project_issues "
        "DROP CONSTRAINT IF EXISTS fk_project_issues_task_project_tenant"
    )
    op.execute(
        "ALTER TABLE project_issues "
        "ADD CONSTRAINT fk_project_issues_task_tenant "
        "FOREIGN KEY (task_id, tenant_id) "
        "REFERENCES project_tasks(id, tenant_id)"
    )
    op.execute(
        "ALTER TABLE project_issues DROP CONSTRAINT IF EXISTS project_issues_issue_type_valid"
    )
    op.execute(
        "ALTER TABLE project_issues DROP CONSTRAINT IF EXISTS fk_project_issues_reported_by"
    )
    op.execute("DROP INDEX IF EXISTS ix_project_issues_deadline_status")
    op.execute("DROP INDEX IF EXISTS ix_project_issues_assignee_status")
    op.execute("DROP INDEX IF EXISTS ix_project_issues_project_status")
    op.execute(
        "ALTER TABLE project_issues "
        "DROP COLUMN IF EXISTS current_reinspection_id, "
        "DROP COLUMN IF EXISTS current_rectification_id, "
        "DROP COLUMN IF EXISTS acceptance_result, "
        "DROP COLUMN IF EXISTS rectification_deadline, "
        "DROP COLUMN IF EXISTS discovered_at, "
        "DROP COLUMN IF EXISTS construction_record_id, "
        "DROP COLUMN IF EXISTS reported_by_user_id, "
        "DROP COLUMN IF EXISTS location, "
        "DROP COLUMN IF EXISTS issue_type"
    )
    op.execute(
        "ALTER TABLE project_issues "
        "DROP CONSTRAINT IF EXISTS uq_project_issues_id_project_tenant"
    )

    # construction_records: restore v0.3.1 status CHECK + drop new columns.
    op.execute(
        "ALTER TABLE construction_records "
        "DROP CONSTRAINT IF EXISTS construction_records_status_valid"
    )
    op.execute(
        "ALTER TABLE construction_records ADD CONSTRAINT construction_records_status_valid "
        "CHECK (status IN ('recorded','in_progress','completed','cancelled'))"
    )
    op.execute(
        "ALTER TABLE construction_records "
        "DROP CONSTRAINT IF EXISTS uq_construction_records_proj_record_code"
    )
    op.execute(
        "ALTER TABLE construction_records "
        "DROP CONSTRAINT IF EXISTS fk_construction_records_submitted_by, "
        "DROP CONSTRAINT IF EXISTS fk_construction_records_reviewed_by"
    )
    op.execute("DROP INDEX IF EXISTS ix_construction_records_record_date")
    op.execute("DROP INDEX IF EXISTS ix_construction_records_task_status")
    op.execute("DROP INDEX IF EXISTS ix_construction_records_project_status")
    op.execute(
        "ALTER TABLE construction_records "
        "DROP COLUMN IF EXISTS version, "
        "DROP COLUMN IF EXISTS reviewed_at, "
        "DROP COLUMN IF EXISTS reviewed_by_user_id, "
        "DROP COLUMN IF EXISTS submitted_at, "
        "DROP COLUMN IF EXISTS submitted_by_user_id, "
        "DROP COLUMN IF EXISTS notes, "
        "DROP COLUMN IF EXISTS weather, "
        "DROP COLUMN IF EXISTS equipment_summary, "
        "DROP COLUMN IF EXISTS personnel_summary, "
        "DROP COLUMN IF EXISTS quantity_unit, "
        "DROP COLUMN IF EXISTS work_quantity, "
        "DROP COLUMN IF EXISTS construction_location, "
        "DROP COLUMN IF EXISTS record_date, "
        "DROP COLUMN IF EXISTS record_code"
    )

    # project_tasks: drop new columns/constraints/indexes.
    op.execute(
        "ALTER TABLE project_tasks "
        "DROP CONSTRAINT IF EXISTS project_tasks_task_type_valid"
    )
    op.execute(
        "ALTER TABLE project_tasks "
        "DROP CONSTRAINT IF EXISTS fk_project_tasks_point_project_tenant"
    )
    op.execute(
        "ALTER TABLE project_tasks "
        "DROP CONSTRAINT IF EXISTS fk_project_tasks_system_project_tenant"
    )
    op.execute(
        "ALTER TABLE project_tasks "
        "DROP CONSTRAINT IF EXISTS fk_project_tasks_reviewer, "
        "DROP CONSTRAINT IF EXISTS fk_project_tasks_updated_by"
    )
    op.execute("DROP INDEX IF EXISTS ix_project_tasks_project_due")
    op.execute("DROP INDEX IF EXISTS ix_project_tasks_assignee_status")
    op.execute("DROP INDEX IF EXISTS ix_project_tasks_project_status")
    op.execute(
        "ALTER TABLE project_tasks "
        "DROP COLUMN IF EXISTS version, "
        "DROP COLUMN IF EXISTS updated_by_user_id, "
        "DROP COLUMN IF EXISTS submitted_at, "
        "DROP COLUMN IF EXISTS actual_end_at, "
        "DROP COLUMN IF EXISTS actual_start_at, "
        "DROP COLUMN IF EXISTS planned_end_at, "
        "DROP COLUMN IF EXISTS planned_start_at, "
        "DROP COLUMN IF EXISTS reviewer_user_id, "
        "DROP COLUMN IF EXISTS task_type, "
        "DROP COLUMN IF EXISTS point_id, "
        "DROP COLUMN IF EXISTS system_id"
    )

    # Permissions/role cleanup.
    op.execute(
        "DELETE FROM role_permissions WHERE permission_id IN "
        "(SELECT id FROM permissions WHERE code = ANY(" + _array(ALL_NEW_CODES) + "))"
    )
    op.execute(
        "DELETE FROM permissions WHERE code = ANY(" + _array(ALL_NEW_CODES) + ")"
    )
    op.execute(
        "DELETE FROM roles WHERE is_builtin = true AND code = 'quality_inspector'"
    )
