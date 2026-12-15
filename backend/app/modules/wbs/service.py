"""WBS service: project work-breakdown tree with cycle-safe moves."""

from __future__ import annotations

import uuid
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.project.models import Project
from app.modules.wbs.models import WBSNode, WBSNodeHistory
from app.modules.wbs.schemas import (
    WBSArchiveRequest,
    WBSHistoryOut,
    WBSNodeCreate,
    WBSNodeMove,
    WBSNodeOut,
    WBSNodeUpdate,
)

MAX_DEPTH = 50


def _node_out(node: WBSNode, *, depth: int = 0) -> WBSNodeOut:
    return WBSNodeOut(
        id=node.id,
        tenant_id=node.tenant_id,
        project_id=node.project_id,
        parent_id=node.parent_id,
        code=node.code,
        name=node.name,
        node_type=node.node_type,
        description=node.description,
        sort_order=node.sort_order,
        status=node.status,
        version=node.version,
        created_by_user_id=node.created_by_user_id,
        updated_by_user_id=node.updated_by_user_id,
        created_at=node.created_at,
        updated_at=node.updated_at,
        depth=depth,
    )


def _ensure_project(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> Project:
    project = session.execute(
        select(Project).where(
            Project.tenant_id == tenant_id,
            Project.id == project_id,
            Project.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if project is None:
        raise NotFoundError("Project not found")
    if project.status in ("archived", "cancelled"):
        raise ValidationError(
            "Project is not editable", code="project_not_editable"
        )
    return project


def _get_node(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> WBSNode:
    stmt = select(WBSNode).where(
        WBSNode.tenant_id == tenant_id,
        WBSNode.project_id == project_id,
        WBSNode.id == node_id,
    )
    if for_update:
        stmt = stmt.with_for_update()
    node = session.execute(stmt).scalar_one_or_none()
    if node is None:
        raise NotFoundError("WBS node not found")
    return node


def _project_of_node(
    session: Session, tenant_id: uuid.UUID, node_id: uuid.UUID
) -> uuid.UUID:
    project_id = session.execute(
        select(WBSNode.project_id).where(
            WBSNode.tenant_id == tenant_id, WBSNode.id == node_id
        )
    ).scalar_one_or_none()
    if project_id is None:
        raise NotFoundError("WBS node not found")
    return project_id


def _lock_project(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> None:
    session.execute(
        select(func.pg_advisory_xact_lock(func.hashtext(f"wbs:{tenant_id}:{project_id}")))
    )


def _assert_parent(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    parent_id: uuid.UUID | None,
) -> None:
    if parent_id is None:
        return
    parent = session.execute(
        select(WBSNode).where(
            WBSNode.tenant_id == tenant_id,
            WBSNode.project_id == project_id,
            WBSNode.id == parent_id,
        )
    ).scalar_one_or_none()
    if parent is None:
        raise ValidationError(
            "Parent WBS node not found in this project",
            code="wbs_parent_project_mismatch",
        )
    if parent.status == "archived":
        raise ValidationError("Parent WBS node is archived", code="wbs_parent_archived")


def _is_descendant(session: Session, node_id: uuid.UUID, candidate: uuid.UUID) -> bool:
    """Return True if ``candidate`` is a descendant of ``node_id`` (cycle guard)."""
    current: uuid.UUID | None = candidate
    seen: set[uuid.UUID] = set()
    while current is not None:
        if current == node_id:
            return True
        if current in seen:  # corrupt tree guard
            return True
        seen.add(current)
        current = session.execute(
            select(WBSNode.parent_id).where(WBSNode.id == current)
        ).scalar_one_or_none()
        if len(seen) > MAX_DEPTH + 1:
            raise ValidationError(
                "WBS tree exceeds the maximum depth", code="wbs_depth_exceeded"
            )
    return False


def _history(
    session: Session,
    node: WBSNode,
    action: str,
    *,
    reason: str | None,
    before: dict[str, object] | None,
    after: dict[str, object] | None,
    actor_user_id: uuid.UUID,
) -> None:
    session.add(
        WBSNodeHistory(
            tenant_id=node.tenant_id,
            project_id=node.project_id,
            node_id=node.id,
            action=action,
            reason=reason,
            before=before,
            after=after,
            actor_user_id=actor_user_id,
        )
    )


def _snapshot(node: WBSNode) -> dict[str, object]:
    return {
        "parent_id": str(node.parent_id) if node.parent_id else None,
        "code": node.code,
        "name": node.name,
        "node_type": node.node_type,
        "description": node.description,
        "sort_order": node.sort_order,
        "status": node.status,
    }


def list_tree(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> list[WBSNodeOut]:
    _ensure_project(session, tenant_id, project_id)
    rows = session.execute(
        select(WBSNode)
        .where(WBSNode.tenant_id == tenant_id, WBSNode.project_id == project_id)
        .order_by(WBSNode.sort_order, WBSNode.code)
    ).scalars().all()
    by_parent: dict[uuid.UUID | None, list[WBSNode]] = defaultdict(list)
    for row in rows:
        by_parent[row.parent_id].append(row)

    out_by_id: dict[uuid.UUID, WBSNodeOut] = {}

    def build(node: WBSNode, depth: int) -> WBSNodeOut:
        if depth > MAX_DEPTH:
            raise ValidationError(
                "WBS tree exceeds the maximum depth", code="wbs_depth_exceeded"
            )
        item = _node_out(node, depth=depth)
        item.children = [build(child, depth + 1) for child in by_parent.get(node.id, [])]
        out_by_id[node.id] = item
        return item

    roots = [build(node, 0) for node in by_parent.get(None, [])]
    # Orphans (parent missing due to legacy data) surface as roots so the tree
    # never silently hides nodes.
    for row in rows:
        if row.id not in out_by_id:
            roots.append(build(row, 0))
    return roots


def list_subtree(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    node_id: uuid.UUID,
) -> WBSNodeOut:
    _ensure_project(session, tenant_id, project_id)
    node = _get_node(session, tenant_id, project_id, node_id)
    rows = session.execute(
        select(WBSNode)
        .where(WBSNode.tenant_id == tenant_id, WBSNode.project_id == project_id)
        .order_by(WBSNode.sort_order, WBSNode.code)
    ).scalars().all()
    by_parent: dict[uuid.UUID | None, list[WBSNode]] = defaultdict(list)
    for row in rows:
        by_parent[row.parent_id].append(row)

    def build(current: WBSNode, depth: int) -> WBSNodeOut:
        if depth > MAX_DEPTH:
            raise ValidationError(
                "WBS tree exceeds the maximum depth", code="wbs_depth_exceeded"
            )
        item = _node_out(current, depth=depth)
        item.children = [
            build(child, depth + 1) for child in by_parent.get(current.id, [])
        ]
        return item

    return build(node, 0)


def node_path(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, node_id: uuid.UUID
) -> list[WBSNodeOut]:
    node = _get_node(session, tenant_id, project_id, node_id)
    chain: list[WBSNodeOut] = []
    current: WBSNode | None = node
    seen: set[uuid.UUID] = set()
    while current is not None:
        if current.id in seen or len(chain) > MAX_DEPTH:
            raise ValidationError("WBS path is cyclic", code="wbs_cycle_detected")
        seen.add(current.id)
        chain.append(_node_out(current))
        if current.parent_id is None:
            break
        current = _get_node(session, tenant_id, project_id, current.parent_id)
    chain.reverse()
    return chain


def create_node(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: WBSNodeCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> WBSNodeOut:
    _ensure_project(session, tenant_id, project_id)
    _lock_project(session, tenant_id, project_id)
    _assert_parent(session, tenant_id, project_id, payload.parent_id)
    node = WBSNode(
        tenant_id=tenant_id,
        project_id=project_id,
        parent_id=payload.parent_id,
        code=payload.code,
        name=payload.name,
        node_type=payload.node_type,
        description=payload.description,
        sort_order=payload.sort_order,
        status="active",
        version=1,
        created_by_user_id=actor_user_id,
        updated_by_user_id=actor_user_id,
    )
    session.add(node)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "WBS node code already exists in this project", code="wbs_code_exists"
        ) from exc
    _history(
        session,
        node,
        "create",
        reason=None,
        before=None,
        after=_snapshot(node),
        actor_user_id=actor_user_id,
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="wbs.create",
        resource_type="wbs_node",
        resource_id=node.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "code": node.code},
    )
    out = _node_out(node)
    session.commit()
    return out


def update_node(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    payload: WBSNodeUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> WBSNodeOut:
    _ensure_project(session, tenant_id, project_id)
    node = _get_node(session, tenant_id, project_id, node_id, for_update=True)
    if node.status == "archived":
        raise ConflictError("WBS node is archived", code="wbs_node_archived")
    if payload.version is not None and payload.version != node.version:
        raise ConflictError(
            "WBS node has been modified by another request", code="wbs_version_conflict"
        )
    before = _snapshot(node)
    changed = payload.model_dump(exclude_unset=True, exclude={"version"})
    for field, value in changed.items():
        setattr(node, field, value)
    node.updated_by_user_id = actor_user_id
    node.version += 1
    _history(
        session,
        node,
        "update",
        reason=None,
        before=before,
        after=_snapshot(node),
        actor_user_id=actor_user_id,
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="wbs.update",
        resource_type="wbs_node",
        resource_id=node.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "changed_fields": sorted(changed)},
    )
    out = _node_out(node)
    session.commit()
    return out


def move_node(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    payload: WBSNodeMove,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> WBSNodeOut:
    _ensure_project(session, tenant_id, project_id)
    _lock_project(session, tenant_id, project_id)
    node = _get_node(session, tenant_id, project_id, node_id, for_update=True)
    if node.status == "archived":
        raise ConflictError("WBS node is archived", code="wbs_node_archived")
    if payload.version is not None and payload.version != node.version:
        raise ConflictError(
            "WBS node has been modified by another request", code="wbs_version_conflict"
        )
    if payload.parent_id == node.id:
        raise ValidationError("A node cannot be its own parent", code="wbs_node_cycle")
    _assert_parent(session, tenant_id, project_id, payload.parent_id)
    if payload.parent_id is not None and _is_descendant(session, node.id, payload.parent_id):
        raise ValidationError(
            "Cannot move a node below one of its descendants", code="wbs_node_cycle"
        )
    before = _snapshot(node)
    node.parent_id = payload.parent_id
    if payload.sort_order is not None:
        node.sort_order = payload.sort_order
    node.updated_by_user_id = actor_user_id
    node.version += 1
    _history(
        session,
        node,
        "move",
        reason=payload.reason,
        before=before,
        after=_snapshot(node),
        actor_user_id=actor_user_id,
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="wbs.move",
        resource_type="wbs_node",
        resource_id=node.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=payload.reason,
        metadata={"project_id": str(project_id)},
    )
    out = _node_out(node)
    session.commit()
    return out


def archive_node(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    payload: WBSArchiveRequest,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> WBSNodeOut:
    from app.modules.quantity.models import QuantityItem
    from app.modules.tasks.models import ProjectTask

    _ensure_project(session, tenant_id, project_id)
    node = _get_node(session, tenant_id, project_id, node_id, for_update=True)
    if node.status == "archived":
        raise ConflictError("WBS node is already archived", code="wbs_node_archived")
    has_child = session.execute(
        select(WBSNode.id).where(
            WBSNode.tenant_id == tenant_id,
            WBSNode.project_id == project_id,
            WBSNode.parent_id == node.id,
            WBSNode.status == "active",
        ).limit(1)
    ).scalar_one_or_none()
    if has_child is not None:
        raise ConflictError(
            "Archive child nodes first", code="wbs_node_in_use"
        )
    referenced_task = session.execute(
        select(ProjectTask.id).where(
            ProjectTask.tenant_id == tenant_id,
            ProjectTask.project_id == project_id,
            ProjectTask.wbs_node_id == node.id,
        ).limit(1)
    ).scalar_one_or_none()
    referenced_quantity = session.execute(
        select(QuantityItem.id).where(
            QuantityItem.tenant_id == tenant_id,
            QuantityItem.project_id == project_id,
            QuantityItem.wbs_node_id == node.id,
        ).limit(1)
    ).scalar_one_or_none()
    if referenced_task is not None or referenced_quantity is not None:
        raise ConflictError(
            "WBS node is referenced by tasks or quantities", code="wbs_node_in_use"
        )
    node.status = "archived"
    node.updated_by_user_id = actor_user_id
    node.version += 1
    _history(
        session,
        node,
        "archive",
        reason=payload.reason,
        before={"status": "active"},
        after={"status": "archived"},
        actor_user_id=actor_user_id,
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="wbs.archive",
        resource_type="wbs_node",
        resource_id=node.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=payload.reason,
        metadata={"project_id": str(project_id)},
    )
    out = _node_out(node)
    session.commit()
    return out


def list_history(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    node_id: uuid.UUID,
) -> list[WBSHistoryOut]:
    _get_node(session, tenant_id, project_id, node_id)
    rows = session.execute(
        select(WBSNodeHistory)
        .where(
            WBSNodeHistory.tenant_id == tenant_id,
            WBSNodeHistory.project_id == project_id,
            WBSNodeHistory.node_id == node_id,
        )
        .order_by(WBSNodeHistory.created_at)
    ).scalars().all()
    return [
        WBSHistoryOut(
            id=row.id,
            node_id=row.node_id,
            action=row.action,
            reason=row.reason,
            before=row.before,
            after=row.after,
            actor_user_id=row.actor_user_id,
            created_at=row.created_at,
        )
        for row in rows
    ]
