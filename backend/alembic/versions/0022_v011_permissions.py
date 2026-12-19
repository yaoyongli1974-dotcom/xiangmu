"""v0.11.0 business intelligence permissions (111 -> 114)

Revision ID: 0022_v011_permissions
Revises: 0021_v011_alert_tables
"""
from __future__ import annotations

from alembic import op

revision = "0022_v011_permissions"
down_revision = "0021_v011_alert_tables"
branch_labels = None
depends_on = None

NEW_PERMISSIONS: list[tuple[str, str, str]] = [
    ("business.alert.read", "Business alert read", "查看项目经营预警与事件时间线"),
    ("business.alert.manage", "Business alert manage", "指派、处理与关闭项目经营预警"),
    ("business.cashflow.read", "Business cashflow read", "查看应付账龄与资金计划预测"),
]

CODES = [c for c, _, _ in NEW_PERMISSIONS]


def upgrade() -> None:
    values = ",\n".join(
        "(" + ", ".join([
            "gen_random_uuid()",
            f"'{code}'",
            f"'{name}'",
            f"'{desc}'",
        ]) + ")"
        for code, name, desc in NEW_PERMISSIONS
    )
    op.execute(
        "INSERT INTO permissions (id, code, name, description) VALUES "
        f"{values} ON CONFLICT (code) DO NOTHING"
    )
    arr = "ARRAY[" + ",".join(f"'{c}'" for c in CODES) + "]"
    op.execute(
        f"INSERT INTO role_permissions (role_id, permission_id) "
        f"SELECT r.id, p.id FROM roles r JOIN permissions p ON p.code = ANY({arr}) "
        "WHERE r.is_builtin = true AND r.code IN ('tenant_owner','tenant_admin','project_manager') "
        "ON CONFLICT DO NOTHING"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM role_permissions WHERE permission_id IN "
        "(SELECT id FROM permissions WHERE code IN ('business.alert.read','business.alert.manage','business.cashflow.read'))"
    )
    op.execute(
        "DELETE FROM permissions WHERE code IN ('business.alert.read','business.alert.manage','business.cashflow.read')"
    )
