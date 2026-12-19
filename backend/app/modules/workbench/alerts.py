"""Persistent cost/business alerts: rule resolution, evaluation, state machine.

ADR-007: only three tables (``business_alert_rules``,
``business_alert_instances``, ``business_alert_events``). Alert rules are seeded
as global defaults (``tenant_id IS NULL``) by migration 0021; a tenant may
override a rule by inserting a row with its own ``tenant_id`` and the same
``code``.

Evaluation is idempotent and concurrency-safe via a partial unique index on
``fingerprint`` for active statuses (OPEN/ASSIGNED/ESCALATED). Re-evaluating an
already-active condition only refreshes ``last_evaluated_at`` / ``last_value``
/ ``trigger_count`` and never creates a duplicate instance.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.modules.v010_common import ZERO, audit, q2
from app.modules.workbench.alert_models import (
    ACTIVE_STATUSES,
    ALERT_STATUSES,
    BusinessAlertEvent,
    BusinessAlertInstance,
    BusinessAlertRule,
)

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "OPEN": {"ASSIGNED", "ESCALATED", "RESOLVED", "RECOVERED", "CLOSED"},
    "ASSIGNED": {"ESCALATED", "RESOLVED", "RECOVERED", "CLOSED"},
    "ESCALATED": {"ASSIGNED", "RESOLVED", "RECOVERED", "CLOSED"},
    "RESOLVED": {"CLOSED", "RECOVERED"},
    "RECOVERED": {"CLOSED", "OPEN"},
    "CLOSED": set(),
}

DEFAULT_THRESHOLDS: dict[str, Decimal] = {
    "COMMITMENT_OVER_BUDGET": Decimal("0"),
    "ACTUAL_OVER_BUDGET": Decimal("0"),
    "CATEGORY_PERSISTENT_OVERSPEND": Decimal("0"),
    "MATERIAL_ISSUE_GROWTH": Decimal("1.5"),
    "SUBCONTRACT_LABOR_OVER_BUDGET": Decimal("0"),
    "BUDGET_ADJUST_FREQUENCY": Decimal("3"),
    "EAC_OVER_BUDGET": Decimal("0"),
    "OVERDUE_PAYABLE": Decimal("0"),
    "PAYMENT_APPLICATION_STALE": Decimal("15"),
}

# Rules that require data sources not yet reliable in v0.11.0 (ADR-004).
DISABLED_REASON: dict[str, str] = {
    "COST_BURN_EXCEEDS_PROGRESS": "planned progress data source unresolved (ADR-004)",
    "OPEN_COMMITMENT_GROWTH": "no trusted historical snapshot for period-over-period growth",
}

STALE_APPLICATION_DAYS = 15
MATERIAL_GROWTH_WINDOW_DAYS = 30
BUDGET_ADJUST_WINDOW_DAYS = 90


def _now() -> datetime:
    return datetime.now(UTC)


def _dec(value: Any) -> Decimal:
    return q2(Decimal(str(value or 0)))


# ---------------------------------------------------------------------------
# Rule resolution
# ---------------------------------------------------------------------------


def resolve_rules(session: Session, tenant_id: uuid.UUID) -> dict[str, BusinessAlertRule]:
    """Effective rule per code: tenant override wins over global default."""
    rows = list(
        session.execute(
            select(BusinessAlertRule).where(
                (BusinessAlertRule.tenant_id == tenant_id) | (BusinessAlertRule.tenant_id.is_(None))
            )
        )
        .scalars()
        .all()
    )
    effective: dict[str, BusinessAlertRule] = {}
    for row in rows:
        current = effective.get(row.code)
        if current is None:
            effective[row.code] = row
        elif row.tenant_id is not None and current.tenant_id is None:
            effective[row.code] = row
    return effective


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


def _event_out(event: BusinessAlertEvent) -> dict[str, Any]:
    return {
        "id": str(event.id),
        "event_type": event.event_type,
        "from_status": event.from_status,
        "to_status": event.to_status,
        "actor_user_id": str(event.actor_user_id) if event.actor_user_id else None,
        "note": event.note,
        "snapshot": event.snapshot or {},
        "created_at": event.created_at.isoformat() if event.created_at else None,
    }


def _instance_out(
    instance: BusinessAlertInstance, events: list[BusinessAlertEvent] | None = None
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(instance.id),
        "project_id": str(instance.project_id),
        "rule_code": instance.rule_code,
        "scope_type": instance.scope_type,
        "scope_id": str(instance.scope_id) if instance.scope_id else None,
        "severity": instance.severity,
        "status": instance.status,
        "trigger_count": instance.trigger_count,
        "first_triggered_at": instance.first_triggered_at.isoformat()
        if instance.first_triggered_at
        else None,
        "last_triggered_at": instance.last_triggered_at.isoformat()
        if instance.last_triggered_at
        else None,
        "last_evaluated_at": instance.last_evaluated_at.isoformat()
        if instance.last_evaluated_at
        else None,
        "last_value": str(instance.last_value) if instance.last_value is not None else None,
        "threshold": str(instance.threshold) if instance.threshold is not None else None,
        "assignee_user_id": str(instance.assignee_user_id) if instance.assignee_user_id else None,
        "resolved_by": str(instance.resolved_by) if instance.resolved_by else None,
        "resolved_at": instance.resolved_at.isoformat() if instance.resolved_at else None,
        "resolve_note": instance.resolve_note,
        "closed_at": instance.closed_at.isoformat() if instance.closed_at else None,
        "escalation_level": instance.escalation_level,
        "created_at": instance.created_at.isoformat() if instance.created_at else None,
        "updated_at": instance.updated_at.isoformat() if instance.updated_at else None,
    }
    if events is not None:
        out["events"] = [_event_out(e) for e in events]
    return out


# ---------------------------------------------------------------------------
# State machine
# ---------------------------------------------------------------------------


def _write_event(
    session: Session,
    instance: BusinessAlertInstance,
    *,
    event_type: str,
    from_status: str | None,
    to_status: str,
    actor_user_id: uuid.UUID | None,
    note: str | None = None,
    snapshot: dict[str, Any] | None = None,
) -> BusinessAlertEvent:
    now = _now()
    event = BusinessAlertEvent(
        id=uuid.uuid4(),
        tenant_id=instance.tenant_id,
        project_id=instance.project_id,
        instance_id=instance.id,
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        actor_user_id=actor_user_id,
        note=note,
        snapshot=snapshot or {},
        created_at=now,
    )
    session.add(event)
    session.flush()
    return event


def transition(
    session: Session,
    instance: BusinessAlertInstance,
    to_status: str,
    *,
    event_type: str,
    actor_user_id: uuid.UUID | None,
    note: str | None = None,
    snapshot: dict[str, Any] | None = None,
) -> BusinessAlertInstance:
    if to_status not in ALERT_STATUSES:
        raise ValidationError(f"Unknown alert status: {to_status}", code="invalid_state")
    allowed = ALLOWED_TRANSITIONS.get(instance.status, set())
    if to_status not in allowed:
        raise ConflictError(
            f"Illegal alert state transition: {instance.status} -> {to_status}",
            code="invalid_state",
        )
    now = _now()
    previous = instance.status
    instance.status = to_status
    instance.updated_at = now
    if to_status in ("RESOLVED", "RECOVERED", "CLOSED"):
        instance.resolved_at = instance.resolved_at or now
        if to_status == "CLOSED":
            instance.closed_at = now
        if to_status == "RECOVERED":
            instance.resolved_at = now
    if note:
        instance.resolve_note = note
    _write_event(
        session,
        instance,
        event_type=event_type,
        from_status=previous,
        to_status=to_status,
        actor_user_id=actor_user_id,
        note=note,
        snapshot=snapshot,
    )
    session.flush()
    return instance


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------


def fingerprint(
    rule_code: str,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    scope_type: str,
    scope_id: uuid.UUID | None,
) -> str:
    from app.modules.workbench.metrics import fraud_fingerprint

    return fraud_fingerprint(
        rule_code, str(tenant_id), str(project_id), scope_type, str(scope_id) if scope_id else ""
    )


def _detect_signals(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> list[dict[str, Any]]:
    """Compute current condition signals for one project.

    Returns a list of ``{rule_code, scope_type, scope_id, value, threshold}``.
    A missing data source never yields a signal (no fake alerts).
    """
    from app.modules.budget.models import ProjectBudgetAdjustment
    from app.modules.cost.models import CostCategory, CostEntry
    from app.modules.payables.models import (
        AccountPayable,
        PayableItem,
        PaymentApplication,
    )
    from app.modules.workbench import metrics

    today = datetime.now(UTC).date()
    signals: list[dict[str, Any]] = []
    m = metrics.get_project_business_metrics(session, tenant_id, project_id)
    budget = q2(m["budget_amount"])
    commitment = q2(m["commitment_amount"])
    actual = q2(m["actual_amount"])
    eac = q2(m["eac"])
    has_budget = budget > ZERO

    if has_budget and commitment > budget:
        signals.append(
            {
                "rule_code": "COMMITMENT_OVER_BUDGET",
                "scope_type": "project",
                "scope_id": None,
                "value": q2(commitment - budget),
                "threshold": budget,
            }
        )
    if has_budget and actual > budget:
        signals.append(
            {
                "rule_code": "ACTUAL_OVER_BUDGET",
                "scope_type": "project",
                "scope_id": None,
                "value": q2(actual - budget),
                "threshold": budget,
            }
        )
    if has_budget and eac > budget:
        signals.append(
            {
                "rule_code": "EAC_OVER_BUDGET",
                "scope_type": "project",
                "scope_id": None,
                "value": q2(eac - budget),
                "threshold": budget,
            }
        )

    # Category persistent overspend: category actual > category budget.
    if has_budget:
        var = metrics.get_project_cost_variance(
            session, tenant_id, project_id, dimension="category"
        )
        for row in var["rows"]:
            cbudget = _dec(row["budget_amount"])
            cactual = _dec(row["actual_amount"])
            if cbudget > ZERO and cactual > cbudget:
                signals.append(
                    {
                        "rule_code": "CATEGORY_PERSISTENT_OVERSPEND",
                        "scope_type": "category",
                        "scope_id": uuid.UUID(row["key"]),
                        "value": q2(cactual - cbudget),
                        "threshold": cbudget,
                    }
                )

    # Material issue growth: last 30 days vs previous 30 days.
    window_start = today - timedelta(days=MATERIAL_GROWTH_WINDOW_DAYS)
    prev_start = window_start - timedelta(days=MATERIAL_GROWTH_WINDOW_DAYS)

    def material_sum(start: date, end: date) -> Decimal:
        total = session.execute(
            select(func.coalesce(func.sum(func.abs(CostEntry.amount)), 0)).where(
                CostEntry.tenant_id == tenant_id,
                CostEntry.project_id == project_id,
                CostEntry.source_domain == "material_issue",
                CostEntry.occurred_at >= start,
                CostEntry.occurred_at <= end,
            )
        ).scalar_one()
        return _dec(total)

    recent = material_sum(window_start + timedelta(days=1), today)
    previous = material_sum(prev_start + timedelta(days=1), window_start)
    if previous > ZERO and recent > q2(previous * DEFAULT_THRESHOLDS["MATERIAL_ISSUE_GROWTH"]):
        signals.append(
            {
                "rule_code": "MATERIAL_ISSUE_GROWTH",
                "scope_type": "project",
                "scope_id": None,
                "value": recent,
                "threshold": q2(previous * DEFAULT_THRESHOLDS["MATERIAL_ISSUE_GROWTH"]),
            }
        )

    # Subcontract / labor settlement actual over budget.
    if has_budget:
        sl_actual = session.execute(
            select(func.coalesce(func.sum(func.abs(CostEntry.amount)), 0)).where(
                CostEntry.tenant_id == tenant_id,
                CostEntry.project_id == project_id,
                CostEntry.source_domain.in_(("subcontract_settlement", "labor_settlement")),
                CostEntry.occurred_at.is_not(None),
            )
        ).scalar_one()
        if _dec(sl_actual) > budget:
            signals.append(
                {
                    "rule_code": "SUBCONTRACT_LABOR_OVER_BUDGET",
                    "scope_type": "project",
                    "scope_id": None,
                    "value": q2(_dec(sl_actual) - budget),
                    "threshold": budget,
                }
            )

    # Budget adjustment frequency: approved adjustments within 90 days.
    adjust_since = today - timedelta(days=BUDGET_ADJUST_WINDOW_DAYS)
    adjust_count = session.execute(
        select(func.count())
        .select_from(ProjectBudgetAdjustment)
        .where(
            ProjectBudgetAdjustment.tenant_id == tenant_id,
            ProjectBudgetAdjustment.project_id == project_id,
            ProjectBudgetAdjustment.status == "approved",
            ProjectBudgetAdjustment.created_at
            >= datetime.combine(adjust_since, datetime.min.time(), tzinfo=UTC),
        )
    ).scalar_one()
    threshold = int(DEFAULT_THRESHOLDS["BUDGET_ADJUST_FREQUENCY"])
    if int(adjust_count or 0) >= threshold:
        signals.append(
            {
                "rule_code": "BUDGET_ADJUST_FREQUENCY",
                "scope_type": "project",
                "scope_id": None,
                "value": Decimal(int(adjust_count)),
                "threshold": DEFAULT_THRESHOLDS["BUDGET_ADJUST_FREQUENCY"],
            }
        )

    # Overdue payable balance.
    overdue = session.execute(
        select(func.coalesce(func.sum(PayableItem.amount - PayableItem.paid_amount), 0))
        .join(AccountPayable, AccountPayable.id == PayableItem.payable_id)
        .where(
            AccountPayable.tenant_id == tenant_id,
            AccountPayable.project_id == project_id,
            AccountPayable.status != "cancelled",
            PayableItem.status != "cancelled",
            PayableItem.due_date < today,
            PayableItem.amount > PayableItem.paid_amount,
        )
    ).scalar_one()
    if _dec(overdue) > ZERO:
        signals.append(
            {
                "rule_code": "OVERDUE_PAYABLE",
                "scope_type": "project",
                "scope_id": None,
                "value": _dec(overdue),
                "threshold": ZERO,
            }
        )

    # Stale submitted payment applications.
    stale_before = datetime.now(UTC) - timedelta(days=STALE_APPLICATION_DAYS)
    stale_count = session.execute(
        select(func.count())
        .select_from(PaymentApplication)
        .where(
            PaymentApplication.tenant_id == tenant_id,
            PaymentApplication.project_id == project_id,
            PaymentApplication.status == "submitted",
            PaymentApplication.submitted_at.is_not(None),
            PaymentApplication.submitted_at < stale_before,
        )
    ).scalar_one()
    if int(stale_count or 0) > 0:
        signals.append(
            {
                "rule_code": "PAYMENT_APPLICATION_STALE",
                "scope_type": "project",
                "scope_id": None,
                "value": Decimal(int(stale_count)),
                "threshold": DEFAULT_THRESHOLDS["PAYMENT_APPLICATION_STALE"],
            }
        )
    _ = CostCategory  # imported for type completeness
    return signals


def evaluate_project(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID | None = None,
) -> dict[str, int]:
    """Evaluate all enabled rules for one project; idempotent per fingerprint."""
    rules = resolve_rules(session, tenant_id)
    signals = _detect_signals(session, tenant_id, project_id)
    active_rules = {
        code: rule for code, rule in rules.items() if rule.enabled and code not in DISABLED_REASON
    }
    now = _now()
    triggered = 0
    refreshed = 0
    recovered = 0
    active_fingerprints: set[str] = set()

    for sig in signals:
        code = sig["rule_code"]
        rule = active_rules.get(code)
        if rule is None:
            continue
        fp = fingerprint(code, tenant_id, project_id, sig["scope_type"], sig["scope_id"])
        active_fingerprints.add(fp)
        existing = session.execute(
            select(BusinessAlertInstance).where(
                BusinessAlertInstance.tenant_id == tenant_id,
                BusinessAlertInstance.fingerprint == fp,
                BusinessAlertInstance.status.in_(ACTIVE_STATUSES),
            )
        ).scalar_one_or_none()
        if existing is not None:
            existing.trigger_count += 1
            existing.last_evaluated_at = now
            existing.last_triggered_at = now
            existing.last_value = q2(sig["value"])
            existing.threshold = q2(sig["threshold"])
            existing.updated_at = now
            session.flush()
            refreshed += 1
            continue
        instance = BusinessAlertInstance(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            project_id=project_id,
            rule_code=code,
            scope_type=sig["scope_type"],
            scope_id=sig["scope_id"],
            fingerprint=fp,
            severity=rule.severity,
            status="OPEN",
            trigger_count=1,
            first_triggered_at=now,
            last_triggered_at=now,
            last_evaluated_at=now,
            last_value=q2(sig["value"]),
            threshold=q2(sig["threshold"]),
            started_at=now,
            escalation_level=0,
            created_at=now,
            updated_at=now,
        )
        stmt = (
            pg_insert(BusinessAlertInstance)
            .values(
                id=instance.id,
                tenant_id=tenant_id,
                project_id=project_id,
                rule_code=code,
                scope_type=sig["scope_type"],
                scope_id=sig["scope_id"],
                fingerprint=fp,
                severity=rule.severity,
                status="OPEN",
                trigger_count=1,
                first_triggered_at=now,
                last_triggered_at=now,
                last_evaluated_at=now,
                last_value=q2(sig["value"]),
                threshold=q2(sig["threshold"]),
                started_at=now,
                escalation_level=0,
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing(
                index_elements=["fingerprint"],
                index_where=text("status IN ('OPEN', 'ASSIGNED', 'ESCALATED')"),
            )
            .returning(BusinessAlertInstance.id)
        )
        inserted_id = session.execute(stmt).scalar_one_or_none()
        if inserted_id is None:
            # Concurrent evaluator created the active instance first.
            existing = session.execute(
                select(BusinessAlertInstance).where(
                    BusinessAlertInstance.tenant_id == tenant_id,
                    BusinessAlertInstance.fingerprint == fp,
                    BusinessAlertInstance.status.in_(ACTIVE_STATUSES),
                )
            ).scalar_one_or_none()
            if existing is not None:
                existing.trigger_count += 1
                existing.last_evaluated_at = now
                existing.last_triggered_at = now
                existing.last_value = q2(sig["value"])
                existing.updated_at = now
                session.flush()
                refreshed += 1
                continue
        stored = session.get(BusinessAlertInstance, inserted_id)
        if stored is not None:
            _write_event(
                session,
                stored,
                event_type="triggered",
                from_status=None,
                to_status="OPEN",
                actor_user_id=actor_user_id,
                note=f"Rule {code} triggered",
                snapshot={
                    "value": str(q2(sig["value"])),
                    "threshold": str(q2(sig["threshold"])),
                    "scope_type": sig["scope_type"],
                    "scope_id": str(sig["scope_id"]) if sig["scope_id"] else None,
                },
            )
            triggered += 1

    # Auto-recover active instances whose condition no longer holds.
    active_instances = list(
        session.execute(
            select(BusinessAlertInstance).where(
                BusinessAlertInstance.tenant_id == tenant_id,
                BusinessAlertInstance.project_id == project_id,
                BusinessAlertInstance.status.in_(ACTIVE_STATUSES),
            )
        )
        .scalars()
        .all()
    )
    for instance in active_instances:
        if instance.fingerprint in active_fingerprints:
            continue
        if instance.rule_code in DISABLED_REASON:
            continue
        transition(
            session,
            instance,
            "RECOVERED",
            event_type="auto_recovered",
            actor_user_id=actor_user_id,
            note="Condition no longer satisfied on re-evaluation",
            snapshot={"evaluated_at": now.isoformat()},
        )
        recovered += 1

    return {"triggered": triggered, "refreshed": refreshed, "recovered": recovered}


# ---------------------------------------------------------------------------
# Queries & actions
# ---------------------------------------------------------------------------


def _get_instance(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, alert_id: uuid.UUID
) -> BusinessAlertInstance:
    instance = session.execute(
        select(BusinessAlertInstance).where(
            BusinessAlertInstance.id == alert_id,
            BusinessAlertInstance.tenant_id == tenant_id,
            BusinessAlertInstance.project_id == project_id,
        )
    ).scalar_one_or_none()
    if instance is None:
        raise NotFoundError("Alert not found")
    return instance


def list_alerts(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    status_filter: str | None = None,
    severity: str | None = None,
    rule_code: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    conditions = [
        BusinessAlertInstance.tenant_id == tenant_id,
        BusinessAlertInstance.project_id == project_id,
    ]
    if status_filter:
        if status_filter not in ALERT_STATUSES:
            raise ValidationError("Invalid status filter", code="invalid_status")
        conditions.append(BusinessAlertInstance.status == status_filter)
    if severity:
        conditions.append(BusinessAlertInstance.severity == severity)
    if rule_code:
        conditions.append(BusinessAlertInstance.rule_code == rule_code)
    total = session.execute(
        select(func.count()).select_from(BusinessAlertInstance).where(*conditions)
    ).scalar_one()
    rows = list(
        session.execute(
            select(BusinessAlertInstance)
            .where(*conditions)
            .order_by(
                BusinessAlertInstance.last_evaluated_at.desc(), BusinessAlertInstance.id.desc()
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return {
        "project_id": str(project_id),
        "items": [_instance_out(r) for r in rows],
        "page": page,
        "page_size": page_size,
        "total": int(total or 0),
    }


def get_alert_detail(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, alert_id: uuid.UUID
) -> dict[str, Any]:
    instance = _get_instance(session, tenant_id, project_id, alert_id)
    events = list(
        session.execute(
            select(BusinessAlertEvent)
            .where(BusinessAlertEvent.instance_id == instance.id)
            .order_by(BusinessAlertEvent.created_at.asc(), BusinessAlertEvent.id.asc())
        )
        .scalars()
        .all()
    )
    return _instance_out(instance, events)


def assign_alert(
    session: Session,
    principal: Any,
    project_id: uuid.UUID,
    alert_id: uuid.UUID,
    *,
    assignee_user_id: uuid.UUID,
    note: str | None = None,
) -> dict[str, Any]:
    from app.modules.identity.models import User

    instance = _get_instance(session, principal.tenant_id, project_id, alert_id)
    assignee = session.execute(select(User).where(User.id == assignee_user_id)).scalar_one_or_none()
    if assignee is None:
        raise NotFoundError("Assignee not found")
    transition(
        session,
        instance,
        "ASSIGNED",
        event_type="assigned",
        actor_user_id=principal.user_id,
        note=note,
        snapshot={"assignee_user_id": str(assignee_user_id)},
    )
    instance.assignee_user_id = assignee_user_id
    session.flush()
    audit(
        session,
        principal,
        "business_alert.assign",
        "business_alert_instance",
        instance.id,
        {"assignee_user_id": str(assignee_user_id), "note": note},
    )
    return _instance_out(instance)


def resolve_alert(
    session: Session,
    principal: Any,
    project_id: uuid.UUID,
    alert_id: uuid.UUID,
    *,
    action: str,
    note: str | None = None,
) -> dict[str, Any]:
    if action not in ("resolve", "close", "escalate", "reopen"):
        raise ValidationError("action must be resolve|close|escalate|reopen", code="invalid_action")
    instance = _get_instance(session, principal.tenant_id, project_id, alert_id)
    if action == "resolve":
        instance.resolved_by = principal.user_id
        transition(
            session,
            instance,
            "RESOLVED",
            event_type="resolved",
            actor_user_id=principal.user_id,
            note=note,
        )
    elif action == "close":
        transition(
            session,
            instance,
            "CLOSED",
            event_type="closed",
            actor_user_id=principal.user_id,
            note=note,
        )
    elif action == "escalate":
        instance.escalation_level = (instance.escalation_level or 0) + 1
        transition(
            session,
            instance,
            "ESCALATED",
            event_type="escalated",
            actor_user_id=principal.user_id,
            note=note,
            snapshot={"escalation_level": instance.escalation_level},
        )
    else:  # reopen
        transition(
            session,
            instance,
            "OPEN",
            event_type="reopened",
            actor_user_id=principal.user_id,
            note=note,
        )
        instance.assignee_user_id = None
        instance.resolved_by = None
        instance.resolved_at = None
        instance.closed_at = None
        instance.resolve_note = None
    session.flush()
    audit(
        session,
        principal,
        f"business_alert.{action}",
        "business_alert_instance",
        instance.id,
        {"action": action, "note": note, "status": instance.status},
    )
    return _instance_out(instance)


def evaluate_tenant_projects(
    session: Session, tenant_id: uuid.UUID, *, project_id: uuid.UUID | None = None
) -> dict[str, int]:
    from app.modules.project.models import Project

    conditions = [Project.tenant_id == tenant_id, Project.deleted_at.is_(None)]
    if project_id is not None:
        conditions.append(Project.id == project_id)
    ids = [row[0] for row in session.execute(select(Project.id).where(*conditions)).all()]
    totals = {"projects": 0, "triggered": 0, "refreshed": 0, "recovered": 0}
    for pid in ids:
        res = evaluate_project(session, tenant_id, pid)
        totals["projects"] += 1
        totals["triggered"] += res["triggered"]
        totals["refreshed"] += res["refreshed"]
        totals["recovered"] += res["recovered"]
    return totals
