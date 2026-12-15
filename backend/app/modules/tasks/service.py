"""Task service: create, assign, update progress, transition and dependencies.

v0.4.0 additions (additive, backward compatible):
- Project/pagination/filter listing and real overdue computation.
- Row-locking (``SELECT ... FOR UPDATE``) on every state-machine write and
  optimistic ``version`` guards to make concurrent status races safe (409).
- Completion evidence rule: a task cannot be completed unless it has at least
  one confirmed construction record (or an explicit reviewer-approved waiver
  via ``review_approve``), preventing "complete with no evidence".
- Submit-for-review / review-approve / review-return actions modelled as a
  ``submitted_at`` flag + status-history rows (NOT a new primary status, so the
  established ``TASK_TRANSITIONS`` semantics remain intact).
"""

from __future__ import annotations

import uuid
from collections import deque
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.modules.audit.diff import build_diff
from app.modules.audit.service import record_audit
from app.modules.identity.models import User
from app.modules.project.models import Project
from app.modules.tasks.models import (
    ProjectTask,
    TaskAssignment,
    TaskDependency,
    TaskStatusHistory,
)
from app.modules.tasks.schemas import (
    OPEN_TASK_STATUSES,
    TaskAssignmentAdd,
    TaskAssignmentOut,
    TaskCreate,
    TaskOut,
    TaskStatusHistoryOut,
    TaskTransitionRequest,
    TaskUpdate,
    can_transition,
)


def _is_overdue(task: ProjectTask) -> bool:
    if task.status not in OPEN_TASK_STATUSES:
        return False
    deadline = task.due_date
    if deadline is None and task.planned_end_at is not None:
        deadline = task.planned_end_at.date()
    if deadline is None:
        return False
    return deadline < date.today()


