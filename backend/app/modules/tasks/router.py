"""Task HTTP endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import (
    TenantAccess,
    project_access,
    project_access_by_row,
    row_project_id,
)
from app.modules.tasks import service
from app.modules.tasks.models import ProjectTask
from app.modules.tasks.schemas import (
    TaskAssignmentAdd,
    TaskAssignmentOut,
    TaskCreate,
    TaskOut,
    TaskReviewApproveRequest,
    TaskReviewReturnRequest,
    TaskStatusHistoryOut,
    TaskSubmitRequest,
    TaskTransitionRequest,
    TaskUpdate,
)

router = APIRouter(tags=["tasks"])


@router.get("/projects/{project_id}/tasks", response_model=list[TaskOut])
def list_project_tasks(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("project.task.read")),
    status_filter: str | None = Query(default=None, alias="status"),
    assignee_id: uuid.UUID | None = Query(default=None),
    wbs_node_id: uuid.UUID | None = Query(default=None),
    overdue: bool | None = Query(default=None),
) -> list[TaskOut]:
    # Backward-compatible flat list (existing clients/tests rely on a JSON array).
    items, _ = service.list_tasks(
        access.session,
        access.principal.tenant_id,
        project_id,
        status=status_filter,
        assignee_id=assignee_id,
        wbs_node_id=wbs_node_id,
        overdue=overdue,
        offset=0,
        limit=1000,
    )
    return items


@router.get("/projects/{project_id}/tasks/page", response_model=Page[TaskOut])
def page_project_tasks(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("project.task.read")),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
    assignee_id: uuid.UUID | None = Query(default=None),
    wbs_node_id: uuid.UUID | None = Query(default=None),
    overdue: bool | None = Query(default=None),
) -> Page[TaskOut]:
    items, total = service.list_tasks(
        access.session,
        access.principal.tenant_id,
        project_id,
        status=status_filter,
        assignee_id=assignee_id,
        wbs_node_id=wbs_node_id,
        overdue=overdue,
        offset=params.offset,
        limit=params.limit,
    )
    return build_page(items, total, params)


@router.post(
    "/projects/{project_id}/tasks",
    response_model=TaskOut,
    status_code=status.HTTP_201_CREATED,
)
def create_task(
    project_id: uuid.UUID,
    payload: TaskCreate,
    access: TenantAccess = Depends(project_access("project.task.manage")),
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
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="task_id",
            resource_type="task",
            label="ProjectTask",
            permission="project.task.read",
            resolve=row_project_id(ProjectTask),
        ),
    ),
) -> TaskOut:
    return service.get_task(access.session, access.principal.tenant_id, task_id)


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(
    task_id: uuid.UUID,
    payload: TaskUpdate,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="task_id",
            resource_type="task",
            label="ProjectTask",
            permission="project.task.manage",
            resolve=row_project_id(ProjectTask),
        ),
    ),
) -> TaskOut:
    return service.update_task(
        access.session,
        access.principal.tenant_id,
        task_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
        can_waive_evidence="construction.task.review" in access.principal.permissions,
    )


@router.post("/tasks/{task_id}/transition", response_model=TaskOut)
def transition_task(
    task_id: uuid.UUID,
    payload: TaskTransitionRequest,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="task_id",
            resource_type="task",
            label="ProjectTask",
            permission="project.task.manage",
            resolve=row_project_id(ProjectTask),
        ),
    ),
) -> TaskOut:
    can_waive = "construction.task.review" in access.principal.permissions
    return service.transition_task(
        access.session,
        access.principal.tenant_id,
        task_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
        can_waive_evidence=can_waive,
    )


@router.post("/tasks/{task_id}/submit", response_model=TaskOut)
def submit_task(
    task_id: uuid.UUID,
    payload: TaskSubmitRequest | None = None,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="task_id",
            resource_type="task",
            label="ProjectTask",
            permission="project.task.manage",
            resolve=row_project_id(ProjectTask),
        ),
    ),
) -> TaskOut:
    body = payload or TaskSubmitRequest()
    return service.submit_task_for_review(
        access.session,
        access.principal.tenant_id,
        task_id,
        reason=body.reason,
        version=body.version,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/tasks/{task_id}/review/approve", response_model=TaskOut)
def review_approve_task(
    task_id: uuid.UUID,
    payload: TaskReviewApproveRequest | None = None,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="task_id",
            resource_type="task",
            label="ProjectTask",
            permission="construction.task.review",
            resolve=row_project_id(ProjectTask),
        ),
    ),
) -> TaskOut:
    body = payload or TaskReviewApproveRequest()
    return service.review_approve_task(
        access.session,
        access.principal.tenant_id,
        task_id,
        reason=body.reason,
        version=body.version,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
        allow_self_review="construction.task.review" in access.principal.permissions,
    )


@router.post("/tasks/{task_id}/review/return", response_model=TaskOut)
def review_return_task(
    task_id: uuid.UUID,
    payload: TaskReviewReturnRequest,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="task_id",
            resource_type="task",
            label="ProjectTask",
            permission="construction.task.review",
            resolve=row_project_id(ProjectTask),
        ),
    ),
) -> TaskOut:
    return service.review_return_task(
        access.session,
        access.principal.tenant_id,
        task_id,
        reason=payload.reason,
        version=payload.version,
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
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="task_id",
            resource_type="task",
            label="ProjectTask",
            permission="project.task.manage",
            resolve=row_project_id(ProjectTask),
        ),
    ),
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
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="task_id",
            resource_type="task",
            label="ProjectTask",
            permission="project.task.read",
            resolve=row_project_id(ProjectTask),
        ),
    ),
) -> list[TaskStatusHistoryOut]:
    return service.list_task_history(access.session, access.principal.tenant_id, task_id)
