"""Access helpers for contract, payment and cost endpoints."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.errors import NotFoundError
from app.core.tenant_dependencies import (
    CurrentPrincipal,
    TenantAccess,
    _check_permission,
    project_roles_permissions,
)
from app.modules.project.models import Project, ProjectMembership
from app.modules.tenancy.models import MembershipRole, Role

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


def accessible_project_ids(session: Session, principal: CurrentPrincipal) -> list[uuid.UUID] | None:
    """None means tenant-wide (tenant owner/admin); otherwise active projects."""
    if is_tenant_admin(session, principal):
        return None
    rows = session.execute(
        select(ProjectMembership.project_id).where(
            ProjectMembership.tenant_id == principal.tenant_id,
            ProjectMembership.user_id == principal.user_id,
            ProjectMembership.status == "active",
            ProjectMembership.deleted_at.is_(None),
        )
    ).all()
    return sorted({row[0] for row in rows})


def ensure_project_visible(
    session: Session, principal: CurrentPrincipal, project_id: uuid.UUID
) -> None:
    ids = accessible_project_ids(session, principal)
    if ids is not None and project_id not in ids:
        raise NotFoundError("Project not found")


def finance_access(permission: str) -> Callable[..., TenantAccess]:
    """Tenant permission OR an active project role grant carrying ``permission``."""

    def dependency(
        principal: CurrentPrincipal,
        session: Session = Depends(get_session),
    ) -> TenantAccess:
        access = TenantAccess(principal=principal, session=session)
        if permission in principal.permissions:
            return access
        project_rows = session.execute(
            select(ProjectMembership.project_id).where(
                ProjectMembership.tenant_id == principal.tenant_id,
                ProjectMembership.user_id == principal.user_id,
                ProjectMembership.status == "active",
                ProjectMembership.deleted_at.is_(None),
            )
        ).all()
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