def _task_out(
    task: ProjectTask, dependencies: list[uuid.UUID] | None = None
) -> TaskOut:
    return TaskOut(
        id=task.id,
        tenant_id=task.tenant_id,
        project_id=task.project_id,
        code=task.code,
        name=task.name,
        description=task.description,
        task_type=task.task_type,
        system_id=task.system_id,
        point_id=task.point_id,
        wbs_node_id=task.wbs_node_id,
        assignee_user_id=task.assignee_user_id,
        reviewer_user_id=task.reviewer_user_id,
        priority=task.priority,
        status=task.status,
        progress=task.progress,
        start_date=task.start_date,
        due_date=task.due_date,
        completed_date=task.completed_date,
        planned_start_at=task.planned_start_at,
        planned_end_at=task.planned_end_at,
        actual_start_at=task.actual_start_at,
        actual_end_at=task.actual_end_at,
        submitted_at=task.submitted_at,
        blocked_reason=task.blocked_reason,
        parent_task_id=task.parent_task_id,
        creator_user_id=task.creator_user_id,
        updated_by_user_id=task.updated_by_user_id,
        version=task.version,
        is_overdue=_is_overdue(task),
        dependencies=dependencies or [],
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def _get_project(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> Project:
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


def _assert_active_project(project: Project) -> None:
    if project.status in ("archived", "cancelled"):
        raise ValidationError("Project is not editable in its current state")


def _get_task_for_update(
    session: Session, tenant_id: uuid.UUID, task_id: uuid.UUID
) -> ProjectTask | None:
    return session.execute(
        select(ProjectTask)
        .where(ProjectTask.tenant_id == tenant_id, ProjectTask.id == task_id)
        .with_for_update()
    ).scalar_one_or_none()


def _has_cycle(
    session: Session,
    tenant_id: uuid.UUID,
    start_task_id: uuid.UUID,
    candidate_dep_id: uuid.UUID,
) -> bool:
    """Check that adding edge start_task -> candidate_dep does not create a cycle."""
    visited: set[uuid.UUID] = set()
    queue = deque([candidate_dep_id])
    while queue:
        current = queue.popleft()
        if current == start_task_id:
            return True
        if current in visited:
            continue
        visited.add(current)
        deps = session.execute(
            select(TaskDependency.depends_on_task_id).where(
                TaskDependency.tenant_id == tenant_id,
                TaskDependency.task_id == current,
            )
        ).scalars().all()
        queue.extend(deps)
    return False


def _dependencies_for(
    session: Session, tenant_id: uuid.UUID, task_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[uuid.UUID]]:
    """Map task_id -> ordered dependency ids for the given tasks."""
    if not task_ids:
        return {}
    rows = session.execute(
        select(TaskDependency.task_id, TaskDependency.depends_on_task_id).where(
            TaskDependency.tenant_id == tenant_id,
            TaskDependency.task_id.in_(task_ids),
        )
    ).all()
    result: dict[uuid.UUID, list[uuid.UUID]] = {tid: [] for tid in task_ids}
    for task_id, dep_id in rows:
        result[task_id].append(dep_id)
    return result


def _verify_assignee(session: Session, user_id: uuid.UUID | None,
        tenant_id: uuid.UUID | None = None) -> None:
    """Assignee/reviewer must exist, be active, and (when tenant known) belong to the tenant."""
    if user_id is None:
        return
    user = session.get(User, user_id)
    if user is None:
        raise ValidationError("Assignee user not found")
    if not user.is_active:
        raise ValidationError("Assignee user is not active", code="assignee_inactive")
    if tenant_id is None:
        return
    from app.modules.identity.models import TenantMembership

    membership = session.execute(
        select(TenantMembership.id).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == user_id,
            TenantMembership.status == "active",
        ).limit(1)
    ).scalar_one_or_none()
    if membership is None:
        raise ValidationError(
            "Assignee user is not an active member of this tenant",
            code="assignee_not_in_tenant",
        )


def _ensure_wbs_node(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    wbs_node_id: uuid.UUID | None,
) -> None:
    if wbs_node_id is None:
        return
    from app.modules.wbs.models import WBSNode

    found = session.execute(
        select(WBSNode.id).where(
            WBSNode.tenant_id == tenant_id,
            WBSNode.project_id == project_id,
            WBSNode.id == wbs_node_id,
            WBSNode.status == "active",
        )
    ).scalar_one_or_none()
    if found is None:
        raise ValidationError(
            "WBS node not found in this project", code="wbs_parent_project_mismatch"
        )


def list_tasks(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    status: str | None = None,
    assignee_id: uuid.UUID | None = None,
    wbs_node_id: uuid.UUID | None = None,
    overdue: bool | None = None,
    offset: int = 0,
    limit: int = 50,
) -> tuple[list[TaskOut], int]:
    _get_project(session, tenant_id, project_id)
    conditions = [
        ProjectTask.tenant_id == tenant_id,
        ProjectTask.project_id == project_id,
    ]
    if status:
        conditions.append(ProjectTask.status == status)
    if assignee_id is not None:
        conditions.append(ProjectTask.assignee_user_id == assignee_id)
    if wbs_node_id is not None:
        conditions.append(ProjectTask.wbs_node_id == wbs_node_id)
    if overdue is True:
        conditions.append(ProjectTask.status.in_(OPEN_TASK_STATUSES))
        conditions.append(ProjectTask.due_date.is_not(None))
        conditions.append(ProjectTask.due_date < date.today())
    elif overdue is False:
        conditions.append(
            ProjectTask.due_date.is_(None)
            | (ProjectTask.due_date >= date.today())
            | (ProjectTask.status.notin_(OPEN_TASK_STATUSES))
        )
    total = session.execute(
        select(func.count()).select_from(ProjectTask).where(*conditions)
    ).scalar_one()
    rows = session.execute(
        select(ProjectTask)
        .where(*conditions)
        .order_by(ProjectTask.created_at)
        .offset(offset)
        .limit(limit)
    ).scalars().all()
    deps = _dependencies_for(session, tenant_id, [row.id for row in rows])
    return (
        [_task_out(row, dependencies=deps.get(row.id, [])) for row in rows],
        total,
    )


def get_task(session: Session, tenant_id: uuid.UUID, task_id: uuid.UUID) -> TaskOut:
    task = session.execute(
        select(ProjectTask).where(
            ProjectTask.tenant_id == tenant_id,
            ProjectTask.id == task_id,
        )
    ).scalar_one_or_none()
    if task is None:
        raise NotFoundError("Task not found")
    deps = _dependencies_for(session, tenant_id, [task.id])
    return _task_out(task, dependencies=deps.get(task.id, []))


def _ensure_reference_in_project(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    model: Any,
    ref_id: uuid.UUID | None,
    label: str,
) -> None:
    if ref_id is None:
        return
    exists = session.execute(
        select(model.id).where(
            model.tenant_id == tenant_id,
            model.project_id == project_id,
            model.id == ref_id,
        )
    ).scalar_one_or_none()
    if exists is None:
        raise ValidationError(
            f"{label} not found in this project",
            code=f"{label.lower().replace(' ', '_')}_project_mismatch",
        )


def create_task(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: TaskCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> TaskOut:
    from app.modules.engineering.models import EngineeringSystem
    from app.modules.equipment.models import LocationPoint

    project = _get_project(session, tenant_id, project_id)
    _assert_active_project(project)
    _ensure_reference_in_project(
        session, tenant_id, project_id, EngineeringSystem, payload.system_id, "System"
    )
    _ensure_reference_in_project(
        session, tenant_id, project_id, LocationPoint, payload.point_id, "Point"
    )
    _ensure_wbs_node(session, tenant_id, project_id, payload.wbs_node_id)
    _verify_assignee(session, payload.assignee_user_id, tenant_id)
    _verify_assignee(session, payload.reviewer_user_id, tenant_id)
    if (
        payload.start_date is not None
        and payload.due_date is not None
        and payload.start_date > payload.due_date
    ):
        raise ValidationError(
            "due_date must be on or after start_date", code="invalid_date_range"
        )
    if payload.parent_task_id is not None:
        parent = session.execute(
            select(ProjectTask).where(
                ProjectTask.tenant_id == tenant_id,
                ProjectTask.project_id == project_id,
                ProjectTask.id == payload.parent_task_id,
            )
        ).scalar_one_or_none()
        if parent is None:
            raise ValidationError("Parent task not found")
    task = ProjectTask(
        tenant_id=tenant_id,
        project_id=project_id,
        code=payload.code,
        name=payload.name,
        description=payload.description,
        task_type=payload.task_type,
        system_id=payload.system_id,
        point_id=payload.point_id,
        wbs_node_id=payload.wbs_node_id,
        assignee_user_id=payload.assignee_user_id,
        reviewer_user_id=payload.reviewer_user_id,
        priority=payload.priority,
        status="todo",
        progress=0,
        start_date=payload.start_date,
        due_date=payload.due_date,
        planned_start_at=payload.planned_start_at,
        planned_end_at=payload.planned_end_at,
        parent_task_id=payload.parent_task_id,
        creator_user_id=actor_user_id,
        updated_by_user_id=actor_user_id,
    )
    session.add(task)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "Task code already exists in this project",
            code="task_code_exists",
        ) from exc
    # Serialise dependency-graph mutations per (tenant, project) so two
    # concurrent creates cannot each pass the cycle check and commit A->B/B->A
    # (P2-01). pg_advisory_xact_lock releases automatically at commit/rollback.
    if payload.dependencies:
        session.execute(
            select(
                func.pg_advisory_xact_lock(
                    func.hashtext(f"task-deps:{tenant_id}:{project_id}")
                )
            )
        )
    for dep_id in set(payload.dependencies):
        if dep_id == task.id:
            raise ValidationError("A task cannot depend on itself")
        dep = session.execute(
            select(ProjectTask).where(
                ProjectTask.tenant_id == tenant_id,
                ProjectTask.project_id == project_id,
                ProjectTask.id == dep_id,
            )
        ).scalar_one_or_none()
        if dep is None:
            raise ValidationError(
                "Dependency task not found",
                details={"dependency_id": str(dep_id)},
            )
        if _has_cycle(session, tenant_id, task.id, dep_id):
            raise ValidationError("Dependency would create a cycle")
        session.add(
            TaskDependency(tenant_id=tenant_id, task_id=task.id, depends_on_task_id=dep_id)
        )
    dep_ids = sorted({uuid.UUID(str(d)) for d in payload.dependencies})
    if payload.assignee_user_id is not None:
        session.add(
            TaskAssignment(
                tenant_id=tenant_id,
                task_id=task.id,
                user_id=payload.assignee_user_id,
                assigned_by=actor_user_id,
            )
        )
    session.flush()
    session.add(
        TaskStatusHistory(
            tenant_id=tenant_id,
            task_id=task.id,
            from_status=None,
            to_status="todo",
            reason=None,
            actor_user_id=actor_user_id,
        )
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="task.create",
        resource_type="task",
        resource_id=task.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "code": payload.code},
    )
    session.commit()
    return _task_out(task, dependencies=dep_ids)


