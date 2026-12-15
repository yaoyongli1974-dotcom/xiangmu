"""Engineering system HTTP endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from app.core.tenant_dependencies import (
    TenantAccess,
    project_access,
    project_access_by_row,
    row_project_id,
)
from app.modules.engineering import service
from app.modules.engineering.models import EngineeringSystem
from app.modules.engineering.schemas import (
    SystemCreate,
    SystemOut,
    SystemTreeNode,
    SystemUpdate,
)

router = APIRouter(tags=["engineering"])


@router.get("/projects/{project_id}/systems", response_model=list[SystemTreeNode])
def list_systems(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("engineering.system.read")),
) -> list[SystemTreeNode]:
    return service.tree(access.session, access.principal.tenant_id, project_id)


@router.post(
    "/projects/{project_id}/systems",
    response_model=SystemOut,
    status_code=status.HTTP_201_CREATED,
)
def create_system(
    project_id: uuid.UUID,
    payload: SystemCreate,
    access: TenantAccess = Depends(project_access("engineering.system.manage")),
) -> SystemOut:
    return service.create_system(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.patch("/systems/{system_id}", response_model=SystemOut)
def update_system(
    system_id: uuid.UUID,
    payload: SystemUpdate,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="system_id",
            resource_type="system",
            label="EngineeringSystem",
            permission="engineering.system.manage",
            resolve=row_project_id(EngineeringSystem),
        ),
    ),
) -> SystemOut:
    return service.update_system(
        access.session,
        access.principal.tenant_id,
        system_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.delete("/systems/{system_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_system(
    system_id: uuid.UUID,
    access: TenantAccess = Depends(
        project_access_by_row(
            path_param="system_id",
            resource_type="system",
            label="EngineeringSystem",
            permission="engineering.system.manage",
            resolve=row_project_id(EngineeringSystem),
        ),
    ),
) -> None:
    service.delete_system(
        access.session,
        access.principal.tenant_id,
        system_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
