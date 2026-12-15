"""v0.6.0 commissioning, testing and acceptance loop

Revision ID: 0014_v060_commissioning
Revises: 0013_v050_project_execution
Create Date: 2026-12-16

Forward-only, additive migration:

1. ``commissioning_tasks`` + ``commissioning_items`` + append-only
   ``commissioning_history`` — the professional test/commissioning loop
   (plan → execute → pass/fail/blocked → retest), with a task-level result
   that is always backed by an append-only history row.
2. ``acceptances`` — sub-item / batch acceptance records with an explicit
   draft → submitted → accepted|rejected lifecycle and optimistic locking.
3. ``project_issues`` gains nullable ``system_id`` / ``point_id`` /
   ``equipment_id`` with project-scoped composite foreign keys so a quality
   issue can be raised directly against the object an acceptance evaluates.
4. ``entity_attachments`` entity-type CHECK is widened (never narrowed) to
   allow evidence on commissioning tasks/items and acceptances.
5. RLS / FORCE RLS / tenant-immutable triggers / grants for every new table
   (``commissioning_history`` is append-only: SELECT+INSERT only).
6. Five new permission codes seeded and granted to the builtin roles exactly
   as declared in ``app/modules/tenancy/catalog.py``.

No existing row is rewritten: every new column is nullable, every new table
starts empty, and no physical deletion of history is performed by upgrade.
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# NOTE: alembic_version.version_num is varchar(32) — keep revisions <= 32 chars.
revision = "0014_v060_commissioning"
down_revision = "0013_v050_project_execution"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
NOW = sa.text("now()")

NEW_TABLES = (
    "commissioning_tasks",
    "commissioning_items",
    "commissioning_history",
    "acceptances",
)

APPEND_ONLY_TABLES = ("commissioning_history",)

NEW_PERMISSIONS = (
    (
        "commissioning.read",
        "Read commissioning tasks",
        "View commissioning tasks, results, history and project fulfilment summary",
    ),
    (
        "commissioning.manage",
        "Manage commissioning tasks",
        "Create and update commissioning tasks and their check items",
    ),
    (
        "commissioning.execute",
        "Execute commissioning tests",
        "Submit test results, cancel a task and register a retest",
    ),
    (
        "acceptance.read",
        "Read acceptances",
        "View acceptance records and their decisions",
    ),
    (
        "acceptance.manage",
        "Manage acceptances",
        "Create, submit and decide sub-item / batch acceptances",
    ),
)

ALL_NEW_CODES = [code for code, _, _ in NEW_PERMISSIONS]


def _array(codes) -> str:
    return "ARRAY[" + ",".join("'" + c + "'" for c in codes) + "]"


def _apply_rls_and_grants(table: str, *, append_only: bool = False) -> None:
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
    if append_only:
        op.execute(f"GRANT SELECT, INSERT ON {table} TO app_runtime")
        op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON {table} FROM app_runtime")
        op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON {table} FROM restore_operator")
    else:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO app_runtime")
    op.execute(f"GRANT SELECT ON {table} TO backup_operator")


def _add_issue_links() -> None:
    """Add the three nullable object links to ``project_issues``."""
    for column in ("system_id", "point_id", "equipment_id"):
        op.execute(
            f"ALTER TABLE project_issues ADD COLUMN IF NOT EXISTS {column} uuid NULL"
        )
        op.execute(
            f"CREATE INDEX IF NOT EXISTS ix_project_issues_{column} "
            f"ON project_issues ({column})"
        )

    pairs = (
        (
            "fk_project_issues_system_project_tenant",
            "system_id",
            "engineering_systems",
        ),
        ("fk_project_issues_point_project_tenant", "point_id", "location_points"),
        ("fk_project_issues_equipment_project_tenant", "equipment_id", "equipment"),
    )
    for name, column, target in pairs:
        op.execute(
            f"""
            DO $$ BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint WHERE conname = '{name}'
                ) THEN
                    ALTER TABLE project_issues
                        ADD CONSTRAINT {name}
                        FOREIGN KEY ({column}, project_id, tenant_id)
                        REFERENCES {target}(id, project_id, tenant_id);
                END IF;
            END $$;
            """
        )


def _widen_attachment_entity_types() -> None:
    """Widen (never narrow) the entity-type CHECK for evidence attachments."""
    op.execute(
        "ALTER TABLE entity_attachments DROP CONSTRAINT IF EXISTS "
        "entity_attachments_entity_type_valid"
    )
    op.execute(
        "ALTER TABLE entity_attachments ADD CONSTRAINT "
        "entity_attachments_entity_type_valid CHECK (entity_type IN ("
        "'construction_task','construction_record','quality_issue',"
        "'issue_rectification','issue_reinspection',"
        "'commissioning_task','commissioning_item','acceptance'))"
    )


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
    # tenant owners / admins already hold every permission via _all(); the
    # inserts below keep migrated tenants consistent with the catalog.
    op.execute(
        f"""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r JOIN permissions p ON p.code = ANY({_array(ALL_NEW_CODES)})
        WHERE r.is_builtin = true AND r.code IN ('tenant_owner','tenant_admin','project_manager')
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        f"""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r
        JOIN permissions p ON p.code = ANY({_array(
            ("commissioning.read", "commissioning.execute", "acceptance.read", "acceptance.manage")
        )})
        WHERE r.is_builtin = true AND r.code = 'quality_inspector'
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        f"""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r
        JOIN permissions p ON p.code = ANY({_array(("commissioning.read", "acceptance.read"))})
        WHERE r.is_builtin = true AND r.code IN ('member','viewer')
        ON CONFLICT DO NOTHING
        """
    )


def upgrade() -> None:
    # --- commissioning tasks ----------------------------------------------
    op.create_table(
        "commissioning_tasks",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("system_id", UUID, nullable=True),
        sa.Column("point_id", UUID, nullable=True),
        sa.Column("equipment_id", UUID, nullable=True),
        sa.Column("wbs_node_id", UUID, nullable=True),
        sa.Column("construction_task_id", UUID, nullable=True),
        sa.Column("task_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.String(2000), nullable=True),
        sa.Column("planned_date", sa.Date(), nullable=True),
        sa.Column("executed_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="planned"),
        sa.Column("result", sa.String(32), nullable=True),
        sa.Column("issue_id", UUID, nullable=True),
        sa.Column("result_note", sa.String(2000), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("updated_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint(
            "tenant_id", "project_id", "task_code",
            name="uq_commissioning_tasks_proj_code",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_commissioning_tasks_id_tenant"),
        sa.UniqueConstraint(
            "id", "project_id", "tenant_id",
            name="uq_commissioning_tasks_id_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_commissioning_tasks_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["system_id", "project_id", "tenant_id"],
            [
                "engineering_systems.id",
                "engineering_systems.project_id",
                "engineering_systems.tenant_id",
            ],
            name="fk_commissioning_tasks_system_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["point_id", "project_id", "tenant_id"],
            [
                "location_points.id",
                "location_points.project_id",
                "location_points.tenant_id",
            ],
            name="fk_commissioning_tasks_point_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["equipment_id", "project_id", "tenant_id"],
            ["equipment.id", "equipment.project_id", "equipment.tenant_id"],
            name="fk_commissioning_tasks_equipment_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["wbs_node_id", "project_id", "tenant_id"],
            ["wbs_nodes.id", "wbs_nodes.project_id", "wbs_nodes.tenant_id"],
            name="fk_commissioning_tasks_wbs_project_tenant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["construction_task_id", "project_id", "tenant_id"],
            [
                "project_tasks.id",
                "project_tasks.project_id",
                "project_tasks.tenant_id",
            ],
            name="fk_commissioning_tasks_construction_task_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["issue_id", "project_id", "tenant_id"],
            [
                "project_issues.id",
                "project_issues.project_id",
                "project_issues.tenant_id",
            ],
            name="fk_commissioning_tasks_issue_project_tenant",
        ),
        sa.CheckConstraint(
            "status IN ('planned','executed','passed','failed','blocked','cancelled')",
            name="commissioning_tasks_status_valid",
        ),
        sa.CheckConstraint(
            "result IS NULL OR result IN ('pass','fail','blocked')",
            name="commissioning_tasks_result_valid",
        ),
        # ``IS TRUE`` matters: PostgreSQL treats a NULL CHECK result as
        # satisfied, and ``result = 'fail'`` is NULL when result is NULL.
        sa.CheckConstraint(
            "CASE status "
            "WHEN 'planned' THEN (result IS NULL) "
            "WHEN 'executed' THEN (result IS NOT NULL) "
            "WHEN 'passed' THEN (result = 'pass') "
            "WHEN 'failed' THEN (result = 'fail') "
            "WHEN 'blocked' THEN (result = 'blocked') "
            "WHEN 'cancelled' THEN (result IS NULL) "
            "ELSE false END IS TRUE",
            name="commissioning_tasks_status_result_consistent",
        ),
        sa.CheckConstraint(
            "(result IS DISTINCT FROM 'fail') OR issue_id IS NOT NULL",
            name="commissioning_tasks_failure_requires_issue",
        ),
        sa.CheckConstraint("version >= 1", name="commissioning_tasks_version_positive"),
    )
    op.execute(
        "CREATE INDEX ix_commissioning_tasks_project_status "
        "ON commissioning_tasks (project_id, status)"
    )
    op.execute(
        "CREATE INDEX ix_commissioning_tasks_project_system "
        "ON commissioning_tasks (project_id, system_id)"
    )
    op.execute(
        "CREATE INDEX ix_commissioning_tasks_issue ON commissioning_tasks (issue_id)"
    )
    op.execute(
        "CREATE INDEX ix_commissioning_tasks_construction_task "
        "ON commissioning_tasks (construction_task_id)"
    )

    # --- check items -------------------------------------------------------
    op.create_table(
        "commissioning_items",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("task_id", UUID, nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("result", sa.String(32), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.String(1000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("id", "tenant_id", name="uq_commissioning_items_id_tenant"),
        sa.UniqueConstraint("task_id", "seq", name="uq_commissioning_items_task_seq"),
        sa.ForeignKeyConstraint(
            ["task_id", "project_id", "tenant_id"],
            [
                "commissioning_tasks.id",
                "commissioning_tasks.project_id",
                "commissioning_tasks.tenant_id",
            ],
            name="fk_commissioning_items_task_project_tenant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_commissioning_items_project_tenant",
        ),
        sa.CheckConstraint("seq >= 1", name="commissioning_items_seq_positive"),
        sa.CheckConstraint(
            "result IS NULL OR result IN ('pass','fail','blocked','not_applicable')",
            name="commissioning_items_result_valid",
        ),
    )

    # --- append-only execution history ------------------------------------
    op.create_table(
        "commissioning_history",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("task_id", UUID, nullable=False),
        sa.Column("from_status", sa.String(32), nullable=True),
        sa.Column("to_status", sa.String(32), nullable=False),
        sa.Column("from_result", sa.String(32), nullable=True),
        sa.Column("to_result", sa.String(32), nullable=True),
        sa.Column("reason", sa.String(1000), nullable=True),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("id", "tenant_id", name="uq_commissioning_history_id_tenant"),
        sa.ForeignKeyConstraint(
            ["task_id", "project_id", "tenant_id"],
            [
                "commissioning_tasks.id",
                "commissioning_tasks.project_id",
                "commissioning_tasks.tenant_id",
            ],
            name="fk_commissioning_history_task_project_tenant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_commissioning_history_project_tenant",
        ),
        sa.CheckConstraint(
            "from_status IN ('planned','executed','passed','failed','blocked','cancelled')",
            name="commissioning_history_from_status_valid",
        ),
        sa.CheckConstraint(
            "to_status IN ('planned','executed','passed','failed','blocked','cancelled')",
            name="commissioning_history_to_status_valid",
        ),
    )
    op.execute(
        "CREATE INDEX ix_commissioning_history_task "
        "ON commissioning_history (task_id, created_at)"
    )

    # --- acceptances -------------------------------------------------------
    op.create_table(
        "acceptances",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("acceptance_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("system_id", UUID, nullable=True),
        sa.Column("point_id", UUID, nullable=True),
        sa.Column("equipment_id", UUID, nullable=True),
        sa.Column("wbs_node_id", UUID, nullable=True),
        sa.Column("scope_note", sa.String(2000), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("conclusion", sa.String(2000), nullable=True),
        sa.Column("reject_reason", sa.String(1000), nullable=True),
        sa.Column("acceptance_date", sa.Date(), nullable=True),
        sa.Column("submitted_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("updated_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint(
            "tenant_id", "project_id", "acceptance_code",
            name="uq_acceptances_proj_code",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_acceptances_id_tenant"),
        sa.UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_acceptances_id_project_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_acceptances_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["system_id", "project_id", "tenant_id"],
            [
                "engineering_systems.id",
                "engineering_systems.project_id",
                "engineering_systems.tenant_id",
            ],
            name="fk_acceptances_system_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["point_id", "project_id", "tenant_id"],
            [
                "location_points.id",
                "location_points.project_id",
                "location_points.tenant_id",
            ],
            name="fk_acceptances_point_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["equipment_id", "project_id", "tenant_id"],
            ["equipment.id", "equipment.project_id", "equipment.tenant_id"],
            name="fk_acceptances_equipment_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["wbs_node_id", "project_id", "tenant_id"],
            ["wbs_nodes.id", "wbs_nodes.project_id", "wbs_nodes.tenant_id"],
            name="fk_acceptances_wbs_project_tenant",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('draft','submitted','accepted','rejected')",
            name="acceptances_status_valid",
        ),
        sa.CheckConstraint(
            "(status <> 'submitted' OR submitted_at IS NOT NULL) "
            "AND (status <> 'accepted' OR (decided_by_user_id IS NOT NULL "
            "AND decided_at IS NOT NULL)) "
            "AND (status <> 'rejected' OR reject_reason IS NOT NULL)",
            name="acceptances_status_timestamps",
        ),
        sa.CheckConstraint(
            "((system_id IS NOT NULL)::int + (point_id IS NOT NULL)::int "
            "+ (equipment_id IS NOT NULL)::int) = 1",
            name="acceptances_exactly_one_object",
        ),
        sa.CheckConstraint("version >= 1", name="acceptances_version_positive"),
    )
    op.execute("CREATE INDEX ix_acceptances_project_status ON acceptances (project_id, status)")
    op.execute(
        "CREATE INDEX ix_acceptances_project_system ON acceptances (project_id, system_id)"
    )

    # --- issue object links + evidence scope ------------------------------
    _add_issue_links()
    _widen_attachment_entity_types()

    # --- RLS + grants ------------------------------------------------------
    for table in NEW_TABLES:
        _apply_rls_and_grants(table, append_only=table in APPEND_ONLY_TABLES)

    # --- permissions -------------------------------------------------------
    _seed_permissions()


def downgrade() -> None:
    op.execute(
        "DELETE FROM role_permissions WHERE permission_id IN "
        "(SELECT id FROM permissions WHERE code IN ("
        + ",".join(f"'{c}'" for c in ALL_NEW_CODES)
        + "))"
    )
    op.execute(
        "DELETE FROM permissions WHERE code IN ("
        + ",".join(f"'{c}'" for c in ALL_NEW_CODES)
        + ")"
    )

    # Restore the v0.5.0 evidence entity-type vocabulary (links created by
    # v0.6.0 would be dropped with their tables anyway).
    op.execute(
        "ALTER TABLE entity_attachments DROP CONSTRAINT IF EXISTS "
        "entity_attachments_entity_type_valid"
    )
    op.execute(
        "ALTER TABLE entity_attachments ADD CONSTRAINT "
        "entity_attachments_entity_type_valid CHECK (entity_type IN ("
        "'construction_task','construction_record','quality_issue',"
        "'issue_rectification','issue_reinspection'))"
    )

    for name, column in (
        ("fk_project_issues_equipment_project_tenant", "equipment_id"),
        ("fk_project_issues_point_project_tenant", "point_id"),
        ("fk_project_issues_system_project_tenant", "system_id"),
    ):
        op.execute(f"ALTER TABLE project_issues DROP CONSTRAINT IF EXISTS {name}")
        op.execute(f"DROP INDEX IF EXISTS ix_project_issues_{column}")
        op.execute(f"ALTER TABLE project_issues DROP COLUMN IF EXISTS {column}")

    for table in reversed(NEW_TABLES):
        op.drop_table(table)
