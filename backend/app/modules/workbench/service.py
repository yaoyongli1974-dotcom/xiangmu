"""Workbench / dashboard aggregation service and router."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.modules.issues.models import ProjectIssue
from app.modules.project.models import Project, ProjectMilestone
from app.modules.tasks.models import ProjectTask


def _scalar(session: Session, stmt: Select[Any]) -> int:
    return session.execute(stmt).scalar_one() or 0


def workbench_summary(
    session: Session,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
) -> dict[str, object]:
    """Aggregate dashboard statistics, scoped to the tenant and the caller.

    Every figure is derived from real database rows under RLS; the caller is a
    member of the tenant so all figures are tenant-filtered.
    """
    today = date.today()
    project_conditions = [Project.tenant_id == tenant_id, Project.deleted_at.is_(None)]

    total_projects = _scalar(
        session, select(func.count()).select_from(Project).where(*project_conditions)
    )
    active_projects = _scalar(
        session,
        select(func.count()).select_from(Project).where(
            *project_conditions, Project.status == "active"
        ),
    )
    completed_projects = _scalar(
        session,
        select(func.count()).select_from(Project).where(
            *project_conditions, Project.status == "completed"
        ),
    )
    planned_projects = _scalar(
        session,
        select(func.count()).select_from(Project).where(
            *project_conditions, Project.status == "planned"
        ),
    )
    draft_projects = _scalar(
        session,
        select(func.count()).select_from(Project).where(
            *project_conditions, Project.status == "draft"
        ),
    )

    # Overdue tasks: not completed and due_date before today.
    overdue_tasks = _scalar(
        session,
        select(func.count()).select_from(ProjectTask).where(
            ProjectTask.tenant_id == tenant_id,
            ProjectTask.status.in_(["todo", "in_progress", "blocked"]),
            ProjectTask.due_date.is_not(None),
            ProjectTask.due_date < today,
        ),
    )
    my_open_tasks = _scalar(
        session,
        select(func.count()).select_from(ProjectTask).where(
            ProjectTask.tenant_id == tenant_id,
            ProjectTask.assignee_user_id == user_id,
            ProjectTask.status.in_(["todo", "in_progress", "blocked"]),
        ),
    )

    pending_issues = _scalar(
        session,
        select(func.count()).select_from(ProjectIssue).where(
            ProjectIssue.tenant_id == tenant_id,
            ProjectIssue.status.in_(["open", "in_progress"]),
        ),
    )
    my_open_issues = _scalar(
        session,
        select(func.count()).select_from(ProjectIssue).where(
            ProjectIssue.tenant_id == tenant_id,
            ProjectIssue.assignee_user_id == user_id,
            ProjectIssue.status.in_(["open", "in_progress"]),
        ),
    )
    overdue_issues = _scalar(
        session,
        select(func.count()).select_from(ProjectIssue).where(
            ProjectIssue.tenant_id == tenant_id,
            ProjectIssue.status.in_(["open", "in_progress"]),
            ProjectIssue.due_date.is_not(None),
            ProjectIssue.due_date < today,
        ),
    )

    # Upcoming milestones in the next 30 days not yet completed.
    upcoming_conditions = [
        ProjectMilestone.tenant_id == tenant_id,
        ProjectMilestone.status != "completed",
        ProjectMilestone.target_date.is_not(None),
        ProjectMilestone.target_date >= today,
        ProjectMilestone.target_date <= today + timedelta(days=30),
    ]
    upcoming_milestones = _scalar(
        session, select(func.count()).select_from(ProjectMilestone).where(*upcoming_conditions)
    )
    upcoming_rows = session.execute(
        select(ProjectMilestone, Project.name)
        .join(Project, Project.id == ProjectMilestone.project_id)
        .where(*upcoming_conditions)
        .order_by(ProjectMilestone.target_date.asc())
        .limit(10)
    ).all()

    # Recent project activity: latest 10 projects ordered by update time.
    recent_projects = session.execute(
        select(Project)
        .where(*project_conditions)
        .order_by(Project.updated_at.desc())
        .limit(10)
    ).scalars().all()

    return {
        "total_projects": total_projects,
        "active_projects": active_projects,
        "completed_projects": completed_projects,
        "planned_projects": planned_projects,
        "draft_projects": draft_projects,
        "overdue_tasks": overdue_tasks,
        "my_open_tasks": my_open_tasks,
        "pending_issues": pending_issues,
        "my_open_issues": my_open_issues,
        "overdue_issues": overdue_issues,
        "upcoming_milestones": upcoming_milestones,
        "upcoming_milestone_list": [
            {
                "id": m.id,
                "name": m.name,
                "project_id": m.project_id,
                "project_name": project_name,
                "target_date": m.target_date,
            }
            for m, project_name in upcoming_rows
        ],
        "recent_projects": [
            {
                "id": p.id,
                "code": p.code,
                "name": p.name,
                "status": p.status,
                "updated_at": p.updated_at,
            }
            for p in recent_projects
        ],
    }


def project_summary(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
) -> dict[str, object]:
    """Project-scoped execution/quality statistics from real database rows.

    All counts are filtered by ``tenant_id`` + ``project_id`` under RLS; no
    global or hard-coded figures leak into the project view.
    """
    from app.core.errors import NotFoundError
    from app.modules.equipment.models import ConstructionRecord

    project = session.execute(
        select(Project).where(
            Project.tenant_id == tenant_id,
            Project.id == project_id,
            Project.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if project is None:
        raise NotFoundError("Project not found")

    today = date.today()
    task_scope = [ProjectTask.tenant_id == tenant_id, ProjectTask.project_id == project_id]
    issue_scope = [ProjectIssue.tenant_id == tenant_id, ProjectIssue.project_id == project_id]
    record_scope = [
        ConstructionRecord.tenant_id == tenant_id,
        ConstructionRecord.project_id == project_id,
    ]
    open_task_statuses = ["todo", "in_progress", "blocked"]

    task_total = _scalar(session, select(func.count()).select_from(ProjectTask).where(*task_scope))
    task_pending = _scalar(
        session,
        select(func.count()).select_from(ProjectTask).where(
            *task_scope, ProjectTask.status.in_(["todo", "blocked"])
        ),
    )
    task_in_progress = _scalar(
        session,
        select(func.count()).select_from(ProjectTask).where(
            *task_scope, ProjectTask.status == "in_progress"
        ),
    )
    task_completed = _scalar(
        session,
        select(func.count()).select_from(ProjectTask).where(
            *task_scope, ProjectTask.status == "completed"
        ),
    )
    task_cancelled = _scalar(
        session,
        select(func.count()).select_from(ProjectTask).where(
            *task_scope, ProjectTask.status == "cancelled"
        ),
    )
    task_submitted = _scalar(
        session,
        select(func.count()).select_from(ProjectTask).where(
            *task_scope,
            ProjectTask.status == "in_progress",
            ProjectTask.submitted_at.is_not(None),
        ),
    )
    task_overdue = _scalar(
        session,
        select(func.count()).select_from(ProjectTask).where(
            *task_scope,
            ProjectTask.status.in_(open_task_statuses),
            ProjectTask.due_date.is_not(None),
            ProjectTask.due_date < today,
        ),
    )

    issue_total = _scalar(
        session, select(func.count()).select_from(ProjectIssue).where(*issue_scope)
    )
    issue_awaiting_rectification = _scalar(
        session,
        select(func.count()).select_from(ProjectIssue).where(
            *issue_scope, ProjectIssue.status.in_(["assigned", "rectifying", "rejected"])
        ),
    )
    issue_awaiting_reinspection = _scalar(
        session,
        select(func.count()).select_from(ProjectIssue).where(
            *issue_scope, ProjectIssue.status == "submitted_for_reinspection"
        ),
    )
    issue_accepted = _scalar(
        session,
        select(func.count()).select_from(ProjectIssue).where(
            *issue_scope, ProjectIssue.status == "accepted"
        ),
    )
    issue_closed = _scalar(
        session,
        select(func.count()).select_from(ProjectIssue).where(
            *issue_scope, ProjectIssue.status == "closed"
        ),
    )
    issue_overdue_rectification = _scalar(
        session,
        select(func.count()).select_from(ProjectIssue).where(
            *issue_scope,
            ProjectIssue.rectification_deadline.is_not(None),
            ProjectIssue.rectification_deadline < today,
            ProjectIssue.status.notin_(["accepted", "closed"]),
        ),
    )

    record_total = _scalar(
        session, select(func.count()).select_from(ConstructionRecord).where(*record_scope)
    )
    record_confirmed = _scalar(
        session,
        select(func.count()).select_from(ConstructionRecord).where(
            *record_scope, ConstructionRecord.status == "confirmed"
        ),
    )
    recent_records = session.execute(
        select(ConstructionRecord)
        .where(*record_scope)
        .order_by(ConstructionRecord.created_at.desc())
        .limit(5)
    ).scalars().all()
    recent_issue_rows = session.execute(
        select(ProjectIssue)
        .where(*issue_scope)
        .order_by(ProjectIssue.created_at.desc())
        .limit(5)
    ).scalars().all()

    return {
        "project_id": project.id,
        "project_name": project.name,
        "project_status": project.status,
        "tasks": {
            "total": task_total,
            "pending": task_pending,
            "in_progress": task_in_progress,
            "submitted_for_review": task_submitted,
            "completed": task_completed,
            "cancelled": task_cancelled,
            "overdue": task_overdue,
        },
        "issues": {
            "total": issue_total,
            "awaiting_rectification": issue_awaiting_rectification,
            "awaiting_reinspection": issue_awaiting_reinspection,
            "accepted": issue_accepted,
            "closed": issue_closed,
            "overdue_rectification": issue_overdue_rectification,
        },
        "records": {
            "total": record_total,
            "confirmed": record_confirmed,
        },
        "recent_records": [
            {
                "id": r.id,
                "record_code": r.record_code,
                "record_date": r.record_date,
                "status": r.status,
                "task_id": r.task_id,
                "construction_location": r.construction_location,
                "created_at": r.created_at,
            }
            for r in recent_records
        ],
        "recent_issues": [
            {
                "id": i.id,
                "code": i.code,
                "title": i.title,
                "status": i.status,
                "severity": i.severity,
                "rectification_deadline": i.rectification_deadline,
            }
            for i in recent_issue_rows
        ],
    }
