"""Task service: create, assign, update progress, transition and dependencies."""

from __future__ import annotations

import uuid
from collections import deque
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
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
    TaskAssignmentAdd,
    TaskAssignmentOut,
    TaskCreate,
    TaskOut,
    TaskStatusHistoryOut,
    TaskTransitionRequest,
    TaskUpdate,
    can_transition,
)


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
        assignee_user_id=task.assignee_user_id,
        priority=task.priority,
        status=task.status,
        progress=task.progress,
        start_date=task.start_date,
        due_date=task.due_date,
        completed_date=task.completed_date,
        blocked_reason=task.blocked_reason,
        parent_task_id=task.parent_task_id,
        creator_user_id=task.creator_user_id,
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


def _has_cycle(
    session: Session,
    tenant_id: uuid.UUID,
    start_task_id: uuid.UUID,
    candidate_dep_id: uuid.UUID,
) -> bool:
    """Check that adding edge start_task -> candidate_dep does not create a cycle."""
    # Walk downstream from candidate_dep: if we ever reach start_task, adding
    # the edge would close a cycle.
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


def list_tasks(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    status: str | None = None,
) -> list[TaskOut]:
    _get_project(session, tenant_id, project_id)
    stmt = select(ProjectTask).where(
        ProjectTask.tenant_id == tenant_id,
        ProjectTask.project_id == project_id,
    )
    if status:
        stmt = stmt.where(ProjectTask.status == status)
    rows = session.execute(stmt.order_by(ProjectTask.created_at)).scalars().all()
    deps = _dependencies_for(session, tenant_id, [row.id for row in rows])
    return [_task_out(row, dependencies=deps.get(row.id, [])) for row in rows]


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


def create_task(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: TaskCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> TaskOut:
    project = _get_project(session, tenant_id, project_id)
    _assert_active_project(project)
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
        assignee_user_id=payload.assignee_user_id,
        priority=payload.priority,
        status="todo",
        progress=0,
        start_date=payload.start_date,
        due_date=payload.due_date,
        parent_task_id=payload.parent_task_id,
        creator_user_id=actor_user_id,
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
            raise ValidationError(
                "Dependency would create a cycle"
            )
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
        task.assignee_user_id = payload.assignee_user_id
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


def update_task(
    session: Session,
    tenant_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: TaskUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> TaskOut:
    task = session.execute(
        select(ProjectTask).where(
            ProjectTask.tenant_id == tenant_id,
            ProjectTask.id == task_id,
        )
    ).scalar_one_or_none()
    if task is None:
        raise NotFoundError("Task not found")
    _assert_active_project(
        _get_project(session, tenant_id, task.project_id)
    )
    before = {"name": task.name, "status": task.status, "progress": task.progress}
    if payload.name is not None:
        task.name = payload.name
    if payload.description is not None:
        task.description = payload.description
    if payload.priority is not None:
        task.priority = payload.priority
    if payload.start_date is not None:
        task.start_date = payload.start_date
    if payload.due_date is not None:
        task.due_date = payload.due_date
    if payload.blocked_reason is not None:
        task.blocked_reason = payload.blocked_reason
    if payload.assignee_user_id is not None:
        _reassign(session, tenant_id, task, payload.assignee_user_id, actor_user_id)
    if payload.progress is not None:
        _apply_progress(
            session, tenant_id, task, payload.progress,
            actor_user_id, actor_membership_id,
        )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="task.update",
        resource_type="task",
        resource_id=task.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"before": before, "after": {"progress": task.progress, "status": task.status}},
    )
    out = _task_out(
        task,
        dependencies=_dependencies_for(session, tenant_id, [task.id]).get(task.id, []),
    )
    session.commit()
    return out


def _reassign(
    session: Session,
    tenant_id: uuid.UUID,
    task: ProjectTask,
    user_id: uuid.UUID,
    actor_user_id: uuid.UUID,
) -> None:
    if session.get(User, user_id) is None:
        raise ValidationError("Assignee user not found")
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
) -> None:
    if not 0 <= progress <= 100:
        raise ValidationError("progress must be between 0 and 100")
    if task.status == "completed" and progress < 100:
        raise ValidationError("A completed task cannot drop below 100% progress")
    task.progress = progress
    if progress == 100 and task.status != "completed":
        _record_history(
            session, tenant_id, task, "completed", None,
            actor_user_id, actor_membership_id,
        )
        task.status = "completed"
        task.completed_date = date.today()
    elif progress < 100 and task.status == "completed":
        _record_history(
            session, tenant_id, task, "todo", "progress reduced",
            actor_user_id, actor_membership_id,
        )
        task.status = "todo"
        task.completed_date = None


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


def transition_task(
    session: Session,
    tenant_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: TaskTransitionRequest,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> TaskOut:
    task = session.execute(
        select(ProjectTask).where(
            ProjectTask.tenant_id == tenant_id,
            ProjectTask.id == task_id,
        )
    ).scalar_one_or_none()
    if task is None:
        raise NotFoundError("Task not found")
    if task.status == payload.to_status:
        raise ConflictError("Task is already in that status", code="task_status_noop")
    if not can_transition(task.status, payload.to_status):
        raise ValidationError(
            f"Illegal task transition from {task.status} to {payload.to_status}",
            details={"from": task.status, "to": payload.to_status},
        )
    if payload.to_status == "completed":
        # Uncompleted dependencies must be done first.
        deps = session.execute(
            select(TaskDependency.depends_on_task_id).where(
                TaskDependency.tenant_id == tenant_id,
                TaskDependency.task_id == task.id,
            )
        ).scalars().all()
        if deps:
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
    from_status = task.status
    _record_history(
        session, tenant_id, task, payload.to_status, payload.reason,
        actor_user_id, actor_membership_id,
    )
    task.status = payload.to_status
    if payload.to_status == "completed":
        task.progress = 100
        task.completed_date = date.today()
        task.blocked_reason = None
    elif payload.to_status in ("todo", "cancelled"):
        task.completed_date = None
        task.progress = 0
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
        metadata={"from": from_status, "to": payload.to_status, "reason": payload.reason},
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
    if session.get(User, payload.user_id) is None:
        raise ValidationError("User not found")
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
