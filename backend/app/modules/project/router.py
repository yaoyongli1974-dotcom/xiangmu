"""Project HTTP endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.core.pagination import Page, PageParams, build_page, pagination_params
from app.core.tenant_dependencies import TenantAccess, tenant_access
from app.modules.project import service
from app.modules.project.schemas import (
    ProjectCreate,
    ProjectMemberAdd,
    ProjectMemberOut,
    ProjectOut,
    ProjectUpdate,
)

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=Page[ProjectOut])
def list_projects(
    access: TenantAccess = Depends(tenant_access("project.read")),
    params: PageParams = Depends(pagination_params),
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=200),
) -> Page[ProjectOut]:
    items, total = service.list_projects(
        access.session,
        access.principal.tenant_id,
        status=status_filter,
        query=q,
        offset=params.offset,
        limit=params.limit,
    )
    return build_page(items, total, params)


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    access: TenantAccess = Depends(tenant_access("project.create")),
) -> ProjectOut:
    return service.create_project(
        access.session,
        access.principal.tenant_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("project.read")),
) -> ProjectOut:
    return service.get_project(access.session, access.principal.tenant_id, project_id)


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    access: TenantAccess = Depends(tenant_access("project.update")),
) -> ProjectOut:
    return service.update_project(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.post("/{project_id}/archive", response_model=ProjectOut)
def archive_project(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("project.archive")),
) -> ProjectOut:
    return service.archive_project(
        access.session,
        access.principal.tenant_id,
        project_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("project.delete")),
) -> None:
    service.delete_project(
        access.session,
        access.principal.tenant_id,
        project_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/{project_id}/members", response_model=list[ProjectMemberOut])
def list_members(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("project.member.read")),
) -> list[ProjectMemberOut]:
    return service.list_members(access.session, access.principal.tenant_id, project_id)


@router.post(
    "/{project_id}/members",
    response_model=ProjectMemberOut,
    status_code=status.HTTP_201_CREATED,
)
def add_member(
    project_id: uuid.UUID,
    payload: ProjectMemberAdd,
    access: TenantAccess = Depends(tenant_access("project.member.manage")),
) -> ProjectMemberOut:
    return service.add_member(
        access.session,
        access.principal.tenant_id,
        project_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.delete("/{project_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("project.member.manage")),
) -> None:
    service.remove_member(
        access.session,
        access.principal.tenant_id,
        project_id,
        user_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
