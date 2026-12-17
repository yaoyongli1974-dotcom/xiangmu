"""v0.10.0 real-PostgreSQL concurrency and isolation checks."""

from __future__ import annotations

import threading
import uuid
from datetime import date
from decimal import Decimal

import pytest
from helpers import create_project
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.tenant_dependencies import Principal, bind_tenant_tx
from app.modules.identity.models import TenantMembership, User
from app.modules.materials import service as material_service
from app.modules.materials.schemas import IssueCreate, IssueItemIn
from app.modules.payables import service as payable_service
from app.modules.payables.schemas import (
    PaymentCreate,
    PaymentItemIn,
)
from app.modules.procurement import service as procurement_service
from app.modules.procurement.schemas import ReceiptCreate, ReceiptItemIn

pytestmark = pytest.mark.integration


def _project(client, headers, code):
    p = create_project(client, headers, code=code, name=code)
    for target in ("planned", "active"):
        assert client.post(f"/api/v1/projects/{p['id']}/transition", headers=headers, json={"to_status": target}).status_code == 200
    return p


def _principal(tenant: dict) -> Principal:
    session = SessionLocal()
    session.begin()
    bind_tenant_tx(session, uuid.UUID(tenant["tenant_id"]))
    user = session.execute(select(User).where(User.email == tenant["email"])).scalar_one()
    membership = session.execute(select(TenantMembership).where(TenantMembership.tenant_id == uuid.UUID(tenant["tenant_id"]), TenantMembership.user_id == user.id)).scalar_one()
    session.commit()
    session.close()
    return Principal(user_id=user.id, tenant_id=uuid.UUID(tenant["tenant_id"]), membership_id=membership.id, jti=uuid.uuid4(), email=user.email, full_name=user.full_name, permissions=frozenset({"*"}), roles=("tenant_owner",))


def _sess(p: Principal):
    s = SessionLocal()
    s.begin()
    bind_tenant_tx(s, p.tenant_id, p.user_id)
    return s


