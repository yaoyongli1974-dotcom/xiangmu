"""Commissioning (调试测试) models.

Scope of the v0.6.0 professional loop: a commissioning task is a test/inspection
assignment against one project object (an engineering system, a point or an
equipment item). Execution produces a task-level result plus append-only
check-item results; a FAILED result must reference a quality issue so that the
rectification/retest loop (``issues`` module) can close it.

Task-level results are immutable history: a later retest creates a *new*
commissioning task and (when it fails) a new issue — the original row keeps its
result and its issue link. Nothing here overwrites a previous result.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

#: Task-level lifecycle. ``executed`` is the transient state right after the
#: execution payload was accepted and before the outcome was resolved.
COMMISSIONING_TASK_STATUS = (
    "planned",
    "executed",
    "passed",
    "failed",
    "blocked",
    "cancelled",
)

#: Outcome vocabulary. ``not_applicable`` exists for *check items* only: a task
#: always has a decisive outcome (or is cancelled).
COMMISSIONING_RESULT = ("pass", "fail", "blocked", "not_applicable")


class CommissioningTask(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "commissioning_tasks"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "project_id", "task_code",
            name="uq_commissioning_tasks_proj_code",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_commissioning_tasks_id_tenant"),
        UniqueConstraint(
            "id", "project_id", "tenant_id",
            name="uq_commissioning_tasks_id_project_tenant",
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_commissioning_tasks_project_tenant",
        ),
        ForeignKeyConstraint(
            ["system_id", "project_id", "tenant_id"],
            [
                "engineering_systems.id",
                "engineering_systems.project_id",
                "engineering_systems.tenant_id",
            ],
            name="fk_commissioning_tasks_system_project_tenant",
        ),
        ForeignKeyConstraint(
            ["point_id", "project_id", "tenant_id"],
            ["location_points.id", "location_points.project_id", "location_points.tenant_id"],
            name="fk_commissioning_tasks_point_project_tenant",
        ),
        ForeignKeyConstraint(
            ["equipment_id", "project_id", "tenant_id"],
            ["equipment.id", "equipment.project_id", "equipment.tenant_id"],
            name="fk_commissioning_tasks_equipment_project_tenant",
        ),
        ForeignKeyConstraint(
            ["wbs_node_id", "project_id", "tenant_id"],
            ["wbs_nodes.id", "wbs_nodes.project_id", "wbs_nodes.tenant_id"],
            name="fk_commissioning_tasks_wbs_project_tenant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["construction_task_id", "project_id", "tenant_id"],
            ["project_tasks.id", "project_tasks.project_id", "project_tasks.tenant_id"],
            name="fk_commissioning_tasks_construction_task_project_tenant",
        ),
        ForeignKeyConstraint(
            ["issue_id", "project_id", "tenant_id"],
            ["project_issues.id", "project_issues.project_id", "project_issues.tenant_id"],
            name="fk_commissioning_tasks_issue_project_tenant",
        ),
        CheckConstraint(
            "status IN ('planned','executed','passed','failed','blocked','cancelled')",
            name="commissioning_tasks_status_valid",
        ),
        CheckConstraint(
            "result IS NULL OR result IN ('pass','fail','blocked')",
            name="commissioning_tasks_result_valid",
        ),
        # ``IS TRUE`` matters: PostgreSQL treats a NULL CHECK result as
        # satisfied, and ``result = 'fail'`` is NULL when result is NULL.
        CheckConstraint(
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
        CheckConstraint(
            "(result IS DISTINCT FROM 'fail') OR issue_id IS NOT NULL",
            name="commissioning_tasks_failure_requires_issue",
        ),
        CheckConstraint("version >= 1", name="commissioning_tasks_version_positive"),
        Index("ix_commissioning_tasks_project_status", "project_id", "status"),
        Index("ix_commissioning_tasks_project_system", "project_id", "system_id"),
        Index("ix_commissioning_tasks_issue", "issue_id"),
        Index("ix_commissioning_tasks_construction_task", "construction_task_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    system_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    point_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    equipment_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    construction_task_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True
    )
    task_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    planned_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    executed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    executed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="planned"
    )
    result: Mapped[str | None] = mapped_column(String(32), nullable=True)
    issue_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    result_note: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    version: Mapped[int] = mapped_column(Integer(), nullable=False, server_default="1")
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class CommissioningItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A single check item of a commissioning task.

    ``required`` items must carry a result before the task can be executed;
    ``not_applicable`` is an explicit outcome, never a silent default.
    """

    __tablename__ = "commissioning_items"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_commissioning_items_id_tenant"),
        UniqueConstraint("task_id", "seq", name="uq_commissioning_items_task_seq"),
        ForeignKeyConstraint(
            ["task_id", "project_id", "tenant_id"],
            [
                "commissioning_tasks.id",
                "commissioning_tasks.project_id",
                "commissioning_tasks.tenant_id",
            ],
            name="fk_commissioning_items_task_project_tenant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_commissioning_items_project_tenant",
        ),
        CheckConstraint("seq >= 1", name="commissioning_items_seq_positive"),
        CheckConstraint(
            "result IS NULL OR result IN ('pass','fail','blocked','not_applicable')",
            name="commissioning_items_result_valid",
        ),
        # ``required`` items must be resolved at *execution* time; this is a
        # service-layer rule (an item row is created before any result exists),
        # so the DB only constrains the value vocabulary here.
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    task_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    seq: Mapped[int] = mapped_column(Integer(), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    required: Mapped[bool] = mapped_column(
        Boolean(), nullable=False, server_default="false"
    )
    result: Mapped[str | None] = mapped_column(String(32), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    note: Mapped[str | None] = mapped_column(String(1000), nullable=True)


class CommissioningHistory(UUIDPrimaryKeyMixin, Base):
    """Append-only execution history for a commissioning task.

    Every accepted execution writes one row in the *same transaction* that moves
    the task, so the stored status can never diverge from its history.
    """

    __tablename__ = "commissioning_history"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_commissioning_history_id_tenant"),
        ForeignKeyConstraint(
            ["task_id", "project_id", "tenant_id"],
            [
                "commissioning_tasks.id",
                "commissioning_tasks.project_id",
                "commissioning_tasks.tenant_id",
            ],
            name="fk_commissioning_history_task_project_tenant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_commissioning_history_project_tenant",
        ),
        CheckConstraint(
            "from_status IN ('planned','executed','passed','failed','blocked','cancelled')",
            name="commissioning_history_from_status_valid",
        ),
        CheckConstraint(
            "to_status IN ('planned','executed','passed','failed','blocked','cancelled')",
            name="commissioning_history_to_status_valid",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    task_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    from_result: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_result: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Acceptance(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Sub-item / batch acceptance record for one project object.

    An acceptance never happens implicitly: it is created as a draft, submitted
    (which verifies its preconditions server-side) and then decided by a second
    person. The decision re-verifies the same preconditions, because the world
    may have changed between submit and decide.
    """

    __tablename__ = "acceptances"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "project_id", "acceptance_code",
            name="uq_acceptances_proj_code",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_acceptances_id_tenant"),
        UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_acceptances_id_project_tenant"
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_acceptances_project_tenant",
        ),
        ForeignKeyConstraint(
            ["system_id", "project_id", "tenant_id"],
            [
                "engineering_systems.id",
                "engineering_systems.project_id",
                "engineering_systems.tenant_id",
            ],
            name="fk_acceptances_system_project_tenant",
        ),
        ForeignKeyConstraint(
            ["point_id", "project_id", "tenant_id"],
            ["location_points.id", "location_points.project_id", "location_points.tenant_id"],
            name="fk_acceptances_point_project_tenant",
        ),
        ForeignKeyConstraint(
            ["equipment_id", "project_id", "tenant_id"],
            ["equipment.id", "equipment.project_id", "equipment.tenant_id"],
            name="fk_acceptances_equipment_project_tenant",
        ),
        ForeignKeyConstraint(
            ["wbs_node_id", "project_id", "tenant_id"],
            ["wbs_nodes.id", "wbs_nodes.project_id", "wbs_nodes.tenant_id"],
            name="fk_acceptances_wbs_project_tenant",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('draft','submitted','accepted','rejected')",
            name="acceptances_status_valid",
        ),
        CheckConstraint(
            "(status <> 'submitted' OR submitted_at IS NOT NULL) "
            "AND (status <> 'accepted' OR (decided_by_user_id IS NOT NULL "
            "AND decided_at IS NOT NULL)) "
            "AND (status <> 'rejected' OR reject_reason IS NOT NULL)",
            name="acceptances_status_timestamps",
        ),
        CheckConstraint(
            "((system_id IS NOT NULL)::int + (point_id IS NOT NULL)::int "
            "+ (equipment_id IS NOT NULL)::int) = 1",
            name="acceptances_exactly_one_object",
        ),
        CheckConstraint("version >= 1", name="acceptances_version_positive"),
        Index("ix_acceptances_project_status", "project_id", "status"),
        Index("ix_acceptances_project_system", "project_id", "system_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    acceptance_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    system_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    point_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    equipment_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    scope_note: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="draft"
    )
    conclusion: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    reject_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    acceptance_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    submitted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    version: Mapped[int] = mapped_column(Integer(), nullable=False, server_default="1")
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