_TASK_UPDATE_FIELDS = (
    "name",
    "description",
    "task_type",
    "system_id",
    "point_id",
    "wbs_node_id",
    "reviewer_user_id",
    "priority",
    "start_date",
    "due_date",
    "planned_start_at",
    "planned_end_at",
    "blocked_reason",
)


def update_task(
    session: Session,
    tenant_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: TaskUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
    can_waive_evidence: bool = False,
) -> TaskOut:
    from app.modules.engineering.models import EngineeringSystem
    from app.modules.equipment.models import LocationPoint

    task = _get_task_for_update(session, tenant_id, task_id)
    if task is None:
        raise NotFoundError("Task not found")
    if payload.version is not None and payload.version != task.version:
        raise ConflictError(
            "Task has been modified by another request",
            code="task_version_conflict",
        )
    _assert_active_project(_get_project(session, tenant_id, task.project_id))
    if task.status == "completed" and payload.progress is not None and payload.progress < 100:
        raise ValidationError("A completed task cannot drop below 100% progress")
    set_fields = payload.model_fields_set
    if "system_id" in set_fields:
        _ensure_reference_in_project(
            session, tenant_id, task.project_id, EngineeringSystem, payload.system_id, "System"
        )
    if "point_id" in set_fields:
        _ensure_reference_in_project(
            session, tenant_id, task.project_id, LocationPoint, payload.point_id, "Point"
        )
    if "wbs_node_id" in set_fields:
        _ensure_wbs_node(session, tenant_id, task.project_id, payload.wbs_node_id)
    if "reviewer_user_id" in set_fields:
        _verify_assignee(session, payload.reviewer_user_id, tenant_id)
    new_start = payload.start_date if "start_date" in set_fields else task.start_date
    new_due = payload.due_date if "due_date" in set_fields else task.due_date
    if new_start is not None and new_due is not None and new_start > new_due:
        raise ValidationError(
            "due_date must be on or after start_date", code="invalid_date_range"
        )
    before = _snapshot(task)
    for field in _TASK_UPDATE_FIELDS:
        if field in set_fields:
            setattr(task, field, getattr(payload, field))
    if "assignee_user_id" in set_fields and payload.assignee_user_id is not None:
        _reassign(session, tenant_id, task, payload.assignee_user_id, actor_user_id)
    if payload.progress is not None:
        _apply_progress(
            session, tenant_id, task, payload.progress,
            actor_user_id, actor_membership_id,
            can_waive_evidence=can_waive_evidence,
        )
    after = _snapshot(task)
    changed, before_diff, after_diff = build_diff(before, after)
    task.updated_by_user_id = actor_user_id
    task.version += 1
    record_audit(
        session,
        tenant_id=tenant_id,
        action="task.update",
        resource_type="task",
        resource_id=task.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "changed_fields": changed,
            "before": before_diff,
            "after": after_diff,
        },
    )
    out = _task_out(
        task,
        dependencies=_dependencies_for(session, tenant_id, [task.id]).get(task.id, []),
    )
    session.commit()
    return out


