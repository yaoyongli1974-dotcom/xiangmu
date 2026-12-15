"""Project issue, comment and status history models."""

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


class ProjectIssue(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "project_issues"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "code", name="uq_project_issues_proj_code"),
        UniqueConstraint("id", "tenant_id", name="uq_project_issues_id_tenant"),
        UniqueConstraint(
            "id", "project_id", "tenant_id", name="uq_project_issues_id_project_tenant"
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_project_issues_project_tenant",
        ),
        ForeignKeyConstraint(
            ["task_id", "project_id", "tenant_id"],
            ["project_tasks.id", "project_tasks.project_id", "project_tasks.tenant_id"],
            name="fk_project_issues_task_project_tenant",
        ),
        ForeignKeyConstraint(
            ["construction_record_id", "project_id", "tenant_id"],
            [
                "construction_records.id",
                "construction_records.project_id",
                "construction_records.tenant_id",
            ],
            name="fk_project_issues_record_project_tenant",
        ),
        ForeignKeyConstraint(
            ["system_id", "project_id", "tenant_id"],
            [
                "engineering_systems.id",
                "engineering_systems.project_id",
                "engineering_systems.tenant_id",
            ],
            name="fk_project_issues_system_project_tenant",
        ),
        ForeignKeyConstraint(
            ["point_id", "project_id", "tenant_id"],
            ["location_points.id", "location_points.project_id", "location_points.tenant_id"],
            name="fk_project_issues_point_project_tenant",
        ),
        ForeignKeyConstraint(
            ["equipment_id", "project_id", "tenant_id"],
            ["equipment.id", "equipment.project_id", "equipment.tenant_id"],
            name="fk_project_issues_equipment_project_tenant",
        ),
        CheckConstraint(
            "issue_type IN ('construction','installation','equipment','document','other')",
            name="project_issues_issue_type_valid",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, server_default="issue")
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    issue_type: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="construction"
    )
    severity: Mapped[str] = mapped_column(String(16), nullable=False, server_default="medium")
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="open")
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    assignee_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )
    reported_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    construction_record_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    # v0.6.0: an issue may also be raised directly against a specialty system,
    # a point or a device so that an acceptance can evaluate its own scope.
    system_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    point_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    equipment_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    discovered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    rectification_deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    resolved_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    closed_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    acceptance_result: Mapped[str | None] = mapped_column(String(32), nullable=True)
    solution: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    current_rectification_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True
    )
    current_reinspection_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True
    )
    creator_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class IssueComment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "issue_comments"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_issue_comments_id_tenant"),
        ForeignKeyConstraint(
            ["issue_id", "tenant_id"],
            ["project_issues.id", "project_issues.tenant_id"],
            name="fk_issue_comments_issue_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    issue_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    content: Mapped[str] = mapped_column(String(2000), nullable=False)


class IssueStatusHistory(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "issue_status_history"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_issue_status_history_id_tenant"),
        ForeignKeyConstraint(
            ["issue_id", "tenant_id"],
            ["project_issues.id", "project_issues.tenant_id"],
            name="fk_issue_status_history_issue_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    issue_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class IssueRectification(UUIDPrimaryKeyMixin, Base):
    """Append-only rectification submissions for a quality issue.

    Each submit-rectification action inserts one row; the issue keeps a
    ``current_rectification_id`` pointer for fast validation while the full
    history is preserved here (never overwritten).
    """

    __tablename__ = "issue_rectifications"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_issue_rectifications_id_tenant"),
        UniqueConstraint(
            "id", "project_id", "tenant_id",
            name="uq_issue_rectifications_id_project_tenant",
        ),
        UniqueConstraint(
            "tenant_id", "issue_id", "seq", name="uq_issue_rectifications_issue_seq"
        ),
        ForeignKeyConstraint(
            ["issue_id", "project_id", "tenant_id"],
            [
                "project_issues.id",
                "project_issues.project_id",
                "project_issues.tenant_id",
            ],
            name="fk_issue_rectifications_issue_project_tenant",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    issue_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    seq: Mapped[int] = mapped_column(nullable=False)
    description: Mapped[str] = mapped_column(String(2000), nullable=False)
    evidence_note: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    rectifier_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class IssueReinspection(UUIDPrimaryKeyMixin, Base):
    """Append-only reinspection decisions against a specific rectification."""

    __tablename__ = "issue_reinspections"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_issue_reinspections_id_tenant"),
        UniqueConstraint(
            "id", "project_id", "tenant_id",
            name="uq_issue_reinspections_id_project_tenant",
        ),
        ForeignKeyConstraint(
            ["issue_id", "project_id", "tenant_id"],
            [
                "project_issues.id",
                "project_issues.project_id",
                "project_issues.tenant_id",
            ],
            name="fk_issue_reinspections_issue_project_tenant",
        ),
        ForeignKeyConstraint(
            ["rectification_id", "project_id", "tenant_id"],
            [
                "issue_rectifications.id",
                "issue_rectifications.project_id",
                "issue_rectifications.tenant_id",
            ],
            name="fk_issue_reinspections_rectification_project_tenant",
        ),
        CheckConstraint(
            "result IN ('passed','rejected')", name="issue_reinspections_result_valid"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    issue_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    rectification_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    result: Mapped[str] = mapped_column(String(32), nullable=False)
    opinion: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    reject_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    inspector_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    inspected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
