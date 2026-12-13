"""Engineering system service (tree CRUD, audited)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.engineering import repository as repo
from app.modules.engineering.models import EngineeringSystem
from app.modules.engineering.schemas import (
    SystemCreate,
    SystemOut,
    SystemTreeNode,
    SystemUpdate,
)
from app.modules.project import repository as project_repo


def _to_out(node: EngineeringSystem) -> SystemOut:
    return SystemOut(
        id=node.id,
        tenant_id=node.tenant_id,
        project_id=node.project_id,
        parent_id=node.parent_id,
        code=node.code,
        name=node.name,
        category=node.category,
        path=node.path,
        sort_no=node.sort_no,
        description=node.description,
        status=node.status,
        created_at=node.created_at,
    )


def tree(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> list[SystemTreeNode]:
    if project_repo.get_project(session, tenant_id, project_id) is None:
        raise NotFoundError("Project not found")
    rows = repo.list_all(session, tenant_id, project_id)
    nodes: dict[uuid.UUID, SystemTreeNode] = {
        row.id: SystemTreeNode(**_to_out(row).model_dump()) for row in rows
    }
    roots: list[SystemTreeNode] = []
    for row in rows:
        node = nodes[row.id]
        if row.parent_id and row.parent_id in nodes:
            nodes[row.parent_id].children.append(node)
        else:
            roots.append(node)
    return roots


def create_system(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: SystemCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> SystemOut:
    if project_repo.get_project(session, tenant_id, project_id) is None:
        raise NotFoundError("Project not found")
    path = payload.code
    if payload.parent_id is not None:
        parent = repo.get(session, tenant_id, payload.parent_id)
        if parent is None or parent.project_id != project_id:
            raise ValidationError(
                "Parent system not found", details={"parent_id": str(payload.parent_id)}
            )
        path = f"{parent.path}/{payload.code}"
    node = EngineeringSystem(
        tenant_id=tenant_id,
        project_id=project_id,
        parent_id=payload.parent_id,
        code=payload.code,
        name=payload.name,
        category=payload.category,
        path=path,
        sort_no=payload.sort_no,
        description=payload.description,
    )
    session.add(node)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "Engineering system code already exists in this project",
            code="system_code_exists",
        ) from exc
    record_audit(
        session,
        tenant_id=tenant_id,
        action="engineering.system.create",
        resource_type="engineering_system",
        resource_id=node.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "code": payload.code, "path": path},
    )
    out = _to_out(node)
    session.commit()
    return out


def update_system(
    session: Session,
    tenant_id: uuid.UUID,
    system_id: uuid.UUID,
    payload: SystemUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> SystemOut:
    node = repo.get(session, tenant_id, system_id)
    if node is None:
        raise NotFoundError("Engineering system not found")
    if payload.name is not None:
        node.name = payload.name
    if payload.category is not None:
        node.category = payload.category
    if payload.description is not None:
        node.description = payload.description
    if payload.sort_no is not None:
        node.sort_no = payload.sort_no
    node.updated_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="engineering.system.update",
        resource_type="engineering_system",
        resource_id=node.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"code": node.code},
    )
    out = _to_out(node)
    session.commit()
    return out


def delete_system(
    session: Session,
    tenant_id: uuid.UUID,
    system_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> None:
    node = repo.get(session, tenant_id, system_id)
    if node is None:
        raise NotFoundError("Engineering system not found")
    if repo.child_count(session, tenant_id, system_id) > 0:
        raise ConflictError("Engineering system has child nodes", code="system_has_children")
    node.deleted_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="engineering.system.delete",
        resource_type="engineering_system",
        resource_id=node.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"code": node.code},
    )
    session.commit()
