"""Access helpers for contract, payment and cost endpoints."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from fastapi import Depends
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.errors import NotFoundError
from app.core.tenant_dependencies import (
    CurrentPrincipal,
    TenantAccess,
    _check_permission,
    project_access_by_row,
    project_roles_permissions,
)
from app.modules.project.models import Project, ProjectMembership
from app.modules.tenancy.models import MembershipRole, Permission, Role, RolePermission

TENANT_ADMIN_ROLES = frozenset({"tenant_owner", "tenant_admin"})


def is_tenant_admin(session: Session, principal: CurrentPrincipal) -> bool:
    rows = session.execute(
        select(Role.code)
        .join(MembershipRole, MembershipRole.role_id == Role.id)
        .where(
            MembershipRole.membership_id == principal.membership_id,
            MembershipRole.project_membership_id.is_(None),
            Role.scope == "tenant",
        )
    ).all()
    return bool({row[0] for row in rows} & TENANT_ADMIN_ROLES)


def _permission_codes(permission: str) -> list[str]:
    """``permission`` plus the wildcard forms a role may grant it through."""
    resource = permission.split(".", 1)[0]
    return [permission, f"{permission}:*", f"{resource}:*", "*"]


def _active_membership_query(principal: CurrentPrincipal) -> Select[Any]:
    return select(ProjectMembership.project_id).where(
        ProjectMembership.tenant_id == principal.tenant_id,
        ProjectMembership.user_id == principal.user_id,
        ProjectMembership.status == "active",
        ProjectMembership.deleted_at.is_(None),
    )


def grants_permission_at_tenant_scope(
    session: Session, principal: CurrentPrincipal, permission: str
) -> bool:
    """True when a *tenant-scope* role of the caller carries ``permission``.

    A tenant-level financial read grant authorises the caller's projects; a
    grant earned on one project never authorises another project.
    """
    found = session.execute(
        select(Permission.id)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .join(MembershipRole, MembershipRole.role_id == Role.id)
        .where(
            MembershipRole.membership_id == principal.membership_id,
            MembershipRole.project_membership_id.is_(None),
            Role.tenant_id == principal.tenant_id,
            Role.scope == "tenant",
            Permission.code.in_(_permission_codes(permission)),
        )
        .limit(1)
    ).scalar_one_or_none()
    return found is not None


def accessible_project_ids(
    session: Session, principal: CurrentPrincipal, permission: str
) -> list[uuid.UUID] | None:
    """Project ids whose financial data the caller may read for ``permission``.

    ``None`` means tenant-wide (tenant owner/admin). Every other caller is
    limited to *active* projects, and — when the permission is not carried by a
    tenant-scope role — further limited to the projects whose *project-scope*
    roles actually grant ``permission``. A bare project membership therefore
    never widens a financial query beyond the projects the caller is authorised
    for (v0.9.1 RBAC hardening, F-091-09): without this, a grant on project A
    would let the caller aggregate the amounts of project B.
    """
    if is_tenant_admin(session, principal):
        return None
    base = _active_membership_query(principal)
    if grants_permission_at_tenant_scope(session, principal, permission):
        rows = session.execute(base).all()
        return sorted({row[0] for row in rows})
    granting = (
        select(MembershipRole.project_membership_id)
        .join(Role, Role.id == MembershipRole.role_id)
        .join(RolePermission, RolePermission.role_id == Role.id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(
            MembershipRole.project_membership_id.is_not(None),
            Role.tenant_id == principal.tenant_id,
            Role.scope == "project",
            Permission.code.in_(_permission_codes(permission)),
        )
    )
    rows = session.execute(base.where(ProjectMembership.id.in_(granting))).all()
    return sorted({row[0] for row in rows})


def ensure_project_visible(
    session: Session, principal: CurrentPrincipal, project_id: uuid.UUID, permission: str
) -> None:
    """404 unless ``project_id`` is inside the caller's authorised project set.

    Existence is never leaked: an unauthorised project and a non-existent one
    answer identically.
    """
    ids = accessible_project_ids(session, principal, permission)
    if ids is not None and project_id not in ids:
        raise NotFoundError("Project not found")


def finance_access(permission: str) -> Callable[..., TenantAccess]:
    """Gate a tenant-wide financial route on ``permission``.

    The caller qualifies through a tenant-scope role or through *any* active
    project role grant carrying ``permission``. Row-level scoping is not this
    dependency's job: the service layer re-derives the authorised project set
    with :func:`accessible_project_ids` (same permission), so a grant earned on
    one project cannot be used to read or aggregate another project's data.
    """

    def dependency(
        principal: CurrentPrincipal,
        session: Session = Depends(get_session),
    ) -> TenantAccess:
        access = TenantAccess(principal=principal, session=session)
        if permission in principal.permissions:
            return access
        project_rows = session.execute(_active_membership_query(principal)).all()
        for row in project_rows:
            perms, _ = project_roles_permissions(
                session,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                project_id=row[0],
            )
            if permission in perms:
                return access
        _check_permission(access, permission, "endpoint")
        return access

    return dependency


def finance_read_row(
    *,
    path_param: str,
    resource_type: str,
    label: str,
    permission: str,
    resolve: Callable[[Session, uuid.UUID, uuid.UUID], uuid.UUID | None],
) -> Callable[..., TenantAccess]:
    """Row dependency for ``/{resource_id}`` financial read routes.

    :func:`project_access_by_row` merges *all* of the caller's project-role
    grants for the row's project before checking ``permission`` — the correct
    rule for project-scoped builtin roles such as ``viewer``. Routing payment
    and cost reads through their own permission (``payment.read`` /
    ``cost.read``) instead of ``contract.read`` keeps the read, manage and
    review capabilities separable (v0.9.1, GAP-091-001).
    """
    return project_access_by_row(
        path_param=path_param,
        resource_type=resource_type,
        label=label,
        permission=permission,
        resolve=resolve,
    )


def contract_project_id(
    session: Session, tenant_id: uuid.UUID, contract_id: uuid.UUID
) -> uuid.UUID | None:
    from app.modules.contracts.models import Contract

    return session.execute(
        select(Contract.project_id).where(
            Contract.id == contract_id, Contract.tenant_id == tenant_id
        )
    ).scalar_one_or_none()


def change_project_id(
    session: Session, tenant_id: uuid.UUID, change_id: uuid.UUID
) -> uuid.UUID | None:
    from app.modules.contracts.models import Contract, ContractChange

    return session.execute(
        select(Contract.project_id)
        .join(ContractChange, ContractChange.contract_id == Contract.id)
        .where(ContractChange.id == change_id, ContractChange.tenant_id == tenant_id)
    ).scalar_one_or_none()


def plan_project_id(session: Session, tenant_id: uuid.UUID, plan_id: uuid.UUID) -> uuid.UUID | None:
    from app.modules.contracts.models import Contract, PaymentPlan

    return session.execute(
        select(Contract.project_id)
        .join(PaymentPlan, PaymentPlan.contract_id == Contract.id)
        .where(PaymentPlan.id == plan_id, PaymentPlan.tenant_id == tenant_id)
    ).scalar_one_or_none()


def receipt_project_id(
    session: Session, tenant_id: uuid.UUID, receipt_id: uuid.UUID
) -> uuid.UUID | None:
    from app.modules.contracts.models import Contract, PaymentReceipt

    return session.execute(
        select(Contract.project_id)
        .join(PaymentReceipt, PaymentReceipt.contract_id == Contract.id)
        .where(PaymentReceipt.id == receipt_id, PaymentReceipt.tenant_id == tenant_id)
    ).scalar_one_or_none()


def cost_record_project_id(
    session: Session, tenant_id: uuid.UUID, record_id: uuid.UUID
) -> uuid.UUID | None:
    from app.modules.cost.models import ProjectCostRecord

    return session.execute(
        select(ProjectCostRecord.project_id).where(
            ProjectCostRecord.id == record_id, ProjectCostRecord.tenant_id == tenant_id
        )
    ).scalar_one_or_none()


def project_exists(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> bool:
    return (
        session.execute(
            select(Project.id).where(
                Project.id == project_id,
                Project.tenant_id == tenant_id,
                Project.deleted_at.is_(None),
            )
        ).scalar_one_or_none()
        is not None
    )
