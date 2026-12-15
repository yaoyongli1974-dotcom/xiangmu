"""Commissioning (调试测试) and acceptance HTTP endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.core.pagination import Page, PageParams, pagination_params
from app.core.tenant_dependencies import (
    TenantAccess,
    project_access,
    project_access_by_row,
    row_project_id,
)
from app.modules.commissioning import service
from app.modules.commissioning.models import Acceptance, CommissioningTask
from app.modules.commissioning.schemas import (
    AcceptanceCreate,
    AcceptanceDecision,
    AcceptanceOut,
    AcceptanceUpdate,
    CommissioningCancel,
    CommissioningExecute,
    CommissioningHistoryOut,
    CommissioningRetestCreate,
    CommissioningTaskCreate,
    CommissioningTaskOut,
    CommissioningTaskUpdate,
    ProjectComplianceOut,
)

router = APIRouter(tags=["commissioning"])


# --- commissioning tasks -----------------------------------------------------


@router.get(
    "/projects/{project_id}/commissioning/tasks",
    response_model=Page[CommissioningTaskOut],
)
def list_tasks(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("commissioning.read")),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
    system_id: uuid.UUID | None = Query(default=None),
    point_id: uuid.UUID | None = Query(default=None),
    equipment_id: uuid.UUID | None = Query(default=None),
) -> Page[CommissioningTaskOut]:
    items, total = service.list_tasks(
        access.session,
        access.principal.tenant_id,
        project_id,
        status=status_filter,
        system_id=system_id,
        point_id=point_id,
        equipment_id=equipment_id,
        offset=params.offset,
        limit=params.limit,
    )
    return service.page(items, total, params)


@router.post(
    "/projects/{project_id}/commissioning/tasks",
    response_model=CommissioningTaskOut,
    status_code=status.HTTP_201_CREATED,
)
def create_task(
    project_id: uuid.UUID,
    payload: CommissioningTaskCreate,
    access: TenantAccess = Depends(project_access("commissioning.manage")),
) -> CommissioningTaskOut:
    return service.create_task(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/commissioning/tasks/{task_id}", response_model=CommissioningTaskOut)
def get_task(
    task_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="task_id",
            resource_type="commissioning_task",
            label="CommissioningTask",
            permission="commissioning.read",
            resolve=row_project_id(CommissioningTask),
        ),
    ),
) -> CommissioningTaskOut:
    return service.get_task(access.session, access.principal.tenant_id, task_id)


@router.patch("/commissioning/tasks/{task_id}", response_model=CommissioningTaskOut)
def update_task(
    task_id: uuid.UUID,
    payload: CommissioningTaskUpdate,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="task_id",
            resource_type="commissioning_task",
            label="CommissioningTask",
            permission="commissioning.manage",
            resolve=row_project_id(CommissioningTask),
        ),
    ),
) -> CommissioningTaskOut:
    return service.update_task(
        access.session,
        access.principal.tenant_id,
        task_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/commissioning/tasks/{task_id}/execute", response_model=CommissioningTaskOut)
def execute_task(
    task_id: uuid.UUID,
    payload: CommissioningExecute,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="task_id",
            resource_type="commissioning_task",
            label="CommissioningTask",
            permission="commissioning.execute",
            resolve=row_project_id(CommissioningTask),
        ),
    ),
) -> CommissioningTaskOut:
    return service.execute_task(
        access.session,
        access.principal.tenant_id,
        task_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/commissioning/tasks/{task_id}/cancel", response_model=CommissioningTaskOut)
def cancel_task(
    task_id: uuid.UUID,
    payload: CommissioningCancel,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="task_id",
            resource_type="commissioning_task",
            label="CommissioningTask",
            permission="commissioning.execute",
            resolve=row_project_id(CommissioningTask),
        ),
    ),
) -> CommissioningTaskOut:
    return service.cancel_task(
        access.session,
        access.principal.tenant_id,
        task_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post(
    "/commissioning/tasks/{task_id}/retest",
    response_model=CommissioningTaskOut,
    status_code=status.HTTP_201_CREATED,
)
def create_retest(
    task_id: uuid.UUID,
    payload: CommissioningRetestCreate,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="task_id",
            resource_type="commissioning_task",
            label="CommissioningTask",
            permission="commissioning.execute",
            resolve=row_project_id(CommissioningTask),
        ),
    ),
) -> CommissioningTaskOut:
    return service.create_retest(
        access.session,
        access.principal.tenant_id,
        task_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get(
    "/commissioning/tasks/{task_id}/history",
    response_model=list[CommissioningHistoryOut],
)
def list_history(
    task_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="task_id",
            resource_type="commissioning_task",
            label="CommissioningTask",
            permission="commissioning.read",
            resolve=row_project_id(CommissioningTask),
        ),
    ),
) -> list[CommissioningHistoryOut]:
    return service.list_history(access.session, access.principal.tenant_id, task_id)


@router.get(
    "/projects/{project_id}/compliance",
    response_model=ProjectComplianceOut,
)
def project_compliance(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("commissioning.read")),
) -> ProjectComplianceOut:
    return service.project_compliance(
        access.session, access.principal.tenant_id, project_id
    )


# --- acceptance --------------------------------------------------------------


@router.get(
    "/projects/{project_id}/acceptances",
    response_model=Page[AcceptanceOut],
)
def list_acceptances(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("acceptance.read")),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
    system_id: uuid.UUID | None = Query(default=None),
) -> Page[AcceptanceOut]:
    items, total = service.list_acceptances(
        access.session,
        access.principal.tenant_id,
        project_id,
        status=status_filter,
        system_id=system_id,
        offset=params.offset,
        limit=params.limit,
    )
    return service.page(items, total, params)


@router.post(
    "/projects/{project_id}/acceptances",
    response_model=AcceptanceOut,
    status_code=status.HTTP_201_CREATED,
)
def create_acceptance(
    project_id: uuid.UUID,
    payload: AcceptanceCreate,
    access: TenantAccess = Depends(project_access("acceptance.manage")),
) -> AcceptanceOut:
    return service.create_acceptance(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/acceptances/{acceptance_id}", response_model=AcceptanceOut)
def get_acceptance(
    acceptance_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="acceptance_id",
            resource_type="acceptance",
            label="Acceptance",
            permission="acceptance.read",
            resolve=row_project_id(Acceptance),
        ),
    ),
) -> AcceptanceOut:
    return service.get_acceptance(
        access.session, access.principal.tenant_id, acceptance_id
    )


@router.patch("/acceptances/{acceptance_id}", response_model=AcceptanceOut)
def update_acceptance(
    acceptance_id: uuid.UUID,
    payload: AcceptanceUpdate,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="acceptance_id",
            resource_type="acceptance",
            label="Acceptance",
            permission="acceptance.manage",
            resolve=row_project_id(Acceptance),
        ),
    ),
) -> AcceptanceOut:
    return service.update_acceptance(
        access.session,
        access.principal.tenant_id,
        acceptance_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/acceptances/{acceptance_id}/submit", response_model=AcceptanceOut)
def submit_acceptance(
    acceptance_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="acceptance_id",
            resource_type="acceptance",
            label="Acceptance",
            permission="acceptance.manage",
            resolve=row_project_id(Acceptance),
        ),
    ),
) -> AcceptanceOut:
    return service.submit_acceptance(
        access.session,
        access.principal.tenant_id,
        acceptance_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/acceptances/{acceptance_id}/decide", response_model=AcceptanceOut)
def decide_acceptance(
    acceptance_id: uuid.UUID,
    payload: AcceptanceDecision,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="acceptance_id",
            resource_type="acceptance",
            label="Acceptance",
            permission="acceptance.manage",
            resolve=row_project_id(Acceptance),
        ),
    ),
) -> AcceptanceOut:
    return service.decide_acceptance(
        access.session,
        access.principal.tenant_id,
        acceptance_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
