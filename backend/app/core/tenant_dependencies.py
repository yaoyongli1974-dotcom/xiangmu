"""Tenant-aware dependencies: authentication, membership, permission and RLS binding."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Annotated, Any

from fastapi import Depends, Header, Path, Request
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core import tenant_context
from app.core.db import get_session
from app.core.errors import ForbiddenError, NotFoundError, UnauthorizedError
from app.core.logging import bind_log_context
from app.core.security import decode_token
from app.modules.audit.service import record_audit
from app.modules.identity.models import TenantMembership, User, UserSession
from app.modules.tenancy.models import (
    MembershipRole,
    Permission,
    Role,
    RolePermission,
)


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    membership_id: uuid.UUID
    jti: uuid.UUID
    email: str
    full_name: str
    permissions: frozenset[str]
    roles: tuple[str, ...]

    def in_tenant(
        self, tenant_id: uuid.UUID, membership_id: uuid.UUID, permissions: set[str]
    ) -> Principal:
        return replace(
            self,
            tenant_id=tenant_id,
            membership_id=membership_id,
            permissions=frozenset(permissions),
        )


def bind_tenant_tx(
    session: Session,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID | None = None,
    membership_id: uuid.UUID | None = None,
) -> None:
    """Bind transaction-local tenant settings used by RLS.

    Must run inside an open transaction. ``is_local=true`` makes PostgreSQL drop
    the setting on commit/rollback; the pool checkin listener additionally runs
    ``RESET ALL`` as defence in depth.

    The setting is (re)issued on every bind rather than only once per
    transaction: a tenant switch rebinds an already-open transaction from the
    caller's identity to the target tenant, and a stale ``app.tenant_id`` must not
    survive that transition.
    """
    session.execute(
        text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
        {"tenant_id": str(tenant_id)},
    )
    if user_id is not None:
        session.execute(
            text("SELECT set_config('app.user_id', :user_id, true)"),
            {"user_id": str(user_id)},
        )


def bind_user_tx(session: Session, user_id: uuid.UUID) -> None:
    """Bind the user identity without a tenant (auth bootstrap phases).

    Any tenant previously bound in this transaction is explicitly cleared so a
    bootstrap read cannot be silently satisfied by the old tenant policy.
    """
    session.execute(text("SELECT set_config('app.tenant_id', '', true)"))
    session.execute(
        text("SELECT set_config('app.user_id', :user_id, true)"),
        {"user_id": str(user_id)},
    )


def load_permissions(
    session: Session, membership_id: uuid.UUID, project_membership_id: uuid.UUID | None = None
) -> tuple[set[str], tuple[str, ...]]:
    stmt = (
        select(Permission.code, Role.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .join(MembershipRole, MembershipRole.role_id == Role.id)
        .where(MembershipRole.membership_id == membership_id)
    )
    rows = session.execute(stmt).all()
    permissions = {row[0] for row in rows}
    roles = {row[1] for row in rows}
    if project_membership_id is not None:
        project_rows = session.execute(
            select(Permission.code, Role.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(Role, Role.id == RolePermission.role_id)
            .join(MembershipRole, MembershipRole.role_id == Role.id)
            .where(MembershipRole.project_membership_id == project_membership_id)
        ).all()
        permissions.update(row[0] for row in project_rows)
        roles.update(row[1] for row in project_rows)
    return permissions, tuple(sorted(roles))


def _membership_or_403(
    session: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> TenantMembership:
    membership = session.execute(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == user_id,
        )
    ).scalar_one_or_none()
    if membership is None or membership.status != "active":
        raise ForbiddenError("No active membership for this tenant", code="tenant_forbidden")
    return membership


def _load_principal(
    session: Session, *, user_id: uuid.UUID, tenant_id: uuid.UUID, jti: uuid.UUID
) -> Principal:
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("User is disabled or missing", code="user_inactive")

    session_row = session.get(UserSession, jti)
    if session_row is None:
        raise UnauthorizedError("Session not found", code="session_invalid")
    if session_row.revoked_at is not None:
        raise UnauthorizedError("Session revoked", code="session_revoked")
    if session_row.user_id != user_id or session_row.tenant_id != tenant_id:
        raise UnauthorizedError("Session does not match token", code="session_mismatch")

    membership = _membership_or_403(session, tenant_id=tenant_id, user_id=user_id)
    permissions, roles = load_permissions(session, membership.id)
    tenant_context.set_context(
        tenant_context.TenantContext(
            tenant_id=tenant_id,
            user_id=user_id,
            membership_id=membership.id,
        )
    )
    bind_log_context(tenant_id=str(tenant_id), user_id=str(user_id))
    return Principal(
        user_id=user_id,
        tenant_id=tenant_id,
        membership_id=membership.id,
        jti=jti,
        email=user.email,
        full_name=user.full_name,
        permissions=frozenset(permissions),
        roles=roles,
    )


def get_principal(
    authorization: Annotated[str | None, Header()] = None,
    session: Session = Depends(get_session),
) -> Principal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise UnauthorizedError("Missing bearer token", code="missing_token")
    token = authorization.split(" ", 1)[1].strip()
    payload = decode_token(token, expected_type="access")
    user_id = uuid.UUID(payload["sub"])
    tenant_id = uuid.UUID(payload["tid"])
    jti = uuid.UUID(payload["jti"])
    # The tenant comes from a signed token, never from the request body.
    bind_tenant_tx(session, tenant_id, user_id)
    return _load_principal(session, user_id=user_id, tenant_id=tenant_id, jti=jti)


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]


@dataclass(slots=True)
class TenantAccess:
    principal: Principal
    session: Session


def _audit_denial(
    session: Session, principal: Principal, permission: str, resource: str
) -> None:
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        action="security.denied",
        resource_type=resource,
        result="denied",
        reason=f"missing permission {permission}",
        metadata={"permission": permission},
    )
    session.commit()


def _check_permission(access: TenantAccess, permission: str, resource: str) -> None:
    if permission not in access.principal.permissions:
        try:
            _audit_denial(access.session, access.principal, permission, resource)
        except Exception:  # pragma: no cover - denial must still be denied
            access.session.rollback()
        raise ForbiddenError(
            f"Missing permission: {permission}",
            code="permission_denied",
            details={"permission": permission},
        )


def tenant_access(permission: str) -> Callable[..., TenantAccess]:
    """Dependency for tenant-scoped routes without a ``tenant_id`` path param."""

    def dependency(
        principal: CurrentPrincipal,
        session: Session = Depends(get_session),
    ) -> TenantAccess:
        access = TenantAccess(principal=principal, session=session)
        _check_permission(access, permission, "endpoint")
        return access

    return dependency


def project_roles_permissions(
    session: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID, project_id: uuid.UUID
) -> tuple[set[str], frozenset[str]]:
    """Permissions and role codes granted to ``user_id`` on ``project_id``.

    Only an *active* project membership with ``scope='project'`` roles counts;
    a removed membership (``status != 'active'`` or soft-deleted) grants nothing.
    """
    from app.modules.project.models import ProjectMembership

    rows = session.execute(
        select(Permission.code, Role.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .join(MembershipRole, MembershipRole.role_id == Role.id)
        .join(
            ProjectMembership,
            ProjectMembership.id == MembershipRole.project_membership_id,
        )
        .where(
            ProjectMembership.tenant_id == tenant_id,
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == user_id,
            ProjectMembership.status == "active",
            ProjectMembership.deleted_at.is_(None),
            Role.tenant_id == tenant_id,
            Role.scope == "project",
        )
    ).all()
    permissions = {row[0] for row in rows}
    roles = frozenset(row[1] for row in rows)
    return permissions, roles


def project_access(permission: str) -> Callable[..., TenantAccess]:
    """Dependency for ``/projects/{project_id}/...`` routes.

    Extends :func:`tenant_access` by merging the caller's *active* project
    membership roles (``scope='project'``) into ``principal.permissions``.
    Project grants are additive and never remove tenant-level grants; a user
    with neither tenant nor project permission is denied with the same
    ``permission_denied`` 403 as before. The path project must be visible to
    the caller's tenant: a cross-tenant and a non-existent project both yield
    404 ``Project not found`` (existence is not leaked).
    """

    def dependency(
        principal: CurrentPrincipal,
        project_id: uuid.UUID = Path(...),
        session: Session = Depends(get_session),
    ) -> TenantAccess:
        project = ensure_project_in_tenant(session, project_id, principal.tenant_id)
        project_permissions, project_roles = project_roles_permissions(
            session, tenant_id=project.tenant_id, user_id=principal.user_id,
            project_id=project.id,
        )
        merged_permissions = set(principal.permissions) | project_permissions
        merged_principal = replace(
            principal,
            permissions=frozenset(merged_permissions),
            roles=tuple(sorted(set(principal.roles) | project_roles)),
        )
        access = TenantAccess(principal=merged_principal, session=session)
        _check_permission(access, permission, f"project:{project_id}")
        return access

    return dependency


def row_project_id(
    model: type[Any],
) -> Callable[[Session, uuid.UUID, uuid.UUID], uuid.UUID | None]:
    """Resolver factory: project of a tenant-scoped row, or ``None`` if absent.

    ``None`` covers both "does not exist" and "belongs to another tenant" — the
    dependency turns it into a 404 so existence is never leaked across tenants.
    """

    def resolve(
        session: Session, tenant_id: uuid.UUID, resource_id: uuid.UUID
    ) -> uuid.UUID | None:
        return session.execute(
            select(model.project_id).where(
                model.id == resource_id, model.tenant_id == tenant_id
            )
        ).scalar_one_or_none()

    return resolve


def project_access_by_row(
    *,
    path_param: str,
    resource_type: str,
    label: str,
    permission: str,
    resolve: Callable[[Session, uuid.UUID, uuid.UUID], uuid.UUID | None],
) -> Callable[..., TenantAccess]:
    """Dependency for ``/{resource_id}`` routes that carry no path project.

    Routes such as ``PATCH /equipment/{equipment_id}`` cannot inject
    ``project_id``, so :func:`project_access` cannot be used directly. This
    dependency resolves the row first (404 when it is missing in the caller's
    tenant), then merges the caller's *active* project membership roles exactly
    like :func:`project_access`, so project-scoped builtin roles work on row
    routes too (GAP-060-001). A user holding neither a tenant-level nor a
    project-level grant is denied with the same 403 ``permission_denied``.
    """

    def dependency(
        principal: CurrentPrincipal,
        request: Request,
        session: Session = Depends(get_session),
    ) -> TenantAccess:
        raw = request.path_params.get(path_param)
        try:
            resource_id = uuid.UUID(str(raw))
        except (TypeError, ValueError, AttributeError) as exc:
            raise NotFoundError(f"{label} not found") from exc
        project_id = resolve(session, principal.tenant_id, resource_id)
        if project_id is None:
            raise NotFoundError(f"{label} not found")
        project_permissions, project_roles = project_roles_permissions(
            session,
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            project_id=project_id,
        )
        merged_principal = replace(
            principal,
            permissions=frozenset(set(principal.permissions) | project_permissions),
            roles=tuple(sorted(set(principal.roles) | project_roles)),
        )
        access = TenantAccess(principal=merged_principal, session=session)
        _check_permission(access, permission, f"{resource_type}:{resource_id}")
        return access

    return dependency


def path_tenant_access(permission: str) -> Callable[..., TenantAccess]:
    """Dependency for ``/tenants/{tenant_id}/...`` routes.

    Validates an active membership for the path tenant (even when it differs
    from the token's tenant), rebinds RLS context to it and reloads permissions
    for that membership.
    """

    def dependency(
        principal: CurrentPrincipal,
        tenant_id: uuid.UUID = Path(...),
        session: Session = Depends(get_session),
    ) -> TenantAccess:
        if tenant_id == principal.tenant_id:
            access = TenantAccess(principal=principal, session=session)
        else:
            # Cross-tenant access must be discovered under the caller's own
            # identity, not the currently bound tenant: the strict tenant
            # policies would otherwise hide the very membership row we need.
            bind_user_tx(session, principal.user_id)
            membership = session.execute(
                select(TenantMembership).where(
                    TenantMembership.tenant_id == tenant_id,
                    TenantMembership.user_id == principal.user_id,
                )
            ).scalar_one_or_none()
            if membership is None or membership.status != "active":
                raise ForbiddenError(
                    "No active membership for this tenant", code="tenant_forbidden"
                )
            bind_tenant_tx(session, tenant_id, principal.user_id)
            permissions, roles = load_permissions(session, membership.id)
            access = TenantAccess(
                principal=principal.in_tenant(tenant_id, membership.id, permissions),
                session=session,
            )
        _check_permission(access, permission, f"tenant:{tenant_id}")
        return access

    return dependency


def ensure_project_in_tenant(
    session: Session, project_id: uuid.UUID, tenant_id: uuid.UUID
) -> Any:
    from app.modules.project.models import Project

    project = session.execute(
        select(Project).where(Project.id == project_id, Project.tenant_id == tenant_id)
    ).scalar_one_or_none()
    if project is None or project.deleted_at is not None:
        raise NotFoundError("Project not found")
    return project
