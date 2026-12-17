"""v0.9.1 receipt idempotency: request fingerprint, conflicts, concurrency, reversal."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from helpers import create_project
from sqlalchemy import text

pytestmark = pytest.mark.integration


def _receipt_payload(
    *,
    receipt_no: str,
    amount: str,
    received_at: date | None = None,
    payment_plan_id: str | None = None,
    payment_method: str = "transfer",
    reference_no: str | None = None,
    description: str | None = None,
) -> dict:
    payload = {
        "receipt_no": receipt_no,
        "received_amount": amount,
        "received_at": (received_at or date.today()).isoformat(),
        "payment_method": payment_method,
    }
    if payment_plan_id is not None:
        payload["payment_plan_id"] = payment_plan_id
    if reference_no is not None:
        payload["reference_no"] = reference_no
    if description is not None:
        payload["description"] = description
    return payload


def _post_receipt(client, headers, contract_id, payload, *, key=None):
    request_headers = dict(headers)
    if key:
        request_headers["Idempotency-Key"] = key
    return client.post(
        f"/api/v1/contracts/{contract_id}/receipts", headers=request_headers, json=payload
    )


def _activate(client, headers, *, code: str, contract_no: str = "HT-IDEM") -> dict:
    project = create_project(client, headers, code=code, name=f"Project {code}")
    for target in ("planned", "active"):
        resp = client.post(
            f"/api/v1/projects/{project['id']}/transition",
            headers=headers,
            json={"to_status": target},
        )
        assert resp.status_code == 200, resp.text
    contract = client.post(
        f"/api/v1/projects/{project['id']}/contracts",
        headers=headers,
        json={
            "contract_no": contract_no,
            "contract_name": f"合同 {contract_no}",
            "contract_type": "construction",
            "counterparty_name": "业主",
            "original_amount": "100000.00",
        },
    )
    assert contract.status_code == 201, contract.text
    cid = contract.json()["id"]
    assert client.post(f"/api/v1/contracts/{cid}/submit", headers=headers).status_code == 200
    assert (
        client.post(
            f"/api/v1/contracts/{cid}/review", headers=headers, json={"approve": True}
        ).status_code
        == 200
    )
    detail = client.get(f"/api/v1/contracts/{cid}", headers=headers).json()
    return {"project": project, "contract": detail}


def _plan(client, headers, contract_id: str, *, amount: str = "50000.00") -> dict:
    resp = client.post(
        f"/api/v1/contracts/{contract_id}/payment-plans",
        headers=headers,
        json={
            "installment_name": "首款",
            "planned_amount": amount,
            "planned_date": (date.today() - timedelta(days=1)).isoformat(),
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _receipt_count(admin_engine, *, tenant_id=None, contract_id=None) -> int:
    clauses = []
    params = {}
    if tenant_id:
        clauses.append("tenant_id = :tenant_id")
        params["tenant_id"] = tenant_id
    if contract_id:
        clauses.append("contract_id = :contract_id")
        params["contract_id"] = contract_id
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with admin_engine.connect() as conn:
        return int(
            conn.execute(
                text(f"SELECT count(*) FROM payment_receipts {where}"),  # noqa: S608
                params,
            ).scalar_one()
        )


def test_same_key_same_receipt_returns_original_without_second_row(client, tenant_a, admin_engine):
    headers = tenant_a["headers"]
    ctx = _activate(client, headers, code="IDEM-SAME")
    cid = ctx["contract"]["id"]
    plan = _plan(client, headers, cid)
    key = f"idem-{uuid.uuid4()}"
    payload = _receipt_payload(
        receipt_no="SK-SAME-1",
        amount="30000.00",
        payment_plan_id=plan["id"],
        reference_no="BANK-1",
        description="首款",
    )

    first = _post_receipt(client, headers, cid, payload, key=key)
    assert first.status_code == 201, first.text
    second = _post_receipt(client, headers, cid, payload, key=key)
    assert second.status_code == 201, second.text
    third = _post_receipt(client, headers, cid, payload, key=key)
    assert third.status_code == 201, third.text

    assert first.json()["id"] == second.json()["id"] == third.json()["id"]
    assert _receipt_count(admin_engine, tenant_id=tenant_a["tenant_id"], contract_id=cid) == 1
    summary = client.get(f"/api/v1/contracts/{cid}/payment-summary", headers=headers).json()
    assert summary["received_amount"] == "30000.00"
    assert summary["outstanding_amount"] == "70000.00"

    with admin_engine.connect() as conn:
        fingerprint = conn.execute(
            text("SELECT request_fingerprint FROM payment_receipts WHERE id = :id"),
            {"id": first.json()["id"]},
        ).scalar_one()
    assert fingerprint is not None and len(fingerprint) == 64


@pytest.mark.parametrize(
    ("field", "mutate"),
    [
        ("payment_plan_id", lambda p, ctx: p.update({"payment_plan_id": ctx["plan2"]["id"]})),
        ("receipt_no", lambda p, ctx: p.update({"receipt_no": "SK-DIFF-NO"})),
        ("received_amount", lambda p, ctx: p.update({"received_amount": "25000.00"})),
        (
            "received_at",
            lambda p, ctx: p.update(
                {"received_at": (date.today() + timedelta(days=1)).isoformat()}
            ),
        ),
        ("payment_method", lambda p, ctx: p.update({"payment_method": "cash"})),
        ("reference_no", lambda p, ctx: p.update({"reference_no": "BANK-CHANGED"})),
        ("description", lambda p, ctx: p.update({"description": "不同说明"})),
    ],
)
def test_same_key_business_payload_conflicts_are_rejected(
    client, tenant_a, admin_engine, field, mutate
):
    headers = tenant_a["headers"]
    ctx = _activate(client, headers, code=f"IDEM-{field.upper()}")
    cid = ctx["contract"]["id"]
    ctx["plan1"] = _plan(client, headers, cid, amount="40000.00")
    ctx["plan2"] = _plan(client, headers, cid, amount="30000.00")

    original = _receipt_payload(
        receipt_no="SK-ORIGINAL",
        amount="20000.00",
        payment_plan_id=ctx["plan1"]["id"],
        reference_no="BANK-1",
        description="原始请求",
    )
    key = f"idem-{uuid.uuid4()}"
    first = _post_receipt(client, headers, cid, original, key=key)
    assert first.status_code == 201, first.text

    conflict_payload = dict(original)
    mutate(conflict_payload, ctx)
    conflict = _post_receipt(client, headers, cid, conflict_payload, key=key)
    assert conflict.status_code == 409, conflict.text
    body = conflict.json()
    assert body["code"] == "idempotency_key_conflict"
    assert field in body["details"]["mismatched_fields"]
    assert _receipt_count(admin_engine, tenant_id=tenant_a["tenant_id"], contract_id=cid) == 1


def test_same_key_different_contract_is_conflict(client, tenant_a, admin_engine):
    headers = tenant_a["headers"]
    a = _activate(client, headers, code="IDEM-CONTRACT-A", contract_no="HT-A")
    b = _activate(client, headers, code="IDEM-CONTRACT-B", contract_no="HT-B")
    key = f"idem-{uuid.uuid4()}"
    payload = _receipt_payload(receipt_no="SK-SAME-KEY", amount="10000.00")

    first = _post_receipt(client, headers, a["contract"]["id"], payload, key=key)
    assert first.status_code == 201, first.text
    second = _post_receipt(client, headers, b["contract"]["id"], payload, key=key)
    assert second.status_code == 409, second.text
    assert second.json()["code"] == "idempotency_key_conflict"
    assert second.json()["details"]["mismatched_fields"][0] == "contract_id"
    assert _receipt_count(admin_engine, tenant_id=tenant_a["tenant_id"]) == 1


def test_different_tenants_can_reuse_the_same_idempotency_key(
    client, tenant_a, tenant_b, admin_engine
):
    headers_a = tenant_a["headers"]
    headers_b = tenant_b["headers"]
    a = _activate(client, headers_a, code="IDEM-TENANT-A", contract_no="HT-TA")
    b = _activate(client, headers_b, code="IDEM-TENANT-B", contract_no="HT-TB")
    key = f"idem-{uuid.uuid4()}"
    payload = _receipt_payload(receipt_no="SK-CROSS-TENANT", amount="10000.00")

    first = _post_receipt(client, headers_a, a["contract"]["id"], payload, key=key)
    assert first.status_code == 201, first.text
    second = _post_receipt(client, headers_b, b["contract"]["id"], payload, key=key)
    assert second.status_code == 201, second.text
    assert first.json()["id"] != second.json()["id"]
    assert _receipt_count(admin_engine) == 2


def test_different_keys_same_receipt_no_are_rejected_by_business_unique(
    client, tenant_a, admin_engine
):
    headers = tenant_a["headers"]
    ctx = _activate(client, headers, code="IDEM-NO")
    cid = ctx["contract"]["id"]
    payload = _receipt_payload(receipt_no="SK-DUP-NO", amount="10000.00")

    first = _post_receipt(client, headers, cid, payload, key=f"idem-{uuid.uuid4()}")
    assert first.status_code == 201, first.text
    second = _post_receipt(client, headers, cid, payload, key=f"idem-{uuid.uuid4()}")
    assert second.status_code == 409, second.text
    assert second.json()["code"] == "receipt_no_exists"
    assert _receipt_count(admin_engine, tenant_id=tenant_a["tenant_id"], contract_id=cid) == 1


def test_concurrent_same_key_same_payload_creates_only_one_receipt(
    client_no_raise, tenant_a, admin_engine
):
    client = client_no_raise
    headers = tenant_a["headers"]
    ctx = _activate(client, headers, code="IDEM-CONC")
    cid = ctx["contract"]["id"]
    key = f"idem-{uuid.uuid4()}"
    payload = _receipt_payload(receipt_no="SK-CONC-SAME", amount="30000.00")
    barrier = threading.Barrier(3)

    def register(_):
        barrier.wait(timeout=10)
        return _post_receipt(client, headers, cid, payload, key=key)

    with ThreadPoolExecutor(max_workers=3) as pool:
        responses = list(pool.map(register, range(3)))

    statuses = [r.status_code for r in responses]
    assert all(s == 201 for s in statuses), statuses
    ids = {r.json()["id"] for r in responses}
    assert len(ids) == 1
    assert _receipt_count(admin_engine, tenant_id=tenant_a["tenant_id"], contract_id=cid) == 1


def test_concurrent_different_payloads_with_same_key_have_one_winner(
    client_no_raise, tenant_a, admin_engine
):
    client = client_no_raise
    headers = tenant_a["headers"]
    ctx = _activate(client, headers, code="IDEM-CONC-DIFF")
    cid = ctx["contract"]["id"]
    key = f"idem-{uuid.uuid4()}"
    first_payload = _receipt_payload(receipt_no="SK-CONC-FIRST", amount="30000.00")
    second_payload = _receipt_payload(receipt_no="SK-CONC-SECOND", amount="31000.00")
    barrier = threading.Barrier(2)

    def register(index: int):
        barrier.wait(timeout=10)
        payload = first_payload if index == 0 else second_payload
        return _post_receipt(client, headers, cid, payload, key=key)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(register, range(2)))

    statuses = sorted(r.status_code for r in responses)
    assert statuses == [201, 409], [(r.status_code, r.text) for r in responses]
    conflict = next(r for r in responses if r.status_code == 409)
    assert conflict.json()["code"] == "idempotency_key_conflict"
    assert _receipt_count(admin_engine, tenant_id=tenant_a["tenant_id"], contract_id=cid) == 1


def test_reversal_keeps_record_and_original_key_retry_does_not_create_second_receipt(
    client, tenant_a, admin_engine
):
    headers = tenant_a["headers"]
    ctx = _activate(client, headers, code="IDEM-REVERSE")
    cid = ctx["contract"]["id"]
    plan = _plan(client, headers, cid, amount="40000.00")
    key = f"idem-{uuid.uuid4()}"
    payload = _receipt_payload(
        receipt_no="SK-REVERSE",
        amount="25000.00",
        payment_plan_id=plan["id"],
    )

    created = _post_receipt(client, headers, cid, payload, key=key)
    assert created.status_code == 201, created.text
    reverse = client.post(
        f"/api/v1/payment-receipts/{created.json()['id']}/reverse",
        headers=headers,
        json={"reason": "误登记"},
    )
    assert reverse.status_code == 200, reverse.text
    assert reverse.json()["status"] == "reversed"
    assert reverse.json()["reversal_reason"] == "误登记"

    retry = _post_receipt(client, headers, cid, payload, key=key)
    assert retry.status_code == 201, retry.text
    assert retry.json()["id"] == created.json()["id"]
    assert retry.json()["status"] == "reversed"
    assert _receipt_count(admin_engine, tenant_id=tenant_a["tenant_id"], contract_id=cid) == 1

    summary = client.get(f"/api/v1/contracts/{cid}/payment-summary", headers=headers).json()
    assert summary["received_amount"] == "0.00"
    assert summary["outstanding_amount"] == "100000.00"

    receipts = client.get(f"/api/v1/contracts/{cid}/receipts", headers=headers).json()
    assert len(receipts) == 1
    assert receipts[0]["status"] == "reversed"


def test_failed_receipt_transaction_leaves_no_partial_receipt_or_audit(
    client, tenant_a, admin_engine
):
    headers = tenant_a["headers"]
    ctx = _activate(client, headers, code="IDEM-ROLLBACK")
    cid = ctx["contract"]["id"]
    plan = _plan(client, headers, cid, amount="20000.00")
    before = _receipt_count(admin_engine, tenant_id=tenant_a["tenant_id"], contract_id=cid)

    failed = _post_receipt(
        client,
        headers,
        cid,
        _receipt_payload(
            receipt_no="SK-OVER",
            amount="25000.00",
            payment_plan_id=plan["id"],
        ),
        key=f"idem-{uuid.uuid4()}",
    )
    assert failed.status_code == 409
    assert failed.json()["code"] == "plan_over_received"
    assert _receipt_count(admin_engine, tenant_id=tenant_a["tenant_id"], contract_id=cid) == before

    from sqlalchemy import text

    with admin_engine.connect() as conn:
        audit_count = conn.execute(
            text(
                "SELECT count(*) FROM audit_events "
                "WHERE tenant_id = :t AND action = 'payment_receipt.recorded'"
            ),
            {"t": tenant_a["tenant_id"]},
        ).scalar_one()
    assert audit_count == 0
