"""Project task, assignment, dependency and status history models."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ProjectTask(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "project_tasks"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "code", name="uq_project_tasks_proj_code"),
        UniqueConstraint("id", "tenant_id", name="uq_project_tasks_id_tenant"),
        UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_project_tasks_id_project_tenant"
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_project_tasks_project_tenant",
        ),
        ForeignKeyConstraint(
            ["system_id", "project_id", "tenant_id"],
            [
                "engineering_systems.id",
                "engineering_systems.project_id",
                "engineering_systems.tenant_id",
            ],
            name="fk_project_tasks_system_project_tenant",
        ),
        ForeignKeyConstraint(
            ["point_id", "project_id", "tenant_id"],
            ["location_points.id", "location_points.project_id", "location_points.tenant_id"],
            name="fk_project_tasks_point_project_tenant",
        ),
        ForeignKeyConstraint(
            ["wbs_node_id", "project_id", "tenant_id"],
            ["wbs_nodes.id", "wbs_nodes.project_id", "wbs_nodes.tenant_id"],
            name="fk_project_tasks_wbs_project_tenant",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "progress >= 0 AND progress <= 100", name="project_tasks_progress_range"
        ),
        CheckConstraint(
            "(status = 'completed' AND progress = 100) OR (status <> 'completed')",
            name="project_tasks_completed_progress",
        ),
        CheckConstraint(
            "task_type IN ('general','install','commissioning','quality','other')",
            name="project_tasks_task_type_valid",
        ),
        CheckConstraint(
            "submitted_at IS NULL OR status = 'in_progress'",
            name="project_tasks_submitted_at_status",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    system_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    wbs_node_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    point_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    task_type: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="general"
    )
    assignee_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    priority: Mapped[str] = mapped_column(String(16), nullable=False, server_default="medium")
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="todo")
    progress: Mapped[int] = mapped_column(nullable=False, server_default="0")
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    completed_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    planned_start_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    planned_end_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    actual_start_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    actual_end_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    blocked_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    parent_task_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project_tasks.id"), nullable=True
    )
    creator_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    version: Mapped[int] = mapped_column(nullable=False, server_default="1")


class TaskAssignment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "task_assignments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "task_id", "user_id", name="uq_task_assignments_task_user"),
        UniqueConstraint("id", "tenant_id", name="uq_task_assignments_id_tenant"),
        ForeignKeyConstraint(
            ["task_id", "tenant_id"],
            ["project_tasks.id", "project_tasks.tenant_id"],
            name="fk_task_assignments_task_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    task_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False, server_default="assignee")
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="active")


class TaskDependency(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "task_dependencies"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "task_id", "depends_on_task_id", name="uq_task_dependencies_task_dep"
        ),
        UniqueConstraint("id", "tenant_id", name="uq_task_dependencies_id_tenant"),
        ForeignKeyConstraint(
            ["task_id", "tenant_id"],
            ["project_tasks.id", "project_tasks.tenant_id"],
            name="fk_task_dependencies_task_tenant",
        ),
        ForeignKeyConstraint(
            ["depends_on_task_id", "tenant_id"],
            ["project_tasks.id", "project_tasks.tenant_id"],
            name="fk_task_dependencies_dep_tenant",
        ),
        CheckConstraint(
            "task_id <> depends_on_task_id", name="task_dependencies_not_self"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    task_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    depends_on_task_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False, server_default="finish_to_start")


class TaskStatusHistory(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "task_status_history"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_task_status_history_id_tenant"),
        ForeignKeyConstraint(
            ["task_id", "tenant_id"],
            ["project_tasks.id", "project_tasks.tenant_id"],
            name="fk_task_status_history_task_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    task_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
