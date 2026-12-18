"""Project-level finance/operations access helpers shared by v0.10.0 domains."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.errors import NotFoundError
from app.core.tenant_dependencies import CurrentPrincipal, TenantAccess, _check_permission
from app.modules.contracts.access import (
    accessible_project_ids,
    ensure_project_visible,
    finance_access,
    grants_permission_at_tenant_scope,
    is_tenant_admin,
)

__all__ = [
    "accessible_project_ids",
    "ensure_project_visible",
    "finance_access",
    "grants_permission_at_tenant_scope",
    "is_tenant_admin",
    "operation_access",
    "project_data_access",
    "row_project_access",
]


def _has_any_project_permission(
    session: Session, principal: CurrentPrincipal, permission: str
) -> bool:
    from sqlalchemy import select

    from app.core.tenant_dependencies import project_roles_permissions
    from app.modules.project.models import ProjectMembership

    rows = session.execute(
        select(ProjectMembership.project_id).where(
            ProjectMembership.tenant_id == principal.tenant_id,
            ProjectMembership.user_id == principal.user_id,
            ProjectMembership.status == "active",
            ProjectMembership.deleted_at.is_(None),
        )
    ).all()
    for row in rows:
        perms, _ = project_roles_permissions(
            session, tenant_id=principal.tenant_id, user_id=principal.user_id, project_id=row[0]
        )
        if permission in perms:
            return True
    return False


def operation_access(permission: str, *, require_grant: bool = True) -> Callable[..., TenantAccess]:
    """Gate tenant-level operation routes (partner/master-data CRUD, created within tenant).

    Tenant-scope permission OR any active project-scope grant qualifies. When
    ``require_grant`` is False the caller only needs to be authenticated (used
    by shared read-only helper routes).
    """

    def dependency(
        principal: CurrentPrincipal,
        session: Session = Depends(get_session),
    ) -> TenantAccess:
        access = TenantAccess(principal=principal, session=session)
        if permission in principal.permissions:
            return access
        if require_grant and _has_any_project_permission(session, principal, permission):
            return access
        if require_grant:
            _check_permission(access, permission, "endpoint")
        return access

    return dependency


def project_data_access(permission: str) -> Callable[..., TenantAccess]:
    """Gate ``/projects/{project_id}/...`` routes for non-admin project members.

    Unlike the generic ``project_access`` dependency this also enforces that a
    project-scoped grant on project A never authorises project B: the principal
    must be either a tenant admin, hold the permission at tenant scope, or hold
    an active project role granting it *on this very project*.
    """

    def dependency(
        principal: CurrentPrincipal,
        project_id: uuid.UUID,
        session: Session = Depends(get_session),
    ) -> TenantAccess:
        from app.modules.v010_common import ensure_project

        access = TenantAccess(principal=principal, session=session)
        if permission in principal.permissions:
            # Tenant-scope permission still needs the project to exist in tenant.
            try:
                ensure_project(session, principal.tenant_id, project_id)
            except NotFoundError:
                raise
            return access
        project = ensure_project(session, principal.tenant_id, project_id)
        ids = accessible_project_ids(session, principal, permission)
        if ids is not None and project.id not in ids:
            # The project exists in the caller's tenant and the caller is a
            # member, but this project role does not carry ``permission``:
            # forbidden, never data.
            _check_permission(access, permission, f"project:{project_id}")
        if ids is None:
            return access
        if permission in principal.permissions:
            return access
        from app.core.tenant_dependencies import project_roles_permissions

        perms, roles = project_roles_permissions(
            session, tenant_id=principal.tenant_id, user_id=principal.user_id, project_id=project.id
        )
        if permission not in perms:
            _check_permission(access, permission, f"project:{project_id}")
        from dataclasses import replace

        return TenantAccess(
            principal=replace(principal, permissions=frozenset(set(principal.permissions) | perms), roles=tuple(sorted(set(principal.roles) | roles))),
            session=session,
        )

    return dependency


def row_project_access(
    *,
    path_param: str,
    resource_type: str,
    label: str,
    permission: str,
    resolve: Callable[[Session, uuid.UUID, uuid.UUID], uuid.UUID | None],
) -> Callable[..., TenantAccess]:
    """Like ``project_access_by_row`` but rejects cross-project grants (404).

    The row is resolved in tenant scope; if the caller does not hold the
    permission on that row's project (tenant admin / tenant-scope grant /
    active project role on that project), the response is 404 so existence is
    not leaked across projects.
    """

    def dependency(
        principal: CurrentPrincipal,
        request: object,
        session: Session = Depends(get_session),
    ) -> TenantAccess:
        from dataclasses import replace

        from fastapi import Request

        if not isinstance(request, Request):
            raise RuntimeError("request dependency misconfigured")
        raw = request.path_params.get(path_param)
        try:
            resource_id = uuid.UUID(str(raw))
        except (TypeError, ValueError, AttributeError) as exc:
            raise NotFoundError(f"{label} not found") from exc
        project_id = resolve(session, principal.tenant_id, resource_id)
        if project_id is None:
            raise NotFoundError(f"{label} not found")
        ids = accessible_project_ids(session, principal, permission)
        if ids is not None and project_id not in ids:
            raise NotFoundError(f"{label} not found")
        access = TenantAccess(principal=principal, session=session)
        if permission in principal.permissions or ids is None:
            return access
        from app.core.tenant_dependencies import project_roles_permissions

        perms, roles = project_roles_permissions(
            session, tenant_id=principal.tenant_id, user_id=principal.user_id, project_id=project_id
        )
        if permission not in perms:
            raise NotFoundError(f"{label} not found")
        return TenantAccess(
            principal=replace(principal, permissions=frozenset(set(principal.permissions) | perms), roles=tuple(sorted(set(principal.roles) | roles))),
            session=session,
        )

    return dependency
