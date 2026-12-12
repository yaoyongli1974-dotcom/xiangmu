"""add refresh-token rotation family and remember flag to sessions

Revision ID: 0007_session_rotation
Revises: 0006_seed_permissions_roles
Create Date: 2026-12-12

Enables refresh-token rotation with reuse detection: every token derived from a
single login shares ``family_id``; reusing a revoked token revokes the family.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007_session_rotation"
down_revision = "0006_seed_permissions_roles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("family_id", sa.Uuid(), nullable=True))
    op.add_column(
        "sessions",
        sa.Column("remember", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    # Backfill: pre-existing sessions become their own family root.
    op.execute("UPDATE sessions SET family_id = id WHERE family_id IS NULL")
    op.create_index("ix_sessions_family_id", "sessions", ["family_id"])


def downgrade() -> None:
    op.drop_index("ix_sessions_family_id", table_name="sessions")
    op.drop_column("sessions", "remember")
    op.drop_column("sessions", "family_id")
