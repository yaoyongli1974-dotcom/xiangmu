"""v0.11.0 persistent business alert tables (rules, instances, events)

Revision ID: 0021_v011_alert_tables
Revises: 0020_v010_business_tables
"""
from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0021_v011_alert_tables"
down_revision = "0020_v010_business_tables"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
NOW = sa.text("now()")

# (code, name, scope_type, severity, enabled, threshold, tolerance_pct, condition_expr)
BUILTIN_RULES: list[tuple[str, str, str, str, bool, str | None, str | None, dict]] = [
    ("COMMITMENT_OVER_BUDGET", "承诺成本超预算", "project", "high", True, "0", "0", {"metric": "commitment_amount", "operator": "gt_budget_ratio", "tolerance_pct": "0"}),
    ("ACTUAL_OVER_BUDGET", "实际成本超预算", "project", "high", True, "0", "0", {"metric": "actual_amount", "operator": "gt_budget_ratio", "tolerance_pct": "0"}),
    ("COST_BURN_EXCEEDS_PROGRESS", "成本消耗率高于进度消耗率", "project", "medium", False, "10", "0", {"metric": "actual_budget_ratio", "operator": "gt_progress_delta", "delta_pct": "10", "reason": "pending ADR-004 progress source"}),
    ("CATEGORY_PERSISTENT_OVERSPEND", "某成本科目持续超支", "category", "medium", True, "3", "0", {"metric": "category_actual_over_budget", "operator": "streak", "periods": 3}),
    ("OPEN_COMMITMENT_GROWTH", "未履约承诺异常增长", "project", "medium", False, "20", "0", {"metric": "open_commitment_amount", "operator": "growth_pct", "growth_pct": "20", "reason": "no historical snapshot source"}),
    ("MATERIAL_ISSUE_GROWTH", "材料领用成本异常增长", "project", "medium", True, "50", "0", {"metric": "material_issue_actual", "operator": "period_growth_pct", "growth_pct": "50"}),
    ("SUBCONTRACT_LABOR_OVER_BUDGET", "分包/劳务结算超预算", "project", "medium", True, "0", "0", {"metric": "settlement_actual", "operator": "gt_budget_ratio", "tolerance_pct": "0"}),
    ("BUDGET_ADJUST_FREQUENCY", "预算调整频率异常", "project", "low", True, "3", "0", {"metric": "budget_adjustment_count", "operator": "gt", "threshold": 3}),
    ("EAC_OVER_BUDGET", "预计完工成本超过预算", "project", "high", True, "0", "0", {"metric": "eac", "operator": "gt_budget", "tolerance_pct": "0"}),
    ("OVERDUE_PAYABLE", "逾期应付", "project", "high", True, "0", "0", {"metric": "overdue_payable_amount", "operator": "gt", "threshold": 0}),
    ("PAYMENT_APPLICATION_STALE", "付款申请长期未审批", "project", "low", True, "15", "0", {"metric": "stale_payment_application_count", "operator": "gt_days", "days": 15}),
]


