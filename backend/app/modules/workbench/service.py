"""Workbench / dashboard aggregation service and router."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.tenant_dependencies import Principal
from app.modules.issues.models import ProjectIssue
from app.modules.project.models import Project, ProjectMembership, ProjectMilestone
from app.modules.tasks.models import ProjectTask
from app.modules.tenancy.models import MembershipRole, Role

TENANT_ADMIN_ROLES = frozenset({"tenant_owner", "tenant_admin"})


def _scalar(session: Session, stmt: Select[Any]) -> int:
    return session.execute(stmt).scalar_one() or 0


def is_tenant_admin(session: Session, principal: Principal) -> bool:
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


def accessible_project_ids(session: Session, principal: Principal) -> list[uuid.UUID] | None:
    """Projects the caller may aggregate in the workbench.

    Tenant owners/admins get the whole tenant (``None`` = no project filter).
    Every other member gets only projects where they hold an active project
    membership; no membership means an empty scope.
    """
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
    return [row[0] for row in rows]


def workbench_summary(
    session: Session,
    principal: Principal,
) -> dict[str, object]:
    """Aggregate dashboard statistics, scoped to the tenant and the caller.

    Tenant administrators see tenant-wide aggregates. Ordinary members only
    aggregate projects where they are active project members, so project names,
    counts, overdue tasks, issues and milestones of other projects never enter
    the result (neither directly nor through totals).
    """
    tenant_id = principal.tenant_id
    user_id = principal.user_id
    project_ids = accessible_project_ids(session, principal)
    today = date.today()
    project_conditions = [Project.tenant_id == tenant_id, Project.deleted_at.is_(None)]
    task_scope = [ProjectTask.tenant_id == tenant_id]
    issue_scope = [ProjectIssue.tenant_id == tenant_id]
    milestone_scope = [ProjectMilestone.tenant_id == tenant_id]
    if project_ids is not None:
        project_conditions.append(Project.id.in_(project_ids))
        task_scope.append(ProjectTask.project_id.in_(project_ids))
        issue_scope.append(ProjectIssue.project_id.in_(project_ids))
        milestone_scope.append(ProjectMilestone.project_id.in_(project_ids))

    total_projects = _scalar(
        session, select(func.count()).select_from(Project).where(*project_conditions)
    )
    active_projects = _scalar(
        session,
        select(func.count())
        .select_from(Project)
        .where(*project_conditions, Project.status == "active"),
    )
    completed_projects = _scalar(
        session,
        select(func.count())
        .select_from(Project)
        .where(*project_conditions, Project.status == "completed"),
    )
    planned_projects = _scalar(
        session,
        select(func.count())
        .select_from(Project)
        .where(*project_conditions, Project.status == "planned"),
    )
    draft_projects = _scalar(
        session,
        select(func.count())
        .select_from(Project)
        .where(*project_conditions, Project.status == "draft"),
    )

    # Overdue tasks: not completed and due_date before today.
    overdue_tasks = _scalar(
        session,
        select(func.count())
        .select_from(ProjectTask)
        .where(
            *task_scope,
            ProjectTask.status.in_(["todo", "in_progress", "blocked"]),
            ProjectTask.due_date.is_not(None),
            ProjectTask.due_date < today,
        ),
    )
    my_open_tasks = _scalar(
        session,
        select(func.count())
        .select_from(ProjectTask)
        .where(
            *task_scope,
            ProjectTask.assignee_user_id == user_id,
            ProjectTask.status.in_(["todo", "in_progress", "blocked"]),
        ),
    )

    pending_issues = _scalar(
        session,
        select(func.count())
        .select_from(ProjectIssue)
        .where(
            *issue_scope,
            ProjectIssue.status.in_(["open", "in_progress"]),
        ),
    )
    my_open_issues = _scalar(
        session,
        select(func.count())
        .select_from(ProjectIssue)
        .where(
            *issue_scope,
            ProjectIssue.assignee_user_id == user_id,
            ProjectIssue.status.in_(["open", "in_progress"]),
        ),
    )
    overdue_issues = _scalar(
        session,
        select(func.count())
        .select_from(ProjectIssue)
        .where(
            *issue_scope,
            ProjectIssue.status.in_(["open", "in_progress"]),
            ProjectIssue.due_date.is_not(None),
            ProjectIssue.due_date < today,
        ),
    )

    # Upcoming milestones in the next 30 days not yet completed.
    upcoming_conditions = [
        *milestone_scope,
        ProjectMilestone.status != "completed",
        ProjectMilestone.target_date.is_not(None),
        ProjectMilestone.target_date >= today,
        ProjectMilestone.target_date <= today + timedelta(days=30),
    ]
    upcoming_milestones = _scalar(
        session, select(func.count()).select_from(ProjectMilestone).where(*upcoming_conditions)
    )
    upcoming_rows = session.execute(
        select(ProjectMilestone, Project.name)
        .join(Project, Project.id == ProjectMilestone.project_id)
        .where(*upcoming_conditions)
        .order_by(ProjectMilestone.target_date.asc())
        .limit(10)
    ).all()

    # Recent project activity: latest 10 projects ordered by update time.
    recent_projects = (
        session.execute(
            select(Project).where(*project_conditions).order_by(Project.updated_at.desc()).limit(10)
        )
        .scalars()
        .all()
    )

    return {
        "total_projects": total_projects,
        "active_projects": active_projects,
        "completed_projects": completed_projects,
        "planned_projects": planned_projects,
        "draft_projects": draft_projects,
        "overdue_tasks": overdue_tasks,
        "my_open_tasks": my_open_tasks,
        "pending_issues": pending_issues,
        "my_open_issues": my_open_issues,
        "overdue_issues": overdue_issues,
        "upcoming_milestones": upcoming_milestones,
        "upcoming_milestone_list": [
            {
                "id": m.id,
                "name": m.name,
                "project_id": m.project_id,
                "project_name": project_name,
                "target_date": m.target_date,
            }
            for m, project_name in upcoming_rows
        ],
        "recent_projects": [
            {
                "id": p.id,
                "code": p.code,
                "name": p.name,
                "status": p.status,
                "updated_at": p.updated_at,
            }
            for p in recent_projects
        ],
        "scope": "tenant" if project_ids is None else "projects",
    }


def project_summary(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
) -> dict[str, object]:
    """Project-scoped execution/quality statistics from real database rows.

    All counts are filtered by ``tenant_id`` + ``project_id`` under RLS; no
    global or hard-coded figures leak into the project view.
    """
    from app.core.errors import NotFoundError
    from app.modules.equipment.models import ConstructionRecord

    project = session.execute(
        select(Project).where(
            Project.tenant_id == tenant_id,
            Project.id == project_id,
            Project.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if project is None:
        raise NotFoundError("Project not found")

    today = date.today()
    task_scope = [ProjectTask.tenant_id == tenant_id, ProjectTask.project_id == project_id]
    issue_scope = [ProjectIssue.tenant_id == tenant_id, ProjectIssue.project_id == project_id]
    record_scope = [
        ConstructionRecord.tenant_id == tenant_id,
        ConstructionRecord.project_id == project_id,
    ]
    open_task_statuses = ["todo", "in_progress", "blocked"]

    task_total = _scalar(session, select(func.count()).select_from(ProjectTask).where(*task_scope))
    task_pending = _scalar(
        session,
        select(func.count())
        .select_from(ProjectTask)
        .where(*task_scope, ProjectTask.status.in_(["todo", "blocked"])),
    )
    task_in_progress = _scalar(
        session,
        select(func.count())
        .select_from(ProjectTask)
        .where(*task_scope, ProjectTask.status == "in_progress"),
    )
    task_completed = _scalar(
        session,
        select(func.count())
        .select_from(ProjectTask)
        .where(*task_scope, ProjectTask.status == "completed"),
    )
    task_cancelled = _scalar(
        session,
        select(func.count())
        .select_from(ProjectTask)
        .where(*task_scope, ProjectTask.status == "cancelled"),
    )
    task_submitted = _scalar(
        session,
        select(func.count())
        .select_from(ProjectTask)
        .where(
            *task_scope,
            ProjectTask.status == "in_progress",
            ProjectTask.submitted_at.is_not(None),
        ),
    )
    task_overdue = _scalar(
        session,
        select(func.count())
        .select_from(ProjectTask)
        .where(
            *task_scope,
            ProjectTask.status.in_(open_task_statuses),
            ProjectTask.due_date.is_not(None),
            ProjectTask.due_date < today,
        ),
    )

    issue_total = _scalar(
        session, select(func.count()).select_from(ProjectIssue).where(*issue_scope)
    )
    issue_awaiting_rectification = _scalar(
        session,
        select(func.count())
        .select_from(ProjectIssue)
        .where(*issue_scope, ProjectIssue.status.in_(["assigned", "rectifying", "rejected"])),
    )
    issue_awaiting_reinspection = _scalar(
        session,
        select(func.count())
        .select_from(ProjectIssue)
        .where(*issue_scope, ProjectIssue.status == "submitted_for_reinspection"),
    )
    issue_accepted = _scalar(
        session,
        select(func.count())
        .select_from(ProjectIssue)
        .where(*issue_scope, ProjectIssue.status == "accepted"),
    )
    issue_closed = _scalar(
        session,
        select(func.count())
        .select_from(ProjectIssue)
        .where(*issue_scope, ProjectIssue.status == "closed"),
    )
    issue_overdue_rectification = _scalar(
        session,
        select(func.count())
        .select_from(ProjectIssue)
        .where(
            *issue_scope,
            ProjectIssue.rectification_deadline.is_not(None),
            ProjectIssue.rectification_deadline < today,
            ProjectIssue.status.notin_(["accepted", "closed"]),
        ),
    )

    record_total = _scalar(
        session, select(func.count()).select_from(ConstructionRecord).where(*record_scope)
    )
    record_confirmed = _scalar(
        session,
        select(func.count())
        .select_from(ConstructionRecord)
        .where(*record_scope, ConstructionRecord.status == "confirmed"),
    )
    recent_records = (
        session.execute(
            select(ConstructionRecord)
            .where(*record_scope)
            .order_by(ConstructionRecord.created_at.desc())
            .limit(5)
        )
        .scalars()
        .all()
    )
    recent_issue_rows = (
        session.execute(
            select(ProjectIssue)
            .where(*issue_scope)
            .order_by(ProjectIssue.created_at.desc())
            .limit(5)
        )
        .scalars()
        .all()
    )

    return {
        "project_id": project.id,
        "project_name": project.name,
        "project_status": project.status,
        "tasks": {
            "total": task_total,
            "pending": task_pending,
            "in_progress": task_in_progress,
            "submitted_for_review": task_submitted,
            "completed": task_completed,
            "cancelled": task_cancelled,
            "overdue": task_overdue,
        },
        "issues": {
            "total": issue_total,
            "awaiting_rectification": issue_awaiting_rectification,
            "awaiting_reinspection": issue_awaiting_reinspection,
            "accepted": issue_accepted,
            "closed": issue_closed,
            "overdue_rectification": issue_overdue_rectification,
        },
        "records": {
            "total": record_total,
            "confirmed": record_confirmed,
        },
        "recent_records": [
            {
                "id": r.id,
                "record_code": r.record_code,
                "record_date": r.record_date,
                "status": r.status,
                "task_id": r.task_id,
                "construction_location": r.construction_location,
                "created_at": r.created_at,
            }
            for r in recent_records
        ],
        "recent_issues": [
            {
                "id": i.id,
                "code": i.code,
                "title": i.title,
                "status": i.status,
                "severity": i.severity,
                "rectification_deadline": i.rectification_deadline,
            }
            for i in recent_issue_rows
        ],
    }


def execution_summary(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
) -> dict[str, object]:
    """Project execution workbench: WBS, quantities, tasks, risks and todos.

    Read-only aggregation over authoritative tables; the dashboard never
    becomes a source of truth. All queries are tenant+project filtered.
    """
    from decimal import Decimal

    from app.modules.equipment.models import ConstructionRecord
    from app.modules.quantity.models import QuantityItem, QuantityProgressEntry
    from app.modules.wbs.models import WBSNode

    project = session.execute(
        select(Project).where(
            Project.tenant_id == tenant_id,
            Project.id == project_id,
            Project.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if project is None:
        from app.core.errors import NotFoundError

        raise NotFoundError("Project not found")

    today = date.today()
    task_conditions = [
        ProjectTask.tenant_id == tenant_id,
        ProjectTask.project_id == project_id,
    ]
    total_tasks = _scalar(
        session, select(func.count()).select_from(ProjectTask).where(*task_conditions)
    )
    completed_tasks = _scalar(
        session,
        select(func.count())
        .select_from(ProjectTask)
        .where(*task_conditions, ProjectTask.status == "completed"),
    )
    in_progress = _scalar(
        session,
        select(func.count())
        .select_from(ProjectTask)
        .where(*task_conditions, ProjectTask.status == "in_progress"),
    )
    blocked = _scalar(
        session,
        select(func.count())
        .select_from(ProjectTask)
        .where(*task_conditions, ProjectTask.status == "blocked"),
    )
    submitted_tasks = _scalar(
        session,
        select(func.count())
        .select_from(ProjectTask)
        .where(*task_conditions, ProjectTask.submitted_at.is_not(None)),
    )
    overdue_tasks = _scalar(
        session,
        select(func.count())
        .select_from(ProjectTask)
        .where(
            *task_conditions,
            ProjectTask.status.in_(("todo", "in_progress", "blocked")),
            ProjectTask.due_date.is_not(None),
            ProjectTask.due_date < today,
        ),
    )

    quantity_conditions = [
        QuantityItem.tenant_id == tenant_id,
        QuantityItem.project_id == project_id,
    ]
    total_quantities = _scalar(
        session, select(func.count()).select_from(QuantityItem).where(*quantity_conditions)
    )
    approved_total = session.execute(
        select(func.coalesce(func.sum(QuantityItem.approved_quantity), 0)).where(
            *quantity_conditions, QuantityItem.status == "approved"
        )
    ).scalar_one()
    completed_total = session.execute(
        select(func.coalesce(func.sum(QuantityItem.completed_quantity), 0)).where(
            *quantity_conditions
        )
    ).scalar_one()
    approved_dec = Decimal(str(approved_total))
    completed_dec = Decimal(str(completed_total))
    quantity_rate = (
        float(completed_dec / approved_dec * Decimal("100")) if approved_dec > 0 else None
    )
    pending_entries = _scalar(
        session,
        select(func.count())
        .select_from(QuantityProgressEntry)
        .where(
            QuantityProgressEntry.tenant_id == tenant_id,
            QuantityProgressEntry.project_id == project_id,
            QuantityProgressEntry.status == "declared",
        ),
    )
    over_approved = _scalar(
        session,
        select(func.count())
        .select_from(QuantityItem)
        .where(
            *quantity_conditions,
            QuantityItem.status == "approved",
            QuantityItem.planned_quantity > QuantityItem.approved_quantity,
        ),
    )

    wbs_total = _scalar(
        session,
        select(func.count())
        .select_from(WBSNode)
        .where(
            WBSNode.tenant_id == tenant_id,
            WBSNode.project_id == project_id,
            WBSNode.status == "active",
        ),
    )
    tasks_without_wbs = _scalar(
        session,
        select(func.count())
        .select_from(ProjectTask)
        .where(*task_conditions, ProjectTask.wbs_node_id.is_(None)),
    )

    record_conditions = [
        ConstructionRecord.tenant_id == tenant_id,
        ConstructionRecord.project_id == project_id,
    ]
    pending_records = _scalar(
        session,
        select(func.count())
        .select_from(ConstructionRecord)
        .where(*record_conditions, ConstructionRecord.status == "submitted"),
    )
    confirmed_records = _scalar(
        session,
        select(func.count())
        .select_from(ConstructionRecord)
        .where(*record_conditions, ConstructionRecord.status == "confirmed"),
    )

    issue_conditions = [
        ProjectIssue.tenant_id == tenant_id,
        ProjectIssue.project_id == project_id,
        ProjectIssue.kind == "issue",
    ]
    awaiting_rectification = _scalar(
        session,
        select(func.count())
        .select_from(ProjectIssue)
        .where(
            *issue_conditions,
            ProjectIssue.status.in_(("assigned", "rectifying", "rejected")),
        ),
    )
    awaiting_reinspection = _scalar(
        session,
        select(func.count())
        .select_from(ProjectIssue)
        .where(*issue_conditions, ProjectIssue.status == "submitted_for_reinspection"),
    )
    overdue_issues = _scalar(
        session,
        select(func.count())
        .select_from(ProjectIssue)
        .where(
            *issue_conditions,
            ProjectIssue.rectification_deadline.is_not(None),
            ProjectIssue.rectification_deadline < today,
            ProjectIssue.status.not_in(("accepted", "closed")),
        ),
    )

    my_open_tasks = session.execute(
        select(ProjectTask.id, ProjectTask.code, ProjectTask.name, ProjectTask.due_date)
        .where(
            *task_conditions,
            ProjectTask.assignee_user_id == user_id,
            ProjectTask.status.in_(("todo", "in_progress", "blocked")),
        )
        .order_by(ProjectTask.due_date.is_(None), ProjectTask.due_date)
        .limit(10)
    ).all()
    my_pending_entries = session.execute(
        select(
            QuantityProgressEntry.id,
            QuantityProgressEntry.entry_no,
            QuantityProgressEntry.quantity,
            QuantityProgressEntry.unit,
        )
        .where(
            QuantityProgressEntry.tenant_id == tenant_id,
            QuantityProgressEntry.project_id == project_id,
            QuantityProgressEntry.submitted_by_user_id == user_id,
            QuantityProgressEntry.status == "declared",
        )
        .limit(10)
    ).all()

    overdue_task_rows = session.execute(
        select(ProjectTask.id, ProjectTask.code, ProjectTask.name, ProjectTask.due_date)
        .where(
            *task_conditions,
            ProjectTask.status.in_(("todo", "in_progress", "blocked")),
            ProjectTask.due_date.is_not(None),
            ProjectTask.due_date < today,
        )
        .order_by(ProjectTask.due_date)
        .limit(10)
    ).all()

    planned_end = project.planned_end_date or project.end_date
    delay_days = (
        (today - planned_end).days
        if planned_end is not None and project.status not in ("completed", "archived")
        else 0
    )

    return {
        "project": {
            "id": project.id,
            "code": project.project_no or project.code,
            "name": project.name,
            "status": project.status,
            "project_manager_id": project.project_manager_id,
            "planned_start_date": project.planned_start_date or project.start_date,
            "planned_end_date": planned_end,
            "actual_start_date": project.actual_start_date,
            "actual_end_date": project.actual_end_date,
            "delay_days": max(delay_days, 0),
        },
        "wbs": {"active_nodes": wbs_total, "tasks_without_wbs": tasks_without_wbs},
        "tasks": {
            "total": total_tasks,
            "completed": completed_tasks,
            "in_progress": in_progress,
            "blocked": blocked,
            "submitted_for_review": submitted_tasks,
            "overdue": overdue_tasks,
            "completion_rate": round(completed_tasks / total_tasks * 100, 2)
            if total_tasks
            else None,
        },
        "quantities": {
            "total": total_quantities,
            "approved_quantity": str(approved_dec),
            "completed_quantity": str(completed_dec),
            "completion_rate": round(quantity_rate, 2) if quantity_rate is not None else None,
            "pending_entries": pending_entries,
            "planned_over_approved": over_approved,
        },
        "records": {"pending": pending_records, "confirmed": confirmed_records},
        "issues": {
            "awaiting_rectification": awaiting_rectification,
            "awaiting_reinspection": awaiting_reinspection,
            "overdue": overdue_issues,
        },
        "my_todos": {
            "open_tasks": [
                {
                    "id": row.id,
                    "code": row.code,
                    "name": row.name,
                    "due_date": row.due_date,
                }
                for row in my_open_tasks
            ],
            "pending_quantity_entries": [
                {
                    "id": row.id,
                    "entry_no": row.entry_no,
                    "quantity": str(row.quantity),
                    "unit": row.unit,
                }
                for row in my_pending_entries
            ],
        },
        "risks": {
            "overdue_tasks": [
                {
                    "id": row.id,
                    "code": row.code,
                    "name": row.name,
                    "due_date": row.due_date,
                }
                for row in overdue_task_rows
            ],
            "overdue_issues": overdue_issues,
            "planned_over_approved": over_approved,
        },
    }


def _decimal(value: Any) -> Decimal:
    return Decimal(value).quantize(Decimal("0.01"))


def _project_scope(
    session: Session, principal: Principal, project_id: uuid.UUID | None
) -> tuple[list[uuid.UUID] | None, list[uuid.UUID]]:
    from app.core.errors import NotFoundError
    from app.modules.contracts.access import accessible_project_ids as finance_projects

    allowed = finance_projects(session, principal, "business.read")
    conditions = [Project.tenant_id == principal.tenant_id, Project.deleted_at.is_(None)]
    if allowed is not None:
        conditions.append(Project.id.in_(allowed))
    if project_id is not None:
        if allowed is not None and project_id not in allowed:
            raise NotFoundError("Project not found")
        conditions.append(Project.id == project_id)
    rows = session.execute(select(Project.id).where(*conditions)).all()
    return allowed, [row[0] for row in rows]


def enterprise_workbench(
    session: Session,
    principal: Principal,
    *,
    project_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    from datetime import datetime, time

    from app.modules.contracts.models import (
        Contract,
        ContractChange,
        PaymentPlan,
        PaymentReceipt,
    )
    from app.modules.cost.models import ProjectCostRecord
    from app.modules.identity.models import User

    tenant_id = principal.tenant_id
    allowed, visible_ids = _project_scope(session, principal, project_id)
    if not visible_ids:
        projects: list[Project] = []
    else:
        projects = list(
            session.execute(
                select(Project)
                .where(Project.tenant_id == tenant_id, Project.id.in_(visible_ids))
                .order_by(Project.created_at.desc(), Project.id.desc())
            )
            .scalars()
            .all()
        )
    project_ids = [p.id for p in projects]
    manager_ids = [p.project_manager_id for p in projects if p.project_manager_id]
    manager_names: dict[uuid.UUID, str] = {}
    if manager_ids:
        rows = session.execute(
            select(User.id, User.full_name).where(User.id.in_(manager_ids))
        ).all()
        manager_names = {row[0]: row[1] for row in rows}

    contract_conditions: list[Any] = [
        Contract.tenant_id == tenant_id,
        Contract.status == "active",
        Contract.project_id.in_(project_ids),
    ]
    if date_from:
        contract_conditions.append(
            Contract.created_at >= datetime.combine(date_from, time.min).astimezone()
        )
    if date_to:
        contract_conditions.append(
            Contract.created_at <= datetime.combine(date_to, time.max).astimezone()
        )

    contract_stats: dict[uuid.UUID, dict[str, Any]] = {
        pid: {"original": _decimal(0), "current": _decimal(0), "count": 0, "incomplete": 0}
        for pid in project_ids
    }
    if project_ids:
        contracts = session.execute(select(Contract).where(*contract_conditions)).scalars().all()
        for contract in contracts:
            entry = contract_stats[contract.project_id]
            entry["original"] = _decimal(entry["original"] + contract.original_amount)
            entry["current"] = _decimal(entry["current"] + contract.current_amount)
            entry["count"] += 1
            if (
                not contract.counterparty_name
                or contract.signed_at is None
                or contract.effective_at is None
                or contract.original_amount <= 0
            ):
                entry["incomplete"] += 1
        overdue_receivable = session.execute(
            select(
                Contract.project_id,
                func.count(),
                func.coalesce(func.sum(Contract.current_amount), 0),
            )
            .where(
                *contract_conditions,
                Contract.expired_at.is_not(None),
                Contract.expired_at < date.today(),
            )
            .group_by(Contract.project_id)
        ).all()
    else:
        overdue_receivable = []

    # Active receipts grouped by contract project (no duplicate joins).
    receipt_conditions: list[Any] = [
        PaymentReceipt.tenant_id == tenant_id,
        PaymentReceipt.status == "active",
        Contract.project_id.in_(project_ids),
        Contract.tenant_id == tenant_id,
    ]
    if date_from:
        receipt_conditions.append(PaymentReceipt.received_at >= date_from)
    if date_to:
        receipt_conditions.append(PaymentReceipt.received_at <= date_to)
    received_by_project: dict[uuid.UUID, Decimal] = {}
    received_by_contract: dict[uuid.UUID, Decimal] = {}
    if project_ids:
        receipt_rows = session.execute(
            select(
                Contract.project_id,
                PaymentReceipt.contract_id,
                func.coalesce(func.sum(PaymentReceipt.received_amount), 0),
            )
            .join(Contract, Contract.id == PaymentReceipt.contract_id)
            .where(*receipt_conditions)
            .group_by(Contract.project_id, PaymentReceipt.contract_id)
        ).all()
        for pid, cid, amount in receipt_rows:
            value = _decimal(amount)
            received_by_project[pid] = _decimal(received_by_project.get(pid, _decimal(0)) + value)
            received_by_contract[cid] = value

    # Payment plans + per-plan received (active receipts, all dates for overdue).
    plan_received: dict[uuid.UUID, Decimal] = {}
    if project_ids:
        plan_rows = session.execute(
            select(
                PaymentReceipt.payment_plan_id,
                func.coalesce(func.sum(PaymentReceipt.received_amount), 0),
            )
            .join(Contract, Contract.id == PaymentReceipt.contract_id)
            .where(
                PaymentReceipt.tenant_id == tenant_id,
                PaymentReceipt.status == "active",
                PaymentReceipt.payment_plan_id.is_not(None),
                Contract.project_id.in_(project_ids),
            )
            .group_by(PaymentReceipt.payment_plan_id)
        ).all()
        plan_received = {row[0]: _decimal(row[1]) for row in plan_rows}
    plan_conditions: list[Any] = [
        PaymentPlan.tenant_id == tenant_id,
        PaymentPlan.status != "cancelled",
        Contract.project_id.in_(project_ids),
        Contract.tenant_id == tenant_id,
    ]
    if date_from:
        plan_conditions.append(PaymentPlan.planned_date >= date_from)
    if date_to:
        plan_conditions.append(PaymentPlan.planned_date <= date_to)
    planned_by_project: dict[uuid.UUID, Decimal] = {}
    overdue_plan_by_project: dict[uuid.UUID, int] = {}
    overdue_plan_amount: dict[uuid.UUID, Decimal] = {}
    if project_ids:
        plan_query = (
            select(PaymentPlan, Contract.project_id)
            .join(Contract, Contract.id == PaymentPlan.contract_id)
            .where(*plan_conditions)
        )
        plan_rows_result: Any = session.execute(plan_query).all()
        for plan, pid in plan_rows_result:
            planned_by_project[pid] = _decimal(
                planned_by_project.get(pid, _decimal(0)) + plan.planned_amount
            )
            received = plan_received.get(plan.id, _decimal(0))
            remaining = _decimal(plan.planned_amount - received)
            if remaining > 0 and plan.planned_date < date.today():
                overdue_plan_by_project[pid] = overdue_plan_by_project.get(pid, 0) + 1
                overdue_plan_amount[pid] = _decimal(
                    overdue_plan_amount.get(pid, _decimal(0)) + remaining
                )

    # Cost totals per project/status.
    cost_conditions: list[Any] = [
        ProjectCostRecord.tenant_id == tenant_id,
        ProjectCostRecord.project_id.in_(project_ids),
    ]
    if date_from:
        cost_conditions.append(ProjectCostRecord.occurred_at >= date_from)
    if date_to:
        cost_conditions.append(ProjectCostRecord.occurred_at <= date_to)
    cost_by_project: dict[uuid.UUID, dict[str, Decimal]] = {
        pid: {
            "confirmed": _decimal(0),
            "unconfirmed": _decimal(0),
        }
        for pid in project_ids
    }
    if project_ids:
        cost_rows = session.execute(
            select(
                ProjectCostRecord.project_id,
                ProjectCostRecord.status,
                func.coalesce(func.sum(ProjectCostRecord.amount), 0),
            )
            .where(*cost_conditions)
            .group_by(ProjectCostRecord.project_id, ProjectCostRecord.status)
        ).all()
        for pid, status_value, amount in cost_rows:
            value = _decimal(amount)
            if status_value == "confirmed":
                cost_by_project[pid]["confirmed"] = _decimal(
                    cost_by_project[pid]["confirmed"] + value
                )
            elif status_value in ("draft", "submitted"):
                cost_by_project[pid]["unconfirmed"] = _decimal(
                    cost_by_project[pid]["unconfirmed"] + value
                )

    # Pending changes grouped by project.
    pending_changes: dict[uuid.UUID, int] = {}
    if project_ids:
        change_rows = session.execute(
            select(Contract.project_id, func.count())
            .join(ContractChange, ContractChange.contract_id == Contract.id)
            .where(
                ContractChange.tenant_id == tenant_id,
                ContractChange.status == "submitted",
                Contract.project_id.in_(project_ids),
            )
            .group_by(Contract.project_id)
        ).all()
        pending_changes = {row[0]: int(row[1]) for row in change_rows}

    from app.modules.workbench.schemas import (
        EnterpriseOverviewOut,
        EnterpriseWorkbenchOut,
        ProjectOperatingOut,
        RiskItem,
    )

    risks: list[RiskItem] = []
    project_outputs: list[ProjectOperatingOut] = []
    contracted_overdue_by_project = {
        row[0]: (int(row[1]), _decimal(row[2])) for row in overdue_receivable
    }
    totals: dict[str, Decimal] = {
        "original": _decimal(0),
        "change": _decimal(0),
        "current": _decimal(0),
        "planned": _decimal(0),
        "received": _decimal(0),
        "outstanding": _decimal(0),
        "confirmed": _decimal(0),
        "unconfirmed": _decimal(0),
        "margin": _decimal(0),
    }
    project_risk_counts: dict[uuid.UUID, int] = {pid: 0 for pid in project_ids}

    def add_risk(item: RiskItem) -> None:
        risks.append(item)
        project_risk_counts[item.project_id] = project_risk_counts.get(item.project_id, 0) + 1

    for project in projects:
        pid = project.id
        stats = contract_stats[pid]
        original = stats["original"]
        current = stats["current"]
        change = _decimal(current - original)
        received = received_by_project.get(pid, _decimal(0))
        outstanding = _decimal(current - received)
        planned = planned_by_project.get(pid, _decimal(0))
        confirmed = cost_by_project[pid]["confirmed"]
        unconfirmed = cost_by_project[pid]["unconfirmed"]
        margin = _decimal(current - confirmed)

        if project.status == "active" and stats["count"] == 0:
            add_risk(
                RiskItem(
                    risk_type="contract_missing",
                    level="high",
                    project_id=pid,
                    project_name=project.name,
                    message="在建项目尚未签订生效合同",
                )
            )
        if stats["incomplete"]:
            add_risk(
                RiskItem(
                    risk_type="contract_incomplete",
                    level="medium",
                    project_id=pid,
                    project_name=project.name,
                    message=f"{stats['incomplete']} 份生效合同信息不完整",
                )
            )
        if overdue_plan_by_project.get(pid):
            add_risk(
                RiskItem(
                    risk_type="overdue_payment_plan",
                    level="high",
                    project_id=pid,
                    project_name=project.name,
                    message=(
                        f"{overdue_plan_by_project[pid]} 个付款计划逾期，待收 "
                        f"{overdue_plan_amount.get(pid, _decimal(0))}"
                    ),
                )
            )
        overdue_receivable_entry = contracted_overdue_by_project.get(pid)
        if overdue_receivable_entry and overdue_receivable_entry[1] > 0:
            add_risk(
                RiskItem(
                    risk_type="overdue_receivable",
                    level="medium",
                    project_id=pid,
                    project_name=project.name,
                    message="合同已到期但仍有待收款",
                )
            )
        if pending_changes.get(pid):
            add_risk(
                RiskItem(
                    risk_type="pending_contract_change",
                    level="medium",
                    project_id=pid,
                    project_name=project.name,
                    message=f"{pending_changes[pid]} 个合同变更待审核",
                )
            )
        if current > 0 and confirmed > current:
            add_risk(
                RiskItem(
                    risk_type="cost_over_contract",
                    level="high",
                    project_id=pid,
                    project_name=project.name,
                    message="累计确认成本超过当前合同金额",
                )
            )
        if project.status in ("suspended", "cancelled"):
            add_risk(
                RiskItem(
                    risk_type="abnormal_project_status",
                    level="low",
                    project_id=pid,
                    project_name=project.name,
                    message=f"项目状态异常：{project.status}",
                )
            )

        project_outputs.append(
            ProjectOperatingOut(
                id=pid,
                code=project.code,
                name=project.name,
                status=project.status,
                project_manager_id=project.project_manager_id,
                project_manager_name=manager_names.get(project.project_manager_id)
                if project.project_manager_id
                else None,
                contract_original_amount=original,
                contract_change_amount=change,
                current_contract_amount=current,
                planned_receipt_amount=planned,
                received_amount=received,
                outstanding_amount=outstanding,
                confirmed_cost=confirmed,
                unconfirmed_cost=unconfirmed,
                registered_gross_margin=margin,
                risk_status="risk" if project_risk_counts.get(pid, 0) else "normal",
                risk_count=project_risk_counts.get(pid, 0),
            )
        )
        totals["original"] = _decimal(totals["original"] + original)
        totals["change"] = _decimal(totals["change"] + change)
        totals["current"] = _decimal(totals["current"] + current)
        totals["planned"] = _decimal(totals["planned"] + planned)
        totals["received"] = _decimal(totals["received"] + received)
        totals["outstanding"] = _decimal(totals["outstanding"] + outstanding)
        totals["confirmed"] = _decimal(totals["confirmed"] + confirmed)
        totals["unconfirmed"] = _decimal(totals["unconfirmed"] + unconfirmed)
        totals["margin"] = _decimal(totals["margin"] + margin)

    overview = EnterpriseOverviewOut(
        total_projects=len(projects),
        active_projects=sum(1 for p in projects if p.status == "active"),
        completed_projects=sum(1 for p in projects if p.status == "completed"),
        suspended_projects=sum(1 for p in projects if p.status == "suspended"),
        contract_original_amount=totals["original"],
        contract_change_amount=totals["change"],
        contract_current_amount=totals["current"],
        planned_receipt_amount=totals["planned"],
        received_amount=totals["received"],
        outstanding_amount=totals["outstanding"],
        confirmed_cost_amount=totals["confirmed"],
        unconfirmed_cost_amount=totals["unconfirmed"],
        registered_gross_margin=totals["margin"],
        risk_count=len(risks),
        scope="tenant" if allowed is None else "projects",
        date_from=date_from,
        date_to=date_to,
        project_id=project_id,
    )
    return EnterpriseWorkbenchOut(
        overview=overview, projects=project_outputs, risks=risks
    ).model_dump(mode="json")


def project_business_summary(
    session: Session,
    principal: Principal,
    project_id: uuid.UUID,
) -> dict[str, Any]:
    from app.modules.workbench.schemas import ProjectBusinessOut

    data = enterprise_workbench(session, principal, project_id=project_id)
    row = data["projects"][0] if data["projects"] else None
    if row is None:
        from app.core.errors import NotFoundError

        raise NotFoundError("Project not found")
    return ProjectBusinessOut(
        project_id=project_id,
        project_name=row["name"],
        current_contract_amount=row["current_contract_amount"],
        contract_change_amount=row["contract_change_amount"],
        planned_receipt_amount=row["planned_receipt_amount"],
        received_amount=row["received_amount"],
        outstanding_amount=row["outstanding_amount"],
        confirmed_cost=row["confirmed_cost"],
        unconfirmed_cost=row["unconfirmed_cost"],
        registered_gross_margin=row["registered_gross_margin"],
        risk_count=row["risk_count"],
    ).model_dump(mode="json")
