"""Tenant, role and permission HTTP endpoints."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.tenant_dependencies import (
    CurrentPrincipal,
    TenantAccess,
    path_tenant_access,
    tenant_access,
)
from app.modules.audit.service import record_audit
from app.modules.identity.service import _map_integrity_error, provision_tenant
from app.modules.tenancy import service
from app.modules.tenancy.models import Permission, Role
from app.modules.tenancy.schemas import (
    PermissionOut,
    RoleCreate,
    RoleOut,
    RoleUpdate,
    TenantCreate,
    TenantOut,
    TenantUpdate,
)

tenant_router = APIRouter(prefix="/tenants", tags=["tenants"])
role_router = APIRouter(prefix="/roles", tags=["roles"])
permission_router = APIRouter(prefix="/permissions", tags=["permissions"])


def _role_out(role: Role, permission_codes: list[str]) -> RoleOut:
    return RoleOut(
        id=role.id,
        tenant_id=role.tenant_id,
        code=role.code,
        name=role.name,
        scope=role.scope,
        is_builtin=role.is_builtin,
        permissions=permission_codes,
    )


@tenant_router.post("", response_model=TenantOut, status_code=status.HTTP_201_CREATED)
def create_tenant(
    payload: TenantCreate,
    principal: CurrentPrincipal,
    session: Session = Depends(get_session),
) -> TenantOut:
    try:
        tenant, _membership = provision_tenant(
            session, user_id=principal.user_id, code=payload.code, name=payload.name
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise _map_integrity_error(exc) from exc
    return TenantOut.model_validate(tenant)


@tenant_router.get("", response_model=list[TenantOut])
def list_tenants(
    principal: CurrentPrincipal, session: Session = Depends(get_session)
) -> list[TenantOut]:
    tenants = service.list_tenants_for_principal(session)
    return [TenantOut.model_validate(tenant) for tenant in tenants]


@tenant_router.get("/{tenant_id}", response_model=TenantOut)
def get_tenant(
    access: TenantAccess = Depends(path_tenant_access("tenant.read")),
) -> TenantOut:
    tenant = service.get_tenant(access.session, access.principal.tenant_id)
    return TenantOut.model_validate(tenant)


@tenant_router.patch("/{tenant_id}", response_model=TenantOut)
def update_tenant(
    payload: TenantUpdate,
    access: TenantAccess = Depends(path_tenant_access("tenant.update")),
) -> TenantOut:
    tenant = service.get_tenant(access.session, access.principal.tenant_id)
    before = {"name": tenant.name, "status": tenant.status}
    if payload.name is not None:
        tenant.name = payload.name
    if payload.status is not None:
        tenant.status = payload.status
    record_audit(
        access.session,
        tenant_id=tenant.id,
        action="tenant.update",
        resource_type="tenant",
        resource_id=tenant.id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
        metadata={"before": before, "after": {"name": tenant.name, "status": tenant.status}},
    )
    tenant.updated_at = datetime.now(UTC)
    out = TenantOut.model_validate(tenant)
    access.session.commit()
    return out


@role_router.get("", response_model=list[RoleOut])
def list_roles(
    access: TenantAccess = Depends(tenant_access("role.read")),
) -> list[RoleOut]:
    rows = service.list_tenant_roles(access.session, access.principal.tenant_id)
    return [_role_out(role, codes) for role, codes in rows]


@role_router.post("", response_model=RoleOut, status_code=status.HTTP_201_CREATED)
def create_role(
    payload: RoleCreate,
    access: TenantAccess = Depends(tenant_access("role.manage")),
) -> RoleOut:
    role = service.create_role(
        access.session,
        access.principal.tenant_id,
        code=payload.code,
        name=payload.name,
        scope=payload.scope,
        permission_codes=payload.permission_codes,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
    codes = sorted(payload.permission_codes)
    return _role_out(role, codes)


@role_router.patch("/{role_id}", response_model=RoleOut)
def update_role(
    role_id: uuid.UUID,
    payload: RoleUpdate,
    access: TenantAccess = Depends(tenant_access("role.manage")),
) -> RoleOut:
    role = service.update_role(
        access.session,
        access.principal.tenant_id,
        role_id,
        name=payload.name,
        permission_codes=payload.permission_codes,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )
    codes = service.role_permission_codes(access.session, role.id)
    return _role_out(role, codes)


@role_router.delete("/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_role(
    role_id: uuid.UUID,
    access: TenantAccess = Depends(tenant_access("role.manage")),
) -> None:
    service.delete_role(
        access.session,
        access.principal.tenant_id,
        role_id,
        actor_user_id=access.principal.user_id,
        actor_membership_id=access.principal.membership_id,
    )


@permission_router.get("", response_model=list[PermissionOut])
def list_permissions(
    access: TenantAccess = Depends(tenant_access("permission.read")),
) -> list[PermissionOut]:
    rows = list(
        access.session.execute(select(Permission).order_by(Permission.code)).scalars()
    )
    return [PermissionOut.model_validate(row) for row in rows]
