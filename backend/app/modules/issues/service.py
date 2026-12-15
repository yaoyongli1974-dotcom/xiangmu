"""Issue service: register, assign, resolve, close and comment."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.pagination import Page, PageParams, build_page
from app.modules.audit.service import record_audit
from app.modules.issues.models import (
    IssueComment,
    IssueRectification,
    IssueReinspection,
    IssueStatusHistory,
    ProjectIssue,
)
from app.modules.issues.schemas import (
    IssueAcceptRequest,
    IssueAssignRequest,
    IssueCommentOut,
    IssueCreate,
    IssueOut,
    IssueRectificationOut,
    IssueReinspectionOut,
    IssueReopenRequest,
    IssueStatusHistoryOut,
    IssueTransitionRequest,
    IssueUpdate,
    RectificationSubmit,
    ReinspectionSubmit,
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
        issue_type=issue.issue_type,
        severity=issue.severity,
        status=issue.status,
        location=issue.location,
        assignee_user_id=issue.assignee_user_id,
        reported_by_user_id=issue.reported_by_user_id,
        task_id=issue.task_id,
        construction_record_id=issue.construction_record_id,
        system_id=issue.system_id,
        point_id=issue.point_id,
        equipment_id=issue.equipment_id,
        discovered_at=issue.discovered_at,
        due_date=issue.due_date,
        rectification_deadline=issue.rectification_deadline,
        resolved_date=issue.resolved_date,
        closed_date=issue.closed_date,
        acceptance_result=issue.acceptance_result,
        solution=issue.solution,
        current_rectification_id=issue.current_rectification_id,
        current_reinspection_id=issue.current_reinspection_id,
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


def _ensure_object(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    model: Any,
    value: uuid.UUID | None,
    field: str,
) -> uuid.UUID | None:
    """Reject an association that does not belong to this tenant + project."""
    if value is None:
        return None
    found = session.execute(
        select(model.id).where(
            model.tenant_id == tenant_id,
            model.project_id == project_id,
            model.id == value,
        )
    ).scalar_one_or_none()
    if found is None:
        raise ValidationError(
            f"Linked {field} not found in this project",
            code="issue_object_mismatch",
            details={"field": field, "value": str(value)},
        )
    return value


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


def insert_issue_row(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: IssueCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ProjectIssue:
    """Insert an issue row with its initial history and audit — no commit.

    Shared by the HTTP ``create_issue`` path and by the commissioning service,
    which must register a failure issue inside the *same* transaction that
    records the failing test result (a half-committed failure would leave a
    task pointing at an issue that does not exist).
    """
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
    if payload.construction_record_id is not None:
        from app.modules.equipment.models import ConstructionRecord

        record = session.execute(
            select(ConstructionRecord.id).where(
                ConstructionRecord.tenant_id == tenant_id,
                ConstructionRecord.project_id == project_id,
                ConstructionRecord.id == payload.construction_record_id,
            )
        ).scalar_one_or_none()
        if record is None:
            raise ValidationError(
                "Linked construction record not found in this project",
                code="construction_record_project_mismatch",
            )
    from app.modules.engineering.models import EngineeringSystem
    from app.modules.equipment.models import Equipment, LocationPoint

    _ensure_object(
        session, tenant_id, project_id, EngineeringSystem, payload.system_id, "system_id"
    )
    _ensure_object(
        session, tenant_id, project_id, LocationPoint, payload.point_id, "point_id"
    )
    _ensure_object(
        session, tenant_id, project_id, Equipment, payload.equipment_id, "equipment_id"
    )
    issue = ProjectIssue(
        tenant_id=tenant_id,
        project_id=project_id,
        system_id=payload.system_id,
        point_id=payload.point_id,
        equipment_id=payload.equipment_id,
        code=payload.code,
        title=payload.title,
        description=payload.description,
        kind=payload.kind,
        category=payload.category,
        issue_type=payload.issue_type,
        severity=payload.severity,
        status="open",
        location=payload.location,
        assignee_user_id=payload.assignee_user_id,
        reported_by_user_id=actor_user_id,
        task_id=payload.task_id,
        construction_record_id=payload.construction_record_id,
        discovered_at=payload.discovered_at,
        due_date=payload.due_date,
        rectification_deadline=payload.rectification_deadline,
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
    return issue


def create_issue(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: IssueCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> IssueOut:
    issue = insert_issue_row(
        session,
        tenant_id,
        project_id,
        payload,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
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
        select(ProjectIssue)
        .where(
            ProjectIssue.tenant_id == tenant_id,
            ProjectIssue.id == issue_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if issue is None:
        raise NotFoundError("Issue not found")
    if issue.status == "closed":
        raise ValidationError(
            "Closed issues must be reopened through the authorized reopen flow",
            code="issue_closed_immutable",
        )
    for field in (
        "title",
        "description",
        "category",
        "issue_type",
        "severity",
        "solution",
        "location",
        "due_date",
        "rectification_deadline",
    ):
        value = getattr(payload, field)
        if value is not None:
            setattr(issue, field, value)
    if "system_id" in payload.model_fields_set:
        from app.modules.engineering.models import EngineeringSystem

        issue.system_id = _ensure_object(
            session, tenant_id, issue.project_id, EngineeringSystem, payload.system_id, "system_id"
        )
    if "point_id" in payload.model_fields_set:
        from app.modules.equipment.models import LocationPoint

        issue.point_id = _ensure_object(
            session, tenant_id, issue.project_id, LocationPoint, payload.point_id, "point_id"
        )
    if "equipment_id" in payload.model_fields_set:
        from app.modules.equipment.models import Equipment

        issue.equipment_id = _ensure_object(
            session, tenant_id, issue.project_id, Equipment, payload.equipment_id, "equipment_id"
        )
    if payload.assignee_user_id is not None:
        issue.assignee_user_id = payload.assignee_user_id
    if payload.task_id is not None:
        from app.modules.tasks.models import ProjectTask

        task = session.execute(
            select(ProjectTask).where(
                ProjectTask.tenant_id == tenant_id,
                ProjectTask.project_id == issue.project_id,
                ProjectTask.id == payload.task_id,
            )
        ).scalar_one_or_none()
        if task is None:
            raise ValidationError("Linked task not found")
        issue.task_id = payload.task_id
    if payload.construction_record_id is not None:
        from app.modules.equipment.models import ConstructionRecord

        record = session.execute(
            select(ConstructionRecord.id).where(
                ConstructionRecord.tenant_id == tenant_id,
                ConstructionRecord.project_id == issue.project_id,
                ConstructionRecord.id == payload.construction_record_id,
            )
        ).scalar_one_or_none()
        if record is None:
            raise ValidationError(
                "Linked construction record not found in this project",
                code="construction_record_project_mismatch",
            )
        issue.construction_record_id = payload.construction_record_id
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
        select(ProjectIssue)
        .where(
            ProjectIssue.tenant_id == tenant_id,
            ProjectIssue.id == issue_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if issue is None:
        raise NotFoundError("Issue not found")
    if issue.kind == "issue":
        # Quality issues follow the dedicated rectification/reinspection state
        # machine (assign/rectify/reinspect/accept/reopen endpoints). The legacy
        # generic transition endpoint must not offer a bypass (e.g. open→closed).
        raise ValidationError(
            "Quality issues must use the rectification/reinspection endpoints",
            code="quality_transition_forbidden",
        )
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


# ---------------------------------------------------------------------------
# v0.4 quality closed loop
# ---------------------------------------------------------------------------


def list_issues_page(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    params: PageParams,
    *,
    status: str | None = None,
    assignee_id: uuid.UUID | None = None,
    kind: str | None = None,
    severity: str | None = None,
    issue_type: str | None = None,
    overdue: bool = False,
) -> Page[IssueOut]:
    _get_project(session, tenant_id, project_id)
    filters = [
        ProjectIssue.tenant_id == tenant_id,
        ProjectIssue.project_id == project_id,
    ]
    if status:
        filters.append(ProjectIssue.status == status)
    if assignee_id is not None:
        filters.append(ProjectIssue.assignee_user_id == assignee_id)
    if kind:
        filters.append(ProjectIssue.kind == kind)
    if severity:
        filters.append(ProjectIssue.severity == severity)
    if issue_type:
        filters.append(ProjectIssue.issue_type == issue_type)
    if overdue:
        filters.append(ProjectIssue.rectification_deadline < date.today())
        filters.append(ProjectIssue.status.notin_(("closed", "accepted")))
    total = session.execute(
        select(func.count()).select_from(ProjectIssue).where(*filters)
    ).scalar_one()
    rows = session.execute(
        select(ProjectIssue)
        .where(*filters)
        .order_by(ProjectIssue.created_at.desc())
        .offset(params.offset)
        .limit(params.limit)
    ).scalars().all()
    return build_page([_issue_out(row) for row in rows], total, params)


def _get_issue_for_update(
    session: Session, tenant_id: uuid.UUID, issue_id: uuid.UUID
) -> ProjectIssue:
    issue = session.execute(
        select(ProjectIssue)
        .where(ProjectIssue.tenant_id == tenant_id, ProjectIssue.id == issue_id)
        .with_for_update()
    ).scalar_one_or_none()
    if issue is None:
        raise NotFoundError("Issue not found")
    return issue


def _append_history(
    session: Session,
    issue: ProjectIssue,
    from_status: str | None,
    to_status: str,
    actor_user_id: uuid.UUID,
    reason: str | None = None,
) -> None:
    session.add(
        IssueStatusHistory(
            tenant_id=issue.tenant_id,
            issue_id=issue.id,
            from_status=from_status,
            to_status=to_status,
            reason=reason,
            actor_user_id=actor_user_id,
        )
    )


def _require_quality_issue(issue: ProjectIssue) -> None:
    if issue.kind != "issue":
        raise ValidationError(
            "Quality lifecycle applies only to kind=issue records",
            code="not_quality_issue",
        )


def assign_rectifier(
    session: Session,
    tenant_id: uuid.UUID,
    issue_id: uuid.UUID,
    payload: IssueAssignRequest,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> IssueOut:
    issue = _get_issue_for_update(session, tenant_id, issue_id)
    _require_quality_issue(issue)
    if issue.status in {"closed", "accepted", "submitted_for_reinspection"}:
        raise ValidationError(
            f"Cannot assign a rectifier while issue is {issue.status}",
            code="issue_assignment_blocked",
            details={"status": issue.status},
        )
    if issue.status not in {"open", "assigned"}:
        raise ValidationError(
            f"Illegal issue transition from {issue.status} to assigned",
            code="illegal_transition",
            details={"from": issue.status, "to": "assigned"},
        )
    from_status = issue.status
    issue.assignee_user_id = payload.assignee_user_id
    if payload.rectification_deadline is not None:
        issue.rectification_deadline = payload.rectification_deadline
    if from_status == "open":
        issue.status = "assigned"
        _append_history(session, issue, from_status, "assigned", actor_user_id, payload.reason)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="quality.issue.assign",
        resource_type="issue",
        resource_id=issue.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "assignee_user_id": str(payload.assignee_user_id),
            "rectification_deadline": payload.rectification_deadline.isoformat()
            if payload.rectification_deadline
            else None,
        },
    )
    out = _issue_out(issue)
    session.commit()
    return out


def start_rectification(
    session: Session,
    tenant_id: uuid.UUID,
    issue_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> IssueOut:
    issue = _get_issue_for_update(session, tenant_id, issue_id)
    _require_quality_issue(issue)
    if issue.status != "assigned":
        raise ValidationError(
            f"Illegal issue transition from {issue.status} to rectifying",
            code="illegal_transition",
            details={"from": issue.status, "to": "rectifying"},
        )
    if issue.assignee_user_id is None:
        raise ValidationError(
            "Rectification requires an assigned responsible user",
            code="rectifier_required",
        )
    issue.status = "rectifying"
    _append_history(session, issue, "assigned", "rectifying", actor_user_id)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="quality.issue.rectify.start",
        resource_type="issue",
        resource_id=issue.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"assignee_user_id": str(issue.assignee_user_id)},
    )
    out = _issue_out(issue)
    session.commit()
    return out


def submit_rectification(
    session: Session,
    tenant_id: uuid.UUID,
    issue_id: uuid.UUID,
    payload: RectificationSubmit,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> IssueOut:
    issue = _get_issue_for_update(session, tenant_id, issue_id)
    _require_quality_issue(issue)
    if issue.status in {"closed", "accepted", "submitted_for_reinspection"}:
        raise ConflictError(
            f"Issue is {issue.status}; cannot accept a rectification now",
            code="issue_status_conflict",
        )
    if issue.status not in {"assigned", "rectifying", "rejected"}:
        raise ValidationError(
            f"Illegal issue transition from {issue.status} to submitted_for_reinspection",
            code="illegal_transition",
            details={"from": issue.status, "to": "submitted_for_reinspection"},
        )
    if issue.assignee_user_id is None:
        raise ValidationError(
            "Rectification requires an assigned responsible user",
            code="rectifier_required",
        )
    if not payload.description.strip():
        raise ValidationError(
            "Rectification description is required",
            code="rectification_description_required",
        )
    from_status = issue.status
    if from_status in {"assigned", "rejected"}:
        # Normalise the intermediate hop so history mirrors the state machine
        # (assigned/rejected -> rectifying -> submitted_for_reinspection).
        _append_history(session, issue, from_status, "rectifying", actor_user_id)
        from_status = "rectifying"
    next_seq = session.execute(
        select(func.max(IssueRectification.seq)).where(
            IssueRectification.tenant_id == tenant_id,
            IssueRectification.issue_id == issue_id,
        )
    ).scalar_one()
    rectification = IssueRectification(
        tenant_id=tenant_id,
        project_id=issue.project_id,
        issue_id=issue.id,
        seq=(next_seq or 0) + 1,
        description=payload.description.strip(),
        evidence_note=payload.evidence_note,
        rectifier_user_id=issue.assignee_user_id,
        created_by_user_id=actor_user_id,
    )
    session.add(rectification)
    session.flush()
    issue.current_rectification_id = rectification.id
    issue.status = "submitted_for_reinspection"
    _append_history(
        session,
        issue,
        "rectifying",
        "submitted_for_reinspection",
        actor_user_id,
        payload.reason,
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="quality.issue.rectification.submit",
        resource_type="issue",
        resource_id=issue.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "rectification_id": str(rectification.id),
            "seq": rectification.seq,
        },
    )
    out = _issue_out(issue)
    session.commit()
    return out


def submit_reinspection(
    session: Session,
    tenant_id: uuid.UUID,
    issue_id: uuid.UUID,
    payload: ReinspectionSubmit,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
    allow_self_review: bool = False,
) -> IssueOut:
    issue = _get_issue_for_update(session, tenant_id, issue_id)
    _require_quality_issue(issue)
    if issue.status in {"accepted", "closed"}:
        raise ConflictError(
            f"Issue is already {issue.status}",
            code="issue_status_conflict",
        )
    if issue.status != "submitted_for_reinspection":
        raise ValidationError(
            f"Illegal issue transition from {issue.status} to reinspection",
            code="illegal_transition",
            details={"from": issue.status, "to": "reinspection"},
        )
    if issue.current_rectification_id is None:
        raise ValidationError(
            "No rectification submission to reinspect",
            code="rectification_required",
        )
    rectification = session.execute(
        select(IssueRectification).where(
            IssueRectification.tenant_id == tenant_id,
            IssueRectification.id == issue.current_rectification_id,
        )
    ).scalar_one_or_none()
    if rectification is None:
        raise ValidationError(
            "Rectification to reinspect not found",
            code="rectification_required",
        )
    if (
        rectification.rectifier_user_id == actor_user_id
        and not allow_self_review
    ):
        raise ValidationError(
            "The rectifier cannot reinspect their own rectification",
            code="reinspection_self_forbidden",
        )
    if payload.result == "rejected" and not (payload.reject_reason or "").strip():
        raise ValidationError(
            "A reject reason is required when reinspection fails",
            code="reinspection_reject_reason_required",
        )
    reinspection = IssueReinspection(
        tenant_id=tenant_id,
        project_id=issue.project_id,
        issue_id=issue.id,
        rectification_id=rectification.id,
        result=payload.result,
        opinion=payload.opinion,
        reject_reason=payload.reject_reason,
        inspector_user_id=actor_user_id,
    )
    session.add(reinspection)
    session.flush()
    from_status = issue.status
    issue.current_reinspection_id = reinspection.id
    if payload.result == "passed":
        issue.status = "accepted"
        issue.acceptance_result = payload.opinion or "passed"
        _append_history(session, issue, from_status, "accepted", actor_user_id)
    else:
        issue.status = "rejected"
        _append_history(
            session,
            issue,
            from_status,
            "rejected",
            actor_user_id,
            payload.reject_reason,
        )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="quality.issue.reinspect",
        resource_type="issue",
        resource_id=issue.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "reinspection_id": str(reinspection.id),
            "rectification_id": str(rectification.id),
            "result": payload.result,
        },
    )
    out = _issue_out(issue)
    session.commit()
    return out


def accept_and_close(
    session: Session,
    tenant_id: uuid.UUID,
    issue_id: uuid.UUID,
    payload: IssueAcceptRequest,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> IssueOut:
    issue = _get_issue_for_update(session, tenant_id, issue_id)
    _require_quality_issue(issue)
    if issue.status == "closed":
        raise ConflictError("Issue is already closed", code="issue_status_conflict")
    if issue.status != "accepted":
        raise ValidationError(
            f"Only a reinspection-accepted issue can be closed (current: {issue.status})",
            code="illegal_transition",
            details={"from": issue.status, "to": "closed"},
        )
    # Closing must be backed by the CURRENT reinspection round, not any historical
    # passed reinspection (P2-05). The current pointer must reference a passed
    # inspection that belongs to the current rectification round.
    current = None
    if issue.current_reinspection_id is not None:
        current = session.execute(
            select(IssueReinspection).where(
                IssueReinspection.tenant_id == tenant_id,
                IssueReinspection.issue_id == issue.id,
                IssueReinspection.id == issue.current_reinspection_id,
            )
        ).scalar_one_or_none()
    if (
        current is None
        or current.result != "passed"
        or issue.current_rectification_id is None
        or current.rectification_id != issue.current_rectification_id
        or issue.acceptance_result is None
    ):
        raise ValidationError(
            "Closing requires the current reinspection round to have passed",
            code="acceptance_evidence_required",
        )
    issue.status = "closed"
    issue.closed_date = date.today()
    if payload.acceptance_result:
        issue.acceptance_result = payload.acceptance_result
    _append_history(session, issue, "accepted", "closed", actor_user_id, payload.reason)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="quality.issue.accept",
        resource_type="issue",
        resource_id=issue.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"acceptance_result": issue.acceptance_result},
    )
    out = _issue_out(issue)
    session.commit()
    return out


def reopen_issue(
    session: Session,
    tenant_id: uuid.UUID,
    issue_id: uuid.UUID,
    payload: IssueReopenRequest,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> IssueOut:
    issue = _get_issue_for_update(session, tenant_id, issue_id)
    _require_quality_issue(issue)
    if issue.status != "closed":
        raise ValidationError(
            f"Only closed issues can be reopened (current: {issue.status})",
            code="illegal_transition",
            details={"from": issue.status, "to": "open"},
        )
    if not payload.reason.strip():
        raise ValidationError(
            "A reason is required to reopen a closed issue", code="reason_required"
        )
    issue.status = "open"
    issue.closed_date = None
    issue.resolved_date = None
    issue.acceptance_result = None
    issue.current_rectification_id = None
    issue.current_reinspection_id = None
    _append_history(session, issue, "closed", "open", actor_user_id, payload.reason)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="quality.issue.reopen",
        resource_type="issue",
        resource_id=issue.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=payload.reason,
        metadata={"from": "closed", "to": "open"},
    )
    out = _issue_out(issue)
    session.commit()
    return out


def list_rectifications(
    session: Session, tenant_id: uuid.UUID, issue_id: uuid.UUID
) -> list[IssueRectificationOut]:
    if session.execute(
        select(ProjectIssue.id).where(
            ProjectIssue.tenant_id == tenant_id, ProjectIssue.id == issue_id
        )
    ).scalar_one_or_none() is None:
        raise NotFoundError("Issue not found")
    rows = session.execute(
        select(IssueRectification)
        .where(
            IssueRectification.tenant_id == tenant_id,
            IssueRectification.issue_id == issue_id,
        )
        .order_by(IssueRectification.seq)
    ).scalars().all()
    return [
        IssueRectificationOut(
            id=row.id,
            tenant_id=row.tenant_id,
            project_id=row.project_id,
            issue_id=row.issue_id,
            seq=row.seq,
            description=row.description,
            evidence_note=row.evidence_note,
            rectifier_user_id=row.rectifier_user_id,
            submitted_at=row.submitted_at,
            created_by_user_id=row.created_by_user_id,
            created_at=row.created_at,
        )
        for row in rows
    ]


def list_reinspections(
    session: Session, tenant_id: uuid.UUID, issue_id: uuid.UUID
) -> list[IssueReinspectionOut]:
    if session.execute(
        select(ProjectIssue.id).where(
            ProjectIssue.tenant_id == tenant_id, ProjectIssue.id == issue_id
        )
    ).scalar_one_or_none() is None:
        raise NotFoundError("Issue not found")
    rows = session.execute(
        select(IssueReinspection)
        .where(
            IssueReinspection.tenant_id == tenant_id,
            IssueReinspection.issue_id == issue_id,
        )
        .order_by(IssueReinspection.inspected_at)
    ).scalars().all()
    return [
        IssueReinspectionOut(
            id=row.id,
            tenant_id=row.tenant_id,
            project_id=row.project_id,
            issue_id=row.issue_id,
            rectification_id=row.rectification_id,
            result=row.result,
            opinion=row.opinion,
            reject_reason=row.reject_reason,
            inspector_user_id=row.inspector_user_id,
            inspected_at=row.inspected_at,
            created_at=row.created_at,
        )
        for row in rows
    ]