def _snapshot(task: ProjectTask) -> dict[str, object]:
    return {
        "name": task.name,
        "description": task.description,
        "task_type": task.task_type,
        "status": task.status,
        "progress": task.progress,
        "assignee_user_id": task.assignee_user_id,
        "reviewer_user_id": task.reviewer_user_id,
        "priority": task.priority,
        "start_date": task.start_date,
        "due_date": task.due_date,
        "submitted_at": task.submitted_at,
    }


def _reassign(
    session: Session,
    tenant_id: uuid.UUID,
    task: ProjectTask,
    user_id: uuid.UUID,
    actor_user_id: uuid.UUID,
) -> None:
    _verify_assignee(session, user_id, tenant_id)
    assignment = session.execute(
        select(TaskAssignment).where(
            TaskAssignment.tenant_id == tenant_id,
            TaskAssignment.task_id == task.id,
            TaskAssignment.user_id == user_id,
        )
    ).scalar_one_or_none()
    if assignment is None:
        session.add(
            TaskAssignment(
                tenant_id=tenant_id,
                task_id=task.id,
                user_id=user_id,
                assigned_by=actor_user_id,
            )
        )
    task.assignee_user_id = user_id


def _apply_progress(
    session: Session,
    tenant_id: uuid.UUID,
    task: ProjectTask,
    progress: int,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
    *,
    can_waive_evidence: bool = False,
) -> None:
    """Progress updates go through the SAME completion rules as the state machine.

    progress=100 on a non-completed task triggers auto-completion, but only when
    the unified completion invariants pass (dependencies done + confirmed
    evidence, unless the caller holds the review permission). Otherwise the
    request is rejected — a plain PATCH can never produce `completed` without
    the full check that `transition_task`/`review_approve_task` apply.
    """
    if not 0 <= progress <= 100:
        raise ValidationError("progress must be between 0 and 100")
    if task.status == "completed" and progress < 100:
        raise ValidationError("A completed task cannot drop below 100% progress")
    if progress == 100 and task.status != "completed":
        _enforce_dependencies_done(session, tenant_id, task)
        if not _has_confirmed_evidence(session, tenant_id, task.id) and not can_waive_evidence:
            raise ValidationError(
                "Task completion requires at least one confirmed construction record",
                code="task_completion_evidence_required",
            )
    task.progress = progress
    if progress == 100 and task.status != "completed":
        _record_history(
            session, tenant_id, task, "completed", None,
            actor_user_id, actor_membership_id,
        )
        task.status = "completed"
        task.completed_date = date.today()
        task.actual_end_at = datetime.now(UTC)
    elif progress < 100 and task.status == "completed":
        _record_history(
            session, tenant_id, task, "todo", "progress reduced",
            actor_user_id, actor_membership_id,
        )
        task.status = "todo"
        task.completed_date = None
        task.actual_end_at = None


