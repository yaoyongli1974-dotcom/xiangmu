"""Cost category and project cost record business services."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.pagination import PageParams
from app.core.tenant_dependencies import Principal
from app.modules.audit.service import record_audit
from app.modules.contracts.access import ensure_project_visible
from app.modules.contracts.models import Contract
from app.modules.cost.models import CostCategory, CostRecordHistory, ProjectCostRecord
from app.modules.cost.schemas import (
    CostCategoryCreate,
    CostCategoryOut,
    CostCategoryTotal,
    CostCategoryUpdate,
    CostHistoryOut,
    CostRecordCreate,
    CostRecordOut,
    CostRecordUpdate,
    CostSummaryOut,
)
from app.modules.project.models import Project

ZERO = Decimal("0.00")

DEFAULT_CATEGORIES: tuple[tuple[str, str, str, int], ...] = (
    ("LABOR", "人工成本", "人工及劳务费用", 1),
    ("MATERIAL", "材料成本", "材料采购及耗用费用", 2),
    ("EQUIPMENT", "设备成本", "设备采购及安装费用", 3),
    ("SUBCONTRACT", "分包成本", "专业及劳务分包费用", 4),
    ("MACHINERY", "机械使用成本", "机械设备使用费用", 5),
    ("TRANSPORT", "运输成本", "运输及物流费用", 6),
    ("OTHER", "其他费用", "其他项目相关费用", 7),
)


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))


def ensure_default_categories(session: Session, tenant_id: uuid.UUID) -> None:
    existing = session.execute(
        select(func.count()).select_from(CostCategory).where(CostCategory.tenant_id == tenant_id)
    ).scalar_one()
    if int(existing) > 0:
        return
    for code, name, description, sort_no in DEFAULT_CATEGORIES:
        session.add(
            CostCategory(
                tenant_id=tenant_id,
                code=code,
                name=name,
                description=description,
                status="active",
                sort_no=sort_no,
            )
        )
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise


def list_categories(session: Session, tenant_id: uuid.UUID) -> list[CostCategoryOut]:
    ensure_default_categories(session, tenant_id)
    rows = (
        session.execute(
            select(CostCategory)
            .where(CostCategory.tenant_id == tenant_id)
            .order_by(CostCategory.sort_no.asc(), CostCategory.code.asc())
        )
        .scalars()
        .all()
    )
    out = [CostCategoryOut.model_validate(row) for row in rows]
    session.commit()
    return out


def create_category(
    session: Session,
    principal: Principal,
    payload: CostCategoryCreate,
) -> CostCategoryOut:
    existing = session.execute(
        select(CostCategory.id).where(
            CostCategory.tenant_id == principal.tenant_id,
            CostCategory.code == payload.code,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError("Cost category code already exists", code="category_code_exists")
    category = CostCategory(
        tenant_id=principal.tenant_id,
        code=payload.code,
        name=payload.name,
        description=payload.description,
        status="active",
        sort_no=payload.sort_no,
    )
    session.add(category)
    session.flush()
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="cost_category.created",
        resource_type="cost_category",
        resource_id=category.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={"code": category.code, "name": category.name},
    )
    session.flush()
    out = CostCategoryOut.model_validate(category)
    session.commit()
    return out


def update_category(
    session: Session,
    principal: Principal,
    category_id: uuid.UUID,
    payload: CostCategoryUpdate,
) -> CostCategoryOut:
    category = session.execute(
        select(CostCategory).where(
            CostCategory.id == category_id,
            CostCategory.tenant_id == principal.tenant_id,
        )
    ).scalar_one_or_none()
    if category is None:
        raise NotFoundError("Cost category not found")
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if field in {"name", "status", "sort_no"} and value is None:
            continue
        setattr(category, field, value)
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="cost_category.updated",
        resource_type="cost_category",
        resource_id=category.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={"code": category.code, "fields": sorted(changes.keys())},
    )
    session.flush()
    out = CostCategoryOut.model_validate(category)
    session.commit()
    return out


def _snapshot(record: ProjectCostRecord) -> dict[str, Any]:
    return {
        "project_id": str(record.project_id),
        "contract_id": str(record.contract_id) if record.contract_id else None,
        "cost_category_id": str(record.cost_category_id),
        "cost_no": record.cost_no,
        "cost_name": record.cost_name,
        "amount": str(record.amount),
        "currency": record.currency,
        "occurred_at": record.occurred_at.isoformat(),
        "source_type": record.source_type,
        "source_id": record.source_id,
        "description": record.description,
        "status": record.status,
    }


def _add_history(
    session: Session,
    record: ProjectCostRecord,
    action: str,
    actor_user_id: uuid.UUID | None,
) -> None:
    session.add(
        CostRecordHistory(
            tenant_id=record.tenant_id,
            record_id=record.id,
            action=action,
            snapshot=_snapshot(record),
            actor_user_id=actor_user_id,
        )
    )


def _category_names(
    session: Session, tenant_id: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = session.execute(
        select(CostCategory.id, CostCategory.name).where(
            CostCategory.tenant_id == tenant_id, CostCategory.id.in_(ids)
        )
    ).all()
    return {row[0]: row[1] for row in rows}


def _record_out(record: ProjectCostRecord, category_name: str | None = None) -> CostRecordOut:
    out = CostRecordOut.model_validate(record)
    out.cost_category_name = category_name
    return out


def _get_record(session: Session, tenant_id: uuid.UUID, record_id: uuid.UUID) -> ProjectCostRecord:
    record = session.execute(
        select(ProjectCostRecord).where(
            ProjectCostRecord.id == record_id,
            ProjectCostRecord.tenant_id == tenant_id,
        )
    ).scalar_one_or_none()
    if record is None:
        raise NotFoundError("Cost record not found")
    return record


def _resolve_category(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    category_id: uuid.UUID | None,
    category_code: str | None,
) -> CostCategory:
    ensure_default_categories(session, tenant_id)
    category: CostCategory | None = None
    if category_id is not None:
        category = session.execute(
            select(CostCategory).where(
                CostCategory.id == category_id, CostCategory.tenant_id == tenant_id
            )
        ).scalar_one_or_none()
    elif category_code:
        category = session.execute(
            select(CostCategory).where(
                CostCategory.tenant_id == tenant_id,
                CostCategory.code == category_code,
            )
        ).scalar_one_or_none()
    else:
        raise ValidationError("cost_category_id or cost_category_code is required")
    if category is None:
        raise NotFoundError("Cost category not found")
    if category.status != "active":
        raise ValidationError("Cost category is archived", code="category_archived")
    return category


def _validate_contract(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, contract_id: uuid.UUID | None
) -> None:
    if contract_id is None:
        return
    contract = session.execute(
        select(Contract).where(Contract.id == contract_id, Contract.tenant_id == tenant_id)
    ).scalar_one_or_none()
    if contract is None or contract.project_id != project_id:
        raise ValidationError(
            "Contract does not belong to this project", code="contract_project_mismatch"
        )


def list_records(
    session: Session,
    principal: Principal,
    project_id: uuid.UUID,
    params: PageParams,
    *,
    status_filter: str | None = None,
    category_id: uuid.UUID | None = None,
    contract_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> tuple[list[CostRecordOut], int]:
    ensure_project_visible(session, principal, project_id, permission="cost.read")
    conditions = [
        ProjectCostRecord.tenant_id == principal.tenant_id,
        ProjectCostRecord.project_id == project_id,
    ]
    if status_filter:
        conditions.append(ProjectCostRecord.status == status_filter)
    if category_id:
        conditions.append(ProjectCostRecord.cost_category_id == category_id)
    if contract_id:
        conditions.append(ProjectCostRecord.contract_id == contract_id)
    if date_from:
        conditions.append(ProjectCostRecord.occurred_at >= date_from)
    if date_to:
        conditions.append(ProjectCostRecord.occurred_at <= date_to)
    total = session.execute(
        select(func.count()).select_from(ProjectCostRecord).where(*conditions)
    ).scalar_one()
    records = (
        session.execute(
            select(ProjectCostRecord)
            .where(*conditions)
            .order_by(ProjectCostRecord.occurred_at.desc(), ProjectCostRecord.created_at.desc())
            .offset(params.offset)
            .limit(params.limit)
        )
        .scalars()
        .all()
    )
    names = _category_names(session, principal.tenant_id, [r.cost_category_id for r in records])
    return [_record_out(r, names.get(r.cost_category_id)) for r in records], int(total)


def get_record(session: Session, principal: Principal, record_id: uuid.UUID) -> CostRecordOut:
    record = _get_record(session, principal.tenant_id, record_id)
    ensure_project_visible(session, principal, record.project_id, permission="cost.read")
    names = _category_names(session, principal.tenant_id, [record.cost_category_id])
    return _record_out(record, names.get(record.cost_category_id))


def create_record(
    session: Session,
    principal: Principal,
    project_id: uuid.UUID,
    payload: CostRecordCreate,
) -> CostRecordOut:
    ensure_project_visible(session, principal, project_id, permission="cost.manage")
    project = session.execute(
        select(Project).where(
            Project.id == project_id,
            Project.tenant_id == principal.tenant_id,
            Project.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if project is None:
        raise NotFoundError("Project not found")
    category = _resolve_category(
        session,
        principal.tenant_id,
        category_id=payload.cost_category_id,
        category_code=payload.cost_category_code,
    )
    _validate_contract(session, principal.tenant_id, project_id, payload.contract_id)
    cost_no = payload.cost_no
    if not cost_no:
        count = session.execute(
            select(func.count())
            .select_from(ProjectCostRecord)
            .where(
                ProjectCostRecord.tenant_id == principal.tenant_id,
                ProjectCostRecord.project_id == project_id,
            )
        ).scalar_one()
        cost_no = f"COST-{int(count) + 1:04d}"
    exists = session.execute(
        select(ProjectCostRecord.id).where(
            ProjectCostRecord.tenant_id == principal.tenant_id,
            ProjectCostRecord.project_id == project_id,
            ProjectCostRecord.cost_no == cost_no,
        )
    ).scalar_one_or_none()
    if exists is not None:
        raise ConflictError("Cost number already exists", code="cost_no_exists")
    record = ProjectCostRecord(
        tenant_id=principal.tenant_id,
        project_id=project_id,
        contract_id=payload.contract_id,
        cost_category_id=category.id,
        cost_no=cost_no,
        cost_name=payload.cost_name,
        amount=_money(payload.amount),
        currency=payload.currency.upper(),
        occurred_at=payload.occurred_at,
        source_type=payload.source_type,
        source_id=payload.source_id,
        description=payload.description,
        status="draft",
        recorded_by=principal.user_id,
    )
    session.add(record)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError("Cost number already exists", code="cost_no_exists") from exc
    _add_history(session, record, "created", principal.user_id)
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="cost_record.created",
        resource_type="cost_record",
        resource_id=record.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={
            "project_id": str(project_id),
            "contract_id": str(record.contract_id) if record.contract_id else None,
            "cost_no": record.cost_no,
            "amount": str(record.amount),
            "category": category.code,
        },
    )
    out = _record_out(record, category.name)
    session.commit()
    return out


def update_record(
    session: Session,
    principal: Principal,
    record_id: uuid.UUID,
    payload: CostRecordUpdate,
) -> CostRecordOut:
    record = session.execute(
        select(ProjectCostRecord)
        .where(
            ProjectCostRecord.id == record_id,
            ProjectCostRecord.tenant_id == principal.tenant_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if record is None:
        raise NotFoundError("Cost record not found")
    ensure_project_visible(session, principal, record.project_id, permission="cost.manage")
    if record.status != "draft":
        raise ConflictError("Only draft cost records can be edited", code="invalid_state")
    changes = payload.model_dump(exclude_unset=True)
    if "cost_category_id" in changes and changes["cost_category_id"] is not None:
        category = _resolve_category(
            session,
            principal.tenant_id,
            category_id=changes["cost_category_id"],
            category_code=None,
        )
        record.cost_category_id = category.id
    if "contract_id" in changes:
        if changes["contract_id"] is not None:
            _validate_contract(
                session, principal.tenant_id, record.project_id, changes["contract_id"]
            )
        record.contract_id = changes["contract_id"]
    for field in (
        "cost_name",
        "amount",
        "currency",
        "occurred_at",
        "source_type",
        "source_id",
        "description",
    ):
        if field in changes:
            value = changes[field]
            if value is not None:
                if field == "amount":
                    value = _money(value)
                elif field == "currency":
                    value = value.upper()
            record.__setattr__(field, value)
    _add_history(session, record, "updated", principal.user_id)
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="cost_record.updated",
        resource_type="cost_record",
        resource_id=record.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={
            "project_id": str(record.project_id),
            "fields": sorted(changes.keys()),
            "amount": str(record.amount),
        },
    )
    session.flush()
    names = _category_names(session, principal.tenant_id, [record.cost_category_id])
    out = _record_out(record, names.get(record.cost_category_id))
    session.commit()
    return out


def submit_record(session: Session, principal: Principal, record_id: uuid.UUID) -> CostRecordOut:
    record = session.execute(
        select(ProjectCostRecord)
        .where(
            ProjectCostRecord.id == record_id,
            ProjectCostRecord.tenant_id == principal.tenant_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if record is None:
        raise NotFoundError("Cost record not found")
    ensure_project_visible(session, principal, record.project_id, permission="cost.manage")
    if record.status != "draft":
        raise ConflictError("Only draft cost records can be submitted", code="invalid_state")
    record.status = "submitted"
    record.submitted_by = principal.user_id
    record.submitted_at = datetime.now().astimezone()
    _add_history(session, record, "submitted", principal.user_id)
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="cost_record.submitted",
        resource_type="cost_record",
        resource_id=record.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={"project_id": str(record.project_id), "amount": str(record.amount)},
    )
    session.flush()
    names = _category_names(session, principal.tenant_id, [record.cost_category_id])
    out = _record_out(record, names.get(record.cost_category_id))
    session.commit()
    return out


def confirm_record(session: Session, principal: Principal, record_id: uuid.UUID) -> CostRecordOut:
    record = session.execute(
        select(ProjectCostRecord)
        .where(
            ProjectCostRecord.id == record_id,
            ProjectCostRecord.tenant_id == principal.tenant_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if record is None:
        raise NotFoundError("Cost record not found")
    ensure_project_visible(session, principal, record.project_id, permission="cost.confirm")
    if record.status != "submitted":
        raise ConflictError("Only submitted cost records can be confirmed", code="invalid_state")
    record.status = "confirmed"
    record.confirmed_by = principal.user_id
    record.confirmed_at = datetime.now().astimezone()
    _add_history(session, record, "confirmed", principal.user_id)
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="cost_record.confirmed",
        resource_type="cost_record",
        resource_id=record.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        metadata={"project_id": str(record.project_id), "amount": str(record.amount)},
    )
    session.flush()
    names = _category_names(session, principal.tenant_id, [record.cost_category_id])
    out = _record_out(record, names.get(record.cost_category_id))
    session.commit()
    return out


def reverse_record(
    session: Session, principal: Principal, record_id: uuid.UUID, reason: str
) -> CostRecordOut:
    record = session.execute(
        select(ProjectCostRecord)
        .where(
            ProjectCostRecord.id == record_id,
            ProjectCostRecord.tenant_id == principal.tenant_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if record is None:
        raise NotFoundError("Cost record not found")
    ensure_project_visible(session, principal, record.project_id, permission="cost.confirm")
    if record.status != "confirmed":
        raise ConflictError("Only confirmed cost records can be reversed", code="invalid_state")
    record.status = "reversed"
    record.reversed_by = principal.user_id
    record.reversed_at = datetime.now().astimezone()
    record.reversal_reason = reason
    _add_history(session, record, "reversed", principal.user_id)
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        action="cost_record.reversed",
        resource_type="cost_record",
        resource_id=record.id,
        actor_user_id=principal.user_id,
        actor_membership_id=principal.membership_id,
        reason=reason,
        metadata={"project_id": str(record.project_id), "amount": str(record.amount)},
    )
    session.flush()
    names = _category_names(session, principal.tenant_id, [record.cost_category_id])
    out = _record_out(record, names.get(record.cost_category_id))
    session.commit()
    return out


def list_history(
    session: Session, principal: Principal, record_id: uuid.UUID
) -> list[CostHistoryOut]:
    record = _get_record(session, principal.tenant_id, record_id)
    ensure_project_visible(session, principal, record.project_id, permission="cost.read")
    rows = (
        session.execute(
            select(CostRecordHistory)
            .where(
                CostRecordHistory.tenant_id == principal.tenant_id,
                CostRecordHistory.record_id == record_id,
            )
            .order_by(CostRecordHistory.created_at.asc())
        )
        .scalars()
        .all()
    )
    return [CostHistoryOut.model_validate(row) for row in rows]


def project_cost_summary(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> CostSummaryOut:
    ensure_default_categories(session, tenant_id)
    conditions = [
        ProjectCostRecord.tenant_id == tenant_id,
        ProjectCostRecord.project_id == project_id,
    ]
    if date_from:
        conditions.append(ProjectCostRecord.occurred_at >= date_from)
    if date_to:
        conditions.append(ProjectCostRecord.occurred_at <= date_to)

    def total_for(status: str) -> Decimal:
        value = session.execute(
            select(func.coalesce(func.sum(ProjectCostRecord.amount), 0)).where(
                *conditions, ProjectCostRecord.status == status
            )
        ).scalar_one()
        return _money(Decimal(value))

    confirmed = total_for("confirmed")
    unconfirmed = _money(total_for("draft") + total_for("submitted"))
    reversed_total = total_for("reversed")
    total_registered = _money(confirmed + unconfirmed + reversed_total)
    rows = session.execute(
        select(
            CostCategory.id,
            CostCategory.code,
            CostCategory.name,
            ProjectCostRecord.status,
            func.coalesce(func.sum(ProjectCostRecord.amount), 0),
        )
        .join(CostCategory, CostCategory.id == ProjectCostRecord.cost_category_id)
        .where(*conditions)
        .group_by(
            CostCategory.id,
            CostCategory.code,
            CostCategory.name,
            ProjectCostRecord.status,
        )
        .order_by(CostCategory.sort_no.asc(), CostCategory.code.asc())
    ).all()
    by_category: dict[uuid.UUID, dict[str, Any]] = {}
    for cat_id, code, name, status, amount in rows:
        entry = by_category.setdefault(
            cat_id,
            {
                "category_id": cat_id,
                "category_code": code,
                "category_name": name,
                "confirmed_amount": ZERO,
                "unconfirmed_amount": ZERO,
            },
        )
        value = _money(Decimal(amount))
        if status == "confirmed":
            entry["confirmed_amount"] = _money(entry["confirmed_amount"] + value)
        elif status in ("draft", "submitted"):
            entry["unconfirmed_amount"] = _money(entry["unconfirmed_amount"] + value)
    session.commit()
    return CostSummaryOut(
        project_id=project_id,
        confirmed_cost=confirmed,
        unconfirmed_cost=unconfirmed,
        reversed_cost=reversed_total,
        total_registered_cost=total_registered,
        by_category=[CostCategoryTotal(**entry) for entry in by_category.values()],
    )
