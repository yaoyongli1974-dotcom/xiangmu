"""v0.11.0 effective_at for purchase_order / subcontract / labor_contract changes

Revision ID: 0023_v011_change_effective_at
Revises: 0022_v011_permissions
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0023_v011_change_effective_at"
down_revision = "0022_v011_permissions"
branch_labels = None
depends_on = None

CHANGE_TABLES = ("purchase_order_changes", "subcontract_changes", "labor_contract_changes")


def upgrade() -> None:
    for table in CHANGE_TABLES:
        op.add_column(table, sa.Column("effective_at", sa.DateTime(timezone=True), nullable=True))
    # Backfill historical approved rows from reviewed_at (approval timestamp is
    # the best available evidence of effective time for pre-v0.11 data).
    for table in CHANGE_TABLES:
        op.execute(
            f"UPDATE {table} SET effective_at = reviewed_at "
            "WHERE status = 'approved' AND effective_at IS NULL AND reviewed_at IS NOT NULL"
        )


def downgrade() -> None:
    for table in CHANGE_TABLES:
        op.drop_column(table, "effective_at")
