"""v0.5.0 project execution: WBS, quantities, task linkage and file GC

Revision ID: 0013_v050_project_execution
Revises: 0012_v041_integrity_hardening
Create Date: 2026-12-16

Forward-only, additive migration:

1. ``wbs_nodes`` + append-only ``wbs_node_history`` — project work breakdown.
2. ``quantity_items`` + append-only ``quantity_revisions`` and
   ``quantity_progress_entries`` / ``quantity_progress_history``.
3. ``task_quantity_links`` and ``project_tasks.wbs_node_id`` (nullable).
4. ``file_gc_jobs`` — attachment physical-reclamation lifecycle.
5. RLS / FORCE RLS / tenant-immutable triggers / grants for every new table.
6. Six new permission codes seeded and granted to builtin roles
   (``gc.admin`` is restricted to tenant administrators).

No existing data is rewritten; new task column is nullable, and no GC job is
pre-created (physical deletion must never start from a migration).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013_v050_project_execution"
down_revision = "0012_v041_integrity_hardening"
branch_labels = None
depends_on = None

NEW_TABLES = (
    "wbs_nodes",
    "wbs_node_history",
    "quantity_items",
    "quantity_revisions",
    "quantity_progress_entries",
    "quantity_progress_history",
    "task_quantity_links",
    "file_gc_jobs",
)

APPEND_ONLY_TABLES = (
    "wbs_node_history",
    "quantity_revisions",
    "quantity_progress_history",
)

NEW_PERMISSIONS = (
    ("wbs.read", "View WBS", "View the project work breakdown structure"),
    ("wbs.manage", "Manage WBS", "Create, update, move and archive WBS nodes"),
    ("quantity.read", "View quantities", "View quantity items and progress entries"),
    ("quantity.manage", "Manage quantities", "Create/update quantity items and submit completed quantities"),
    ("quantity.approve", "Approve quantities", "Approve quantity baselines and confirm completed quantities"),
    ("gc.admin", "Administer file GC", "Scan, dry-run, enqueue and execute attachment garbage collection"),
)

UUID = postgresql.UUID(as_uuid=True)
NOW = sa.text("now()")


def _bind():
    return op.get_bind()


def _apply_rls_and_grants(table: str, *, append_only: bool = False) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"DROP POLICY IF EXISTS p_{table}_tenant_isolation ON {table}")
    op.execute(
        f"CREATE POLICY p_{table}_tenant_isolation ON {table} "
        "USING (tenant_id = app_current_tenant()) "
        "WITH CHECK (tenant_id = app_current_tenant())"
    )
    op.execute(
        f"DROP TRIGGER IF EXISTS trg_{table}_tenant_immutable ON {table}"
    )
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


def _tenant_fk(table: str) -> None:  # documentation helper, not used directly
    return None


def upgrade() -> None:
    # --- WBS ---------------------------------------------------------------
    op.create_table(
        "wbs_nodes",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("parent_id", UUID, nullable=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("node_type", sa.String(32), nullable=False, server_default="work_package"),
        sa.Column("description", sa.String(2000), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("updated_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "project_id", "code", name="uq_wbs_nodes_proj_code"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_wbs_nodes_id_tenant"),
        sa.UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_wbs_nodes_id_project_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_wbs_nodes_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["parent_id", "project_id", "tenant_id"],
            ["wbs_nodes.id", "wbs_nodes.project_id", "wbs_nodes.tenant_id"],
            name="fk_wbs_nodes_parent_project_tenant",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("parent_id IS NULL OR parent_id <> id", name="wbs_nodes_no_self_parent"),
        sa.CheckConstraint("sort_order >= 0", name="wbs_nodes_sort_non_negative"),
        sa.CheckConstraint(
            "node_type IN ('phase','building','floor','area','work_package','other')",
            name="wbs_nodes_node_type_valid",
        ),
        sa.CheckConstraint("status IN ('active','archived')", name="wbs_nodes_status_valid"),
        sa.CheckConstraint("version >= 1", name="wbs_nodes_version_positive"),
    )
    op.execute("CREATE INDEX ix_wbs_nodes_project_parent ON wbs_nodes (project_id, parent_id)")
    op.execute(
        "CREATE INDEX ix_wbs_nodes_tenant_project_status "
        "ON wbs_nodes (tenant_id, project_id, status)"
    )

    op.create_table(
        "wbs_node_history",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("node_id", UUID, nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.Column("before", postgresql.JSONB, nullable=True),
        sa.Column("after", postgresql.JSONB, nullable=True),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("id", "tenant_id", name="uq_wbs_node_history_id_tenant"),
        sa.ForeignKeyConstraint(
            ["node_id", "project_id", "tenant_id"],
            ["wbs_nodes.id", "wbs_nodes.project_id", "wbs_nodes.tenant_id"],
            name="fk_wbs_node_history_node_project_tenant",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "action IN ('create','update','move','archive')",
            name="wbs_node_history_action_valid",
        ),
    )
    op.execute(
        "CREATE INDEX ix_wbs_node_history_node ON wbs_node_history (node_id, created_at)"
    )

    # --- Quantities --------------------------------------------------------
    op.create_table(
        "quantity_items",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("wbs_node_id", UUID, nullable=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("specification", sa.String(500), nullable=True),
        sa.Column("unit", sa.String(16), nullable=False, server_default="unit"),
        sa.Column("planned_quantity", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.Column("approved_quantity", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.Column("completed_quantity", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.Column("status", sa.String(32), nullable=False, server_default="planned"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("updated_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint(
            "tenant_id", "project_id", "code", name="uq_quantity_items_proj_code"
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_quantity_items_id_tenant"),
        sa.UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_quantity_items_id_project_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_quantity_items_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["wbs_node_id", "project_id", "tenant_id"],
            ["wbs_nodes.id", "wbs_nodes.project_id", "wbs_nodes.tenant_id"],
            name="fk_quantity_items_wbs_project_tenant",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("planned_quantity >= 0", name="quantity_items_planned_non_negative"),
        sa.CheckConstraint("approved_quantity >= 0", name="quantity_items_approved_non_negative"),
        sa.CheckConstraint("completed_quantity >= 0", name="quantity_items_completed_non_negative"),
        sa.CheckConstraint(
            "completed_quantity <= approved_quantity",
            name="quantity_items_completed_within_approved",
        ),
        sa.CheckConstraint(
            "status IN ('planned','approved','archived')", name="quantity_items_status_valid"
        ),
        sa.CheckConstraint("version >= 1", name="quantity_items_version_positive"),
    )
    op.execute(
        "CREATE INDEX ix_quantity_items_project_status ON quantity_items (project_id, status)"
    )
    op.execute("CREATE INDEX ix_quantity_items_wbs ON quantity_items (wbs_node_id)")

    op.create_table(
        "quantity_revisions",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("quantity_id", UUID, nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("change_kind", sa.String(32), nullable=False),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.Column("before", postgresql.JSONB, nullable=True),
        sa.Column("after", postgresql.JSONB, nullable=True),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("id", "tenant_id", name="uq_quantity_revisions_id_tenant"),
        sa.UniqueConstraint(
            "tenant_id", "quantity_id", "seq", name="uq_quantity_revisions_quantity_seq"
        ),
        sa.ForeignKeyConstraint(
            ["quantity_id", "project_id", "tenant_id"],
            ["quantity_items.id", "quantity_items.project_id", "quantity_items.tenant_id"],
            name="fk_quantity_revisions_quantity_project_tenant",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("seq >= 1", name="quantity_revisions_seq_positive"),
        sa.CheckConstraint(
            "change_kind IN ('create','update','approve','adjust','archive')",
            name="quantity_revisions_kind_valid",
        ),
    )
    op.execute(
        "CREATE INDEX ix_quantity_revisions_quantity ON quantity_revisions (quantity_id, seq)"
    )

    op.create_table(
        "quantity_progress_entries",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("quantity_id", UUID, nullable=False),
        sa.Column("task_id", UUID, nullable=True),
        sa.Column("entry_no", sa.String(64), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False, server_default="unit"),
        sa.Column("evidence_note", sa.String(1000), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="declared"),
        sa.Column("submitted_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("reviewed_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.String(1000), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("id", "tenant_id", name="uq_quantity_progress_entries_id_tenant"),
        sa.UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_quantity_progress_entries_id_project_tenant"
        ),
        sa.UniqueConstraint(
            "tenant_id", "entry_no", name="uq_quantity_progress_entries_entry_no"
        ),
        sa.ForeignKeyConstraint(
            ["quantity_id", "project_id", "tenant_id"],
            ["quantity_items.id", "quantity_items.project_id", "quantity_items.tenant_id"],
            name="fk_quantity_progress_entries_quantity_project_tenant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["task_id", "project_id", "tenant_id"],
            ["project_tasks.id", "project_tasks.project_id", "project_tasks.tenant_id"],
            name="fk_quantity_progress_entries_task_project_tenant",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("quantity > 0", name="quantity_progress_entries_quantity_positive"),
        sa.CheckConstraint(
            "status IN ('declared','confirmed','rejected','cancelled')",
            name="quantity_progress_entries_status_valid",
        ),
        sa.CheckConstraint("version >= 1", name="quantity_progress_entries_version_positive"),
        sa.CheckConstraint(
            "(status = 'confirmed' AND reviewed_by_user_id IS NOT NULL "
            "AND reviewed_at IS NOT NULL) OR status <> 'confirmed'",
            name="quantity_progress_entries_confirmed_review",
        ),
    )
    op.execute(
        "CREATE INDEX ix_quantity_progress_entries_quantity_status "
        "ON quantity_progress_entries (quantity_id, status)"
    )
    op.execute(
        "CREATE INDEX ix_quantity_progress_entries_task ON quantity_progress_entries (task_id)"
    )

    op.create_table(
        "quantity_progress_history",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("entry_id", UUID, nullable=False),
        sa.Column("from_status", sa.String(32), nullable=True),
        sa.Column("to_status", sa.String(32), nullable=False),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("id", "tenant_id", name="uq_quantity_progress_history_id_tenant"),
        sa.ForeignKeyConstraint(
            ["entry_id", "project_id", "tenant_id"],
            [
                "quantity_progress_entries.id",
                "quantity_progress_entries.project_id",
                "quantity_progress_entries.tenant_id",
            ],
            name="fk_quantity_progress_history_entry_project_tenant",
            ondelete="RESTRICT",
        ),
    )
    op.execute(
        "CREATE INDEX ix_quantity_progress_history_entry "
        "ON quantity_progress_history (entry_id, created_at)"
    )

    op.create_table(
        "task_quantity_links",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("task_id", UUID, nullable=False),
        sa.Column("quantity_id", UUID, nullable=False),
        sa.Column("created_by_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint(
            "tenant_id", "task_id", "quantity_id", name="uq_task_quantity_links_task_quantity"
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_task_quantity_links_id_tenant"),
        sa.ForeignKeyConstraint(
            ["task_id", "project_id", "tenant_id"],
            ["project_tasks.id", "project_tasks.project_id", "project_tasks.tenant_id"],
            name="fk_task_quantity_links_task_project_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["quantity_id", "project_id", "tenant_id"],
            ["quantity_items.id", "quantity_items.project_id", "quantity_items.tenant_id"],
            name="fk_task_quantity_links_quantity_project_tenant",
            ondelete="CASCADE",
        ),
    )
    op.execute(
        "CREATE INDEX ix_task_quantity_links_quantity ON task_quantity_links (quantity_id)"
    )

    # --- Task → WBS --------------------------------------------------------
    op.execute("ALTER TABLE project_tasks ADD COLUMN wbs_node_id uuid NULL")
    op.execute(
        "ALTER TABLE project_tasks ADD CONSTRAINT fk_project_tasks_wbs_project_tenant "
        "FOREIGN KEY (wbs_node_id, project_id, tenant_id) "
        "REFERENCES wbs_nodes (id, project_id, tenant_id) ON DELETE RESTRICT"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_project_tasks_wbs ON project_tasks (wbs_node_id)"
    )

    # --- File GC -----------------------------------------------------------
    op.create_table(
        "file_gc_jobs",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("file_object_id", UUID, nullable=False),
        sa.Column("project_id", UUID, nullable=True),
        sa.Column("candidate_reason", sa.String(500), nullable=True),
        sa.Column("eligible_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="candidate"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_owner", sa.String(200), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.String(64), nullable=True),
        sa.Column("last_error_summary", sa.String(500), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "file_object_id", name="uq_file_gc_jobs_file"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_file_gc_jobs_id_tenant"),
        sa.ForeignKeyConstraint(
            ["file_object_id", "tenant_id"],
            ["file_objects.id", "file_objects.tenant_id"],
            name="fk_file_gc_jobs_file_tenant",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('candidate','pending','leased','deleting','deleted',"
            "'failed_retryable','failed_terminal','cancelled','protected')",
            name="file_gc_jobs_status_valid",
        ),
        sa.CheckConstraint("attempt_count >= 0", name="file_gc_jobs_attempt_non_negative"),
    )
    op.execute("CREATE INDEX ix_file_gc_jobs_tenant_status ON file_gc_jobs (tenant_id, status)")
    op.execute("CREATE INDEX ix_file_gc_jobs_retry ON file_gc_jobs (status, next_retry_at)")
    op.execute("CREATE INDEX ix_file_gc_jobs_lease ON file_gc_jobs (status, lease_expires_at)")

    # --- RLS + grants ------------------------------------------------------
    for table in NEW_TABLES:
        _apply_rls_and_grants(table, append_only=table in APPEND_ONLY_TABLES)

    # --- Permissions -------------------------------------------------------
    op.execute(
        "INSERT INTO permissions (id, code, name, description) VALUES "
        + ",".join(
            f"(gen_random_uuid(),'{code}','{name}','{description}')"
            for code, name, description in NEW_PERMISSIONS
        )
        + " ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name, "
        "description = EXCLUDED.description"
    )
    codes = ",".join(f"'{code}'" for code, _, _ in NEW_PERMISSIONS)
    op.execute(
        f"""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r JOIN permissions p ON p.code = ANY(ARRAY[{codes}])
        WHERE r.is_builtin = true AND r.code IN ('tenant_owner','tenant_admin','project_manager')
          AND p.code <> 'gc.admin'
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        f"""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r JOIN permissions p ON p.code = ANY(ARRAY[{codes}])
        WHERE r.is_builtin = true AND r.code IN ('tenant_owner','tenant_admin')
          AND p.code = 'gc.admin'
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r
        JOIN permissions p ON p.code IN ('wbs.read','quantity.read')
        WHERE r.is_builtin = true
          AND r.code IN ('quality_inspector','member','viewer')
        ON CONFLICT DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_project_tasks_wbs")
    op.execute(
        "ALTER TABLE project_tasks DROP CONSTRAINT IF EXISTS fk_project_tasks_wbs_project_tenant"
    )
    op.execute("ALTER TABLE project_tasks DROP COLUMN IF EXISTS wbs_node_id")

    for table in reversed(NEW_TABLES):
        op.drop_table(table)

    op.execute(
        "DELETE FROM role_permissions WHERE permission_id IN "
        "(SELECT id FROM permissions WHERE code IN "
        "('wbs.read','wbs.manage','quantity.read','quantity.manage',"
        "'quantity.approve','gc.admin'))"
    )
    op.execute(
        "DELETE FROM permissions WHERE code IN "
        "('wbs.read','wbs.manage','quantity.read','quantity.manage',"
        "'quantity.approve','gc.admin')"
    )