def _approver(client, tenant_a, prefix="rev"):
    email = f"{prefix}-{uuid.uuid4().hex[:6]}@example.com"
    client.post("/api/v1/auth/register", json={"email": email, "password": "Passw0rd123", "full_name": "R", "tenant_name": f"H {email}", "tenant_code": f"h-{uuid.uuid4().hex[:6]}"})
    client.post(f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships", headers=tenant_a["headers"], json={"email": email, "role_codes": ["tenant_admin"]})
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _base_data(client, headers, pid, code="CFG"):
    partner = client.post("/api/v1/business-partners", headers=headers, json={"partner_no": f"SUP-{uuid.uuid4().hex[:6]}", "name": "sup", "partner_category": "supplier"}).json()
    cat = client.post("/api/v1/material-categories", headers=headers, json={"code": f"WC{uuid.uuid4().hex[:4]}", "name": "线材"}).json()
    unit = client.post("/api/v1/material-units", headers=headers, json={"code": f"U{uuid.uuid4().hex[:4]}", "name": "米"}).json()
    mat = client.post("/api/v1/materials", headers=headers, json={"material_code": f"M{uuid.uuid4().hex[:6]}", "name": "网线", "base_unit_id": unit["id"], "category_id": cat["id"]}).json()
    wh = client.post(f"/api/v1/projects/{pid}/materials/warehouses", headers=headers, json={"warehouse_no": f"WH{uuid.uuid4().hex[:5]}", "name": "仓"}).json()
    return partner, mat, wh


def test_concurrent_stock_issue_cannot_overdraw(client, tenant_a):
    headers = tenant_a["headers"]
    project = _project(client, headers, f"P-STK-{uuid.uuid4().hex[:5]}")
    pid = project["id"]
    partner, mat, wh = _base_data(client, headers, pid)
    order = client.post(f"/api/v1/projects/{pid}/procurement/orders", headers=headers, json={"supplier_partner_id": partner["id"], "items": [{"material_id": mat["id"], "item_name": "网线", "unit": "米", "quantity": "100", "unit_price": "10"}]}).json()
    principal = _principal(tenant_a)
    s = _sess(principal)
    procurement_service.submit_order(s, principal, uuid.UUID(pid), uuid.UUID(order["id"]))
    s.close()
    appr_headers = _approver(client, tenant_a)
    assert client.post(f"/api/v1/projects/{pid}/procurement/orders/{order['id']}/review", headers=appr_headers, json={"approve": True}).status_code == 200
    s = _sess(principal)
    procurement_service.create_receipt(s, principal, uuid.UUID(pid), ReceiptCreate(order_id=uuid.UUID(order["id"]), warehouse_id=uuid.UUID(wh["id"]), received_at=date.today(), items=[ReceiptItemIn(order_item_id=uuid.UUID(order["items"][0]["id"]), quantity=Decimal("100"))]))
    s.rollback()
    s.close()
    # 5 concurrent issues of 30 each against 100 stock: exactly 3 succeed, 2 conflict, balance 10
    results: list[str] = []
    lock = threading.Lock()
    barrier = threading.Barrier(5)

    def worker(i: int):
        barrier.wait()
        s = _sess(principal)
        try:
            material_service.create_issue(s, principal, uuid.UUID(pid), IssueCreate(warehouse_id=uuid.UUID(wh["id"]), issued_at=date.today(), items=[IssueItemIn(material_id=uuid.UUID(mat["id"]), quantity=Decimal("30"))]))
            with lock:
                results.append("ok")
        except Exception as exc:  # noqa: BLE001
            with lock:
                results.append(type(exc).__name__)
            s.rollback()
        finally:
            if s.in_transaction():
                s.rollback()
            s.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert results.count("ok") == 3, results
    assert results.count("ConflictError") == 2, results
    stock = client.get(f"/api/v1/projects/{pid}/materials/stock", headers=headers, params={"warehouse_id": wh["id"]}).json()
    assert Decimal(stock["items"][0]["quantity_on_hand"]) == Decimal("10")
    assert Decimal(stock["items"][0]["total_value"]) == Decimal("100.00")
    # actual cost = 3 * 300 = 900
    q = client.get(f"/api/v1/projects/{pid}/cost/four-quadrants", headers=headers).json()
    assert Decimal(q["actual_amount"]) == Decimal("900.00")


def test_concurrent_receipts_cannot_over_receive(client, tenant_a):
    headers = tenant_a["headers"]
    project = _project(client, headers, f"P-RCV-{uuid.uuid4().hex[:5]}")
    pid = project["id"]
    partner, mat, wh = _base_data(client, headers, pid)
    order = client.post(f"/api/v1/projects/{pid}/procurement/orders", headers=headers, json={"supplier_partner_id": partner["id"], "items": [{"material_id": mat["id"], "item_name": "网线", "unit": "米", "quantity": "100", "unit_price": "10"}]}).json()
    principal = _principal(tenant_a)
    s = _sess(principal)
    procurement_service.submit_order(s, principal, uuid.UUID(pid), uuid.UUID(order["id"]))
    s.close()
    appr_headers = _approver(client, tenant_a)
    assert client.post(f"/api/v1/projects/{pid}/procurement/orders/{order['id']}/review", headers=appr_headers, json={"approve": True}).status_code == 200
    results: list[str] = []
    lock = threading.Lock()
    barrier = threading.Barrier(3)

    def worker():
        barrier.wait()
        s = _sess(principal)
        try:
            procurement_service.create_receipt(s, principal, uuid.UUID(pid), ReceiptCreate(order_id=uuid.UUID(order["id"]), warehouse_id=uuid.UUID(wh["id"]), received_at=date.today(), items=[ReceiptItemIn(order_item_id=uuid.UUID(order["items"][0]["id"]), quantity=Decimal("60"))]))
            with lock:
                results.append("ok")
        except Exception as exc:  # noqa: BLE001
            with lock:
                results.append(type(exc).__name__)
            s.rollback()
        finally:
            if s.in_transaction():
                s.rollback()
            s.close()

    threads = [threading.Thread(target=worker) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert results.count("ok") == 1, results
    order_after = client.get(f"/api/v1/projects/{pid}/procurement/orders/{order['id']}", headers=headers).json()
    assert Decimal(order_after["items"][0]["received_quantity"]) == Decimal("60")
    receipts = client.get(f"/api/v1/projects/{pid}/procurement/receipts", headers=headers).json()
    assert receipts["total"] == 1


def test_concurrent_payment_and_duplicate_idempotency(client, tenant_a):
    headers = tenant_a["headers"]
    project = _project(client, headers, f"P-PAY-{uuid.uuid4().hex[:5]}")
    pid = project["id"]
    partner, mat, wh = _base_data(client, headers, pid)
    order = client.post(f"/api/v1/projects/{pid}/procurement/orders", headers=headers, json={"supplier_partner_id": partner["id"], "items": [{"material_id": mat["id"], "item_name": "网线", "unit": "米", "quantity": "100", "unit_price": "100"}]}).json()
    principal = _principal(tenant_a)
    s = _sess(principal)
    procurement_service.submit_order(s, principal, uuid.UUID(pid), uuid.UUID(order["id"]))
    s.close()
    appr_headers = _approver(client, tenant_a)
    assert client.post(f"/api/v1/projects/{pid}/procurement/orders/{order['id']}/review", headers=appr_headers, json={"approve": True}).status_code == 200
    s = _sess(principal)
    procurement_service.create_receipt(s, principal, uuid.UUID(pid), ReceiptCreate(order_id=uuid.UUID(order["id"]), warehouse_id=uuid.UUID(wh["id"]), received_at=date.today(), items=[ReceiptItemIn(order_item_id=uuid.UUID(order["items"][0]["id"]), quantity=Decimal("60"))]))
    s.close()
    payable = client.get(f"/api/v1/projects/{pid}/payables", headers=headers).json()["items"][0]
    pi_id = payable["items"][0]["id"]
    app = client.post(f"/api/v1/projects/{pid}/payment-applications", headers=headers, json={"counterparty_id": partner["id"], "items": [{"payable_item_id": pi_id, "applied_amount": "5000.00"}]}).json()
    client.post(f"/api/v1/projects/{pid}/payment-applications/{app['id']}/submit", headers=headers)
    # approve via a second tenant admin to avoid self-approval
    email = f"rev-{uuid.uuid4().hex[:6]}@example.com"
    client.post("/api/v1/auth/register", json={"email": email, "password": "Passw0rd123", "full_name": "R", "tenant_name": f"H {email}", "tenant_code": f"h-{uuid.uuid4().hex[:6]}"})
    client.post(f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships", headers=headers, json={"email": email, "role_codes": ["tenant_admin"]})
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"})
    rev_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.post(f"/api/v1/projects/{pid}/payment-applications/{app['id']}/review", headers=rev_headers, json={"approve": True}).status_code == 200

    # 4 concurrent payments of 2000 against 5000 approved: only 2 succeed
    results: list[str] = []
    lock = threading.Lock()
    barrier = threading.Barrier(4)

    def worker():
        barrier.wait()
        s = _sess(principal)
        try:
            payable_service.register_payment(s, principal, uuid.UUID(pid), PaymentCreate(application_id=uuid.UUID(app["id"]), paid_at=date.today(), items=[PaymentItemIn(payable_item_id=uuid.UUID(pi_id), amount=Decimal("2000"))]))
            with lock:
                results.append("ok")
        except Exception as exc:  # noqa: BLE001
            with lock:
                results.append(type(exc).__name__)
            s.rollback()
        finally:
            if s.in_transaction():
                s.rollback()
            s.close()

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert results.count("ok") == 2, results
    pays = client.get(f"/api/v1/projects/{pid}/supplier-payments", headers=headers).json()
    assert pays["total"] == 2
    total_paid = sum(Decimal(p["amount"]) for p in pays["items"])
    assert total_paid == Decimal("4000.00")
    summary = client.get(f"/api/v1/projects/{pid}/payables/summary", headers=headers).json()
    assert Decimal(summary["paid_amount"]) == Decimal("4000.00")
    # duplicate idempotent payment of remaining approved 1000 twice with same key -> single payment
    key = str(uuid.uuid4())
    body = {"application_id": app["id"], "paid_at": date.today().isoformat(), "items": [{"payable_item_id": pi_id, "amount": "1000.00"}]}
    first = client.post(f"/api/v1/projects/{pid}/supplier-payments", headers={**headers, "Idempotency-Key": key}, json=body)
    second = client.post(f"/api/v1/projects/{pid}/supplier-payments", headers={**headers, "Idempotency-Key": key}, json=body)
    assert first.status_code == 201 and second.status_code == 201, (first.text, second.text)
    assert first.json()["id"] == second.json()["id"]
    pays2 = client.get(f"/api/v1/projects/{pid}/supplier-payments", headers=headers).json()
    assert pays2["total"] == 3
