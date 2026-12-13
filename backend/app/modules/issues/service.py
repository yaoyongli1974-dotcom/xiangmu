"""Issue service: register, assign, resolve, close and comment."""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.issues.models import IssueComment, IssueStatusHistory, ProjectIssue
from app.modules.issues.schemas import (
    IssueCommentOut,
    IssueCreate,
    IssueOut,
    IssueStatusHistoryOut,
    IssueTransitionRequest,
    IssueUpdate,
    can_transition,
)
from app.modules.project.models import Project


def _issue_out(issue: ProjectIssue) -> IssueOut:
    return IssueOut(
        id=issue.id,
        tenant_id=issue.tenant_id,
        project_id=issue.project_id,
        code=issue.code,
        title=issue.title,
        description=issue.description,
        kind=issue.kind,
        category=issue.category,
        severity=issue.severity,
        status=issue.status,
        assignee_user_id=issue.assignee_user_id,
        task_id=issue.task_id,
        due_date=issue.due_date,
        resolved_date=issue.resolved_date,
        closed_date=issue.closed_date,
        solution=issue.solution,
        creator_user_id=issue.creator_user_id,
        created_at=issue.created_at,
        updated_at=issue.updated_at,
    )


def _get_project(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> Project:
    project = session.execute(
        select(Project).where(
            Project.tenant_id == tenant_id,
            Project.id == project_id,
            Project.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if project is None:
        raise NotFoundError("Project not found")
    return project


def list_issues(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    status: str | None = None,
    assignee_id: uuid.UUID | None = None,
    kind: str | None = None,
    severity: str | None = None,
) -> list[IssueOut]:
    _get_project(session, tenant_id, project_id)
    stmt = select(ProjectIssue).where(
        ProjectIssue.tenant_id == tenant_id,
        ProjectIssue.project_id == project_id,
    )
    if status:
        stmt = stmt.where(ProjectIssue.status == status)
    if assignee_id is not None:
        stmt = stmt.where(ProjectIssue.assignee_user_id == assignee_id)
    if kind:
        stmt = stmt.where(ProjectIssue.kind == kind)
    if severity:
        stmt = stmt.where(ProjectIssue.severity == severity)
    rows = session.execute(stmt.order_by(ProjectIssue.created_at)).scalars().all()
    return [_issue_out(row) for row in rows]


def get_issue(session: Session, tenant_id: uuid.UUID, issue_id: uuid.UUID) -> IssueOut:
    issue = session.execute(
        select(ProjectIssue).where(
            ProjectIssue.tenant_id == tenant_id,
            ProjectIssue.id == issue_id,
        )
    ).scalar_one_or_none()
    if issue is None:
        raise NotFoundError("Issue not found")
    return _issue_out(issue)


def create_issue(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: IssueCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> IssueOut:
    _get_project(session, tenant_id, project_id)
    if payload.task_id is not None:
        from app.modules.tasks.models import ProjectTask

        task = session.execute(
            select(ProjectTask).where(
                ProjectTask.tenant_id == tenant_id,
                ProjectTask.project_id == project_id,
                ProjectTask.id == payload.task_id,
            )
        ).scalar_one_or_none()
        if task is None:
            raise ValidationError("Linked task not found in this project")
    issue = ProjectIssue(
        tenant_id=tenant_id,
        project_id=project_id,
        code=payload.code,
        title=payload.title,
        description=payload.description,
        kind=payload.kind,
        category=payload.category,
        severity=payload.severity,
        status="open",
        assignee_user_id=payload.assignee_user_id,
        task_id=payload.task_id,
        due_date=payload.due_date,
        creator_user_id=actor_user_id,
    )
    session.add(issue)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "Issue code already exists in this project",
            code="issue_code_exists",
        ) from exc
    session.add(
        IssueStatusHistory(
            tenant_id=tenant_id,
            issue_id=issue.id,
            from_status=None,
            to_status="open",
            actor_user_id=actor_user_id,
        )
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="issue.create",
        resource_type="issue",
        resource_id=issue.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "code": payload.code, "kind": payload.kind},
    )
    session.commit()
    return _issue_out(issue)


def update_issue(
    session: Session,
    tenant_id: uuid.UUID,
    issue_id: uuid.UUID,
    payload: IssueUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> IssueOut:
    issue = session.execute(
        select(ProjectIssue).where(
            ProjectIssue.tenant_id == tenant_id,
            ProjectIssue.id == issue_id,
        )
    ).scalar_one_or_none()
    if issue is None:
        raise NotFoundError("Issue not found")
    for field in ("title", "description", "category", "severity", "solution", "due_date"):
        value = getattr(payload, field)
        if value is not None:
            setattr(issue, field, value)
    if payload.assignee_user_id is not None:
        issue.assignee_user_id = payload.assignee_user_id
    if payload.task_id is not None:
        from app.modules.tasks.models import ProjectTask

        task = session.execute(
            select(ProjectTask).where(
                ProjectTask.tenant_id == tenant_id,
                ProjectTask.id == payload.task_id,
            )
        ).scalar_one_or_none()
        if task is None:
            raise ValidationError("Linked task not found")
        issue.task_id = payload.task_id
    record_audit(
        session,
        tenant_id=tenant_id,
        action="issue.update",
        resource_type="issue",
        resource_id=issue.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"code": issue.code},
    )
    out = _issue_out(issue)
    session.commit()
    return out


def transition_issue(
    session: Session,
    tenant_id: uuid.UUID,
    issue_id: uuid.UUID,
    payload: IssueTransitionRequest,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> IssueOut:
    issue = session.execute(
        select(ProjectIssue).where(
            ProjectIssue.tenant_id == tenant_id,
            ProjectIssue.id == issue_id,
        )
    ).scalar_one_or_none()
    if issue is None:
        raise NotFoundError("Issue not found")
    if issue.status == payload.to_status:
        raise ConflictError("Issue is already in that status", code="issue_status_noop")
    if not can_transition(issue.status, payload.to_status):
        raise ValidationError(
            f"Illegal issue transition from {issue.status} to {payload.to_status}",
            details={"from": issue.status, "to": payload.to_status},
        )
    from_status = issue.status
    issue.status = payload.to_status
    if payload.to_status == "resolved":
        issue.resolved_date = date.today()
        if payload.solution is not None:
            issue.solution = payload.solution
    elif payload.to_status == "closed":
        if issue.resolved_date is None:
            issue.resolved_date = date.today()
        issue.closed_date = date.today()
    elif payload.to_status == "open":
        issue.closed_date = None
        issue.resolved_date = None
    session.add(
        IssueStatusHistory(
            tenant_id=tenant_id,
            issue_id=issue.id,
            from_status=from_status,
            to_status=payload.to_status,
            reason=payload.reason,
            actor_user_id=actor_user_id,
        )
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="issue.status.change",
        resource_type="issue",
        resource_id=issue.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"from": from_status, "to": payload.to_status, "reason": payload.reason},
    )
    out = _issue_out(issue)
    session.commit()
    return out


def add_comment(
    session: Session,
    tenant_id: uuid.UUID,
    issue_id: uuid.UUID,
    content: str,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> IssueCommentOut:
    if session.execute(
        select(ProjectIssue.id).where(
            ProjectIssue.tenant_id == tenant_id, ProjectIssue.id == issue_id
        )
    ).scalar_one_or_none() is None:
        raise NotFoundError("Issue not found")
    comment = IssueComment(
        tenant_id=tenant_id,
        issue_id=issue_id,
        user_id=actor_user_id,
        content=content,
    )
    session.add(comment)
    session.flush()
    record_audit(
        session,
        tenant_id=tenant_id,
        action="issue.comment",
        resource_type="issue_comment",
        resource_id=comment.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"issue_id": str(issue_id)},
    )
    session.commit()
    return IssueCommentOut(
        id=comment.id,
        issue_id=comment.issue_id,
        user_id=comment.user_id,
        content=comment.content,
        created_at=comment.created_at,
    )


def list_issue_history(
    session: Session, tenant_id: uuid.UUID, issue_id: uuid.UUID
) -> list[IssueStatusHistoryOut]:
    if session.execute(
        select(ProjectIssue.id).where(
            ProjectIssue.tenant_id == tenant_id, ProjectIssue.id == issue_id
        )
    ).scalar_one_or_none() is None:
        raise NotFoundError("Issue not found")
    rows = session.execute(
        select(IssueStatusHistory).where(
            IssueStatusHistory.tenant_id == tenant_id,
            IssueStatusHistory.issue_id == issue_id,
        ).order_by(IssueStatusHistory.created_at)
    ).scalars().all()
    return [
        IssueStatusHistoryOut(
            id=row.id,
            issue_id=row.issue_id,
            from_status=row.from_status,
            to_status=row.to_status,
            reason=row.reason,
            actor_user_id=row.actor_user_id,
            created_at=row.created_at,
        )
        for row in rows
    ]
