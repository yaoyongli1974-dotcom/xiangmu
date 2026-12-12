"""Organization HTTP endpoints (tree scoped to the token tenant)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from app.core.tenant_dependencies import TenantAccess, tenant_access
from app.modules.organization import service
from app.modules.organization.schemas import (
    OrganizationCreate,
    OrganizationOut,
    OrganizationTreeNode,
    OrganizationUpdate,
)

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.get("", response_model=list[OrganizationOut])
def list_organizations(
    access: TenantAccess = Depends(tenant_access("org.read")),
) -> list[OrganizationOut]:
    return service.list_organizations(access.session, access.principal.tenant_id)


@router.get("/tree", response_model=list[OrganizationTreeNode])
def organization_tree(
    access: TenantAccess = Depends(tenant_access("org.read")),
) -> list[OrganizationTreeNode]:
    return service.tree(access.session, access.principal.tenant_id)


@router.post("", response_model=OrganizationOut, status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: OrganizationCreate,
    access: TenantAccess = Depends(tenant_access("org.manage")),
) -> OrganizationOut:
    return service.create_organization(
        access.session,
        access.principal.tenant_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.get("/{org_id}", response_model=OrganizationOut)
def get_organization(
    org_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("org.read")),
) -> OrganizationOut:
    return service.get_organization(access.session, access.principal.tenant_id, org_id)


@router.patch("/{org_id}", response_model=OrganizationOut)
def update_organization(
    org_id: uuid.UUID,
    payload: OrganizationUpdate,
    access: TenantAccess = Depends(tenant_access("org.manage")),
) -> OrganizationOut:
    return service.update_organization(
        access.session,
        access.principal.tenant_id,
        org_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.delete("/{org_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_organization(
    org_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("org.manage")),
) -> None:
    service.delete_organization(
        access.session,
        access.principal.tenant_id,
        org_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
