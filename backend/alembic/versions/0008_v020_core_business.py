"""v0.2.0 core business tables, project field expansion, RLS and permissions

Revision ID: 0008_v020_core_business
Revises: 0007_session_rotation
Create Date: 2026-12-13

Adds the v0.2.0 core business domain:
- expanded ``projects`` fields and 7-state lifecycle
- enterprise org: ``organization_positions``, ``organization_memberships``
- project: ``project_status_history``, ``project_participants``, ``project_milestones``
- tasks: ``project_tasks``, ``task_assignments``, ``task_dependencies``, ``task_status_history``
- issues: ``project_issues``, ``issue_comments``, ``issue_status_history``

Every new tenant-scoped table is wired into RLS (FORCE ROW LEVEL SECURITY,
tenant isolation policy, tenant immutable trigger) and granted to app_runtime /
backup_operator / restore_operator. The permission catalog and builtin-role
grants are extended idempotently. No existing v0.1.0 data is lost.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008_v020_core_business"
down_revision = "0007_session_rotation"
branch_labels = None
depends_on = None

UUID = sa.dialects.postgresql.UUID(as_uuid=True)
NOW = sa.text("now()")
UUID_DEFAULT = sa.text("gen_random_uuid()")

# New tenant-scoped tables that need RLS + FORCE + immutable tenant trigger.
TENANT_TABLES = (
    "organization_positions",
    "organization_memberships",
    "project_status_history",
    "project_participants",
    "project_milestones",
    "project_tasks",
    "task_assignments",
    "task_dependencies",
    "task_status_history",
    "project_issues",
    "issue_comments",
    "issue_status_history",
)

NEW_PERMISSIONS = (
    ("organization.member.read", "Read organization members", "List enterprise members and positions"),
    ("organization.member.manage", "Manage organization members", "Add/update/disable enterprise members"),
    ("organization.position.manage", "Manage positions", "Create and update organization positions"),
    ("project.milestone.manage", "Manage milestones", "Create and update project milestones"),
    ("project.lifecycle.manage", "Manage project lifecycle", "Transition project lifecycle states"),
    ("project.participant.read", "Read project participants", "List project responsibility assignments"),
    ("project.participant.manage", "Manage project participants", "Assign and remove project participants"),
    ("project.task.read", "Read tasks", "View project tasks and progress"),
    ("project.task.manage", "Manage tasks", "Create, update, assign and transition tasks"),
    ("project.issue.read", "Read issues", "View project issues and risks"),
    ("project.issue.manage", "Manage issues", "Register, update and close project issues"),
    ("workbench.read", "Read workbench", "View the project dashboard statistics"),
)

ALL_NEW_CODES = [code for code, _, _ in NEW_PERMISSIONS]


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
    # The broad grant above would re-grant UPDATE/DELETE on the append-only
    # audit_events table. Re-apply the audit append-only revocations so the
    # v0.1.0 security invariant is preserved.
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

    # Grant the new tenant-scope permissions to tenant admin roles (owner/admin).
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
    # project_manager gets the full project collaboration permission set.
    pm_codes = [
        "project.milestone.manage",
        "project.lifecycle.manage",
        "project.participant.read",
        "project.participant.manage",
        "project.task.read",
        "project.task.manage",
        "project.issue.read",
        "project.issue.manage",
        "organization.member.read",
        "workbench.read",
    ]
    op.execute(
        """
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id
        FROM roles r
        JOIN permissions p ON p.code = ANY("""
        + _array(pm_codes)
        + """)
        WHERE r.is_builtin = true AND r.code = 'project_manager'
        ON CONFLICT DO NOTHING
        """
    )


def upgrade() -> None:
    # --- expand projects table -------------------------------------------------
    op.add_column("projects", sa.Column("project_no", sa.String(64), nullable=True))
    op.add_column("projects", sa.Column("project_type", sa.String(64), nullable=True))
    op.add_column("projects", sa.Column("engineering_category", sa.String(64), nullable=True))
    op.add_column("projects", sa.Column("construction_unit", sa.String(200), nullable=True))
    op.add_column("projects", sa.Column("design_unit", sa.String(200), nullable=True))
    op.add_column("projects", sa.Column("supervision_unit", sa.String(200), nullable=True))
    op.add_column("projects", sa.Column("general_contractor", sa.String(200), nullable=True))
    op.add_column("projects", sa.Column("project_manager_id", UUID, nullable=True))
    op.add_column("projects", sa.Column("address", sa.String(500), nullable=True))
    op.add_column("projects", sa.Column("contract_amount", sa.Numeric(18, 2), nullable=True))
    op.add_column("projects", sa.Column("planned_start_date", sa.Date(), nullable=True))
    op.add_column("projects", sa.Column("planned_end_date", sa.Date(), nullable=True))
    op.add_column("projects", sa.Column("actual_start_date", sa.Date(), nullable=True))
    op.add_column("projects", sa.Column("actual_end_date", sa.Date(), nullable=True))
    op.add_column("projects", sa.Column("description", sa.String(2000), nullable=True))
    op.add_column("projects", sa.Column("creator_user_id", UUID, nullable=True))
    op.create_unique_constraint(
        "uq_projects_tenant_project_no", "projects", ["tenant_id", "project_no"]
    )
    op.create_foreign_key(
        "fk_projects_project_manager", "projects", "users",
        ["project_manager_id"], ["id"],
    )
    op.create_foreign_key(
        "fk_projects_creator", "projects", "users",
        ["creator_user_id"], ["id"],
    )
    # Align the v0.1.0 5-state lifecycle with the v0.2.0 7-state lifecycle:
    # ``paused`` -> ``suspended``; all other legacy values map 1:1. Existing
    # projects keep their current status; new projects default to ``draft``.
    op.execute("UPDATE projects SET status = 'suspended' WHERE status = 'paused'")
    op.alter_column("projects", "status", server_default="draft")

    # --- enterprise org positions ----------------------------------------------
    op.create_table(
        "organization_positions",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("org_id", UUID, nullable=False, index=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("sort_no", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["org_id", "tenant_id"], ["organizations.id", "organizations.tenant_id"],
            name="fk_org_positions_org_tenant",
        ),
        sa.UniqueConstraint("tenant_id", "org_id", "code", name="uq_org_positions_tenant_org_code"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_org_positions_id_tenant"),
    )

    # --- enterprise memberships ------------------------------------------------
    op.create_table(
        "organization_memberships",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("org_id", UUID, nullable=False),
        sa.Column("position_id", UUID, nullable=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("employee_no", sa.String(64), nullable=True),
        sa.Column("title", sa.String(200), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["org_id", "tenant_id"], ["organizations.id", "organizations.tenant_id"],
            name="fk_org_memberships_org_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["position_id", "tenant_id"], ["organization_positions.id", "organization_positions.tenant_id"],
            name="fk_org_memberships_position_tenant",
        ),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_org_memberships_tenant_user"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_org_memberships_id_tenant"),
    )

    # --- project status history ------------------------------------------------
    op.create_table(
        "project_status_history",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False, index=True),
        sa.Column("from_status", sa.String(32), nullable=True),
        sa.Column("to_status", sa.String(32), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=True),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("actor_membership_id", UUID, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"],
            name="fk_project_status_history_project_tenant",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_project_status_history_id_tenant"),
    )

    # --- project participants --------------------------------------------------
    op.create_table(
        "project_participants",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False, index=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id"), nullable=True, index=True),
        sa.Column("role", sa.String(32), nullable=False, server_default="member"),
        sa.Column("external_company", sa.String(200), nullable=True),
        sa.Column("external_contact", sa.String(200), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"],
            name="fk_project_participants_project_tenant",
        ),
        sa.UniqueConstraint("project_id", "user_id", name="uq_project_participants_project_user"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_project_participants_id_tenant"),
    )

    # --- project milestones ----------------------------------------------------
    op.create_table(
        "project_milestones",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False, index=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.String(1000), nullable=True),
        sa.Column("target_date", sa.Date(), nullable=True),
        sa.Column("actual_date", sa.Date(), nullable=True),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(32), nullable=False, server_default="todo"),
        sa.Column("sort_no", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("creator_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"],
            name="fk_project_milestones_project_tenant",
        ),
        sa.UniqueConstraint("tenant_id", "project_id", "code", name="uq_project_milestones_proj_code"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_project_milestones_id_tenant"),
    )

    # --- project tasks ---------------------------------------------------------
    op.create_table(
        "project_tasks",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False, index=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.String(2000), nullable=True),
        sa.Column("assignee_user_id", UUID, sa.ForeignKey("users.id"), nullable=True, index=True),
        sa.Column("priority", sa.String(16), nullable=False, server_default="medium"),
        sa.Column("status", sa.String(32), nullable=False, server_default="todo"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("completed_date", sa.Date(), nullable=True),
        sa.Column("blocked_reason", sa.String(1000), nullable=True),
        sa.Column("parent_task_id", UUID, sa.ForeignKey("project_tasks.id"), nullable=True),
        sa.Column("creator_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"],
            name="fk_project_tasks_project_tenant",
        ),
        sa.CheckConstraint("progress >= 0 AND progress <= 100", name="project_tasks_progress_range"),
        sa.CheckConstraint(
            "(status = 'completed' AND progress = 100) OR (status <> 'completed')",
            name="project_tasks_completed_progress",
        ),
        sa.UniqueConstraint("tenant_id", "project_id", "code", name="uq_project_tasks_proj_code"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_project_tasks_id_tenant"),
    )

    # --- task assignments ------------------------------------------------------
    op.create_table(
        "task_assignments",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("task_id", UUID, nullable=False, index=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("role", sa.String(32), nullable=False, server_default="assignee"),
        sa.Column("assigned_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["task_id", "tenant_id"], ["project_tasks.id", "project_tasks.tenant_id"],
            name="fk_task_assignments_task_tenant",
        ),
        sa.UniqueConstraint("tenant_id", "task_id", "user_id", name="uq_task_assignments_task_user"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_task_assignments_id_tenant"),
    )

    # --- task dependencies -----------------------------------------------------
    op.create_table(
        "task_dependencies",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("task_id", UUID, nullable=False, index=True),
        sa.Column("depends_on_task_id", UUID, nullable=False, index=True),
        sa.Column("kind", sa.String(32), nullable=False, server_default="finish_to_start"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["task_id", "tenant_id"], ["project_tasks.id", "project_tasks.tenant_id"],
            name="fk_task_dependencies_task_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["depends_on_task_id", "tenant_id"], ["project_tasks.id", "project_tasks.tenant_id"],
            name="fk_task_dependencies_dep_tenant",
        ),
        sa.CheckConstraint("task_id <> depends_on_task_id", name="task_dependencies_not_self"),
        sa.UniqueConstraint("tenant_id", "task_id", "depends_on_task_id", name="uq_task_dependencies_task_dep"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_task_dependencies_id_tenant"),
    )

    # --- task status history ---------------------------------------------------
    op.create_table(
        "task_status_history",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("task_id", UUID, nullable=False, index=True),
        sa.Column("from_status", sa.String(32), nullable=True),
        sa.Column("to_status", sa.String(32), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=True),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["task_id", "tenant_id"], ["project_tasks.id", "project_tasks.tenant_id"],
            name="fk_task_status_history_task_tenant",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_task_status_history_id_tenant"),
    )

    # --- project issues --------------------------------------------------------
    op.create_table(
        "project_issues",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("project_id", UUID, nullable=False, index=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("description", sa.String(2000), nullable=True),
        sa.Column("kind", sa.String(16), nullable=False, server_default="issue"),
        sa.Column("category", sa.String(64), nullable=True),
        sa.Column("severity", sa.String(16), nullable=False, server_default="medium"),
        sa.Column("status", sa.String(32), nullable=False, server_default="open"),
        sa.Column("assignee_user_id", UUID, sa.ForeignKey("users.id"), nullable=True, index=True),
        sa.Column("task_id", UUID, nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("resolved_date", sa.Date(), nullable=True),
        sa.Column("closed_date", sa.Date(), nullable=True),
        sa.Column("solution", sa.String(2000), nullable=True),
        sa.Column("creator_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"], ["projects.id", "projects.tenant_id"],
            name="fk_project_issues_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["task_id", "tenant_id"], ["project_tasks.id", "project_tasks.tenant_id"],
            name="fk_project_issues_task_tenant",
        ),
        sa.UniqueConstraint("tenant_id", "project_id", "code", name="uq_project_issues_proj_code"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_project_issues_id_tenant"),
    )

    # --- issue comments --------------------------------------------------------
    op.create_table(
        "issue_comments",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("issue_id", UUID, nullable=False, index=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("content", sa.String(2000), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["issue_id", "tenant_id"], ["project_issues.id", "project_issues.tenant_id"],
            name="fk_issue_comments_issue_tenant",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_issue_comments_id_tenant"),
    )

    # --- issue status history --------------------------------------------------
    op.create_table(
        "issue_status_history",
        sa.Column("id", UUID, primary_key=True, server_default=UUID_DEFAULT),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("issue_id", UUID, nullable=False, index=True),
        sa.Column("from_status", sa.String(32), nullable=True),
        sa.Column("to_status", sa.String(32), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=True),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["issue_id", "tenant_id"], ["project_issues.id", "project_issues.tenant_id"],
            name="fk_issue_status_history_issue_tenant",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_issue_status_history_id_tenant"),
    )

    _apply_rls()
    _grants()
    _seed_permissions()


def downgrade() -> None:
    # Reverse RLS on the new tables first (policies/triggers block DROP).
    for table in reversed(TENANT_TABLES):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_tenant_immutable ON {table}")
        op.execute(f"DROP POLICY IF EXISTS p_{table}_tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    tables_in_order = [
        "issue_status_history",
        "issue_comments",
        "project_issues",
        "task_status_history",
        "task_dependencies",
        "task_assignments",
        "project_tasks",
        "project_milestones",
        "project_participants",
        "project_status_history",
        "organization_memberships",
        "organization_positions",
    ]
    for table in tables_in_order:
        op.drop_table(table)

    op.drop_constraint("fk_projects_creator", "projects", type_="foreignkey")
    op.drop_constraint("fk_projects_project_manager", "projects", type_="foreignkey")
    op.drop_constraint("uq_projects_tenant_project_no", "projects", type_="unique")
    for col in (
        "project_no",
        "project_type",
        "engineering_category",
        "construction_unit",
        "design_unit",
        "supervision_unit",
        "general_contractor",
        "project_manager_id",
        "address",
        "contract_amount",
        "planned_start_date",
        "planned_end_date",
        "actual_start_date",
        "actual_end_date",
        "description",
        "creator_user_id",
    ):
        op.drop_column("projects", col)

    # Remove the v0.2.0 permission catalog additions (idempotent, data-destructive
    # on disposable dev/test databases only).
    op.execute(
        "DELETE FROM role_permissions WHERE permission_id IN "
        "(SELECT id FROM permissions WHERE code = ANY(" + _array(ALL_NEW_CODES) + "))"
    )
    op.execute(
        "DELETE FROM permissions WHERE code = ANY(" + _array(ALL_NEW_CODES) + ")"
    )
