"""Quantity (工程量) models.

Quantities are project-scoped measures with an approved baseline and confirmed
completed amounts. They are intentionally independent from task progress:
task progress percentages never substitute for quantity completion.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class QuantityItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "quantity_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "code", name="uq_quantity_items_proj_code"),
        UniqueConstraint("id", "tenant_id", name="uq_quantity_items_id_tenant"),
        UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_quantity_items_id_project_tenant"
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_quantity_items_project_tenant",
        ),
        ForeignKeyConstraint(
            ["wbs_node_id", "project_id", "tenant_id"],
            ["wbs_nodes.id", "wbs_nodes.project_id", "wbs_nodes.tenant_id"],
            name="fk_quantity_items_wbs_project_tenant",
            ondelete="RESTRICT",
        ),
        CheckConstraint("planned_quantity >= 0", name="quantity_items_planned_non_negative"),
        CheckConstraint("approved_quantity >= 0", name="quantity_items_approved_non_negative"),
        CheckConstraint("completed_quantity >= 0", name="quantity_items_completed_non_negative"),
        CheckConstraint(
            "completed_quantity <= approved_quantity",
            name="quantity_items_completed_within_approved",
        ),
        CheckConstraint(
            "status IN ('planned','approved','archived')", name="quantity_items_status_valid"
        ),
        CheckConstraint("version >= 1", name="quantity_items_version_positive"),
        Index("ix_quantity_items_project_status", "project_id", "status"),
        Index("ix_quantity_items_wbs", "wbs_node_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    specification: Mapped[str | None] = mapped_column(String(500), nullable=True)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, default="unit")
    planned_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0")
    )
    approved_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0")
    )
    completed_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0")
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="planned")
    version: Mapped[int] = mapped_column(Integer(), nullable=False, default=1)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class QuantityRevision(UUIDPrimaryKeyMixin, Base):
    """Append-only quantity change log."""

    __tablename__ = "quantity_revisions"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_quantity_revisions_id_tenant"),
        UniqueConstraint(
            "tenant_id", "quantity_id", "seq", name="uq_quantity_revisions_quantity_seq"
        ),
        ForeignKeyConstraint(
            ["quantity_id", "project_id", "tenant_id"],
            ["quantity_items.id", "quantity_items.project_id", "quantity_items.tenant_id"],
            name="fk_quantity_revisions_quantity_project_tenant",
            ondelete="RESTRICT",
        ),
        CheckConstraint("seq >= 1", name="quantity_revisions_seq_positive"),
        CheckConstraint(
            "change_kind IN ('create','update','approve','adjust','archive')",
            name="quantity_revisions_kind_valid",
        ),
        Index("ix_quantity_revisions_quantity", "quantity_id", "seq"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    quantity_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    seq: Mapped[int] = mapped_column(Integer(), nullable=False)
    change_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    before: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    after: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class QuantityProgressEntry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Completed-quantity declaration with review state.

    * ``declared``  — submitted by a worker, awaiting confirmation.
    * ``confirmed`` — approved by a manager; counted in completed quantity.
    * ``rejected``  — returned for correction (resubmission allowed).
    * ``cancelled`` — withdrawn by the submitter before confirmation.

    Only ``confirmed`` entries contribute to ``quantity_items.completed_quantity``.
    Every transition is additionally appended to ``quantity_progress_history``.
    """

    __tablename__ = "quantity_progress_entries"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_quantity_progress_entries_id_tenant"),
        UniqueConstraint(
            "id",
            "project_id",
            "tenant_id",
            name="uq_quantity_progress_entries_id_project_tenant",
        ),
        UniqueConstraint(
            "tenant_id", "entry_no", name="uq_quantity_progress_entries_entry_no"
        ),
        ForeignKeyConstraint(
            ["quantity_id", "project_id", "tenant_id"],
            ["quantity_items.id", "quantity_items.project_id", "quantity_items.tenant_id"],
            name="fk_quantity_progress_entries_quantity_project_tenant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["task_id", "project_id", "tenant_id"],
            ["project_tasks.id", "project_tasks.project_id", "project_tasks.tenant_id"],
            name="fk_quantity_progress_entries_task_project_tenant",
            ondelete="RESTRICT",
        ),
        CheckConstraint("quantity > 0", name="quantity_progress_entries_quantity_positive"),
        CheckConstraint(
            "status IN ('declared','confirmed','rejected','cancelled')",
            name="quantity_progress_entries_status_valid",
        ),
        CheckConstraint("version >= 1", name="quantity_progress_entries_version_positive"),
        CheckConstraint(
            "(status = 'confirmed' AND reviewed_by_user_id IS NOT NULL "
            "AND reviewed_at IS NOT NULL) OR status <> 'confirmed'",
            name="quantity_progress_entries_confirmed_review",
        ),
        Index("ix_quantity_progress_entries_quantity_status", "quantity_id", "status"),
        Index("ix_quantity_progress_entries_task", "task_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    quantity_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    task_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    entry_no: Mapped[str] = mapped_column(String(64), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, default="unit")
    evidence_note: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="declared")
    submitted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    review_note: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    version: Mapped[int] = mapped_column(Integer(), nullable=False, default=1)


class QuantityProgressHistory(UUIDPrimaryKeyMixin, Base):
    """Append-only quantity progress transition history."""

    __tablename__ = "quantity_progress_history"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_quantity_progress_history_id_tenant"),
        ForeignKeyConstraint(
            ["entry_id", "project_id", "tenant_id"],
            [
                "quantity_progress_entries.id",
                "quantity_progress_entries.project_id",
                "quantity_progress_entries.tenant_id",
            ],
            name="fk_quantity_progress_history_entry_project_tenant",
            ondelete="RESTRICT",
        ),
        Index("ix_quantity_progress_history_entry", "entry_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    entry_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TaskQuantityLink(UUIDPrimaryKeyMixin, Base):
    """Links a task to the quantity items it contributes to."""

    __tablename__ = "task_quantity_links"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "task_id", "quantity_id", name="uq_task_quantity_links_task_quantity"
        ),
        UniqueConstraint("id", "tenant_id", name="uq_task_quantity_links_id_tenant"),
        ForeignKeyConstraint(
            ["task_id", "project_id", "tenant_id"],
            ["project_tasks.id", "project_tasks.project_id", "project_tasks.tenant_id"],
            name="fk_task_quantity_links_task_project_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["quantity_id", "project_id", "tenant_id"],
            ["quantity_items.id", "quantity_items.project_id", "quantity_items.tenant_id"],
            name="fk_task_quantity_links_quantity_project_tenant",
            ondelete="CASCADE",
        ),
        Index("ix_task_quantity_links_quantity", "quantity_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    task_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    quantity_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
