"""Tenant-aware dependencies: authentication, membership, permission and RLS binding."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Annotated, Any

from fastapi import Depends, Header, Path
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
            stmt.where(MembershipRole.project_membership_id == project_membership_id)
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
