"""Organization service (tree CRUD, audited)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.identity.models import TenantMembership, User
from app.modules.organization import repository as repo
from app.modules.organization.models import (
    Organization,
    OrganizationMembership,
    OrganizationPosition,
)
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


def list_organizations(session: Session, tenant_id: uuid.UUID) -> list[OrganizationOut]:
    return [
        OrganizationOut.model_validate(row) for row in repo.list_all(session, tenant_id)
    ]


def get_organization(
    session: Session, tenant_id: uuid.UUID, org_id: uuid.UUID
) -> OrganizationOut:
    org = repo.get(session, tenant_id, org_id)
    if org is None:
        raise NotFoundError("Organization not found")
    return OrganizationOut.model_validate(org)


def tree(session: Session, tenant_id: uuid.UUID) -> list[OrganizationTreeNode]:
    rows = repo.list_all(session, tenant_id)
    nodes: dict[uuid.UUID, OrganizationTreeNode] = {
        row.id: OrganizationTreeNode.model_validate(row) for row in rows
    }
    roots: list[OrganizationTreeNode] = []
    for row in rows:
        node = nodes[row.id]
        if row.parent_id and row.parent_id in nodes:
            nodes[row.parent_id].children.append(node)
        else:
            roots.append(node)
    return roots


def create_organization(
    session: Session,
    tenant_id: uuid.UUID,
    payload: OrganizationCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> OrganizationOut:
    path = payload.code
    if payload.parent_id is not None:
        parent = repo.get(session, tenant_id, payload.parent_id)
        if parent is None:
            raise ValidationError(
                "Parent organization not found",
                details={"parent_id": str(payload.parent_id)},
            )
        path = f"{parent.path}/{payload.code}"
    org = Organization(
        tenant_id=tenant_id,
        parent_id=payload.parent_id,
        code=payload.code,
        name=payload.name,
        path=path,
        node_type=payload.node_type,
        sort_no=payload.sort_no,
    )
    session.add(org)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError("Organization code already exists", code="org_code_exists") from exc
    record_audit(
        session,
        tenant_id=tenant_id,
        action="org.create",
        resource_type="organization",
        resource_id=org.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"code": payload.code, "path": path},
    )
    session.commit()
    return OrganizationOut.model_validate(org)


def update_organization(
    session: Session,
    tenant_id: uuid.UUID,
    org_id: uuid.UUID,
    payload: OrganizationUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> OrganizationOut:
    org = repo.get(session, tenant_id, org_id)
    if org is None:
        raise NotFoundError("Organization not found")
    before = {"name": org.name, "node_type": org.node_type, "sort_no": org.sort_no}
    if payload.name is not None:
        org.name = payload.name
    if payload.node_type is not None:
        org.node_type = payload.node_type
    if payload.sort_no is not None:
        org.sort_no = payload.sort_no
    org.updated_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="org.update",
        resource_type="organization",
        resource_id=org.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "before": before,
            "after": {"name": org.name, "node_type": org.node_type, "sort_no": org.sort_no},
        },
    )
    out = OrganizationOut.model_validate(org)
    session.commit()
    return out


def delete_organization(
    session: Session,
    tenant_id: uuid.UUID,
    org_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> None:
    org = repo.get(session, tenant_id, org_id)
    if org is None:
        raise NotFoundError("Organization not found")
    if repo.child_count(session, tenant_id, org_id) > 0:
        raise ConflictError("Organization has child nodes", code="org_has_children")
    org.deleted_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="org.delete",
        resource_type="organization",
        resource_id=org.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"code": org.code},
    )
    session.commit()


# --- positions ---------------------------------------------------------------

def list_positions(session: Session, tenant_id: uuid.UUID) -> list[PositionOut]:
    rows = session.execute(
        select(OrganizationPosition).where(
            OrganizationPosition.tenant_id == tenant_id,
            OrganizationPosition.deleted_at.is_(None),
        ).order_by(OrganizationPosition.sort_no, OrganizationPosition.code)
    ).scalars().all()
    return [
        PositionOut(
            id=row.id,
            tenant_id=row.tenant_id,
            org_id=row.org_id,
            code=row.code,
            name=row.name,
            description=row.description,
            sort_no=row.sort_no,
            status=row.status,
            created_at=row.created_at,
        )
        for row in rows
    ]


def create_position(
    session: Session,
    tenant_id: uuid.UUID,
    payload: PositionCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> PositionOut:
    if repo.get(session, tenant_id, payload.org_id) is None:
        raise ValidationError("Organization not found", details={"org_id": str(payload.org_id)})
    position = OrganizationPosition(
        tenant_id=tenant_id,
        org_id=payload.org_id,
        code=payload.code,
        name=payload.name,
        description=payload.description,
        sort_no=payload.sort_no,
    )
    session.add(position)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "Position code already exists in this org", code="position_code_exists"
        ) from exc
    record_audit(
        session,
        tenant_id=tenant_id,
        action="org.position.create",
        resource_type="organization_position",
        resource_id=position.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"org_id": str(payload.org_id), "code": payload.code},
    )
    session.commit()
    return PositionOut(
        id=position.id,
        tenant_id=position.tenant_id,
        org_id=position.org_id,
        code=position.code,
        name=position.name,
        description=position.description,
        sort_no=position.sort_no,
        status=position.status,
        created_at=position.created_at,
    )


def update_position(
    session: Session,
    tenant_id: uuid.UUID,
    position_id: uuid.UUID,
    payload: PositionUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> PositionOut:
    position = session.execute(
        select(OrganizationPosition).where(
            OrganizationPosition.tenant_id == tenant_id,
            OrganizationPosition.id == position_id,
            OrganizationPosition.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if position is None:
        raise NotFoundError("Position not found")
    if payload.name is not None:
        position.name = payload.name
    if payload.description is not None:
        position.description = payload.description
    if payload.sort_no is not None:
        position.sort_no = payload.sort_no
    record_audit(
        session,
        tenant_id=tenant_id,
        action="org.position.update",
        resource_type="organization_position",
        resource_id=position.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"code": position.code},
    )
    session.commit()
    return PositionOut(
        id=position.id,
        tenant_id=position.tenant_id,
        org_id=position.org_id,
        code=position.code,
        name=position.name,
        description=position.description,
        sort_no=position.sort_no,
        status=position.status,
        created_at=position.created_at,
    )


# --- memberships -------------------------------------------------------------

def list_members(session: Session, tenant_id: uuid.UUID) -> list[MemberOut]:
    rows = session.execute(
        select(
            OrganizationMembership,
            Organization.name.label("org_name"),
            OrganizationPosition.name.label("position_name"),
            User.email,
            User.full_name,
        )
        .join(Organization, Organization.id == OrganizationMembership.org_id)
        .outerjoin(
            OrganizationPosition, OrganizationPosition.id == OrganizationMembership.position_id
        )
        .outerjoin(User, User.id == OrganizationMembership.user_id)
        .where(OrganizationMembership.tenant_id == tenant_id)
        .order_by(OrganizationMembership.created_at)
    ).all()
    return [
        MemberOut(
            id=row[0].id,
            tenant_id=row[0].tenant_id,
            org_id=row[0].org_id,
            org_name=row[1],
            position_id=row[0].position_id,
            position_name=row[2],
            user_id=row[0].user_id,
            email=row[3],
            full_name=row[4],
            employee_no=row[0].employee_no,
            title=row[0].title,
            status=row[0].status,
            joined_at=row[0].joined_at,
            left_at=row[0].left_at,
            created_at=row[0].created_at,
        )
        for row in rows
    ]


def add_member(
    session: Session,
    tenant_id: uuid.UUID,
    payload: MemberAdd,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> MemberOut:
    org = repo.get(session, tenant_id, payload.org_id)
    if org is None:
        raise ValidationError("Organization not found", details={"org_id": str(payload.org_id)})
    org_name = org.name
    user = session.get(User, payload.user_id)
    if user is None:
        raise ValidationError("User not found")
    tenant_membership = session.execute(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == payload.user_id,
        )
    ).scalar_one_or_none()
    if tenant_membership is None:
        raise ValidationError("User is not a member of this tenant")
    position_name = None
    if payload.position_id is not None:
        pos = session.execute(
            select(OrganizationPosition).where(
                OrganizationPosition.tenant_id == tenant_id,
                OrganizationPosition.id == payload.position_id,
            )
        ).scalar_one_or_none()
        if pos is None:
            raise ValidationError(
                "Position not found",
                details={"position_id": str(payload.position_id)},
            )
        position_name = pos.name
    existing = session.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.tenant_id == tenant_id,
            OrganizationMembership.user_id == payload.user_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError("User already has an enterprise membership", code="org_member_exists")
    membership = OrganizationMembership(
        tenant_id=tenant_id,
        org_id=payload.org_id,
        position_id=payload.position_id,
        user_id=payload.user_id,
        employee_no=payload.employee_no,
        title=payload.title,
        status="active",
        joined_at=datetime.now(UTC),
    )
    session.add(membership)
    session.flush()
    record_audit(
        session,
        tenant_id=tenant_id,
        action="org.member.add",
        resource_type="organization_membership",
        resource_id=membership.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"org_id": str(payload.org_id), "user_id": str(payload.user_id)},
    )
    session.commit()
    return MemberOut(
        id=membership.id,
        tenant_id=membership.tenant_id,
        org_id=membership.org_id,
        org_name=org_name,
        position_id=payload.position_id,
        position_name=position_name,
        user_id=membership.user_id,
        email=user.email,
        full_name=user.full_name,
        employee_no=membership.employee_no,
        title=membership.title,
        status=membership.status,
        joined_at=membership.joined_at,
        left_at=membership.left_at,
        created_at=membership.created_at,
    )


def update_member(
    session: Session,
    tenant_id: uuid.UUID,
    member_id: uuid.UUID,
    payload: MemberUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> MemberOut:
    membership = session.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.tenant_id == tenant_id,
            OrganizationMembership.id == member_id,
        )
    ).scalar_one_or_none()
    if membership is None:
        raise NotFoundError("Enterprise member not found")
    if payload.org_id is not None:
        if repo.get(session, tenant_id, payload.org_id) is None:
            raise ValidationError("Organization not found", details={"org_id": str(payload.org_id)})
        membership.org_id = payload.org_id
    if payload.position_id is not None:
        pos = session.execute(
            select(OrganizationPosition).where(
                OrganizationPosition.tenant_id == tenant_id,
                OrganizationPosition.id == payload.position_id,
            )
        ).scalar_one_or_none()
        if pos is None:
            raise ValidationError(
                "Position not found",
                details={"position_id": str(payload.position_id)},
            )
        membership.position_id = payload.position_id
    if payload.title is not None:
        membership.title = payload.title
    if payload.status is not None:
        membership.status = payload.status
        if payload.status == "left" and payload.left_at is not None:
            membership.left_at = datetime.combine(payload.left_at, datetime.min.time(), tzinfo=UTC)
        elif payload.status == "active":
            membership.left_at = None
    record_audit(
        session,
        tenant_id=tenant_id,
        action="org.member.update",
        resource_type="organization_membership",
        resource_id=membership.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"user_id": str(membership.user_id), "status": membership.status},
    )
    session.commit()
    user = session.get(User, membership.user_id)
    return MemberOut(
        id=membership.id,
        tenant_id=membership.tenant_id,
        org_id=membership.org_id,
        position_id=membership.position_id,
        user_id=membership.user_id,
        email=user.email if user else None,
        full_name=user.full_name if user else None,
        employee_no=membership.employee_no,
        title=membership.title,
        status=membership.status,
        joined_at=membership.joined_at,
        left_at=membership.left_at,
        created_at=membership.created_at,
    )
