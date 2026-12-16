"""Workbench HTTP endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.tenant_dependencies import (
    CurrentPrincipal,
    TenantAccess,
    _check_permission,
    project_access,
)
from app.modules.project.models import ProjectMembership
from app.modules.tenancy.models import MembershipRole, Permission, Role, RolePermission
from app.modules.workbench import service

router = APIRouter(prefix="/workbench", tags=["workbench"])


def workbench_access(
    principal: CurrentPrincipal,
    session: Session = Depends(get_session),
) -> TenantAccess:
    """Endpoint gate: tenant ``workbench.read`` or an active project role grant."""
    access = TenantAccess(principal=principal, session=session)
    if "workbench.read" in principal.permissions:
        return access
    found = session.execute(
        select(Permission.id)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .join(MembershipRole, MembershipRole.role_id == Role.id)
        .join(
            ProjectMembership,
            ProjectMembership.id == MembershipRole.project_membership_id,
        )
        .where(
            MembershipRole.project_membership_id.is_not(None),
            ProjectMembership.tenant_id == principal.tenant_id,
            ProjectMembership.user_id == principal.user_id,
            ProjectMembership.status == "active",
            ProjectMembership.deleted_at.is_(None),
            Role.tenant_id == principal.tenant_id,
            Role.scope == "project",
            Permission.code.in_(
                ["workbench.read", "workbench:*", "workbench.*", "*"]
            ),
        )
        .limit(1)
    ).scalar_one_or_none()
    if found is not None:
        return access
    _check_permission(access, "workbench.read", "endpoint")
    return access


@router.get("/summary")
def workbench_summary(
    access: TenantAccess = Depends(workbench_access),
) -> dict[str, object]:
    return service.workbench_summary(access.session, access.principal)


@router.get("/projects/{project_id}/execution")
def project_execution(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("workbench.read")),
) -> dict[str, object]:
    return service.execution_summary(
        access.session,
        access.principal.tenant_id,
        project_id,
        access.principal.user_id,
    )


@router.get("/projects/{project_id}")
def project_summary(
    project_id: uuid.UUID,
    access: TenantAccess = Depends(project_access("workbench.read")),
) -> dict[str, object]:
    return service.project_summary(
        access.session,
        access.principal.tenant_id,
        project_id,
    )
