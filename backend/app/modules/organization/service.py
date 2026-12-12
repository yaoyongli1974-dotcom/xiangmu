"""Organization service (tree CRUD, audited)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.organization import repository as repo
from app.modules.organization.models import Organization
from app.modules.organization.schemas import (
    OrganizationCreate,
    OrganizationOut,
    OrganizationTreeNode,
    OrganizationUpdate,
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
