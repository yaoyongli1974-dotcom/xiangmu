"""Project issue, comment and status history models."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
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
        UniqueConstraint("tenant_id", "project_id", "code", name="uq_project_issues_tenant_project_code"),
        UniqueConstraint("id", "tenant_id", name="uq_project_issues_id_tenant"),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_project_issues_project_tenant",
        ),
        ForeignKeyConstraint(
            ["task_id", "tenant_id"],
            ["project_tasks.id", "project_tasks.tenant_id"],
            name="fk_project_issues_task_tenant",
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
    severity: Mapped[str] = mapped_column(String(16), nullable=False, server_default="medium")
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="open")
    assignee_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    resolved_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    closed_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    solution: Mapped[str | None] = mapped_column(String(2000), nullable=True)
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