def _record_history(
    session: Session,
    tenant_id: uuid.UUID,
    task: ProjectTask,
    to_status: str,
    reason: str | None,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> None:
    session.add(
        TaskStatusHistory(
            tenant_id=tenant_id,
            task_id=task.id,
            from_status=task.status,
            to_status=to_status,
            reason=reason,
            actor_user_id=actor_user_id,
        )
    )


def _has_confirmed_evidence(
    session: Session, tenant_id: uuid.UUID, task_id: uuid.UUID
) -> bool:
    from app.modules.equipment.models import ConstructionRecord

    return (
        session.execute(
            select(ConstructionRecord.id).where(
                ConstructionRecord.tenant_id == tenant_id,
                ConstructionRecord.task_id == task_id,
                ConstructionRecord.status == "confirmed",
            ).limit(1)
        ).scalar_one_or_none()
        is not None
    )


def _enforce_dependencies_done(
    session: Session, tenant_id: uuid.UUID, task: ProjectTask
) -> None:
    deps = session.execute(
        select(TaskDependency.depends_on_task_id).where(
            TaskDependency.tenant_id == tenant_id,
            TaskDependency.task_id == task.id,
        )
    ).scalars().all()
    if not deps:
        return
    unresolved = session.execute(
        select(ProjectTask).where(
            ProjectTask.tenant_id == tenant_id,
            ProjectTask.id.in_(deps),
            ProjectTask.status != "completed",
        )
    ).scalars().all()
    if unresolved:
        raise ValidationError(
            "Task has uncompleted dependencies",
            details={"unresolved_dependency_ids": [str(t.id) for t in unresolved]},
        )


def transition_task(
    session: Session,
    tenant_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: TaskTransitionRequest,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
    can_waive_evidence: bool = False,
) -> TaskOut:
    task = _get_task_for_update(session, tenant_id, task_id)
    if task is None:
        raise NotFoundError("Task not found")
    if payload.version is not None and payload.version != task.version:
        raise ConflictError(
            "Task has been modified by another request",
            code="task_version_conflict",
        )
    if task.status == payload.to_status and task.submitted_at is None:
        raise ConflictError("Task is already in that status", code="task_status_noop")
    if not can_transition(task.status, payload.to_status):
        raise ValidationError(
            f"Illegal task transition from {task.status} to {payload.to_status}",
            details={"from": task.status, "to": payload.to_status},
        )
    if payload.to_status == "completed":
        _enforce_dependencies_done(session, tenant_id, task)
        if not _has_confirmed_evidence(session, tenant_id, task.id) and not can_waive_evidence:
            raise ValidationError(
                "Task completion requires at least one confirmed construction record",
                code="task_completion_evidence_required",
            )
    if payload.to_status == "cancelled" and not (payload.reason or "").strip():
        raise ValidationError(
            "Cancelling a task requires a reason", code="task_cancel_reason_required"
        )
    from_status = task.status
    _record_history(
        session, tenant_id, task, payload.to_status, payload.reason,
        actor_user_id, actor_membership_id,
    )
    task.status = payload.to_status
    task.updated_by_user_id = actor_user_id
    task.submitted_at = None
    task.version += 1
    if payload.to_status == "completed":
        task.progress = 100
        task.completed_date = date.today()
        task.actual_end_at = datetime.now(UTC)
        task.blocked_reason = None
    elif payload.to_status in ("todo", "cancelled"):
        task.completed_date = None
        task.actual_end_at = None
        task.progress = 0
    if payload.to_status == "in_progress" and task.actual_start_at is None:
        task.actual_start_at = datetime.now(UTC)
    if payload.to_status == "blocked":
        task.blocked_reason = payload.reason
    record_audit(
        session,
        tenant_id=tenant_id,
        action="task.status.change",
        resource_type="task",
        resource_id=task.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=payload.reason,
        metadata={"from": from_status, "to": payload.to_status, "reason": payload.reason},
    )
    out = _task_out(
        task,
        dependencies=_dependencies_for(session, tenant_id, [task.id]).get(task.id, []),
    )
    session.commit()
    return out


def submit_task_for_review(
    session: Session,
    tenant_id: uuid.UUID,
    task_id: uuid.UUID,
    *,
    reason: str | None,
    version: int | None,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> TaskOut:
    """Flag an in-progress task as submitted for review (no primary status change)."""
    task = _get_task_for_update(session, tenant_id, task_id)
    if task is None:
        raise NotFoundError("Task not found")
    if version is not None and version != task.version:
        raise ConflictError(
            "Task has been modified by another request", code="task_version_conflict"
        )
    if task.status != "in_progress":
        raise ValidationError(
            "Only in-progress tasks can be submitted for review",
            code="task_not_submittable",
            details={"status": task.status},
        )
    if task.submitted_at is not None:
        raise ConflictError(
            "Task is already submitted for review", code="task_already_submitted"
        )
    if not _has_confirmed_evidence(session, tenant_id, task.id):
        raise ValidationError(
            "Submitting for review requires at least one confirmed construction record",
            code="task_completion_evidence_required",
        )
    previous = task.status
    task.submitted_at = datetime.now(UTC)
    task.updated_by_user_id = actor_user_id
    task.version += 1
    session.add(
        TaskStatusHistory(
            tenant_id=tenant_id,
            task_id=task.id,
            from_status=previous,
            to_status="submitted",
            reason=reason,
            actor_user_id=actor_user_id,
        )
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="task.submit",
        resource_type="task",
        resource_id=task.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=reason,
        metadata={"status": previous},
    )
    out = _task_out(
        task,
        dependencies=_dependencies_for(session, tenant_id, [task.id]).get(task.id, []),
    )
    session.commit()
    return out


def review_approve_task(
    session: Session,
    tenant_id: uuid.UUID,
    task_id: uuid.UUID,
    *,
    reason: str | None,
    version: int | None,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
    allow_self_review: bool = False,
) -> TaskOut:
    """Approve a submitted task: moves it to completed (reviewer != submitter)."""
    task = _get_task_for_update(session, tenant_id, task_id)
    if task is None:
        raise NotFoundError("Task not found")
    if version is not None and version != task.version:
        raise ConflictError(
            "Task has been modified by another request", code="task_version_conflict"
        )
    if task.submitted_at is None:
        raise ValidationError(
            "Task is not awaiting review", code="task_not_submitted"
        )
    if (
        not allow_self_review
        and task.updated_by_user_id is not None
        and task.updated_by_user_id == actor_user_id
    ):
        raise ValidationError(
            "Reviewer cannot approve a task they last updated",
            code="task_self_review_forbidden",
        )
    _enforce_dependencies_done(session, tenant_id, task)
    from_status = task.status
    _record_history(
        session, tenant_id, task, "completed", reason or "review approved",
        actor_user_id, actor_membership_id,
    )
    task.status = "completed"
    task.progress = 100
    task.completed_date = date.today()
    task.actual_end_at = datetime.now(UTC)
    task.submitted_at = None
    task.updated_by_user_id = actor_user_id
    task.version += 1
    record_audit(
        session,
        tenant_id=tenant_id,
        action="task.review.approve",
        resource_type="task",
        resource_id=task.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=reason,
        metadata={"from": from_status, "to": "completed"},
    )
    out = _task_out(
        task,
        dependencies=_dependencies_for(session, tenant_id, [task.id]).get(task.id, []),
    )
    session.commit()
    return out


def review_return_task(
    session: Session,
    tenant_id: uuid.UUID,
    task_id: uuid.UUID,
    *,
    reason: str,
    version: int | None,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> TaskOut:
    """Return a submitted task to in_progress with a required return reason."""
    task = _get_task_for_update(session, tenant_id, task_id)
    if task is None:
        raise NotFoundError("Task not found")
    if version is not None and version != task.version:
        raise ConflictError(
            "Task has been modified by another request", code="task_version_conflict"
        )
    if task.submitted_at is None:
        raise ValidationError("Task is not awaiting review", code="task_not_submitted")
    if not reason.strip():
        raise ValidationError(
            "A return reason is required", code="task_return_reason_required"
        )
    _record_history(
        session, tenant_id, task, "in_progress", reason,
        actor_user_id, actor_membership_id,
    )
    task.status = "in_progress"
    task.submitted_at = None
    task.updated_by_user_id = actor_user_id
    task.version += 1
    record_audit(
        session,
        tenant_id=tenant_id,
        action="task.review.return",
        resource_type="task",
        resource_id=task.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=reason,
        metadata={"to": "in_progress"},
    )
    out = _task_out(
        task,
        dependencies=_dependencies_for(session, tenant_id, [task.id]).get(task.id, []),
    )
    session.commit()
    return out


def add_assignment(
    session: Session,
    tenant_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: TaskAssignmentAdd,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> TaskAssignmentOut:
    task = session.execute(
        select(ProjectTask).where(
            ProjectTask.tenant_id == tenant_id,
            ProjectTask.id == task_id,
        )
    ).scalar_one_or_none()
    if task is None:
        raise NotFoundError("Task not found")
    _verify_assignee(session, payload.user_id, tenant_id)
    assignment = session.execute(
        select(TaskAssignment).where(
            TaskAssignment.tenant_id == tenant_id,
            TaskAssignment.task_id == task_id,
            TaskAssignment.user_id == payload.user_id,
        )
    ).scalar_one_or_none()
    if assignment is not None:
        raise ConflictError("User is already assigned to this task", code="task_assignment_exists")
    assignment = TaskAssignment(
        tenant_id=tenant_id,
        task_id=task_id,
        user_id=payload.user_id,
        role=payload.role,
        assigned_by=actor_user_id,
    )
    session.add(assignment)
    if task.assignee_user_id is None:
        task.assignee_user_id = payload.user_id
    session.flush()
    record_audit(
        session,
        tenant_id=tenant_id,
        action="task.assign",
        resource_type="task_assignment",
        resource_id=assignment.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"task_id": str(task_id), "user_id": str(payload.user_id)},
    )
    session.commit()
    return TaskAssignmentOut(
        id=assignment.id,
        task_id=assignment.task_id,
        user_id=assignment.user_id,
        role=assignment.role,
        assigned_by=assignment.assigned_by,
        assigned_at=assignment.assigned_at,
        status=assignment.status,
    )


def list_task_history(
    session: Session, tenant_id: uuid.UUID, task_id: uuid.UUID
) -> list[TaskStatusHistoryOut]:
    if session.execute(
        select(ProjectTask.id).where(ProjectTask.tenant_id == tenant_id, ProjectTask.id == task_id)
    ).scalar_one_or_none() is None:
        raise NotFoundError("Task not found")
    rows = session.execute(
        select(TaskStatusHistory).where(
            TaskStatusHistory.tenant_id == tenant_id,
            TaskStatusHistory.task_id == task_id,
        ).order_by(TaskStatusHistory.created_at)
    ).scalars().all()
    return [
        TaskStatusHistoryOut(
            id=row.id,
            task_id=row.task_id,
            from_status=row.from_status,
            to_status=row.to_status,
            reason=row.reason,
            actor_user_id=row.actor_user_id,
            created_at=row.created_at,
        )
        for row in rows
    ]
