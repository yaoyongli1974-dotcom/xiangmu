"""Commissioning service: plan, execute, retest and project acceptance.

Design rules enforced here (see docs/releases/v0.6.0/DOMAIN_DESIGN.md):

* A commissioning task targets exactly one project object (system, point or
  equipment) and is always created in the ``planned`` state.
* Execution is the only transition out of ``planned``. The task-level result is
  derived from the check items (or supplied explicitly when there are none) and
  is written **together with** an append-only history row and the audit event in
  one transaction.
* A ``fail`` outcome always carries an ``issue_id``: either a quality issue that
  already exists in the same project, or one registered in the same transaction.
* Results are immutable: a retest creates a *new* task that points at the issue
  produced by the earlier failure. Nothing rewrites an earlier result.
* Acceptance never follows automatically from task completion or quantity
  approval — it verifies its own preconditions on submit and again on decision.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit_context import current_audit_context
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.pagination import Page, PageParams, build_page
from app.modules.audit.service import record_audit
from app.modules.commissioning.models import (
    Acceptance,
    CommissioningHistory,
    CommissioningItem,
    CommissioningTask,
)
from app.modules.commissioning.schemas import (
    AcceptanceCreate,
    AcceptanceDecision,
    AcceptanceOut,
    AcceptancePreconditionFailure,
    AcceptanceUpdate,
    CommissioningCancel,
    CommissioningExecute,
    CommissioningHistoryOut,
    CommissioningItemOut,
    CommissioningRetestCreate,
    CommissioningSystemCount,
    CommissioningTaskCreate,
    CommissioningTaskOut,
    CommissioningTaskUpdate,
    ProjectComplianceOut,
)
from app.modules.engineering.models import EngineeringSystem
from app.modules.equipment.models import (
    ConstructionRecord,
    Equipment,
    EquipmentPointBinding,
    LocationPoint,
)
from app.modules.issues import service as issues_service
from app.modules.issues.models import ProjectIssue
from app.modules.issues.schemas import IssueCreate
from app.modules.project.models import Project
from app.modules.tasks.models import ProjectTask
from app.modules.wbs.models import WBSNode

#: Statuses that mark a point as verified by testing.
POINT_TESTED = frozenset({"tested"})
#: Statuses that mark a device as installed and ready for acceptance.
EQUIPMENT_READY = frozenset({"installed", "accepted"})
#: Issue statuses that are still "open" for acceptance purposes.
ISSUE_BLOCKING = frozenset(
    {
        "open",
        "assigned",
        "rectifying",
        "submitted_for_reinspection",
        "rejected",
        "in_progress",
        "resolved",
    }
)
#: Commissioning states that block acceptance (unfinished or failed tests).
TEST_BLOCKING = frozenset({"planned", "executed", "failed", "blocked"})


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


def _ensure_project(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> Project:
    project = session.execute(
        select(Project).where(
            Project.tenant_id == tenant_id,
            Project.id == project_id,
            Project.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if project is None:
        raise NotFoundError("Project not found")
    return project


def _require_in_project(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    model: Any,
    value: uuid.UUID | None,
    field: str,
    *,
    allow_archived: bool = True,
) -> uuid.UUID | None:
    """Validate that ``value`` (when set) exists inside this tenant + project.

    Composite ownership is checked in SQL (not only by the API filter) so a
    cross-project or cross-tenant id can never be stored, even if the caller
    bypasses the list endpoints.
    """
    if value is None:
        return None
    stmt = select(model.id).where(
        model.tenant_id == tenant_id,
        model.project_id == project_id,
        model.id == value,
    )
    if not allow_archived and hasattr(model, "deleted_at"):
        stmt = stmt.where(model.deleted_at.is_(None))
    found = session.execute(stmt).scalar_one_or_none()
    if found is None:
        raise ValidationError(
            f"{field} not found in this project",
            code="commissioning_object_mismatch",
            details={"field": field, "value": str(value)},
        )
    return value


def _target_columns(payload: object) -> tuple[uuid.UUID | None, uuid.UUID | None, uuid.UUID | None]:
    return (
        getattr(payload, "system_id", None),
        getattr(payload, "point_id", None),
        getattr(payload, "equipment_id", None),
    )


def _item_out(item: CommissioningItem) -> CommissioningItemOut:
    return CommissioningItemOut(
        id=item.id,
        tenant_id=item.tenant_id,
        project_id=item.project_id,
        task_id=item.task_id,
        seq=item.seq,
        name=item.name,
        required=item.required,
        result=item.result,
        executed_at=item.executed_at,
        note=item.note,
    )


def _items_for(
    session: Session, tenant_id: uuid.UUID, task_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[CommissioningItem]]:
    if not task_ids:
        return {}
    rows = session.execute(
        select(CommissioningItem)
        .where(
            CommissioningItem.tenant_id == tenant_id,
            CommissioningItem.task_id.in_(task_ids),
        )
        .order_by(CommissioningItem.seq)
    ).scalars().all()
    grouped: dict[uuid.UUID, list[CommissioningItem]] = {}
    for row in rows:
        grouped.setdefault(row.task_id, []).append(row)
    return grouped


def _task_out(task: CommissioningTask, items: list[CommissioningItem]) -> CommissioningTaskOut:
    return CommissioningTaskOut(
        id=task.id,
        tenant_id=task.tenant_id,
        project_id=task.project_id,
        system_id=task.system_id,
        point_id=task.point_id,
        equipment_id=task.equipment_id,
        wbs_node_id=task.wbs_node_id,
        construction_task_id=task.construction_task_id,
        task_code=task.task_code,
        name=task.name,
        description=task.description,
        planned_date=task.planned_date,
        executed_by_user_id=task.executed_by_user_id,
        executed_at=task.executed_at,
        status=task.status,
        result=task.result,
        issue_id=task.issue_id,
        result_note=task.result_note,
        version=task.version,
        created_by_user_id=task.created_by_user_id,
        created_at=task.created_at,
        updated_at=task.updated_at,
        items=[_item_out(item) for item in items],
    )


def _history_out(row: CommissioningHistory) -> CommissioningHistoryOut:
    return CommissioningHistoryOut(
        id=row.id,
        task_id=row.task_id,
        from_status=row.from_status,
        to_status=row.to_status,
        from_result=row.from_result,
        to_result=row.to_result,
        reason=row.reason,
        actor_user_id=row.actor_user_id,
        request_id=row.request_id,
        created_at=row.created_at,
    )


def _get_task_for_update(
    session: Session, tenant_id: uuid.UUID, task_id: uuid.UUID
) -> CommissioningTask:
    task = session.execute(
        select(CommissioningTask)
        .where(CommissioningTask.tenant_id == tenant_id, CommissioningTask.id == task_id)
        .with_for_update()
    ).scalar_one_or_none()
    if task is None:
        raise NotFoundError("Commissioning task not found")
    return task


def _record_history(
    session: Session,
    task: CommissioningTask,
    *,
    to_status: str,
    to_result: str | None,
    reason: str | None,
    actor_user_id: uuid.UUID | None,
) -> None:
    session.add(
        CommissioningHistory(
            tenant_id=task.tenant_id,
            project_id=task.project_id,
            task_id=task.id,
            from_status=task.status,
            to_status=to_status,
            from_result=task.result,
            to_result=to_result,
            reason=reason,
            actor_user_id=actor_user_id,
            request_id=current_audit_context().request_id,
        )
    )


def _derive_result(
    explicit: str | None, results: list[str]
) -> str:
    """Combine check-item outcomes into one decisive task-level result."""
    if not results:
        # No check items: the caller supplied the result explicitly.
        assert explicit is not None
        return explicit
    if "fail" in results:
        derived = "fail"
    elif "blocked" in results:
        derived = "blocked"
    elif "pass" in results:
        derived = "pass"
    else:
        raise ValidationError(
            "Every check item is not_applicable; there is nothing to conclude",
            code="commissioning_no_applicable_item",
        )
    if explicit is not None and explicit != derived:
        raise ValidationError(
            "Supplied result contradicts the check items",
            code="commissioning_result_mismatch",
            details={"supplied": explicit, "derived": derived},
        )
    return derived


def _link_issue(
    session: Session,
    task: CommissioningTask,
    issue_input: object,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> uuid.UUID:
    """Attach an existing quality issue, or register a new one, atomically."""
    issue_id = getattr(issue_input, "issue_id", None)
    if issue_id is not None:
        issue = session.execute(
            select(ProjectIssue)
            .where(
                ProjectIssue.tenant_id == task.tenant_id,
                ProjectIssue.project_id == task.project_id,
                ProjectIssue.id == issue_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if issue is None:
            raise ValidationError(
                "Issue not found in this project",
                code="commissioning_issue_mismatch",
                details={"issue_id": str(issue_id)},
            )
        if issue.status == "closed":
            raise ConflictError(
                "A closed issue cannot be reused for a new failure",
                code="issue_closed_immutable",
            )
        return issue.id

    code = getattr(issue_input, "issue_code", None)
    title = getattr(issue_input, "issue_title", None)
    if not code or not title:
        raise ValidationError(
            "A failing result needs issue_id or (issue_code + issue_title)",
            code="commissioning_failure_requires_issue",
        )
    payload = IssueCreate(
        code=code,
        title=title,
        description=getattr(issue_input, "issue_description", None)
        or f"Commissioning failure on task {task.task_code}",
        kind="issue",
        issue_type="equipment",
        severity=getattr(issue_input, "severity", "medium"),
        rectification_deadline=getattr(issue_input, "rectification_deadline", None),
        discovered_at=datetime.now(UTC),
    )
    issue = issues_service.insert_issue_row(
        session,
        task.tenant_id,
        task.project_id,
        payload,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
    )
    return issue.id


# --------------------------------------------------------------------------
# commissioning tasks
# --------------------------------------------------------------------------


def list_tasks(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    status: str | None = None,
    system_id: uuid.UUID | None = None,
    point_id: uuid.UUID | None = None,
    equipment_id: uuid.UUID | None = None,
    offset: int,
    limit: int,
) -> tuple[list[CommissioningTaskOut], int]:
    _ensure_project(session, tenant_id, project_id)
    stmt = select(CommissioningTask).where(
        CommissioningTask.tenant_id == tenant_id,
        CommissioningTask.project_id == project_id,
    )
    if status:
        stmt = stmt.where(CommissioningTask.status == status)
    if system_id is not None:
        stmt = stmt.where(CommissioningTask.system_id == system_id)
    if point_id is not None:
        stmt = stmt.where(CommissioningTask.point_id == point_id)
    if equipment_id is not None:
        stmt = stmt.where(CommissioningTask.equipment_id == equipment_id)
    total = session.execute(
        select(func.count()).select_from(stmt.subquery())
    ).scalar_one()
    rows = (
        session.execute(
            stmt.order_by(CommissioningTask.created_at.desc()).offset(offset).limit(limit)
        )
        .scalars()
        .all()
    )
    items_by_task = _items_for(session, tenant_id, [row.id for row in rows])
    return (
        [_task_out(row, items_by_task.get(row.id, [])) for row in rows],
        total,
    )


def get_task(
    session: Session, tenant_id: uuid.UUID, task_id: uuid.UUID
) -> CommissioningTaskOut:
    task = session.execute(
        select(CommissioningTask).where(
            CommissioningTask.tenant_id == tenant_id,
            CommissioningTask.id == task_id,
        )
    ).scalar_one_or_none()
    if task is None:
        raise NotFoundError("Commissioning task not found")
    items = _items_for(session, tenant_id, [task.id]).get(task.id, [])
    return _task_out(task, items)


def create_task(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: CommissioningTaskCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> CommissioningTaskOut:
    _ensure_project(session, tenant_id, project_id)
    system_id, point_id, equipment_id = _target_columns(payload)
    _require_in_project(
        session, tenant_id, project_id, EngineeringSystem, system_id, "system_id",
        allow_archived=False,
    )
    _require_in_project(session, tenant_id, project_id, LocationPoint, point_id, "point_id")
    _require_in_project(session, tenant_id, project_id, Equipment, equipment_id, "equipment_id")
    _require_in_project(
        session, tenant_id, project_id, WBSNode, payload.wbs_node_id, "wbs_node_id"
    )
    _require_in_project(
        session, tenant_id, project_id, ProjectTask, payload.construction_task_id,
        "construction_task_id",
    )

    task = CommissioningTask(
        tenant_id=tenant_id,
        project_id=project_id,
        system_id=system_id,
        point_id=point_id,
        equipment_id=equipment_id,
        wbs_node_id=payload.wbs_node_id,
        construction_task_id=payload.construction_task_id,
        task_code=payload.task_code,
        name=payload.name,
        description=payload.description,
        planned_date=payload.planned_date,
        status="planned",
        created_by_user_id=actor_user_id,
    )
    session.add(task)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "Commissioning task code already exists in this project",
            code="commissioning_code_exists",
        ) from exc

    for seq, item in enumerate(payload.items, start=1):
        session.add(
            CommissioningItem(
                tenant_id=tenant_id,
                project_id=project_id,
                task_id=task.id,
                seq=seq,
                name=item.name,
                required=item.required,
                note=item.note,
            )
        )
    _record_history(
        session, task, to_status="planned", to_result=None,
        reason="task created", actor_user_id=actor_user_id,
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="commissioning.task.create",
        resource_type="commissioning_task",
        resource_id=task.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "project_id": str(project_id),
            "task_code": payload.task_code,
            "items": len(payload.items),
        },
    )
    session.flush()
    out = _task_out(task, _items_for(session, tenant_id, [task.id]).get(task.id, []))
    session.commit()
    return out


def update_task(
    session: Session,
    tenant_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: CommissioningTaskUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> CommissioningTaskOut:
    task = _get_task_for_update(session, tenant_id, task_id)
    if payload.version != task.version:
        raise ConflictError(
            "Commissioning task has been modified by another request",
            code="commissioning_version_conflict",
        )
    if task.status != "planned":
        raise ConflictError(
            f"Only a planned task can be edited (current: {task.status})",
            code="commissioning_task_not_editable",
        )
    if (
        payload.system_id is not None
        or payload.point_id is not None
        or payload.equipment_id is not None
    ):
        # Re-targeting must still land on at least one object of this project.
        system_id = payload.system_id if payload.system_id is not None else task.system_id
        point_id = payload.point_id if payload.point_id is not None else task.point_id
        equipment_id = (
            payload.equipment_id if payload.equipment_id is not None else task.equipment_id
        )
        targets = [t for t in (system_id, point_id, equipment_id) if t is not None]
        if not targets:
            raise ValidationError(
                "a commissioning task must reference at least one of "
                "system_id, point_id or equipment_id",
                code="commissioning_object_required",
            )
        _require_in_project(
            session, tenant_id, task.project_id, EngineeringSystem, system_id, "system_id",
            allow_archived=False,
        )
        _require_in_project(
            session, tenant_id, task.project_id, LocationPoint, point_id, "point_id"
        )
        _require_in_project(
            session, tenant_id, task.project_id, Equipment, equipment_id, "equipment_id"
        )
        task.system_id, task.point_id, task.equipment_id = system_id, point_id, equipment_id
    _require_in_project(
        session, tenant_id, task.project_id, WBSNode, payload.wbs_node_id, "wbs_node_id"
    )
    _require_in_project(
        session, tenant_id, task.project_id, ProjectTask, payload.construction_task_id,
        "construction_task_id",
    )
    if payload.name is not None:
        task.name = payload.name
    if payload.description is not None:
        task.description = payload.description
    if "wbs_node_id" in payload.model_fields_set:
        task.wbs_node_id = payload.wbs_node_id
    if "construction_task_id" in payload.model_fields_set:
        task.construction_task_id = payload.construction_task_id
    if payload.planned_date is not None or "planned_date" in payload.model_fields_set:
        task.planned_date = payload.planned_date
    task.version += 1
    task.updated_by_user_id = actor_user_id
    task.updated_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="commissioning.task.update",
        resource_type="commissioning_task",
        resource_id=task.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"task_code": task.task_code, "version": task.version},
    )
    session.flush()
    out = _task_out(task, _items_for(session, tenant_id, [task.id]).get(task.id, []))
    session.commit()
    return out


def execute_task(
    session: Session,
    tenant_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: CommissioningExecute,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> CommissioningTaskOut:
    """Execute a planned task: results, history and audit in one transaction."""
    task = _get_task_for_update(session, tenant_id, task_id)
    if task.status != "planned":
        raise ConflictError(
            f"Only a planned task can be executed (current: {task.status})",
            code="commissioning_invalid_transition",
            details={"from": task.status, "to": "executed"},
        )

    rows = session.execute(
        select(CommissioningItem)
        .where(
            CommissioningItem.tenant_id == tenant_id,
            CommissioningItem.task_id == task.id,
        )
        .with_for_update()
        .order_by(CommissioningItem.seq)
    ).scalars().all()
    by_id = {row.id: row for row in rows}

    seen: set[uuid.UUID] = set()
    results: list[str] = []
    now = datetime.now(UTC)
    for entry in payload.items:
        item = by_id.get(entry.item_id)
        if item is None:
            raise ValidationError(
                "Check item does not belong to this commissioning task",
                code="commissioning_item_mismatch",
                details={"item_id": str(entry.item_id)},
            )
        if entry.item_id in seen:
            raise ValidationError(
                "Duplicate check item result in one submission",
                code="commissioning_duplicate_item",
                details={"item_id": str(entry.item_id)},
            )
        seen.add(entry.item_id)
        item.result = entry.result
        item.note = entry.note
        item.executed_at = now
        results.append(entry.result)

    missing = [row.name for row in rows if row.required and row.result is None]
    if missing:
        raise ValidationError(
            "Required check items have no result",
            code="commissioning_required_item_missing",
            details={"items": missing},
        )

    derived = _derive_result(payload.result, results)
    issue_id: uuid.UUID | None = None
    if derived == "fail":
        if payload.issue is None:
            raise ValidationError(
                "A failing result must reference or register a quality issue",
                code="commissioning_failure_requires_issue",
            )
        issue_id = _link_issue(
            session, task, payload.issue,
            actor_user_id=actor_user_id, actor_membership_id=actor_membership_id,
        )

    new_status = {"pass": "passed", "fail": "failed", "blocked": "blocked"}[derived]
    _record_history(
        session, task, to_status=new_status, to_result=derived,
        reason=payload.result_note, actor_user_id=actor_user_id,
    )
    task.status = new_status
    task.result = derived
    task.issue_id = issue_id
    task.result_note = payload.result_note
    task.executed_by_user_id = actor_user_id
    task.executed_at = now
    task.version += 1
    task.updated_by_user_id = actor_user_id
    task.updated_at = now
    record_audit(
        session,
        tenant_id=tenant_id,
        action="commissioning.task.execute",
        resource_type="commissioning_task",
        resource_id=task.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=payload.result_note,
        metadata={
            "task_code": task.task_code,
            "result": derived,
            "issue_id": str(issue_id) if issue_id else None,
            "items": len(rows),
        },
    )
    session.flush()
    out = _task_out(task, _items_for(session, tenant_id, [task.id]).get(task.id, []))
    session.commit()
    return out


def cancel_task(
    session: Session,
    tenant_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: CommissioningCancel,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> CommissioningTaskOut:
    task = _get_task_for_update(session, tenant_id, task_id)
    if task.status not in {"planned", "blocked"}:
        raise ConflictError(
            f"Only a planned or blocked task can be cancelled (current: {task.status})",
            code="commissioning_invalid_transition",
            details={"from": task.status, "to": "cancelled"},
        )
    _record_history(
        session, task, to_status="cancelled", to_result=None,
        reason=payload.reason, actor_user_id=actor_user_id,
    )
    task.status = "cancelled"
    task.result = None
    task.version += 1
    task.updated_by_user_id = actor_user_id
    task.updated_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="commissioning.task.cancel",
        resource_type="commissioning_task",
        resource_id=task.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=payload.reason,
        metadata={"task_code": task.task_code},
    )
    session.flush()
    out = _task_out(task, _items_for(session, tenant_id, [task.id]).get(task.id, []))
    session.commit()
    return out


def create_retest(
    session: Session,
    tenant_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: CommissioningRetestCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> CommissioningTaskOut:
    """Register the follow-up test for a failed/blocked task.

    The original row keeps its result and its issue link — a retest never
    rewrites history, it adds a new task that shares the same issue so the
    rectification → retest chain stays traceable.
    """
    original = _get_task_for_update(session, tenant_id, task_id)
    if original.status not in {"failed", "blocked"}:
        raise ConflictError(
            f"Only a failed or blocked task can be retested (current: {original.status})",
            code="commissioning_invalid_transition",
            details={"from": original.status, "to": "retest"},
        )
    retest = CommissioningTask(
        tenant_id=tenant_id,
        project_id=original.project_id,
        system_id=original.system_id,
        point_id=original.point_id,
        equipment_id=original.equipment_id,
        wbs_node_id=original.wbs_node_id,
        construction_task_id=original.construction_task_id,
        task_code=payload.task_code,
        name=payload.name or f"Retest: {original.name}",
        description=f"Retest of {original.task_code}: {payload.reason}",
        planned_date=payload.planned_date,
        status="planned",
        issue_id=original.issue_id,
        created_by_user_id=actor_user_id,
    )
    session.add(retest)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "Commissioning task code already exists in this project",
            code="commissioning_code_exists",
        ) from exc

    # Copy the check items so the retest covers the same scope.
    for row in session.execute(
        select(CommissioningItem)
        .where(
            CommissioningItem.tenant_id == tenant_id,
            CommissioningItem.task_id == original.id,
        )
        .order_by(CommissioningItem.seq)
    ).scalars().all():
        session.add(
            CommissioningItem(
                tenant_id=tenant_id,
                project_id=original.project_id,
                task_id=retest.id,
                seq=row.seq,
                name=row.name,
                required=row.required,
                note=row.note,
            )
        )
    _record_history(
        session, retest, to_status="planned", to_result=None,
        reason=f"retest of {original.task_code}: {payload.reason}",
        actor_user_id=actor_user_id,
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="commissioning.task.retest",
        resource_type="commissioning_task",
        resource_id=retest.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=payload.reason,
        metadata={
            "retest_of": str(original.id),
            "retest_of_code": original.task_code,
            "issue_id": str(original.issue_id) if original.issue_id else None,
        },
    )
    session.flush()
    out = _task_out(retest, _items_for(session, tenant_id, [retest.id]).get(retest.id, []))
    session.commit()
    return out


def list_history(
    session: Session, tenant_id: uuid.UUID, task_id: uuid.UUID
) -> list[CommissioningHistoryOut]:
    task = session.execute(
        select(CommissioningTask).where(
            CommissioningTask.tenant_id == tenant_id,
            CommissioningTask.id == task_id,
        )
    ).scalar_one_or_none()
    if task is None:
        raise NotFoundError("Commissioning task not found")
    rows = session.execute(
        select(CommissioningHistory)
        .where(
            CommissioningHistory.tenant_id == tenant_id,
            CommissioningHistory.task_id == task_id,
        )
        .order_by(CommissioningHistory.created_at)
    ).scalars().all()
    return [_history_out(row) for row in rows]


# --------------------------------------------------------------------------
# project fulfilment summary
# --------------------------------------------------------------------------


def _count(session: Session, stmt: Select[Any]) -> int:
    return int(session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())


def project_compliance(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> ProjectComplianceOut:
    """Independent per-domain counters for the professional fulfilment view.

    Every ratio states its own numerator/denominator; none of them is derived
    from another domain's progress (a passed test never counts as a passed
    acceptance, and task progress never counts as quantity completion).
    """
    _ensure_project(session, tenant_id, project_id)

    def point_stmt(statuses: tuple[str, ...] | None = None) -> Select[Any]:
        stmt = select(LocationPoint.id).where(
            LocationPoint.tenant_id == tenant_id,
            LocationPoint.project_id == project_id,
        )
        if statuses is not None:
            stmt = stmt.where(LocationPoint.status.in_(statuses))
        return stmt

    def equip_stmt(statuses: tuple[str, ...] | None = None) -> Select[Any]:
        stmt = select(Equipment.id).where(
            Equipment.tenant_id == tenant_id,
            Equipment.project_id == project_id,
        )
        if statuses is not None:
            stmt = stmt.where(Equipment.status.in_(statuses))
        return stmt

    points_total = _count(session, point_stmt())
    points_tested = _count(session, point_stmt(("tested",)))
    points_failed = _count(
        session,
        select(LocationPoint.id).where(
            LocationPoint.tenant_id == tenant_id,
            LocationPoint.project_id == project_id,
            LocationPoint.id.in_(
                select(CommissioningTask.point_id).where(
                    CommissioningTask.tenant_id == tenant_id,
                    CommissioningTask.project_id == project_id,
                    CommissioningTask.status == "failed",
                    CommissioningTask.point_id.is_not(None),
                )
            ),
        ),
    )
    devices_total = _count(session, equip_stmt())
    devices_tested = _count(session, equip_stmt(("installed", "accepted")))
    devices_failed = _count(
        session,
        select(Equipment.id).where(
            Equipment.tenant_id == tenant_id,
            Equipment.project_id == project_id,
            Equipment.id.in_(
                select(CommissioningTask.equipment_id).where(
                    CommissioningTask.tenant_id == tenant_id,
                    CommissioningTask.project_id == project_id,
                    CommissioningTask.status == "failed",
                    CommissioningTask.equipment_id.is_not(None),
                )
            ),
        ),
    )

    records_total = _count(
        session,
        select(ConstructionRecord.id).where(
            ConstructionRecord.tenant_id == tenant_id,
            ConstructionRecord.project_id == project_id,
        ),
    )
    records_confirmed = _count(
        session,
        select(ConstructionRecord.id).where(
            ConstructionRecord.tenant_id == tenant_id,
            ConstructionRecord.project_id == project_id,
            ConstructionRecord.status.in_(("confirmed", "completed")),
        ),
    )

    tasks_total = _count(
        session,
        select(ProjectTask.id).where(
            ProjectTask.tenant_id == tenant_id, ProjectTask.project_id == project_id
        ),
    )
    tasks_completed = _count(
        session,
        select(ProjectTask.id).where(
            ProjectTask.tenant_id == tenant_id,
            ProjectTask.project_id == project_id,
            ProjectTask.status == "completed",
        ),
    )

    ct_total = _count(
        session,
        select(CommissioningTask.id).where(
            CommissioningTask.tenant_id == tenant_id,
            CommissioningTask.project_id == project_id,
        ),
    )
    ct_passed = _count(
        session,
        select(CommissioningTask.id).where(
            CommissioningTask.tenant_id == tenant_id,
            CommissioningTask.project_id == project_id,
            CommissioningTask.status == "passed",
        ),
    )
    ct_failed = _count(
        session,
        select(CommissioningTask.id).where(
            CommissioningTask.tenant_id == tenant_id,
            CommissioningTask.project_id == project_id,
            CommissioningTask.status == "failed",
        ),
    )
    ct_open = _count(
        session,
        select(CommissioningTask.id).where(
            CommissioningTask.tenant_id == tenant_id,
            CommissioningTask.project_id == project_id,
            CommissioningTask.status.in_(("planned", "executed", "blocked")),
        ),
    )

    issues_total = _count(
        session,
        select(ProjectIssue.id).where(
            ProjectIssue.tenant_id == tenant_id, ProjectIssue.project_id == project_id
        ),
    )
    issues_closed = _count(
        session,
        select(ProjectIssue.id).where(
            ProjectIssue.tenant_id == tenant_id,
            ProjectIssue.project_id == project_id,
            ProjectIssue.status == "closed",
        ),
    )
    issues_open = issues_total - issues_closed

    acc_total = _count(
        session,
        select(Acceptance.id).where(
            Acceptance.tenant_id == tenant_id, Acceptance.project_id == project_id
        ),
    )
    acc_passed = _count(
        session,
        select(Acceptance.id).where(
            Acceptance.tenant_id == tenant_id,
            Acceptance.project_id == project_id,
            Acceptance.status == "accepted",
        ),
    )

    systems_rows = session.execute(
        select(EngineeringSystem)
        .where(
            EngineeringSystem.tenant_id == tenant_id,
            EngineeringSystem.project_id == project_id,
            EngineeringSystem.deleted_at.is_(None),
        )
        .order_by(EngineeringSystem.path)
    ).scalars().all()

    systems: list[CommissioningSystemCount] = []
    for system in systems_rows:
        point_ids = select(LocationPoint.id).where(
            LocationPoint.tenant_id == tenant_id,
            LocationPoint.project_id == project_id,
            LocationPoint.system_id == system.id,
        )
        equip_ids = select(Equipment.id).where(
            Equipment.tenant_id == tenant_id,
            Equipment.project_id == project_id,
            Equipment.system_id == system.id,
        )
        pt_total = _count(session, point_ids)
        pt_tested = _count(
            session,
            select(LocationPoint.id).where(
                LocationPoint.tenant_id == tenant_id,
                LocationPoint.project_id == project_id,
                LocationPoint.system_id == system.id,
                LocationPoint.status.in_(POINT_TESTED),
            ),
        )
        pt_failed = _count(
            session,
            select(LocationPoint.id).where(
                LocationPoint.tenant_id == tenant_id,
                LocationPoint.project_id == project_id,
                LocationPoint.system_id == system.id,
                LocationPoint.id.in_(
                    select(CommissioningTask.point_id).where(
                        CommissioningTask.tenant_id == tenant_id,
                        CommissioningTask.project_id == project_id,
                        CommissioningTask.status == "failed",
                    )
                ),
            ),
        )
        dv_total = _count(session, equip_ids)
        dv_tested = _count(
            session,
            select(Equipment.id).where(
                Equipment.tenant_id == tenant_id,
                Equipment.project_id == project_id,
                Equipment.system_id == system.id,
                Equipment.status.in_(EQUIPMENT_READY),
            ),
        )
        dv_failed = _count(
            session,
            select(Equipment.id).where(
                Equipment.tenant_id == tenant_id,
                Equipment.project_id == project_id,
                Equipment.system_id == system.id,
                Equipment.id.in_(
                    select(CommissioningTask.equipment_id).where(
                        CommissioningTask.tenant_id == tenant_id,
                        CommissioningTask.project_id == project_id,
                        CommissioningTask.status == "failed",
                    )
                ),
            ),
        )
        task_total = _count(
            session,
            select(CommissioningTask.id).where(
                CommissioningTask.tenant_id == tenant_id,
                CommissioningTask.project_id == project_id,
                CommissioningTask.system_id == system.id,
            ),
        )
        task_passed = _count(
            session,
            select(CommissioningTask.id).where(
                CommissioningTask.tenant_id == tenant_id,
                CommissioningTask.project_id == project_id,
                CommissioningTask.system_id == system.id,
                CommissioningTask.status == "passed",
            ),
        )
        task_failed = _count(
            session,
            select(CommissioningTask.id).where(
                CommissioningTask.tenant_id == tenant_id,
                CommissioningTask.project_id == project_id,
                CommissioningTask.system_id == system.id,
                CommissioningTask.status == "failed",
            ),
        )
        task_open = _count(
            session,
            select(CommissioningTask.id).where(
                CommissioningTask.tenant_id == tenant_id,
                CommissioningTask.project_id == project_id,
                CommissioningTask.system_id == system.id,
                CommissioningTask.status.in_(("planned", "executed", "blocked")),
            ),
        )
        issue_open = _count(
            session,
            select(ProjectIssue.id).where(
                ProjectIssue.tenant_id == tenant_id,
                ProjectIssue.project_id == project_id,
                ProjectIssue.system_id == system.id,
                ProjectIssue.status.in_(tuple(ISSUE_BLOCKING)),
            ),
        )
        systems.append(
            CommissioningSystemCount(
                system_id=system.id,
                system_code=system.code,
                system_name=system.name,
                points_total=pt_total,
                points_tested=pt_tested,
                points_failed=pt_failed,
                points_pending=pt_total - pt_tested - pt_failed,
                devices_total=dv_total,
                devices_tested=dv_tested,
                devices_failed=dv_failed,
                tasks_total=task_total,
                tasks_passed=task_passed,
                tasks_failed=task_failed,
                tasks_open=task_open,
                issues_open=issue_open,
                tests_total=task_total,
                tests_passed=task_passed,
                tests_failed=task_failed,
                tests_blocked=task_open,
            )
        )

    def rate(numerator: int, denominator: int) -> float | None:
        if denominator == 0:
            return None
        return round(numerator / denominator, 4)

    return ProjectComplianceOut(
        project_id=project_id,
        generated_at=datetime.now(UTC),
        points_total=points_total,
        points_tested=points_tested,
        points_failed=points_failed,
        devices_total=devices_total,
        devices_tested=devices_tested,
        devices_failed=devices_failed,
        construction_records_total=records_total,
        construction_records_confirmed=records_confirmed,
        tasks_total=tasks_total,
        tasks_completed=tasks_completed,
        task_completion_rate=rate(tasks_completed, tasks_total),
        commissioning_tasks_total=ct_total,
        commissioning_tasks_passed=ct_passed,
        commissioning_tasks_failed=ct_failed,
        commissioning_tasks_open=ct_open,
        commissioning_test_pass_rate=rate(ct_passed, ct_total),
        issues_total=issues_total,
        issues_open=issues_open,
        issues_closed=issues_closed,
        issue_closure_rate=rate(issues_closed, issues_total),
        acceptances_total=acc_total,
        acceptances_passed=acc_passed,
        acceptance_pass_rate=rate(acc_passed, acc_total),
        systems=systems,
    )


# --------------------------------------------------------------------------
# acceptance
# --------------------------------------------------------------------------


def _acceptance_out(row: Acceptance) -> AcceptanceOut:
    return AcceptanceOut(
        id=row.id,
        tenant_id=row.tenant_id,
        project_id=row.project_id,
        acceptance_code=row.acceptance_code,
        name=row.name,
        system_id=row.system_id,
        point_id=row.point_id,
        equipment_id=row.equipment_id,
        wbs_node_id=row.wbs_node_id,
        scope_note=row.scope_note,
        status=row.status,
        conclusion=row.conclusion,
        reject_reason=row.reject_reason,
        acceptance_date=row.acceptance_date,
        submitted_by_user_id=row.submitted_by_user_id,
        submitted_at=row.submitted_at,
        decided_by_user_id=row.decided_by_user_id,
        decided_at=row.decided_at,
        version=row.version,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _blockers(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    system_id: uuid.UUID | None,
    point_id: uuid.UUID | None,
    equipment_id: uuid.UUID | None,
) -> list[AcceptancePreconditionFailure]:
    """Compute the preconditions that block an acceptance decision.

    A system acceptance requires every point of the system to be tested, every
    device to be installed/accepted, no failing or unfinished commissioning
    task, and no issue that is not closed. A point or device acceptance applies
    the same rules to that single object (plus the devices bound to the point).
    """
    failures: list[AcceptancePreconditionFailure] = []

    point_scope: Select[Any] = select(LocationPoint.id).where(
        LocationPoint.tenant_id == tenant_id,
        LocationPoint.project_id == project_id,
    )
    equip_scope: Select[Any] = select(Equipment.id).where(
        Equipment.tenant_id == tenant_id,
        Equipment.project_id == project_id,
    )
    if system_id is not None:
        point_scope = point_scope.where(LocationPoint.system_id == system_id)
        equip_scope = equip_scope.where(Equipment.system_id == system_id)
        object_type, object_ref = "system", system_id
    elif point_id is not None:
        point_scope = point_scope.where(LocationPoint.id == point_id)
        object_type, object_ref = "point", point_id
    else:
        assert equipment_id is not None
        equip_scope = equip_scope.where(Equipment.id == equipment_id)
        object_type, object_ref = "equipment", equipment_id

    bound_equip = select(EquipmentPointBinding.equipment_id).where(
        EquipmentPointBinding.tenant_id == tenant_id,
        EquipmentPointBinding.project_id == project_id,
        EquipmentPointBinding.status == "active",
    )

    if system_id is not None:
        untested = _count(
            session,
            select(LocationPoint.id)
            .where(
                LocationPoint.tenant_id == tenant_id,
                LocationPoint.project_id == project_id,
                LocationPoint.id.in_(point_scope),
            )
            .where(LocationPoint.status.not_in(POINT_TESTED)),
        )
        if untested:
            failures.append(
                AcceptancePreconditionFailure(
                    code="points_not_tested",
                    message=f"{untested} point(s) are not in the tested state",
                    object_type=object_type,
                    object_id=object_ref,
                )
            )
        not_ready = _count(
            session,
            select(Equipment.id)
            .where(
                Equipment.tenant_id == tenant_id,
                Equipment.project_id == project_id,
                Equipment.id.in_(equip_scope),
            )
            .where(Equipment.status.not_in(EQUIPMENT_READY)),
        )
        if not_ready:
            failures.append(
                AcceptancePreconditionFailure(
                    code="equipment_not_installed",
                    message=f"{not_ready} device(s) are not installed or accepted",
                    object_type=object_type,
                    object_id=object_ref,
                )
            )
    elif point_id is not None:
        status = session.execute(
            select(LocationPoint.status).where(
                LocationPoint.tenant_id == tenant_id,
                LocationPoint.project_id == project_id,
                LocationPoint.id == point_id,
            )
        ).scalar_one_or_none()
        if status is None:
            raise NotFoundError("Point not found")
        if status not in POINT_TESTED:
            failures.append(
                AcceptancePreconditionFailure(
                    code="point_not_tested",
                    message="The point is not in the tested state",
                    object_type="point",
                    object_id=point_id,
                )
            )
        bound_not_ready = _count(
            session,
            select(Equipment.id)
            .where(
                Equipment.tenant_id == tenant_id,
                Equipment.project_id == project_id,
                Equipment.id.in_(bound_equip.where(
                    EquipmentPointBinding.point_id == point_id
                )),
            )
            .where(Equipment.status.not_in(EQUIPMENT_READY)),
        )
        if bound_not_ready:
            failures.append(
                AcceptancePreconditionFailure(
                    code="equipment_not_installed",
                    message=f"{bound_not_ready} bound device(s) are not installed or accepted",
                    object_type="point",
                    object_id=point_id,
                )
            )
    else:
        assert equipment_id is not None
        status = session.execute(
            select(Equipment.status).where(
                Equipment.tenant_id == tenant_id,
                Equipment.project_id == project_id,
                Equipment.id == equipment_id,
            )
        ).scalar_one_or_none()
        if status is None:
            raise NotFoundError("Equipment not found")
        if status not in EQUIPMENT_READY:
            failures.append(
                AcceptancePreconditionFailure(
                    code="equipment_not_installed",
                    message="The device is not installed or accepted",
                    object_type="equipment",
                    object_id=equipment_id,
                )
            )

    # Outstanding quality issues on the scoped objects.
    issue_scope = select(ProjectIssue.id).where(
        ProjectIssue.tenant_id == tenant_id,
        ProjectIssue.project_id == project_id,
        ProjectIssue.status.in_(tuple(ISSUE_BLOCKING)),
    )
    if system_id is not None:
        issue_scope = issue_scope.where(
            (ProjectIssue.system_id == system_id)
            | (ProjectIssue.point_id.in_(point_scope))
            | (ProjectIssue.equipment_id.in_(equip_scope))
        )
    elif point_id is not None:
        issue_scope = issue_scope.where(
            (ProjectIssue.point_id == point_id)
            | (
                ProjectIssue.equipment_id.in_(
                    bound_equip.where(EquipmentPointBinding.point_id == point_id)
                )
            )
        )
    else:
        issue_scope = issue_scope.where(ProjectIssue.equipment_id == equipment_id)

    open_issues = _count(session, issue_scope)
    if open_issues:
        failures.append(
            AcceptancePreconditionFailure(
                code="issues_open",
                message=f"{open_issues} quality issue(s) are not closed yet",
                object_type=object_type,
                object_id=object_ref,
            )
        )

    # Unfinished tests always block. A *failed* test stops blocking only once
    # its issue has been closed — i.e. the rectification → retest chain has
    # been completed. The failed row itself is never rewritten.
    closed_issue_ids = select(ProjectIssue.id).where(
        ProjectIssue.tenant_id == tenant_id,
        ProjectIssue.project_id == project_id,
        ProjectIssue.status == "closed",
    )
    task_scope = select(CommissioningTask.id).where(
        CommissioningTask.tenant_id == tenant_id,
        CommissioningTask.project_id == project_id,
    ).where(
        CommissioningTask.status.in_(("planned", "executed", "blocked"))
        | (
            (CommissioningTask.status == "failed")
            & (
                CommissioningTask.issue_id.is_(None)
                | CommissioningTask.issue_id.not_in(closed_issue_ids)
            )
        )
    )
    if system_id is not None:
        task_scope = task_scope.where(
            (CommissioningTask.system_id == system_id)
            | (CommissioningTask.point_id.in_(point_scope))
            | (CommissioningTask.equipment_id.in_(equip_scope))
        )
    elif point_id is not None:
        task_scope = task_scope.where(CommissioningTask.point_id == point_id)
    else:
        task_scope = task_scope.where(CommissioningTask.equipment_id == equipment_id)

    blocking_tests = _count(session, task_scope)
    if blocking_tests:
        failures.append(
            AcceptancePreconditionFailure(
                code="tests_not_passed",
                message=f"{blocking_tests} commissioning task(s) are not passed yet",
                object_type=object_type,
                object_id=object_ref,
            )
        )
    return failures


def create_acceptance(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: AcceptanceCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> AcceptanceOut:
    _ensure_project(session, tenant_id, project_id)
    system_id, point_id, equipment_id = _target_columns(payload)
    _require_in_project(
        session, tenant_id, project_id, EngineeringSystem, system_id, "system_id",
        allow_archived=False,
    )
    _require_in_project(session, tenant_id, project_id, LocationPoint, point_id, "point_id")
    _require_in_project(session, tenant_id, project_id, Equipment, equipment_id, "equipment_id")
    _require_in_project(
        session, tenant_id, project_id, WBSNode, payload.wbs_node_id, "wbs_node_id"
    )
    row = Acceptance(
        tenant_id=tenant_id,
        project_id=project_id,
        acceptance_code=payload.acceptance_code,
        name=payload.name,
        system_id=system_id,
        point_id=point_id,
        equipment_id=equipment_id,
        wbs_node_id=payload.wbs_node_id,
        scope_note=payload.scope_note,
        acceptance_date=payload.acceptance_date,
        status="draft",
        created_by_user_id=actor_user_id,
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            "Acceptance code already exists in this project",
            code="acceptance_code_exists",
        ) from exc
    record_audit(
        session,
        tenant_id=tenant_id,
        action="acceptance.create",
        resource_type="acceptance",
        resource_id=row.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "code": payload.acceptance_code},
    )
    session.flush()
    out = _acceptance_out(row)
    session.commit()
    return out


def update_acceptance(
    session: Session,
    tenant_id: uuid.UUID,
    acceptance_id: uuid.UUID,
    payload: AcceptanceUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> AcceptanceOut:
    row = session.execute(
        select(Acceptance)
        .where(Acceptance.tenant_id == tenant_id, Acceptance.id == acceptance_id)
        .with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Acceptance not found")
    if payload.version != row.version:
        raise ConflictError(
            "Acceptance has been modified by another request",
            code="acceptance_version_conflict",
        )
    if row.status not in {"draft", "rejected"}:
        raise ConflictError(
            f"Only a draft or rejected acceptance can be edited (current: {row.status})",
            code="acceptance_not_editable",
        )
    if payload.name is not None:
        row.name = payload.name
    if payload.scope_note is not None:
        row.scope_note = payload.scope_note
    if "acceptance_date" in payload.model_fields_set:
        row.acceptance_date = payload.acceptance_date
    row.version += 1
    row.updated_by_user_id = actor_user_id
    row.updated_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="acceptance.update",
        resource_type="acceptance",
        resource_id=row.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"code": row.acceptance_code, "version": row.version},
    )
    session.flush()
    out = _acceptance_out(row)
    session.commit()
    return out


def submit_acceptance(
    session: Session,
    tenant_id: uuid.UUID,
    acceptance_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> AcceptanceOut:
    row = session.execute(
        select(Acceptance)
        .where(Acceptance.tenant_id == tenant_id, Acceptance.id == acceptance_id)
        .with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Acceptance not found")
    if row.status != "draft":
        raise ConflictError(
            f"Only a draft acceptance can be submitted (current: {row.status})",
            code="acceptance_status_conflict",
        )
    failures = _blockers(
        session,
        tenant_id,
        row.project_id,
        system_id=row.system_id,
        point_id=row.point_id,
        equipment_id=row.equipment_id,
    )
    if failures:
        raise ValidationError(
            "Acceptance preconditions are not met",
            code="acceptance_preconditions_unmet",
            details={"failures": [f.model_dump(mode="json") for f in failures]},
        )
    row.status = "submitted"
    row.submitted_by_user_id = actor_user_id
    row.submitted_at = datetime.now(UTC)
    row.version += 1
    row.updated_by_user_id = actor_user_id
    row.updated_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="acceptance.submit",
        resource_type="acceptance",
        resource_id=row.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"code": row.acceptance_code},
    )
    session.flush()
    out = _acceptance_out(row)
    session.commit()
    return out


def decide_acceptance(
    session: Session,
    tenant_id: uuid.UUID,
    acceptance_id: uuid.UUID,
    payload: AcceptanceDecision,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> AcceptanceOut:
    row = session.execute(
        select(Acceptance)
        .where(Acceptance.tenant_id == tenant_id, Acceptance.id == acceptance_id)
        .with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Acceptance not found")
    if payload.version != row.version:
        raise ConflictError(
            "Acceptance has been modified by another request",
            code="acceptance_version_conflict",
        )
    if row.status != "submitted":
        raise ConflictError(
            f"Only a submitted acceptance can be decided (current: {row.status})",
            code="acceptance_status_conflict",
        )
    if row.submitted_by_user_id == actor_user_id:
        # Same separation-of-duties rule as quality reinspection: the person who
        # submits an acceptance cannot be the one who signs it off.
        raise ValidationError(
            "The submitter cannot decide their own acceptance",
            code="acceptance_self_review_forbidden",
        )
    now = datetime.now(UTC)
    if payload.decision == "accepted":
        # Re-verify: conditions may have regressed since the submission.
        failures = _blockers(
            session,
            tenant_id,
            row.project_id,
            system_id=row.system_id,
            point_id=row.point_id,
            equipment_id=row.equipment_id,
        )
        if failures:
            raise ValidationError(
                "Acceptance preconditions are not met",
                code="acceptance_preconditions_unmet",
                details={"failures": [f.model_dump(mode="json") for f in failures]},
            )
        row.status = "accepted"
        row.conclusion = payload.conclusion
        row.reject_reason = None
        action = "acceptance.accept"
        reason = payload.conclusion
    else:
        row.status = "rejected"
        row.reject_reason = payload.reject_reason
        row.conclusion = payload.conclusion
        action = "acceptance.reject"
        reason = payload.reject_reason
    row.decided_by_user_id = actor_user_id
    row.decided_at = now
    row.acceptance_date = row.acceptance_date or date.today()
    row.version += 1
    row.updated_by_user_id = actor_user_id
    row.updated_at = now
    record_audit(
        session,
        tenant_id=tenant_id,
        action=action,
        resource_type="acceptance",
        resource_id=row.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        reason=reason,
        metadata={"code": row.acceptance_code, "status": row.status},
    )
    session.flush()
    out = _acceptance_out(row)
    session.commit()
    return out


def list_acceptances(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    status: str | None = None,
    system_id: uuid.UUID | None = None,
    offset: int,
    limit: int,
) -> tuple[list[AcceptanceOut], int]:
    _ensure_project(session, tenant_id, project_id)
    stmt = select(Acceptance).where(
        Acceptance.tenant_id == tenant_id,
        Acceptance.project_id == project_id,
    )
    if status:
        stmt = stmt.where(Acceptance.status == status)
    if system_id is not None:
        stmt = stmt.where(Acceptance.system_id == system_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = (
        session.execute(
            stmt.order_by(Acceptance.created_at.desc()).offset(offset).limit(limit)
        )
        .scalars()
        .all()
    )
    return [_acceptance_out(row) for row in rows], total


def get_acceptance(
    session: Session, tenant_id: uuid.UUID, acceptance_id: uuid.UUID
) -> AcceptanceOut:
    row = session.execute(
        select(Acceptance).where(
            Acceptance.tenant_id == tenant_id, Acceptance.id == acceptance_id
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Acceptance not found")
    return _acceptance_out(row)


def page[T](items: list[T], total: int, params: PageParams) -> Page[T]:
    """Thin wrapper so routers keep one pagination entry point."""
    return build_page(items, total, params)
