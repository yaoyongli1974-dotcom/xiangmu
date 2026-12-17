"""v0.10.0 prerequisite gate: canonical contract lock order.

The v0.9.1 code locked ``payment_plans`` before ``contracts`` in
``update_payment_plan`` while ``register_receipt`` locked ``contracts`` before
``payment_plans``.  On real PostgreSQL this deadlocks (40P01).  These tests pin
the canonical order ``contracts -> contract_changes / payment_plans ->
payment_receipts`` and exercise the real services concurrently.
"""

from __future__ import annotations

import threading
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from helpers import create_project
from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql

from app.core.db import SessionLocal
from app.core.tenant_dependencies import Principal, bind_tenant_tx
from app.modules.contracts import service
from app.modules.contracts.models import (
    Contract,
    PaymentPlan,
    PaymentReceipt,
)
from app.modules.contracts.schemas import (
    ContractChangeCreate,
    ContractReview,
    PaymentPlanUpdate,
    PaymentReceiptCreate,
)
from app.modules.identity.models import TenantMembership, User

pytestmark = pytest.mark.integration


def _setup_contract(client, headers, code: str, amount: str = "100000.00") -> dict:
    project = create_project(client, headers, code=code, name=f"Project {code}")
    for target in ("planned", "active"):
        assert (
            client.post(
                f"/api/v1/projects/{project['id']}/transition",
                headers=headers,
                json={"to_status": target},
            ).status_code
            == 200
        )
    resp = client.post(
        f"/api/v1/projects/{project['id']}/contracts",
        headers=headers,
        json={
            "contract_no": f"HT-{code}",
            "contract_name": f"Contract {code}",
            "contract_type": "construction",
            "counterparty_name": "Owner",
            "original_amount": amount,
        },
    )
    assert resp.status_code == 201, resp.text
    cid = resp.json()["id"]
    assert client.post(f"/api/v1/contracts/{cid}/submit", headers=headers).status_code == 200
    assert (
        client.post(
            f"/api/v1/contracts/{cid}/review", headers=headers, json={"approve": True}
        ).status_code
        == 200
    )
    return {"project_id": project["id"], "contract_id": cid}


