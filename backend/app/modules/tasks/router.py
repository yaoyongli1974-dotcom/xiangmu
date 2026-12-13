"""Task HTTP endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.core.tenant_dependencies import TenantAccess, tenant_access
from app.modules.tasks import service
from app.modules.tasks.schemas import (
    TaskAssignmentAdd,
    TaskAssignmentOut,
    TaskCreate,
    TaskOut,
    TaskStatusHistoryOut,
    TaskTransitionRequest,
    TaskUpdate,
)

router = APIRouter(tags=["tasks"])


@router.get("/projects/{project_id}/tasks", response_model=list[TaskOut])
def list_project_tasks(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("project.task.read")),
    status_filter: str | None = Query(default=None, alias="status"),
) -> list[TaskOut]:
    return service.list_tasks(
        access.session, access.principal.tenant_id, project_id, status=status_filter
    )


@router.post(
    "/projects/{project_id}/tasks",
    response_model=TaskOut,
    status_code=status.HTTP_201_CREATED,
)
def create_task(
    project_id: uuid.UUID,
    payload: TaskCreate,
    access: TenantAccess = Depends(tenant_access("project.task.manage")),
) -> TaskOut:
    return service.create_task(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(
    task_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("project.task.read")),
) -> TaskOut:
    return service.get_task(access.session, access.principal.tenant_id, task_id)


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(
    task_id: uuid.UUID,
    payload: TaskUpdate,
    access: TenantAccess = Depends(tenant_access("project.task.manage")),
) -> TaskOut:
    return service.update_task(
        access.session,
        access.principal.tenant_id,
        task_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/tasks/{task_id}/transition", response_model=TaskOut)
def transition_task(
    task_id: uuid.UUID,
    payload: TaskTransitionRequest,
    access: TenantAccess = Depends(tenant_access("project.task.manage")),
) -> TaskOut:
    return service.transition_task(
        access.session,
        access.principal.tenant_id,
        task_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post(
    "/tasks/{task_id}/assignments",
    response_model=TaskAssignmentOut,
    status_code=status.HTTP_201_CREATED,
)
def add_assignment(
    task_id: uuid.UUID,
    payload: TaskAssignmentAdd,
    access: TenantAccess = Depends(tenant_access("project.task.manage")),
) -> TaskAssignmentOut:
    return service.add_assignment(
        access.session,
        access.principal.tenant_id,
        task_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/tasks/{task_id}/history", response_model=list[TaskStatusHistoryOut])
def list_task_history(
    task_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("project.task.read")),
) -> list[TaskStatusHistoryOut]:
    return service.list_task_history(access.session, access.principal.tenant_id, task_id)
