"""Document authorization model (v0.8.0).

Two kinds of files share one table:

* **tenant-public files** (``project_id IS NULL``) are authorised by the
  caller's tenant-level permission alone;
* **project files** (``project_id IS NOT NULL``) require an *active* project
  membership on that project plus the permission in the merged set
  (tenant permissions ∪ project-scoped role permissions).

Cross-tenant, missing, and unauthorised project files all resolve to 404 so
existence is never leaked. Denials are audited with ``security.denied``.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ForbiddenError, NotFoundError
from app.core.tenant_dependencies import Principal
from app.modules.audit.service import record_audit
from app.modules.project.models import Project, ProjectMembership
from app.modules.tenancy.models import MembershipRole, Permission, Role, RolePermission

TENANT_ADMIN_ROLES = frozenset({"tenant_owner", "tenant_admin"})


def _audit_denial(
    session: Session,
    principal: Principal,
    *,
    permission: str,
    resource_type: str,
    resource_id: uuid.UUID | None,
    reason: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        action="security.denied",
        resource_type=resource_type,
        resource_id=resource_id,
        result="denied",
        reason=reason,
        metadata={"permission": permission, **(metadata or {})},
    )
    session.commit()


def tenant_roles(session: Session, membership_id: uuid.UUID) -> frozenset[str]:
    rows = session.execute(
        select(Role.code)
        .join(MembershipRole, MembershipRole.role_id == Role.id)
        .where(
            MembershipRole.membership_id == membership_id,
            MembershipRole.project_membership_id.is_(None),
            Role.scope == "tenant",
        )
    ).all()
    return frozenset(row[0] for row in rows)


def is_tenant_admin(session: Session, principal: Principal) -> bool:
    """True when the caller holds a tenant-level owner/admin role."""
    return bool(tenant_roles(session, principal.membership_id) & TENANT_ADMIN_ROLES)


def matches_permission(perms: Any, permission: str) -> bool:
    """Exact, wildcard (``resource:*``) or superuser (``*``) match."""
    if not perms:
        return False
    if permission in perms or "*" in perms:
        return True
    if permission.endswith(".*") or permission.endswith(":*"):
        return False
    resource = permission.split(".", 1)[0]
    return f"{resource}:*" in perms or f"{resource}.*" in perms


def has_tenant_permission(principal: Principal, permission: str) -> bool:
    return matches_permission(principal.permissions, permission)


def _active_project_member(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, user_id: uuid.UUID
) -> bool:
    found = session.execute(
        select(ProjectMembership.id).where(
            ProjectMembership.tenant_id == tenant_id,
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == user_id,
            ProjectMembership.status == "active",
            ProjectMembership.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    return found is not None


def project_document_permission(
    session: Session, principal: Principal, project_id: uuid.UUID, permission: str
) -> bool:
    """Whether the caller may perform ``permission`` on ``project_id`` files."""
    if is_tenant_admin(session, principal):
        return True
    if not _active_project_member(session, principal.tenant_id, project_id, principal.user_id):
        return False
    if has_tenant_permission(principal, permission):
        return True
    from app.core.tenant_dependencies import project_roles_permissions

    project_perms, _roles = project_roles_permissions(
        session,
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        project_id=project_id,
    )
    return matches_permission(project_perms, permission)


def project_exists_in_tenant(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> bool:
    found = session.execute(
        select(Project.id).where(
            Project.id == project_id,
            Project.tenant_id == tenant_id,
            Project.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    return found is not None


def require_project_document_access(
    session: Session,
    principal: Principal,
    *,
    project_id: uuid.UUID,
    permission: str,
) -> None:
    """Authorise a project-scoped document operation (list/upload)."""
    if not project_exists_in_tenant(session, principal.tenant_id, project_id):
        _audit_denial(
            session,
            principal,
            permission=permission,
            resource_type="project",
            resource_id=project_id,
            reason="project not found or not accessible",
            metadata={"project_id": str(project_id)},
        )
        raise NotFoundError("Project not found")
    if not project_document_permission(session, principal, project_id, permission):
        _audit_denial(
            session,
            principal,
            permission=permission,
            resource_type="project",
            resource_id=project_id,
            reason="missing project document access",
            metadata={"project_id": str(project_id)},
        )
        raise NotFoundError("Project not found")


def require_document_access(
    session: Session,
    principal: Principal,
    *,
    file_object: Any,
    permission: str,
) -> None:
    """Authorise access to one file row after it was loaded for this tenant.

    Public files (``project_id IS NULL``) need the tenant-level permission;
    missing it is a 403. Project files need *both* an active project
    membership and the merged permission; failing either is a 404 (and the
    caller only ever learns "not found").
    """
    project_id = file_object.project_id
    if project_id is None:
        if not has_tenant_permission(principal, permission):
            raise ForbiddenError(
                f"Missing permission: {permission}",
                code="permission_denied",
                details={"permission": permission},
            )
        return
    if project_document_permission(session, principal, project_id, permission):
        return
    _audit_denial(
        session,
        principal,
        permission=permission,
        resource_type="file_object",
        resource_id=file_object.id,
        reason="missing project document access",
        metadata={"project_id": str(project_id)},
    )
    raise NotFoundError("File not found")


def accessible_project_ids(
    session: Session, principal: Principal, permission: str
) -> list[uuid.UUID] | None:
    """Project ids whose documents the caller may access; ``None`` = all projects.

    A tenant admin (owner/admin) gets every project of the tenant (``None``).
    Every other caller gets only projects where they hold an *active* project
    membership and the merged permission set contains ``permission``.
    """
    if is_tenant_admin(session, principal):
        return None
    base = select(ProjectMembership.project_id).where(
        ProjectMembership.tenant_id == principal.tenant_id,
        ProjectMembership.user_id == principal.user_id,
        ProjectMembership.status == "active",
        ProjectMembership.deleted_at.is_(None),
    )
    if has_tenant_permission(principal, permission):
        rows = session.execute(base).all()
        return [row[0] for row in rows]
    resource = permission.split(".", 1)[0]
    codes = [permission, f"{permission}:*", f"{resource}:*", "*"]
    matching_pm = (
        select(MembershipRole.project_membership_id)
        .join(Role, Role.id == MembershipRole.role_id)
        .join(RolePermission, RolePermission.role_id == Role.id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(
            MembershipRole.project_membership_id.is_not(None),
            Role.tenant_id == principal.tenant_id,
            Role.scope == "project",
            Permission.code.in_(codes),
        )
    )
    rows = session.execute(base.where(ProjectMembership.id.in_(matching_pm))).all()
    return [row[0] for row in rows]

def project_document_roles_any(
    session: Session, principal: Principal, permission: str
) -> bool:
    """True when *any* of the caller's active project roles grants ``permission``."""
    pms = (
        select(ProjectMembership.id)
        .where(
            ProjectMembership.tenant_id == principal.tenant_id,
            ProjectMembership.user_id == principal.user_id,
            ProjectMembership.status == "active",
            ProjectMembership.deleted_at.is_(None),
        )
        .scalar_subquery()
    )
    found = session.execute(
        select(MembershipRole.id)
        .join(Role, Role.id == MembershipRole.role_id)
        .join(RolePermission, RolePermission.role_id == Role.id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(
            MembershipRole.project_membership_id.in_(pms),
            Role.tenant_id == principal.tenant_id,
            Role.scope == "project",
            Permission.code.in_(
                [permission, f"{permission}:*", f"{permission.split('.', 1)[0]}:*", "*"]
            ),
        )
        .limit(1)
    ).scalar_one_or_none()
    return found is not None
