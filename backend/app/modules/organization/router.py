"""Organization HTTP endpoints (tree scoped to the token tenant)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from app.core.tenant_dependencies import TenantAccess, tenant_access
from app.modules.organization import service
from app.modules.organization.schemas import (
    MemberAdd,
    MemberOut,
    MemberUpdate,
    OrganizationCreate,
    OrganizationOut,
    OrganizationTreeNode,
    OrganizationUpdate,
    PositionCreate,
    PositionOut,
    PositionUpdate,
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


# --- positions ---------------------------------------------------------------
# NOTE: literal sub-paths (departments/positions, members) MUST be declared
# before the catch-all /{org_id} routes below, or FastAPI would try to parse
# "members" as an org UUID.

@router.get("/departments/positions", response_model=list[PositionOut])
def list_positions(
    access: TenantAccess = Depends(tenant_access("organization.member.read")),
) -> list[PositionOut]:
    return service.list_positions(access.session, access.principal.tenant_id)


@router.post(
    "/departments/positions",
    response_model=PositionOut,
    status_code=status.HTTP_201_CREATED,
)
def create_position(
    payload: PositionCreate,
    access: TenantAccess = Depends(tenant_access("organization.position.manage")),
) -> PositionOut:
    return service.create_position(
        access.session,
        access.principal.tenant_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.patch("/departments/positions/{position_id}", response_model=PositionOut)
def update_position(
    position_id: uuid.UUID,
    payload: PositionUpdate,
    access: TenantAccess = Depends(tenant_access("organization.position.manage")),
) -> PositionOut:
    return service.update_position(
        access.session,
        access.principal.tenant_id,
        position_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


# --- enterprise members ------------------------------------------------------

@router.get("/members", response_model=list[MemberOut])
def list_members(
    access: TenantAccess = Depends(tenant_access("organization.member.read")),
) -> list[MemberOut]:
    return service.list_members(access.session, access.principal.tenant_id)


@router.post("/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
def add_member(
    payload: MemberAdd,
    access: TenantAccess = Depends(tenant_access("organization.member.manage")),
) -> MemberOut:
    return service.add_member(
        access.session,
        access.principal.tenant_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@router.patch("/members/{member_id}", response_model=MemberOut)
def update_member(
    member_id: uuid.UUID,
    payload: MemberUpdate,
    access: TenantAccess = Depends(tenant_access("organization.member.manage")),
) -> MemberOut:
    return service.update_member(
        access.session,
        access.principal.tenant_id,
        member_id,
        payload,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


# --- single-organization routes (declared last so literal sub-paths win) ------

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
