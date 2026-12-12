"""Tenancy service: permission catalog, builtin roles, tenants and roles."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.tenancy.catalog import BUILTIN_ROLES, PERMISSIONS
from app.modules.tenancy.models import (
    MembershipRole,
    Permission,
    Role,
    RolePermission,
    Tenant,
)


def ensure_permissions(session: Session) -> dict[str, Permission]:
    existing = {p.code: p for p in session.execute(select(Permission)).scalars()}
    for code, name, description in PERMISSIONS:
        if code not in existing:
            permission = Permission(code=code, name=name, description=description)
            session.add(permission)
            existing[code] = permission
    session.flush()
    return existing


def create_builtin_roles(session: Session, tenant_id: uuid.UUID) -> dict[str, Role]:
    permissions = ensure_permissions(session)
    existing = {
        role.code: role
        for role in session.execute(select(Role).where(Role.tenant_id == tenant_id)).scalars()
    }
    created: dict[str, Role] = {}
    for template in BUILTIN_ROLES:
        role = existing.get(template.code)
        if role is None:
            role = Role(
                tenant_id=tenant_id,
                code=template.code,
                name=template.name,
                scope=template.scope,
                is_builtin=True,
            )
            session.add(role)
            session.flush()
            missing_codes = [code for code in template.permissions if code not in permissions]
            if missing_codes:
                raise ValidationError(
                    "Permission catalog incomplete", details={"missing": missing_codes}
                )
            for code in template.permissions:
                session.add(
                    RolePermission(role_id=role.id, permission_id=permissions[code].id)
                )
            session.flush()
        created[template.code] = role
    return created


def assign_role_to_membership(
    session: Session, membership_id: uuid.UUID, role_id: uuid.UUID
) -> None:
    exists = session.execute(
        select(MembershipRole.id).where(
            MembershipRole.membership_id == membership_id,
            MembershipRole.role_id == role_id,
        )
    ).scalar_one_or_none()
    if exists is None:
        session.add(MembershipRole(membership_id=membership_id, role_id=role_id))


def get_roles_by_codes(
    session: Session,
    tenant_id: uuid.UUID,
    codes: list[str],
    *,
    scope: str | None = None,
) -> list[Role]:
    if not codes:
        return []
    roles = list(
        session.execute(
            select(Role).where(Role.tenant_id == tenant_id, Role.code.in_(codes))
        ).scalars()
    )
    found = {role.code for role in roles}
    missing = sorted(set(codes) - found)
    if missing:
        raise ValidationError("Unknown role codes", details={"missing": missing})
    if scope is not None:
        wrong = [role.code for role in roles if role.scope != scope]
        if wrong:
            raise ValidationError(
                f"Roles must have scope {scope}", details={"invalid_scope": wrong}
            )
    return roles


def list_tenant_roles(session: Session, tenant_id: uuid.UUID) -> list[tuple[Role, list[str]]]:
    roles = list(
        session.execute(
            select(Role).where(Role.tenant_id == tenant_id).order_by(Role.code)
        ).scalars()
    )
    permission_rows = session.execute(
        select(RolePermission.role_id, Permission.code)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(RolePermission.role_id.in_([role.id for role in roles] or [uuid.uuid4()]))
    ).all()
    by_role: dict[uuid.UUID, list[str]] = {}
    for role_id, code in permission_rows:
        by_role.setdefault(role_id, []).append(code)
    return [(role, sorted(by_role.get(role.id, []))) for role in roles]


def role_permission_codes(session: Session, role_id: uuid.UUID) -> list[str]:
    return sorted(
        session.execute(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role_id)
        ).scalars()
    )


def create_role(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    code: str,
    name: str,
    scope: str,
    permission_codes: list[str],
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> Role:
    if scope not in ("tenant", "project"):
        raise ValidationError("scope must be tenant or project")
    exists = session.execute(
        select(Role.id).where(Role.tenant_id == tenant_id, Role.code == code)
    ).scalar_one_or_none()
    if exists is not None:
        raise ConflictError("Role code already exists in this tenant")
    permissions = ensure_permissions(session)
    unknown = sorted(set(permission_codes) - set(permissions))
    if unknown:
        raise ValidationError("Unknown permissions", details={"unknown": unknown})
    role = Role(tenant_id=tenant_id, code=code, name=name, scope=scope, is_builtin=False)
    session.add(role)
    session.flush()
    for permission_code in sorted(set(permission_codes)):
        session.add(
            RolePermission(role_id=role.id, permission_id=permissions[permission_code].id)
        )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="role.create",
        resource_type="role",
        resource_id=role.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"code": code, "scope": scope, "permissions": sorted(set(permission_codes))},
    )
    session.commit()
    return role


def update_role(
    session: Session,
    tenant_id: uuid.UUID,
    role_id: uuid.UUID,
    *,
    name: str | None,
    permission_codes: list[str] | None,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> Role:
    role = session.execute(
        select(Role).where(Role.id == role_id, Role.tenant_id == tenant_id)
    ).scalar_one_or_none()
    if role is None:
        raise NotFoundError("Role not found")
    if role.is_builtin:
        raise ForbiddenError("Builtin roles cannot be modified", code="builtin_role_protected")
    before = {"name": role.name}
    if name is not None:
        role.name = name
    if permission_codes is not None:
        permissions = ensure_permissions(session)
        unknown = sorted(set(permission_codes) - set(permissions))
        if unknown:
            raise ValidationError("Unknown permissions", details={"unknown": unknown})
        session.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
        for permission_code in sorted(set(permission_codes)):
            session.add(
                RolePermission(
                    role_id=role.id, permission_id=permissions[permission_code].id
                )
            )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="role.update",
        resource_type="role",
        resource_id=role.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"before": before, "after": {"name": role.name}},
    )
    session.commit()
    return role


def delete_role(
    session: Session,
    tenant_id: uuid.UUID,
    role_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> None:
    role = session.execute(
        select(Role).where(Role.id == role_id, Role.tenant_id == tenant_id)
    ).scalar_one_or_none()
    if role is None:
        raise NotFoundError("Role not found")
    if role.is_builtin:
        raise ForbiddenError("Builtin roles cannot be deleted", code="builtin_role_protected")
    in_use = session.execute(
        select(func.count()).select_from(MembershipRole).where(MembershipRole.role_id == role.id)
    ).scalar_one()
    if in_use:
        raise ConflictError("Role is assigned and cannot be deleted")
    session.delete(role)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="role.delete",
        resource_type="role",
        resource_id=role.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"code": role.code},
    )
    session.commit()


def list_tenants_for_principal(session: Session) -> list[Tenant]:
    return list(
        session.execute(select(Tenant).where(Tenant.deleted_at.is_(None)).order_by(Tenant.name))
        .scalars()
        .all()
    )


def get_tenant(session: Session, tenant_id: uuid.UUID) -> Tenant:
    tenant = session.get(Tenant, tenant_id)
    if tenant is None or tenant.deleted_at is not None:
        raise NotFoundError("Tenant not found")
    return tenant
