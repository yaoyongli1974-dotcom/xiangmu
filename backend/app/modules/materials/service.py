"""Materials master data, stock ledger (moving weighted average) and movements."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.pagination import PageParams
from app.core.tenant_dependencies import Principal
from app.modules.cost import ledger
from app.modules.materials.models import (
    Material,
    MaterialAdjustment,
    MaterialCategory,
    MaterialIssue,
    MaterialIssueItem,
    MaterialReceipt,
    MaterialReturn,
    MaterialReturnItem,
    MaterialStockBalance,
    MaterialStockTransaction,
    MaterialUnit,
    Warehouse,
)
from app.modules.materials.schemas import (
    AdjustmentCreate,
    AdjustmentOut,
    CategoryIn,
    CategoryOut,
    IssueCreate,
    IssueItemOut,
    IssueOut,
    MaterialCreate,
    MaterialOut,
    MaterialUpdate,
    ReturnCreate,
    ReturnOut,
    StockBalanceOut,
    StockTxnOut,
    UnitIn,
    UnitOut,
    WarehouseCreate,
    WarehouseOut,
)
from app.modules.v010_common import (
    ZERO,
    audit,
    category_by_code,
    check_idempotency,
    fingerprint,
    q2,
    q4,
    q6,
)

# --- master data -----------------------------------------------------------


def list_categories(session: Session, tenant_id: uuid.UUID, params: PageParams) -> tuple[list[CategoryOut], int]:
    stmt = select(MaterialCategory).where(MaterialCategory.tenant_id == tenant_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(MaterialCategory.sort_no, MaterialCategory.code).offset(params.offset).limit(params.limit)).scalars().all()
    return [CategoryOut.model_validate(r) for r in rows], int(total)


def create_category(session: Session, principal: Principal, payload: CategoryIn) -> CategoryOut:
    exists = session.execute(select(MaterialCategory.id).where(MaterialCategory.tenant_id == principal.tenant_id, MaterialCategory.code == payload.code)).scalar_one_or_none()
    if exists:
        raise ConflictError("Material category code exists", code="code_exists")
    row = MaterialCategory(tenant_id=principal.tenant_id, **payload.model_dump())
    session.add(row)
    session.flush()
    audit(session, principal, "material_category.created", "material_category", row.id, {"code": row.code})
    out = CategoryOut.model_validate(row)
    session.commit()
    return out


def list_units(session: Session, tenant_id: uuid.UUID, params: PageParams) -> tuple[list[UnitOut], int]:
    stmt = select(MaterialUnit).where(MaterialUnit.tenant_id == tenant_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(MaterialUnit.code).offset(params.offset).limit(params.limit)).scalars().all()
    return [UnitOut.model_validate(r) for r in rows], int(total)


def create_unit(session: Session, principal: Principal, payload: UnitIn) -> UnitOut:
    exists = session.execute(select(MaterialUnit.id).where(MaterialUnit.tenant_id == principal.tenant_id, MaterialUnit.code == payload.code)).scalar_one_or_none()
    if exists:
        raise ConflictError("Material unit code exists", code="code_exists")
    row = MaterialUnit(tenant_id=principal.tenant_id, **payload.model_dump())
    session.add(row)
    session.flush()
    audit(session, principal, "material_unit.created", "material_unit", row.id, {"code": row.code})
    out = UnitOut.model_validate(row)
    session.commit()
    return out


def list_materials(session: Session, tenant_id: uuid.UUID, params: PageParams, *, keyword: str | None = None, category_id: uuid.UUID | None = None, status_filter: str | None = None) -> tuple[list[MaterialOut], int]:
    stmt = select(Material).where(Material.tenant_id == tenant_id)
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(or_(Material.name.ilike(like), Material.material_code.ilike(like), Material.spec.ilike(like)))
    if category_id:
        stmt = stmt.where(Material.category_id == category_id)
    if status_filter:
        stmt = stmt.where(Material.status == status_filter)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(Material.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [MaterialOut.model_validate(r) for r in rows], int(total)


def get_material(session: Session, tenant_id: uuid.UUID, material_id: uuid.UUID) -> MaterialOut:
    row = session.execute(select(Material).where(Material.id == material_id, Material.tenant_id == tenant_id)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Material not found")
    return MaterialOut.model_validate(row)


def create_material(session: Session, principal: Principal, payload: MaterialCreate) -> MaterialOut:
    exists = session.execute(select(Material.id).where(Material.tenant_id == principal.tenant_id, Material.material_code == payload.material_code)).scalar_one_or_none()
    if exists:
        raise ConflictError("Material code exists", code="material_code_exists")
    unit = session.execute(select(MaterialUnit).where(MaterialUnit.id == payload.base_unit_id, MaterialUnit.tenant_id == principal.tenant_id)).scalar_one_or_none()
    if unit is None:
        raise NotFoundError("Material unit not found")
    cat = session.execute(select(MaterialCategory).where(MaterialCategory.id == payload.category_id, MaterialCategory.tenant_id == principal.tenant_id)).scalar_one_or_none()
    if cat is None:
        raise NotFoundError("Material category not found")
    row = Material(tenant_id=principal.tenant_id, created_by=principal.user_id, **payload.model_dump())
    session.add(row)
    session.flush()
    audit(session, principal, "material.created", "material", row.id, {"material_code": row.material_code})
    out = MaterialOut.model_validate(row)
    session.commit()
    return out


def update_material(session: Session, principal: Principal, material_id: uuid.UUID, payload: MaterialUpdate) -> MaterialOut:
    row = session.execute(select(Material).where(Material.id == material_id, Material.tenant_id == principal.tenant_id)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Material not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(row, k, v)
    audit(session, principal, "material.updated", "material", row.id, {"fields": sorted(payload.model_dump(exclude_unset=True).keys())})
    session.flush()
    out = MaterialOut.model_validate(row)
    session.commit()
    return out


# --- warehouses ------------------------------------------------------------


def list_warehouses(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams) -> tuple[list[WarehouseOut], int]:
    stmt = select(Warehouse).where(Warehouse.tenant_id == tenant_id, Warehouse.project_id == project_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(Warehouse.warehouse_no).offset(params.offset).limit(params.limit)).scalars().all()
    return [WarehouseOut.model_validate(r) for r in rows], int(total)


def create_warehouse(session: Session, principal: Principal, project_id: uuid.UUID, payload: WarehouseCreate) -> WarehouseOut:
    exists = session.execute(select(Warehouse.id).where(Warehouse.tenant_id == principal.tenant_id, Warehouse.project_id == project_id, Warehouse.warehouse_no == payload.warehouse_no)).scalar_one_or_none()
    if exists:
        raise ConflictError("Warehouse number exists", code="warehouse_no_exists")
    row = Warehouse(tenant_id=principal.tenant_id, project_id=project_id, **payload.model_dump())
    session.add(row)
    session.flush()
    audit(session, principal, "warehouse.created", "warehouse", row.id, {"warehouse_no": row.warehouse_no, "project_id": str(project_id)})
    out = WarehouseOut.model_validate(row)
    session.commit()
    return out


# --- stock ledger core -----------------------------------------------------


def _lock_balance(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, warehouse_id: uuid.UUID, material_id: uuid.UUID, unit: str) -> MaterialStockBalance:
    balance = session.execute(
        select(MaterialStockBalance)
        .where(
            MaterialStockBalance.tenant_id == tenant_id,
            MaterialStockBalance.warehouse_id == warehouse_id,
            MaterialStockBalance.material_id == material_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if balance is None:
        # Create the zero balance row then lock it (unique constraint secures race).
        balance = MaterialStockBalance(
            tenant_id=tenant_id, project_id=project_id, warehouse_id=warehouse_id,
            material_id=material_id, unit=unit, quantity_on_hand=ZERO, avg_unit_cost=ZERO, total_value=ZERO,
        )
        session.add(balance)
        session.flush()
        balance = session.execute(
            select(MaterialStockBalance).where(MaterialStockBalance.id == balance.id).with_for_update()
        ).scalar_one()
    return balance


def _post_txn(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    material_id: uuid.UUID,
    txn_type: str,
    direction: str,
    quantity: Decimal,
    unit: str,
    unit_cost: Decimal,
    source_domain: str,
    source_id: uuid.UUID,
    source_line_id: uuid.UUID,
    occurred_at: date,
    actor_id: uuid.UUID | None,
    idempotency_key: str | None = None,
    reverses_txn_id: uuid.UUID | None = None,
) -> tuple[MaterialStockTransaction, MaterialStockBalance]:
    if quantity <= 0:
        raise ValidationError("Quantity must be positive", code="non_positive_quantity")
    existing = session.execute(
        select(MaterialStockTransaction).where(
            MaterialStockTransaction.tenant_id == tenant_id,
            MaterialStockTransaction.source_domain == source_domain,
            MaterialStockTransaction.source_id == source_id,
            MaterialStockTransaction.source_line_id == source_line_id,
            MaterialStockTransaction.txn_type == txn_type,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing, session.execute(select(MaterialStockBalance).where(MaterialStockBalance.id == session.execute(select(MaterialStockBalance.id).where(MaterialStockBalance.tenant_id == tenant_id, MaterialStockBalance.warehouse_id == warehouse_id, MaterialStockBalance.material_id == material_id)).scalar_one())).scalar_one()
    balance = _lock_balance(session, tenant_id, project_id, warehouse_id, material_id, unit)
    quantity = q4(quantity)
    if direction == "IN":
        unit_cost = q6(unit_cost)
        incoming_value = q2(quantity * unit_cost)
        new_qty = q4(balance.quantity_on_hand + quantity)
        new_val = q2(balance.total_value + incoming_value)
        avg = q6(new_val / new_qty) if new_qty > 0 else ZERO
        amount = incoming_value
    else:
        if balance.quantity_on_hand < quantity:
            raise ConflictError("Insufficient stock", code="insufficient_stock", details={"available": str(balance.quantity_on_hand), "requested": str(quantity)})
        new_qty = q4(balance.quantity_on_hand - quantity)
        if new_qty == 0:
            amount = balance.total_value
            unit_cost = q6(amount / quantity) if quantity > 0 else ZERO
            new_val = ZERO
            avg = ZERO
        else:
            if unit_cost <= 0:
                unit_cost = balance.avg_unit_cost
            unit_cost = q6(unit_cost)
            amount = q2(quantity * unit_cost)
            new_val = q2(balance.total_value - amount)
            if new_val < 0:
                new_val = ZERO
            avg = q6(new_val / new_qty) if new_qty > 0 else ZERO
    balance.quantity_on_hand = new_qty
    balance.total_value = new_val
    balance.avg_unit_cost = avg
    balance.version = balance.version + 1
    txn = MaterialStockTransaction(
        tenant_id=tenant_id, project_id=project_id, warehouse_id=warehouse_id,
        material_id=material_id, txn_no=f"ST-{uuid.uuid4().hex[:12].upper()}",
        txn_type=txn_type, direction=direction, quantity=quantity, unit=unit,
        unit_cost=q6(unit_cost), amount=q2(amount),
        balance_quantity_after=new_qty, balance_value_after=new_val,
        source_domain=source_domain, source_id=source_id, source_line_id=source_line_id,
        reverses_txn_id=reverses_txn_id, occurred_at=occurred_at,
        idempotency_key=idempotency_key, created_by=actor_id,
    )
    session.add(txn)
    session.flush()
    return txn, balance


def receive_from_purchase(
    session: Session,
    *,
    principal: Principal,
    project_id: uuid.UUID,
    purchase_receipt_id: uuid.UUID,
    purchase_receipt_item_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    material_id: uuid.UUID,
    quantity: Decimal,
    unit_cost: Decimal,
    occurred_at: date,
) -> MaterialReceipt:
    """Called by procurement receipt posting inside the same transaction."""
    warehouse = session.execute(
        select(Warehouse).where(
            Warehouse.id == warehouse_id, Warehouse.tenant_id == principal.tenant_id,
            Warehouse.project_id == project_id, Warehouse.status == "active",
        )
    ).scalar_one_or_none()
    if warehouse is None:
        raise NotFoundError("Warehouse not found")
    material = session.execute(
        select(Material).where(Material.id == material_id, Material.tenant_id == principal.tenant_id)
    ).scalar_one_or_none()
    if material is None:
        raise NotFoundError("Material not found")
    if material.status != "active":
        raise ValidationError("Material is disabled", code="material_disabled")
    unit_row = session.execute(select(MaterialUnit).where(MaterialUnit.id == material.base_unit_id)).scalar_one()
    existing_receipt = session.execute(
        select(MaterialReceipt).where(
            MaterialReceipt.tenant_id == principal.tenant_id,
            MaterialReceipt.purchase_receipt_item_id == purchase_receipt_item_id,
        )
    ).scalar_one_or_none()
    if existing_receipt is not None:
        raise ConflictError("Purchase receipt item already stocked in", code="duplicate_stock_in")
    receipt_row = MaterialReceipt(
        tenant_id=principal.tenant_id, project_id=project_id,
        receipt_no=f"MR-{uuid.uuid4().hex[:12].upper()}",
        purchase_receipt_id=purchase_receipt_id,
        purchase_receipt_item_id=purchase_receipt_item_id,
        warehouse_id=warehouse_id, material_id=material_id,
        quantity=q4(quantity), unit=unit_row.code,
        unit_cost=q6(unit_cost), amount=q2(q4(quantity) * q6(unit_cost)),
        status="posted", created_by=principal.user_id,
    )
    session.add(receipt_row)
    txn, _ = _post_txn(
        session, tenant_id=principal.tenant_id, project_id=project_id,
        warehouse_id=warehouse_id, material_id=material_id,
        txn_type="purchase_receipt", direction="IN", quantity=quantity,
        unit=unit_row.code, unit_cost=unit_cost,
        source_domain="purchase_receipt",
        source_id=purchase_receipt_id, source_line_id=purchase_receipt_item_id,
        occurred_at=occurred_at, actor_id=principal.user_id,
    )
    receipt_row.amount = txn.amount
    receipt_row.unit_cost = txn.unit_cost
    session.flush()
    audit(session, principal, "material.received", "material_receipt", receipt_row.id, {"purchase_receipt_id": str(purchase_receipt_id), "material_id": str(material_id), "quantity": str(quantity), "amount": str(txn.amount)})
    return receipt_row


def reverse_purchase_receipt_item(
    session: Session,
    *,
    principal: Principal,
    purchase_receipt_id: uuid.UUID,
    purchase_receipt_item_id: uuid.UUID,
    quantity: Decimal,
    occurred_at: date,
    reason: str,
    source_id: uuid.UUID,
    source_line_id: uuid.UUID,
) -> MaterialStockTransaction:
    """Purchase return: stock OUT for returned quantity."""
    receipt = session.execute(
        select(MaterialReceipt).where(
            MaterialReceipt.tenant_id == principal.tenant_id,
            MaterialReceipt.purchase_receipt_item_id == purchase_receipt_item_id,
        )
    ).scalar_one_or_none()
    if receipt is None:
        raise NotFoundError("Material receipt not found")
    original_txn = session.execute(
        select(MaterialStockTransaction).where(
            MaterialStockTransaction.tenant_id == principal.tenant_id,
            MaterialStockTransaction.source_domain == "purchase_receipt",
            MaterialStockTransaction.source_id == purchase_receipt_id,
            MaterialStockTransaction.source_line_id == purchase_receipt_item_id,
            MaterialStockTransaction.txn_type == "purchase_receipt",
        )
    ).scalar_one_or_none()
    txn, _ = _post_txn(
        session, tenant_id=principal.tenant_id, project_id=receipt.project_id,
        warehouse_id=receipt.warehouse_id, material_id=receipt.material_id,
        txn_type="purchase_return", direction="OUT", quantity=quantity,
        unit=receipt.unit, unit_cost=receipt.unit_cost,
        source_domain="purchase_return", source_id=source_id, source_line_id=source_line_id,
        occurred_at=occurred_at, actor_id=principal.user_id,
        reverses_txn_id=original_txn.id if original_txn else None,
    )
    audit(session, principal, "material.adjusted", "material_stock_transaction", txn.id, {"type": "purchase_return", "quantity": str(quantity), "reason": reason})
    return txn


# --- issues ----------------------------------------------------------------


def _material_unit(session: Session, tenant_id: uuid.UUID, material_id: uuid.UUID) -> tuple[Material, str]:
    material = session.execute(select(Material).where(Material.id == material_id, Material.tenant_id == tenant_id)).scalar_one_or_none()
    if material is None:
        raise NotFoundError("Material not found")
    if material.status != "active":
        raise ValidationError("Material is disabled", code="material_disabled")
    unit_row = session.execute(select(MaterialUnit).where(MaterialUnit.id == material.base_unit_id)).scalar_one()
    return material, unit_row.code


def _issue_out(session: Session, issue: MaterialIssue) -> IssueOut:
    items = session.execute(select(MaterialIssueItem).where(MaterialIssueItem.issue_id == issue.id).order_by(MaterialIssueItem.line_no)).scalars().all()
    out = IssueOut.model_validate(issue)
    out.items = [IssueItemOut.model_validate(i) for i in items]
    return out


def create_issue(
    session: Session, principal: Principal, project_id: uuid.UUID, payload: IssueCreate, *, idempotency_key: str | None = None
) -> IssueOut:
    fp_payload = payload.model_dump(mode="json")
    existing = check_idempotency(session, MaterialIssue, tenant_id=principal.tenant_id, idempotency_key=idempotency_key, request_payload=fp_payload, resource_label="material issue")
    if existing is not None:
        return _issue_out(session, existing)
    warehouse = session.execute(
        select(Warehouse).where(Warehouse.id == payload.warehouse_id, Warehouse.tenant_id == principal.tenant_id, Warehouse.project_id == project_id, Warehouse.status == "active")
    ).scalar_one_or_none()
    if warehouse is None:
        raise NotFoundError("Warehouse not found")
    issue = MaterialIssue(
        tenant_id=principal.tenant_id, project_id=project_id,
        issue_no=f"MI-{uuid.uuid4().hex[:12].upper()}", warehouse_id=payload.warehouse_id,
        issued_at=payload.issued_at, issued_to=payload.issued_to, description=payload.description,
        status="posted", idempotency_key=idempotency_key,
        request_fingerprint=fingerprint(fp_payload) if idempotency_key else None,
        created_by=principal.user_id,
    )
    session.add(issue)
    session.flush()
    # Lock balance rows in deterministic (material_id) order to avoid deadlocks.
    # Pre-create the item rows so txn source_line_id can equal the item id, then
    # lock balances in deterministic (material_id) order before posting.
    prepared: list[tuple[Any, MaterialIssueItem, str]] = []
    for idx, item in enumerate(sorted(payload.items, key=lambda i: str(i.material_id)), start=1):
        material, unit_code = _material_unit(session, principal.tenant_id, item.material_id)
        issue_item = MaterialIssueItem(
            tenant_id=principal.tenant_id, project_id=project_id, issue_id=issue.id,
            line_no=idx, material_id=item.material_id, quantity=q4(item.quantity),
            unit=unit_code, unit_cost=ZERO, amount=ZERO,
            wbs_node_id=item.wbs_node_id, quantity_item_id=item.quantity_item_id, task_id=item.task_id,
        )
        session.add(issue_item)
        session.flush()
        prepared.append((item, issue_item, unit_code))
    for item, _issue_item, unit_code in prepared:
        _lock_balance(session, principal.tenant_id, project_id, payload.warehouse_id, item.material_id, unit_code)
    for item, issue_item, unit_code in prepared:
        txn, _balance = _post_txn(
            session, tenant_id=principal.tenant_id, project_id=project_id,
            warehouse_id=payload.warehouse_id, material_id=item.material_id,
            txn_type="project_issue", direction="OUT", quantity=item.quantity,
            unit=unit_code, unit_cost=ZERO,
            source_domain="material_issue", source_id=issue.id, source_line_id=issue_item.id,
            occurred_at=payload.issued_at, actor_id=principal.user_id,
        )
        issue_item.unit_cost = txn.unit_cost
        issue_item.amount = txn.amount
        category = category_by_code(session, principal.tenant_id, "MATERIAL")
        ledger.post_actual(
            session, tenant_id=principal.tenant_id, project_id=project_id,
            source_domain="material_issue", source_id=issue.id, source_line_id=issue_item.id,
            source_version=1, cost_category_id=category.id, wbs_node_id=item.wbs_node_id,
            amount=txn.amount, occurred_at=payload.issued_at, actor_id=principal.user_id,
            description=f"Material issue {issue.issue_no}", currency="CNY",
        )
    audit(session, principal, "material.issued", "material_issue", issue.id, {"issue_no": issue.issue_no, "items": len(payload.items)})
    out = _issue_out(session, issue)
    session.commit()
    return out


def list_issues(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams) -> tuple[list[IssueOut], int]:
    stmt = select(MaterialIssue).where(MaterialIssue.tenant_id == tenant_id, MaterialIssue.project_id == project_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(MaterialIssue.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [_issue_out(session, r) for r in rows], int(total)


def get_issue(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, issue_id: uuid.UUID) -> IssueOut:
    row = session.execute(select(MaterialIssue).where(MaterialIssue.id == issue_id, MaterialIssue.tenant_id == tenant_id, MaterialIssue.project_id == project_id)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Material issue not found")
    return _issue_out(session, row)


def create_return(session: Session, principal: Principal, project_id: uuid.UUID, payload: ReturnCreate) -> ReturnOut:
    issue = session.execute(
        select(MaterialIssue).where(MaterialIssue.id == payload.issue_id, MaterialIssue.tenant_id == principal.tenant_id, MaterialIssue.project_id == project_id)
    ).scalar_one_or_none()
    if issue is None:
        raise NotFoundError("Material issue not found")
    if issue.status != "posted":
        raise ConflictError("Issue is not posted", code="invalid_status")
    ret = MaterialReturn(
        tenant_id=principal.tenant_id, project_id=project_id,
        return_no=f"MT-{uuid.uuid4().hex[:12].upper()}", issue_id=issue.id,
        warehouse_id=issue.warehouse_id, returned_at=payload.returned_at, reason=payload.reason,
        status="posted", created_by=principal.user_id,
    )
    session.add(ret)
    session.flush()
    for item in payload.items:
        issue_item = session.execute(
            select(MaterialIssueItem)
            .where(MaterialIssueItem.id == item.issue_item_id, MaterialIssueItem.issue_id == issue.id, MaterialIssueItem.tenant_id == principal.tenant_id)
            .with_for_update()
        ).scalar_one_or_none()
        if issue_item is None:
            raise NotFoundError("Material issue item not found")
        remaining = q4(issue_item.quantity - issue_item.returned_quantity)
        if item.quantity <= 0 or item.quantity > remaining:
            raise ConflictError("Return quantity exceeds returnable quantity", code="over_return", details={"returnable": str(remaining)})
        txn, _ = _post_txn(
            session, tenant_id=principal.tenant_id, project_id=project_id,
            warehouse_id=issue.warehouse_id, material_id=issue_item.material_id,
            txn_type="project_return", direction="IN", quantity=item.quantity,
            unit=issue_item.unit, unit_cost=issue_item.unit_cost,
            source_domain="material_return", source_id=ret.id, source_line_id=issue_item.id,
            occurred_at=payload.returned_at, actor_id=principal.user_id,
        )
        issue_item.returned_quantity = q4(issue_item.returned_quantity + item.quantity)
        session.add(MaterialReturnItem(
            tenant_id=principal.tenant_id, project_id=project_id, return_id=ret.id,
            issue_item_id=issue_item.id, material_id=issue_item.material_id,
            quantity=q4(item.quantity), unit=issue_item.unit,
            unit_cost=issue_item.unit_cost, amount=txn.amount,
        ))
        original_entry = ledger.get_entry_by_source(session, principal.tenant_id, "material_issue", issue.id, issue_item.id)
        if original_entry is not None:
            ledger.reverse_actual(
                session, tenant_id=principal.tenant_id, original_entry_id=original_entry.id,
                source_domain="material_return", source_id=ret.id, source_line_id=issue_item.id,
                amount=txn.amount, occurred_at=payload.returned_at, actor_id=principal.user_id,
                description=f"Material return {ret.return_no}",
            )
        session.flush()
    audit(session, principal, "material.returned", "material_return", ret.id, {"return_no": ret.return_no, "issue_id": str(issue.id)})
    out = ReturnOut.model_validate(ret)
    session.commit()
    return out


def list_returns(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams) -> tuple[list[ReturnOut], int]:
    stmt = select(MaterialReturn).where(MaterialReturn.tenant_id == tenant_id, MaterialReturn.project_id == project_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(MaterialReturn.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [ReturnOut.model_validate(r) for r in rows], int(total)


def create_adjustment(session: Session, principal: Principal, project_id: uuid.UUID, payload: AdjustmentCreate) -> AdjustmentOut:
    warehouse = session.execute(
        select(Warehouse).where(Warehouse.id == payload.warehouse_id, Warehouse.tenant_id == principal.tenant_id, Warehouse.project_id == project_id, Warehouse.status == "active")
    ).scalar_one_or_none()
    if warehouse is None:
        raise NotFoundError("Warehouse not found")
    material, unit_code = _material_unit(session, principal.tenant_id, payload.material_id)
    balance = _lock_balance(session, principal.tenant_id, project_id, payload.warehouse_id, payload.material_id, unit_code)
    direction = "IN" if payload.adjustment_type == "adjustment_in" else "OUT"
    adj_id = uuid.uuid4()
    if payload.adjustment_type == "adjustment_out" and payload.unit_cost == 0:
        unit_cost = balance.avg_unit_cost
    else:
        unit_cost = payload.unit_cost
    txn, _ = _post_txn(
        session, tenant_id=principal.tenant_id, project_id=project_id,
        warehouse_id=payload.warehouse_id, material_id=payload.material_id,
        txn_type=payload.adjustment_type, direction=direction, quantity=payload.quantity,
        unit=unit_code, unit_cost=unit_cost,
        source_domain="material_adjustment", source_id=adj_id, source_line_id=adj_id,
        occurred_at=payload.occurred_at, actor_id=principal.user_id,
    )
    row = MaterialAdjustment(
        id=adj_id, tenant_id=principal.tenant_id, project_id=project_id,
        adjustment_no=f"MA-{uuid.uuid4().hex[:12].upper()}", warehouse_id=payload.warehouse_id,
        material_id=payload.material_id, adjustment_type=payload.adjustment_type,
        quantity=q4(payload.quantity), unit=unit_code, unit_cost=txn.unit_cost,
        amount=txn.amount, reason=payload.reason, occurred_at=payload.occurred_at,
        created_by=principal.user_id,
    )
    session.add(row)
    session.flush()
    audit(session, principal, "material.adjusted", "material_adjustment", row.id, {"adjustment_no": row.adjustment_no, "type": payload.adjustment_type, "quantity": str(payload.quantity), "reason": payload.reason})
    out = AdjustmentOut.model_validate(row)
    session.commit()
    return out


def list_adjustments(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams) -> tuple[list[AdjustmentOut], int]:
    stmt = select(MaterialAdjustment).where(MaterialAdjustment.tenant_id == tenant_id, MaterialAdjustment.project_id == project_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(MaterialAdjustment.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [AdjustmentOut.model_validate(r) for r in rows], int(total)


def list_stock(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams, *, warehouse_id: uuid.UUID | None = None, material_id: uuid.UUID | None = None) -> tuple[list[StockBalanceOut], int]:
    stmt = select(MaterialStockBalance).where(MaterialStockBalance.tenant_id == tenant_id, MaterialStockBalance.project_id == project_id)
    if warehouse_id:
        stmt = stmt.where(MaterialStockBalance.warehouse_id == warehouse_id)
    if material_id:
        stmt = stmt.where(MaterialStockBalance.material_id == material_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(MaterialStockBalance.updated_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [StockBalanceOut.model_validate(r) for r in rows], int(total)


def list_transactions(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, params: PageParams, *, warehouse_id: uuid.UUID | None = None, material_id: uuid.UUID | None = None, txn_type: str | None = None) -> tuple[list[StockTxnOut], int]:
    stmt = select(MaterialStockTransaction).where(MaterialStockTransaction.tenant_id == tenant_id, MaterialStockTransaction.project_id == project_id)
    if warehouse_id:
        stmt = stmt.where(MaterialStockTransaction.warehouse_id == warehouse_id)
    if material_id:
        stmt = stmt.where(MaterialStockTransaction.material_id == material_id)
    if txn_type:
        stmt = stmt.where(MaterialStockTransaction.txn_type == txn_type)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = session.execute(stmt.order_by(MaterialStockTransaction.created_at.desc()).offset(params.offset).limit(params.limit)).scalars().all()
    return [StockTxnOut.model_validate(r) for r in rows], int(total)
