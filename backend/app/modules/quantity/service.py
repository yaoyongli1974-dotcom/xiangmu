"""Quantity service: items, approved baselines and completed-quantity reviews."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.project.models import Project
from app.modules.quantity.models import (
    QuantityItem,
    QuantityProgressEntry,
    QuantityProgressHistory,
    QuantityRevision,
    TaskQuantityLink,
)
from app.modules.quantity.schemas import (
    ProgressCancel,
    ProgressEntryOut,
    ProgressHistoryOut,
    ProgressReview,
    ProgressSubmit,
    QuantityApprove,
    QuantityItemCreate,
    QuantityItemOut,
    QuantityItemUpdate,
    QuantityRevisionOut,
    TaskQuantityLinkOut,
)
from app.modules.tasks.models import ProjectTask
from app.modules.wbs.models import WBSNode

ZERO = Decimal("0")


def _completion_rate(completed: Decimal, approved: Decimal) -> float | None:
    if approved <= ZERO:
        return None
    return float((completed / approved) * Decimal("100"))


def _item_out(item: QuantityItem) -> QuantityItemOut:
    return QuantityItemOut(
        id=item.id,
        tenant_id=item.tenant_id,
        project_id=item.project_id,
        wbs_node_id=item.wbs_node_id,
        code=item.code,
        name=item.name,
        specification=item.specification,
        unit=item.unit,
        planned_quantity=item.planned_quantity,
        approved_quantity=item.approved_quantity,
        completed_quantity=item.completed_quantity,
        completion_rate=_completion_rate(item.completed_quantity, item.approved_quantity),
        status=item.status,
        version=item.version,
        created_by_user_id=item.created_by_user_id,
        updated_by_user_id=item.updated_by_user_id,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def _entry_out(entry: QuantityProgressEntry) -> ProgressEntryOut:
    return ProgressEntryOut(
        id=entry.id,
        tenant_id=entry.tenant_id,
        project_id=entry.project_id,
        quantity_id=entry.quantity_id,
        task_id=entry.task_id,
        entry_no=entry.entry_no,
        quantity=entry.quantity,
        unit=entry.unit,
        evidence_note=entry.evidence_note,
        status=entry.status,
        submitted_by_user_id=entry.submitted_by_user_id,
        submitted_at=entry.submitted_at,
        reviewed_by_user_id=entry.reviewed_by_user_id,
        reviewed_at=entry.reviewed_at,
        review_note=entry.review_note,
        cancelled_at=entry.cancelled_at,
        version=entry.version,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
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
        raise ValidationError("Project is not editable", code="project_not_editable")
    return project


def _project_of_item(
    session: Session, tenant_id: uuid.UUID, quantity_id: uuid.UUID
) -> uuid.UUID:
    project_id = session.execute(
        select(QuantityItem.project_id).where(
            QuantityItem.tenant_id == tenant_id, QuantityItem.id == quantity_id
        )
    ).scalar_one_or_none()
    if project_id is None:
        raise NotFoundError("Quantity item not found")
    return project_id


def _get_item(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    quantity_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> QuantityItem:
    stmt = select(QuantityItem).where(
        QuantityItem.tenant_id == tenant_id,
        QuantityItem.project_id == project_id,
        QuantityItem.id == quantity_id,
    )
    if for_update:
        stmt = stmt.with_for_update()
    item = session.execute(stmt).scalar_one_or_none()
    if item is None:
        raise NotFoundError("Quantity item not found")
    return item


def _assert_wbs(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    wbs_node_id: uuid.UUID | None,
) -> None:
    if wbs_node_id is None:
        return
    found = session.execute(
        select(WBSNode.id).where(
            WBSNode.tenant_id == tenant_id,
            WBSNode.project_id == project_id,
            WBSNode.id == wbs_node_id,
            WBSNode.status == "active",
        )
    ).scalar_one_or_none()
    if found is None:
        raise ValidationError(
            "WBS node not found in this project", code="wbs_parent_project_mismatch"
        )


def _next_seq(session: Session, tenant_id: uuid.UUID, quantity_id: uuid.UUID) -> int:
    current = session.execute(
        select(func.max(QuantityRevision.seq)).where(
            QuantityRevision.tenant_id == tenant_id,
            QuantityRevision.quantity_id == quantity_id,
        )
    ).scalar_one()
    return int(current or 0) + 1


def _revision(
    session: Session,
    item: QuantityItem,
    kind: str,
    *,
    reason: str | None,
    before: dict[str, object] | None,
    after: dict[str, object] | None,
    actor_user_id: uuid.UUID,
) -> None:
    session.add(
        QuantityRevision(
            tenant_id=item.tenant_id,
            project_id=item.project_id,
            quantity_id=item.id,
            seq=_next_seq(session, item.tenant_id, item.id),
            change_kind=kind,
            reason=reason,
            before=before,
            after=after,
            actor_user_id=actor_user_id,
        )
    )


def _snapshot(item: QuantityItem) -> dict[str, object]:
    return {
        "name": item.name,
        "wbs_node_id": str(item.wbs_node_id) if item.wbs_node_id else None,
        "specification": item.specification,
        "unit": item.unit,
        "planned_quantity": str(item.planned_quantity),
        "approved_quantity": str(item.approved_quantity),
        "completed_quantity": str(item.completed_quantity),
        "status": item.status,
    }


def list_items(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    status: str | None = None,
    wbs_node_id: uuid.UUID | None = None,
    q: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> tuple[list[QuantityItemOut], int]:
    _ensure_project(session, tenant_id, project_id)
    filters = [
        QuantityItem.tenant_id == tenant_id,
        QuantityItem.project_id == project_id,
    ]
    if status:
        filters.append(QuantityItem.status == status)
    if wbs_node_id is not None:
        filters.append(QuantityItem.wbs_node_id == wbs_node_id)
    if q:
        like = f"%{q}%"
        filters.append(QuantityItem.code.ilike(like) | QuantityItem.name.ilike(like))
    total = session.execute(
        select(func.count()).select_from(QuantityItem).where(*filters)
    ).scalar_one()
    rows = session.execute(
        select(QuantityItem)
        .where(*filters)
        .order_by(QuantityItem.code)
        .offset(offset)
        .limit(limit)
    ).scalars().all()
    return [_item_out(row) for row in rows], int(total)


def get_item(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, quantity_id: uuid.UUID
) -> QuantityItemOut:
    return _item_out(_get_item(session, tenant_id, project_id, quantity_id))


def create_item(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: QuantityItemCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> QuantityItemOut:
    _ensure_project(session, tenant_id, project_id)
    _assert_wbs(session, tenant_id, project_id, payload.wbs_node_id)
    item = QuantityItem(
        tenant_id=tenant_id,
        project_id=project_id,
        wbs_node_id=payload.wbs_node_id,
        code=payload.code,
        name=payload.name,
        specification=payload.specification,
        unit=payload.unit,
        planned_quantity=payload.planned_quantity,
        approved_quantity=ZERO,
        completed_quantity=ZERO,
        status="planned",
        version=1,
        created_by_user_id=actor_user_id,
        updated_by_user_id=actor_user_id,
    )
    session.add(item)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "Quantity code already exists in this project", code="quantity_code_exists"
        ) from exc
    _revision(
        session,
        item,
        "create",
        reason=None,
        before=None,
        after=_snapshot(item),
        actor_user_id=actor_user_id,
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="quantity.create",
        resource_type="quantity_item",
        resource_id=item.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "code": item.code},
    )
    out = _item_out(item)
    session.commit()
    return out


def update_item(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    quantity_id: uuid.UUID,
    payload: QuantityItemUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> QuantityItemOut:
    _ensure_project(session, tenant_id, project_id)
    item = _get_item(session, tenant_id, project_id, quantity_id, for_update=True)
    if item.status == "archived":
        raise ConflictError("Quantity item is archived", code="quantity_archived")
    if payload.version != item.version:
        raise ConflictError(
            "Quantity item has been modified by another request",
            code="quantity_version_conflict",
        )
    if item.status == "approved" and (
        payload.planned_quantity is not None or payload.unit is not None
    ):
        raise ConflictError(
            "Approved quantity baseline cannot be overwritten; use an adjustment",
            code="quantity_baseline_locked",
        )
    before = _snapshot(item)
    changes = payload.model_dump(exclude_unset=True, exclude={"version", "reason"})
    if payload.wbs_node_id is not None:
        _assert_wbs(session, tenant_id, project_id, payload.wbs_node_id)
    for field, value in changes.items():
        setattr(item, field, value)
    item.updated_by_user_id = actor_user_id
    item.version += 1
    _revision(
        session,
        item,
        "update",
        reason=payload.reason,
        before=before,
        after=_snapshot(item),
        actor_user_id=actor_user_id,
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="quantity.update",
        resource_type="quantity_item",
        resource_id=item.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=payload.reason,
        metadata={"project_id": str(project_id), "changed_fields": sorted(changes)},
    )
    out = _item_out(item)
    session.commit()
    return out


def approve_item(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    quantity_id: uuid.UUID,
    payload: QuantityApprove,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> QuantityItemOut:
    _ensure_project(session, tenant_id, project_id)
    item = _get_item(session, tenant_id, project_id, quantity_id, for_update=True)
    if item.status != "planned":
        raise ConflictError(
            "Only planned quantities can be approved", code="quantity_status_conflict"
        )
    if payload.version != item.version:
        raise ConflictError(
            "Quantity item has been modified by another request",
            code="quantity_version_conflict",
        )
    if payload.approved_quantity < item.completed_quantity:
        raise ValidationError(
            "Approved quantity cannot be below the confirmed completed quantity",
            code="quantity_overrun",
        )
    before = _snapshot(item)
    item.approved_quantity = payload.approved_quantity
    item.status = "approved"
    item.updated_by_user_id = actor_user_id
    item.version += 1
    _revision(
        session,
        item,
        "approve",
        reason=payload.reason,
        before=before,
        after=_snapshot(item),
        actor_user_id=actor_user_id,
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="quantity.approve",
        resource_type="quantity_item",
        resource_id=item.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=payload.reason,
        metadata={
            "project_id": str(project_id),
            "approved_quantity": str(payload.approved_quantity),
        },
    )
    out = _item_out(item)
    session.commit()
    return out


def list_revisions(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, quantity_id: uuid.UUID
) -> list[QuantityRevisionOut]:
    _get_item(session, tenant_id, project_id, quantity_id)
    rows = session.execute(
        select(QuantityRevision)
        .where(
            QuantityRevision.tenant_id == tenant_id,
            QuantityRevision.quantity_id == quantity_id,
        )
        .order_by(QuantityRevision.seq)
    ).scalars().all()
    return [
        QuantityRevisionOut(
            id=row.id,
            quantity_id=row.quantity_id,
            seq=row.seq,
            change_kind=row.change_kind,
            reason=row.reason,
            before=row.before,
            after=row.after,
            actor_user_id=row.actor_user_id,
            created_at=row.created_at,
        )
        for row in rows
    ]


def _history(
    session: Session,
    entry: QuantityProgressEntry,
    from_status: str | None,
    to_status: str,
    *,
    reason: str | None,
    actor_user_id: uuid.UUID,
) -> None:
    session.add(
        QuantityProgressHistory(
            tenant_id=entry.tenant_id,
            project_id=entry.project_id,
            entry_id=entry.id,
            from_status=from_status,
            to_status=to_status,
            reason=reason,
            actor_user_id=actor_user_id,
        )
    )


def submit_progress(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    quantity_id: uuid.UUID,
    payload: ProgressSubmit,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ProgressEntryOut:
    _ensure_project(session, tenant_id, project_id)
    item = _get_item(session, tenant_id, project_id, quantity_id, for_update=True)
    if item.status != "approved":
        raise ConflictError(
            "Completed quantity can only be submitted against an approved baseline",
            code="quantity_not_approved",
        )
    if payload.task_id is not None:
        task = session.execute(
            select(ProjectTask.id).where(
                ProjectTask.tenant_id == tenant_id,
                ProjectTask.project_id == project_id,
                ProjectTask.id == payload.task_id,
            )
        ).scalar_one_or_none()
        if task is None:
            raise ValidationError(
                "Task not found in this project", code="task_project_mismatch"
            )
    entry = QuantityProgressEntry(
        tenant_id=tenant_id,
        project_id=project_id,
        quantity_id=quantity_id,
        task_id=payload.task_id,
        entry_no=f"QP-{uuid.uuid4().hex[:16].upper()}",
        quantity=payload.quantity,
        unit=item.unit,
        evidence_note=payload.evidence_note,
        status="declared",
        submitted_by_user_id=actor_user_id,
        submitted_at=datetime.now(UTC),
        version=1,
    )
    session.add(entry)
    session.flush()
    _history(
        session, entry, None, "declared", reason=None, actor_user_id=actor_user_id
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="quantity.progress.submit",
        resource_type="quantity_progress_entry",
        resource_id=entry.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "quantity_id": str(quantity_id)},
    )
    out = _entry_out(entry)
    session.commit()
    return out


def list_progress(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    quantity_id: uuid.UUID,
    *,
    status: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> tuple[list[ProgressEntryOut], int]:
    _get_item(session, tenant_id, project_id, quantity_id)
    filters = [
        QuantityProgressEntry.tenant_id == tenant_id,
        QuantityProgressEntry.project_id == project_id,
        QuantityProgressEntry.quantity_id == quantity_id,
    ]
    if status:
        filters.append(QuantityProgressEntry.status == status)
    total = session.execute(
        select(func.count()).select_from(QuantityProgressEntry).where(*filters)
    ).scalar_one()
    rows = session.execute(
        select(QuantityProgressEntry)
        .where(*filters)
        .order_by(QuantityProgressEntry.submitted_at.desc())
        .offset(offset)
        .limit(limit)
    ).scalars().all()
    return [_entry_out(row) for row in rows], int(total)


def _get_entry(
    session: Session,
    tenant_id: uuid.UUID,
    entry_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> QuantityProgressEntry:
    stmt = select(QuantityProgressEntry).where(
        QuantityProgressEntry.tenant_id == tenant_id,
        QuantityProgressEntry.id == entry_id,
    )
    if for_update:
        stmt = stmt.with_for_update()
    entry = session.execute(stmt).scalar_one_or_none()
    if entry is None:
        raise NotFoundError("Quantity progress entry not found")
    return entry


def confirm_progress(
    session: Session,
    tenant_id: uuid.UUID,
    entry_id: uuid.UUID,
    payload: ProgressReview,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ProgressEntryOut:
    entry = _get_entry(session, tenant_id, entry_id, for_update=True)
    if entry.submitted_by_user_id == actor_user_id:
        raise ValidationError(
            "The submitter cannot confirm their own completed quantity",
            code="quantity_self_review_forbidden",
        )
    if payload.version != entry.version:
        raise ConflictError(
            "Progress entry has been modified by another request",
            code="quantity_version_conflict",
        )
    if entry.status != "declared":
        raise ConflictError(
            "Only declared entries can be confirmed", code="quantity_status_conflict"
        )
    item = _get_item(
        session, tenant_id, entry.project_id, entry.quantity_id, for_update=True
    )
    confirmed_others = session.execute(
        select(func.coalesce(func.sum(QuantityProgressEntry.quantity), 0)).where(
            QuantityProgressEntry.tenant_id == tenant_id,
            QuantityProgressEntry.quantity_id == item.id,
            QuantityProgressEntry.status == "confirmed",
            QuantityProgressEntry.id != entry.id,
        )
    ).scalar_one()
    projected = Decimal(str(confirmed_others)) + entry.quantity
    if projected > item.approved_quantity:
        raise ConflictError(
            "Confirming this entry would exceed the approved quantity",
            code="quantity_overrun",
            details={
                "approved_quantity": str(item.approved_quantity),
                "projected_completed_quantity": str(projected),
            },
        )
    entry.status = "confirmed"
    entry.reviewed_by_user_id = actor_user_id
    entry.reviewed_at = datetime.now(UTC)
    entry.review_note = payload.note
    entry.version += 1
    item.completed_quantity = projected
    item.updated_by_user_id = actor_user_id
    item.version += 1
    _history(
        session,
        entry,
        "declared",
        "confirmed",
        reason=payload.note,
        actor_user_id=actor_user_id,
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="quantity.progress.confirm",
        resource_type="quantity_progress_entry",
        resource_id=entry.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "project_id": str(entry.project_id),
            "quantity_id": str(item.id),
            "quantity": str(entry.quantity),
        },
    )
    out = _entry_out(entry)
    session.commit()
    return out


def reject_progress(
    session: Session,
    tenant_id: uuid.UUID,
    entry_id: uuid.UUID,
    payload: ProgressReview,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ProgressEntryOut:
    entry = _get_entry(session, tenant_id, entry_id, for_update=True)
    if payload.version != entry.version:
        raise ConflictError(
            "Progress entry has been modified by another request",
            code="quantity_version_conflict",
        )
    if entry.status != "declared":
        raise ConflictError(
            "Only declared entries can be rejected", code="quantity_status_conflict"
        )
    entry.status = "rejected"
    entry.reviewed_by_user_id = actor_user_id
    entry.reviewed_at = datetime.now(UTC)
    entry.review_note = payload.note
    entry.version += 1
    _history(
        session,
        entry,
        "declared",
        "rejected",
        reason=payload.note,
        actor_user_id=actor_user_id,
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="quantity.progress.reject",
        resource_type="quantity_progress_entry",
        resource_id=entry.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(entry.project_id)},
    )
    out = _entry_out(entry)
    session.commit()
    return out


def cancel_progress(
    session: Session,
    tenant_id: uuid.UUID,
    entry_id: uuid.UUID,
    payload: ProgressCancel,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ProgressEntryOut:
    entry = _get_entry(session, tenant_id, entry_id, for_update=True)
    if payload.version != entry.version:
        raise ConflictError(
            "Progress entry has been modified by another request",
            code="quantity_version_conflict",
        )
    if entry.status != "declared":
        raise ConflictError(
            "Only declared entries can be cancelled", code="quantity_status_conflict"
        )
    if entry.submitted_by_user_id != actor_user_id:
        raise ValidationError(
            "Only the submitter can cancel a progress entry",
            code="quantity_cancel_forbidden",
        )
    entry.status = "cancelled"
    entry.cancelled_at = datetime.now(UTC)
    entry.version += 1
    _history(
        session,
        entry,
        "declared",
        "cancelled",
        reason=payload.reason,
        actor_user_id=actor_user_id,
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="quantity.progress.cancel",
        resource_type="quantity_progress_entry",
        resource_id=entry.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=payload.reason,
        metadata={"project_id": str(entry.project_id)},
    )
    out = _entry_out(entry)
    session.commit()
    return out


def list_progress_history(
    session: Session, tenant_id: uuid.UUID, entry_id: uuid.UUID
) -> list[ProgressHistoryOut]:
    _get_entry(session, tenant_id, entry_id)
    rows = session.execute(
        select(QuantityProgressHistory)
        .where(
            QuantityProgressHistory.tenant_id == tenant_id,
            QuantityProgressHistory.entry_id == entry_id,
        )
        .order_by(QuantityProgressHistory.created_at)
    ).scalars().all()
    return [
        ProgressHistoryOut(
            id=row.id,
            entry_id=row.entry_id,
            from_status=row.from_status,
            to_status=row.to_status,
            reason=row.reason,
            actor_user_id=row.actor_user_id,
            created_at=row.created_at,
        )
        for row in rows
    ]


def link_task(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    quantity_id: uuid.UUID,
    task_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> TaskQuantityLinkOut:
    _get_item(session, tenant_id, project_id, quantity_id)
    task = session.execute(
        select(ProjectTask.id).where(
            ProjectTask.tenant_id == tenant_id,
            ProjectTask.project_id == project_id,
            ProjectTask.id == task_id,
        )
    ).scalar_one_or_none()
    if task is None:
        raise ValidationError("Task not found in this project", code="task_project_mismatch")
    link = TaskQuantityLink(
        tenant_id=tenant_id,
        project_id=project_id,
        task_id=task_id,
        quantity_id=quantity_id,
        created_by_user_id=actor_user_id,
    )
    session.add(link)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "Task is already linked to this quantity", code="task_quantity_exists"
        ) from exc
    record_audit(
        session,
        tenant_id=tenant_id,
        action="quantity.task.link",
        resource_type="task_quantity_link",
        resource_id=link.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "task_id": str(task_id)},
    )
    out = TaskQuantityLinkOut(
        id=link.id, task_id=link.task_id, quantity_id=link.quantity_id, created_at=link.created_at
    )
    session.commit()
    return out


def list_task_links(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, quantity_id: uuid.UUID
) -> list[TaskQuantityLinkOut]:
    _get_item(session, tenant_id, project_id, quantity_id)
    rows = session.execute(
        select(TaskQuantityLink).where(
            TaskQuantityLink.tenant_id == tenant_id,
            TaskQuantityLink.quantity_id == quantity_id,
        )
    ).scalars().all()
    return [
        TaskQuantityLinkOut(
            id=row.id, task_id=row.task_id, quantity_id=row.quantity_id, created_at=row.created_at
        )
        for row in rows
    ]


def unlink_task(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    quantity_id: uuid.UUID,
    task_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> None:
    link = session.execute(
        select(TaskQuantityLink).where(
            TaskQuantityLink.tenant_id == tenant_id,
            TaskQuantityLink.project_id == project_id,
            TaskQuantityLink.quantity_id == quantity_id,
            TaskQuantityLink.task_id == task_id,
        )
    ).scalar_one_or_none()
    if link is None:
        raise NotFoundError("Task-quantity link not found")
    session.delete(link)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="quantity.task.unlink",
        resource_type="task_quantity_link",
        resource_id=link.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "task_id": str(task_id)},
    )
    session.commit()
