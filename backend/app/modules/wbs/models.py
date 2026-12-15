"""WBS (work breakdown structure) models.

The WBS tree decomposes a project into controllable scopes (building, floor,
area, work package). It is deliberately separate from ``engineering_systems``
which models the installed system catalogue.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class WBSNode(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "wbs_nodes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "code", name="uq_wbs_nodes_proj_code"),
        UniqueConstraint("id", "tenant_id", name="uq_wbs_nodes_id_tenant"),
        UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_wbs_nodes_id_project_tenant"
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_wbs_nodes_project_tenant",
        ),
        ForeignKeyConstraint(
            ["parent_id", "project_id", "tenant_id"],
            ["wbs_nodes.id", "wbs_nodes.project_id", "wbs_nodes.tenant_id"],
            name="fk_wbs_nodes_parent_project_tenant",
            ondelete="RESTRICT",
        ),
        CheckConstraint("parent_id IS NULL OR parent_id <> id", name="wbs_nodes_no_self_parent"),
        CheckConstraint("sort_order >= 0", name="wbs_nodes_sort_non_negative"),
        CheckConstraint(
            "node_type IN ('phase','building','floor','area','work_package','other')",
            name="wbs_nodes_node_type_valid",
        ),
        CheckConstraint("status IN ('active','archived')", name="wbs_nodes_status_valid"),
        CheckConstraint("version >= 1", name="wbs_nodes_version_positive"),
        Index("ix_wbs_nodes_project_parent", "project_id", "parent_id"),
        Index("ix_wbs_nodes_tenant_project_status", "tenant_id", "project_id", "status"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    node_type: Mapped[str] = mapped_column(String(32), nullable=False, default="work_package")
    description: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    version: Mapped[int] = mapped_column(Integer(), nullable=False, default=1)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class WBSNodeHistory(UUIDPrimaryKeyMixin, Base):
    """Append-only WBS change log (create/update/move/archive)."""

    __tablename__ = "wbs_node_history"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_wbs_node_history_id_tenant"),
        ForeignKeyConstraint(
            ["node_id", "project_id", "tenant_id"],
            ["wbs_nodes.id", "wbs_nodes.project_id", "wbs_nodes.tenant_id"],
            name="fk_wbs_node_history_node_project_tenant",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "action IN ('create','update','move','archive')",
            name="wbs_node_history_action_valid",
        ),
        Index("ix_wbs_node_history_node", "node_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    node_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    before: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    after: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