def _plan(client, headers, contract_id: str, *, amount: str = "50000.00") -> dict:
    resp = client.post(
        f"/api/v1/contracts/{contract_id}/payment-plans",
        headers=headers,
        json={
            "installment_name": "首款",
            "planned_amount": amount,
            "planned_date": (date.today() + timedelta(days=1)).isoformat(),
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _principal_for(tenant: dict) -> Principal:
    session = SessionLocal()
    session.begin()
    bind_tenant_tx(session, uuid.UUID(tenant["tenant_id"]))
    user = session.execute(select(User).where(User.email == tenant["email"])).scalar_one()
    membership = session.execute(
        select(TenantMembership).where(
            TenantMembership.tenant_id == uuid.UUID(tenant["tenant_id"]),
            TenantMembership.user_id == user.id,
        )
    ).scalar_one()
    session.commit()
    session.close()
    return Principal(
        user_id=user.id,
        tenant_id=uuid.UUID(tenant["tenant_id"]),
        membership_id=membership.id,
        jti=uuid.uuid4(),
        email=user.email,
        full_name=user.full_name,
        permissions=frozenset({"*"}),
        roles=("tenant_owner",),
    )


def _session(principal: Principal):
    session = SessionLocal()
    session.begin()
    bind_tenant_tx(session, principal.tenant_id, principal.user_id)
    return session


class _LockRecorder:
    """Proxy recording the table order of locking SELECT ... FOR UPDATE."""

    def __init__(self, session):
        self._session = session
        self.locks: list[str] = []

    def __getattr__(self, name):
        return getattr(self._session, name)

    @staticmethod
    def _locked_table(stmt) -> str | None:
        try:
            sql = str(stmt.compile(dialect=postgresql.dialect()))
        except Exception:  # pragma: no cover - text clauses
            sql = str(stmt)
        upper = sql.upper()
        if "FOR UPDATE" not in upper:
            return None
        for table in (
            "contracts",
            "contract_changes",
            "payment_plans",
            "payment_receipts",
        ):
            if f"FROM {table}" in sql:
                return table
        return "other"

    def execute(self, stmt, *args, **kwargs):
        table = self._locked_table(stmt)
        result = self._session.execute(stmt, *args, **kwargs)
        if table is not None:
            self.locks.append(table)
        return result


def test_services_lock_contract_before_children(client, tenant_a):
    headers = tenant_a["headers"]
    ids = _setup_contract(client, headers, "LOCK-ORDER")
    plan = _plan(client, headers, ids["contract_id"])
    principal = _principal_for(tenant_a)

    # Payment plan update: contract -> payment_plan.
    session = _session(principal)
    recorder = _LockRecorder(session)
    service.update_payment_plan(
        recorder,
        principal,
        uuid.UUID(plan["id"]),
        PaymentPlanUpdate(planned_amount="51000.00"),
    )
    assert recorder.locks == ["contracts", "payment_plans"]
    session.close()

    # Receipt registration: contract -> payment_plan.
    session = _session(principal)
    recorder = _LockRecorder(session)
    receipt = service.register_receipt(
        recorder,
        principal,
        uuid.UUID(ids["contract_id"]),
        PaymentReceiptCreate(
            receipt_no="R-ORDER-1",
            received_amount="1000.00",
            received_at=date.today(),
            payment_plan_id=uuid.UUID(plan["id"]),
        ),
    )
    assert recorder.locks == ["contracts", "payment_plans"]
    session.close()

    # Receipt reversal: contract -> payment_plan -> payment_receipt.
    session = _session(principal)
    recorder = _LockRecorder(session)
    service.reverse_receipt(recorder, principal, receipt.id, "lock order check")
    assert recorder.locks == ["contracts", "payment_plans", "payment_receipts"]
    session.close()

    # Contract change update/submit/review: contract -> contract_change.
    created = client.post(
        f"/api/v1/contracts/{ids['contract_id']}/changes",
        headers=headers,
        json={"change_type": "amount", "change_reason": "追加", "amount_delta": "1000.00"},
    )
    assert created.status_code == 201, created.text
    change_id = uuid.UUID(created.json()["id"])

    session = _session(principal)
    recorder = _LockRecorder(session)
    service.update_contract_change(
        recorder,
        principal,
        change_id,
        ContractChangeCreate(
            change_type="amount", change_reason="追加范围", amount_delta=Decimal("2000.00")
        ),
    )
    assert recorder.locks == ["contracts", "contract_changes"]
    session.close()

    session = _session(principal)
    recorder = _LockRecorder(session)
    service.submit_contract_change(recorder, principal, change_id)
    assert recorder.locks == ["contracts", "contract_changes"]
    session.close()

    session = _session(principal)
    recorder = _LockRecorder(session)
    service.review_contract_change(
        recorder, principal, change_id, ContractReview(approve=True, comment="ok")
    )
    assert recorder.locks == ["contracts", "contract_changes"]
    session.close()


def test_concurrent_plan_updates_receipts_and_reversals_have_no_deadlock(client, tenant_a):
    headers = tenant_a["headers"]
    ids = _setup_contract(client, headers, "LOCK-RACE")
    plan = _plan(client, headers, ids["contract_id"], amount="50000.00")
    principal = _principal_for(tenant_a)
    contract_id = uuid.UUID(ids["contract_id"])
    plan_id = uuid.UUID(plan["id"])

    failures: list[str] = []
    created_receipt_ids: list[uuid.UUID] = []
    lock = threading.Lock()

    def run_plan_update(label: str, amount: str) -> None:
        try:
            session = _session(principal)
            try:
                service.update_payment_plan(
                    session, principal, plan_id, PaymentPlanUpdate(planned_amount=amount)
                )
            finally:
                session.close()
        except Exception as exc:  # noqa: BLE001
            with lock:
                failures.append(f"{label}: {type(exc).__name__}: {exc}")

    def run_receipt(label: str, no: str, amount: str) -> None:
        try:
            session = _session(principal)
            try:
                out = service.register_receipt(
                    session,
                    principal,
                    contract_id,
                    PaymentReceiptCreate(
                        receipt_no=no,
                        received_amount=amount,
                        received_at=date.today(),
                        payment_plan_id=plan_id,
                    ),
                )
                with lock:
                    created_receipt_ids.append(out.id)
            finally:
                session.close()
        except Exception as exc:  # noqa: BLE001
            with lock:
                failures.append(f"{label}: {type(exc).__name__}: {exc}")

    def run_reversal(label: str, receipt_id: uuid.UUID) -> None:
        try:
            session = _session(principal)
            try:
                service.reverse_receipt(session, principal, receipt_id, "concurrent reversal")
            finally:
                session.close()
        except Exception as exc:  # noqa: BLE001
            with lock:
                failures.append(f"{label}: {type(exc).__name__}: {exc}")

    start = threading.Barrier(3)

    def plan_worker() -> None:
        start.wait()
        for i in range(8):
            run_plan_update(f"plan-{i}", "52000.00" if i % 2 == 0 else "50000.00")

    def receipt_worker() -> None:
        start.wait()
        for i in range(8):
            run_receipt(f"receipt-{i}", f"R-RACE-{i:02d}", "100.00")

    def reverse_worker() -> None:
        start.wait()
        # Let a few receipts land, then reverse them concurrently with new ones.
        while True:
            with lock:
                pending = list(created_receipt_ids[:4])
            if len(pending) >= 4:
                break
            import time

            time.sleep(0.01)
        for i, rid in enumerate(pending):
            run_reversal(f"reverse-{i}", rid)

    threads = [
        threading.Thread(target=plan_worker),
        threading.Thread(target=receipt_worker),
        threading.Thread(target=reverse_worker),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
        assert not t.is_alive(), "concurrent worker hung (possible lock wait)"

    assert not failures, failures
    # No deadlock / serialization failures surfaced as errors.
    assert not any("deadlock" in f.lower() or "40P01" in f for f in failures)

    # Inspect final database facts directly.
    session = _session(principal)
    contract = session.execute(select(Contract).where(Contract.id == contract_id)).scalar_one()
    plan_row = session.execute(select(PaymentPlan).where(PaymentPlan.id == plan_id)).scalar_one()
    active_total = session.execute(
        select(func.coalesce(func.sum(PaymentReceipt.received_amount), 0)).where(
            PaymentReceipt.contract_id == contract_id,
            PaymentReceipt.status == "active",
        )
    ).scalar_one()
    plan_total = session.execute(
        select(func.coalesce(func.sum(PaymentReceipt.received_amount), 0)).where(
            PaymentReceipt.payment_plan_id == plan_id,
            PaymentReceipt.status == "active",
        )
    ).scalar_one()
    all_receipts = session.execute(
        select(func.count())
        .select_from(PaymentReceipt)
        .where(PaymentReceipt.contract_id == contract_id)
    ).scalar_one()
    contract_current = Decimal(contract.current_amount)
    plan_planned = Decimal(plan_row.planned_amount)
    session.rollback()
    session.close()

    reversed_count = session_rows_reversed(client, headers, ids["contract_id"])
    assert Decimal(active_total) <= contract_current
    assert Decimal(plan_total) <= plan_planned
    assert int(all_receipts) == len(created_receipt_ids) == 8
    assert reversed_count == 4
    assert int(all_receipts) - reversed_count == 4

    # All four reversals landed with preserved original records.
    summary = client.get(
        f"/api/v1/contracts/{ids['contract_id']}/payment-summary", headers=headers
    )
    assert summary.status_code == 200, summary.text
    assert Decimal(summary.json()["received_amount"]) == Decimal(active_total)


def session_rows_reversed(client, headers, contract_id: str) -> int:
    resp = client.get(f"/api/v1/contracts/{contract_id}/receipts", headers=headers)
    assert resp.status_code == 200, resp.text
    return sum(1 for row in resp.json() if row["status"] == "reversed")