def _rls(table: str, append_only: bool = False) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"DROP POLICY IF EXISTS p_{table}_tenant_isolation ON {table}")
    op.execute(
        f"CREATE POLICY p_{table}_tenant_isolation ON {table} "
        "USING (tenant_id = app_current_tenant()) WITH CHECK (tenant_id = app_current_tenant())"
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
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO app_runtime")
        op.execute(f"REVOKE DELETE, TRUNCATE ON {table} FROM app_runtime")
    op.execute(f"GRANT SELECT ON {table} TO backup_operator")


def upgrade() -> None:
    # --- rules -----------------------------------------------------------
    op.create_table(
        "business_alert_rules",
        sa.Column("id", UUID, primary_key=True),
        # tenant_id NULL = global builtin rule (no FK so TRUNCATE tenants CASCADE does not remove global rules)
        sa.Column("tenant_id", UUID, nullable=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("scope_type", sa.String(16), nullable=False),
        sa.Column("condition_expr", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("tenant_id", "code", name="uq_business_alert_rules_tenant_code"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_business_alert_rules_id_tenant"),
        sa.CheckConstraint("scope_type IN ('project','category','wbs','partner')", name="scope_type_valid"),
        sa.CheckConstraint("severity IN ('low','medium','high')", name="severity_valid"),
        sa.CheckConstraint("version >= 1", name="version_positive"),
        sa.Index("ix_business_alert_rules_code", "code"),
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_business_alert_rules_global_code "
        "ON business_alert_rules (code) WHERE tenant_id IS NULL"
    )

    # --- instances -------------------------------------------------------
    op.create_table(
        "business_alert_instances",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("rule_code", sa.String(64), nullable=False),
        sa.Column("scope_type", sa.String(16), nullable=False),
        sa.Column("scope_id", UUID, nullable=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="OPEN"),
        sa.Column("trigger_count", sa.Integer, nullable=False, server_default="1"),
        sa.Column("first_triggered_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("last_evaluated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("last_value", sa.Numeric(18, 2), nullable=True),
        sa.Column("threshold", sa.Numeric(18, 2), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_triggered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("assignee_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("resolved_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolve_note", sa.String(1000), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("escalation_level", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("id", "tenant_id", "project_id", name="uq_business_alert_instances_id_tenant_project"),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_business_alert_instances_project_tenant",
        ),
        sa.CheckConstraint("scope_type IN ('project','category','wbs','partner')", name="scope_type_valid"),
        sa.CheckConstraint("severity IN ('low','medium','high')", name="severity_valid"),
        sa.CheckConstraint(
            "status IN ('OPEN','ASSIGNED','ESCALATED','RESOLVED','RECOVERED','CLOSED')",
            name="status_valid",
        ),
        sa.CheckConstraint("trigger_count >= 1", name="trigger_count_positive"),
        sa.Index("ix_business_alert_instances_tenant_project_status", "tenant_id", "project_id", "status"),
        sa.Index("ix_business_alert_instances_project_rule", "project_id", "rule_code"),
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_business_alert_instances_active_fingerprint "
        "ON business_alert_instances (fingerprint) "
        "WHERE status IN ('OPEN', 'ASSIGNED', 'ESCALATED')"
    )

    # --- events (append-only) -------------------------------------------
    op.create_table(
        "business_alert_events",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("project_id", UUID, nullable=False),
        sa.Column("instance_id", UUID, nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("from_status", sa.String(16), nullable=True),
        sa.Column("to_status", sa.String(16), nullable=False),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("note", sa.String(1000), nullable=True),
        sa.Column("snapshot", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["instance_id", "tenant_id", "project_id"],
            ["business_alert_instances.id", "business_alert_instances.tenant_id", "business_alert_instances.project_id"],
            name="fk_business_alert_events_instance_tenant_project",
        ),
        sa.Index("ix_business_alert_events_instance_created", "instance_id", "created_at"),
        sa.Index("ix_business_alert_events_tenant_project", "tenant_id", "project_id"),
    )

    # Seed builtin global rules BEFORE enabling RLS so the migration role can
    # write rows with ``tenant_id IS NULL`` under FORCE RLS.
    for code, name, scope_type, severity, enabled, threshold, tolerance_pct, expr in BUILTIN_RULES:
        expr_json = json.dumps(expr)
        op.execute(
            "INSERT INTO business_alert_rules (id, tenant_id, code, name, scope_type, condition_expr, severity, enabled, version) "
            f"VALUES (gen_random_uuid(), NULL, '{code}', '{name}', '{scope_type}', '{expr_json}'::jsonb, '{severity}', {str(enabled).lower()}, 1) "
            "ON CONFLICT DO NOTHING"
        )

    _rls("business_alert_rules")
    # Global default rules (tenant_id NULL) are readable by every tenant but
    # never writable through the runtime role.
    op.execute("DROP POLICY IF EXISTS p_business_alert_rules_global_read ON business_alert_rules")
    op.execute(
        "CREATE POLICY p_business_alert_rules_global_read ON business_alert_rules "
        "FOR SELECT USING (tenant_id IS NULL)"
    )
    _rls("business_alert_instances")
    _rls("business_alert_events", append_only=True)
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON business_alert_events FROM app_runtime")


def downgrade() -> None:
    for table in ("business_alert_events", "business_alert_instances", "business_alert_rules"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
