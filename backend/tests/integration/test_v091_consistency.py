"""v0.9.1 Phase 2: contract change / payment plan / receipt consistency tests.

Covers the hardening fixes:
- submit_contract_change rejects a negative proposed amount (lock + re-check at submit);
- review_contract_change rejects reducing the contract below active receipts
  (409 change_below_received);
- receipt reversal restores outstanding/planned amounts (DB final-state asserts).
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from helpers import create_project
from sqlalchemy import text

pytestmark = pytest.mark.integration


def _active_project(client, headers, code: str) -> dict:
    project = create_project(client, headers, code=code, name=f"Project {code}")
    for target in ("planned", "active"):
        resp = client.post(
            f"/api/v1/projects/{project['id']}/transition",
            headers=headers,
            json={"to_status": target},
        )
        assert resp.status_code == 200, resp.text
    return project


def _active_contract(client, headers, project: dict, *, contract_no: str, amount: str) -> dict:
    resp = client.post(
        f"/api/v1/projects/{project['id']}/contracts",
        headers=headers,
        json={
            "contract_no": contract_no,
            "contract_name": f"合同 {contract_no}",
            "contract_type": "construction",
            "counterparty_name": "业主",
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
    return client.get(f"/api/v1/contracts/{cid}", headers=headers).json()


def _plan(client, headers, contract_id: str, *, amount: str, name: str = "首款") -> dict:
    resp = client.post(
        f"/api/v1/contracts/{contract_id}/payment-plans",
        headers=headers,
        json={
            "installment_name": name,
            "planned_amount": amount,
            "planned_date": (date.today() - timedelta(days=1)).isoformat(),
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _receipt(client, headers, contract_id: str, plan_id: str, *, no: str, amount: str) -> dict:
    resp = client.post(
        f"/api/v1/contracts/{contract_id}/receipts",
        headers=headers,
        json={
            "receipt_no": no,
            "received_amount": amount,
            "received_at": date.today().isoformat(),
            "payment_plan_id": plan_id,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_submit_change_recomputes_proposed_and_rejects_negative(client, tenant_a):
    headers = tenant_a["headers"]
    project = _active_project(client, headers, "V091-CHG-A")
    contract = _active_contract(
        client, headers, project, contract_no="HT-CHG-A", amount="100000.00"
    )
    cid = contract["id"]

    # -95000 at 100000 is created with proposed 5000 (valid then); submit+approve
    # works later at 110000 (proposed 15000).
    change = client.post(
        f"/api/v1/contracts/{cid}/changes",
        headers=headers,
        json={"change_type": "scope", "change_reason": "追加范围", "amount_delta": "-95000.00"},
    )
    assert change.status_code == 201, change.text

    grow = client.post(
        f"/api/v1/contracts/{cid}/changes",
        headers=headers,
        json={"change_type": "scope", "change_reason": "增项", "amount_delta": "10000.00"},
    )
    assert grow.status_code == 201, grow.text
    gid = grow.json()["id"]
    assert client.post(f"/api/v1/contract-changes/{gid}/submit", headers=headers).status_code == 200
    assert (
        client.post(
            f"/api/v1/contract-changes/{gid}/review", headers=headers, json={"approve": True}
        ).status_code
        == 200
    )
    contract = client.get(f"/api/v1/contracts/{cid}", headers=headers).json()
    assert contract["current_amount"] == "110000.00"

    # -110000 at 100000 is created with proposed 0.00 (boundary is allowed, not negative):
    deep = client.post(
        f"/api/v1/contracts/{cid}/changes",
        headers=headers,
        json={"change_type": "scope", "change_reason": "减项", "amount_delta": "-110000.00"},
    )
    assert deep.status_code == 201, deep.text
    deep_id = deep.json()["id"]
    assert deep.json()["proposed_amount"] == "0.00"

    # Below-zero proposed (-150000) is rejected at creation:
    deep = client.post(
        f"/api/v1/contracts/{cid}/changes",
        headers=headers,
        json={"change_type": "scope", "change_reason": "减项", "amount_delta": "-150000.00"},
    )
    assert deep.status_code == 422, deep.text
    assert deep.json()["code"] == "negative_proposed_amount"

    # The boundary draft (-110000) goes negative at submit when the contract SHRANK
    # to 90000 (a second approved change): submit must lock the contract, recompute
    # (90000-110000 < 0) and reject instead of trusting the stale proposed_amount.
    cut = client.post(
        f"/api/v1/contracts/{cid}/changes",
        headers=headers,
        json={"change_type": "scope", "change_reason": "核减", "amount_delta": "-10000.00"},
    )
    assert cut.status_code == 201, cut.text
    cut_id = cut.json()["id"]
    assert (
        client.post(f"/api/v1/contract-changes/{cut_id}/submit", headers=headers).status_code == 200
    )
    assert (
        client.post(
            f"/api/v1/contract-changes/{cut_id}/review", headers=headers, json={"approve": True}
        ).status_code
        == 200
    )
    contract = client.get(f"/api/v1/contracts/{cid}", headers=headers).json()
    assert contract["current_amount"] == "100000.00"  # 110000 - 10000

    resp = client.post(f"/api/v1/contract-changes/{deep_id}/submit", headers=headers)
    assert resp.status_code == 422
    assert resp.json()["code"] == "negative_proposed_amount"


def test_approve_change_below_received_receipts_is_rejected(client, tenant_a, admin_engine):
    headers = tenant_a["headers"]
    project = _active_project(client, headers, "V091-CHG-B")
    contract = _active_contract(
        client, headers, project, contract_no="HT-CHG-B", amount="100000.00"
    )
    cid = contract["id"]
    plan = _plan(client, headers, cid, amount="40000.00")
    _receipt(client, headers, cid, plan["id"], no="SK-CHG-B-1", amount="40000.00")

    # Created at 100000: proposed -10000 would be negative; rejected at creation.
    change = client.post(
        f"/api/v1/contracts/{cid}/changes",
        headers=headers,
        json={"change_type": "scope", "change_reason": "大幅核减", "amount_delta": "-110000.00"},
    )
    assert change.status_code == 422, change.text
    assert change.json()["code"] == "negative_proposed_amount"

    # A legal-at-submit cut to proposed 30000 (< received 40000, < planned 40000) is
    # rejected at approval: the plan guard fires first (receipts<=planned invariant),
    # and the direct receipts guard (change_below_received) is defence-in-depth.
    change = client.post(
        f"/api/v1/contracts/{cid}/changes",
        headers=headers,
        json={
            "change_type": "scope",
            "change_reason": "核减到收款以下",
            "amount_delta": "-70000.00",
        },
    )
    assert change.status_code == 201, change.text
    chid = change.json()["id"]
    assert (
        client.post(f"/api/v1/contract-changes/{chid}/submit", headers=headers).status_code == 200
    )
    resp = client.post(
        f"/api/v1/contract-changes/{chid}/review", headers=headers, json={"approve": True}
    )
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] in (
        "change_below_received",
        "change_conflicts_with_payment_plans",
    )

    # DB final state: contract amount unchanged, change stays submitted.
    with admin_engine.connect() as conn:
        row = conn.execute(
            text("SELECT current_amount FROM contracts WHERE id = :cid"),  # noqa: S608
            {"cid": cid},
        ).one()
        change_row = conn.execute(
            text("SELECT status FROM contract_changes WHERE id = :xid"),  # noqa: S608
            {"xid": chid},
        ).one()
    assert row.current_amount == 100000
    assert change_row.status == "submitted"


def test_approve_change_reducing_below_planned_total_still_rejected(client, tenant_a):
    headers = tenant_a["headers"]
    project = _active_project(client, headers, "V091-CHG-C")
    contract = _active_contract(
        client, headers, project, contract_no="HT-CHG-C", amount="100000.00"
    )
    cid = contract["id"]
    _plan(client, headers, cid, amount="60000.00")

    change = client.post(
        f"/api/v1/contracts/{cid}/changes",
        headers=headers,
        json={"change_type": "scope", "change_reason": "核减", "amount_delta": "-70000.00"},
    )
    assert change.status_code == 201, change.text
    chid = change.json()["id"]
    assert (
        client.post(f"/api/v1/contract-changes/{chid}/submit", headers=headers).status_code == 200
    )
    resp = client.post(
        f"/api/v1/contract-changes/{chid}/review", headers=headers, json={"approve": True}
    )
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] in (
        "change_below_received",
        "change_conflicts_with_payment_plans",
    )

    versions = client.get(f"/api/v1/contracts/{cid}/versions", headers=headers).json()
    assert len(versions) == 1  # only the activation snapshot


def test_receipt_reversal_restores_outstanding_and_plan_remaining(
    client, tenant_a, admin_engine
):
    headers = tenant_a["headers"]
    project = _active_project(client, headers, "V091-CHG-D")
    contract = _active_contract(
        client, headers, project, contract_no="HT-CHG-D", amount="100000.00"
    )
    cid = contract["id"]
    plan = _plan(client, headers, cid, amount="40000.00")
    receipt = _receipt(client, headers, cid, plan["id"], no="SK-CHG-D-1", amount="30000.00")

    summary = client.get(f"/api/v1/contracts/{cid}/payment-summary", headers=headers).json()
    assert summary["received_amount"] == "30000.00"
    assert summary["outstanding_amount"] == "70000.00"

    resp = client.post(
        f"/api/v1/payment-receipts/{receipt['id']}/reverse",
        headers=headers,
        json={"reason": "录入错误"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "reversed"

    summary = client.get(f"/api/v1/contracts/{cid}/payment-summary", headers=headers).json()
    assert summary["received_amount"] == "0.00"
    assert summary["outstanding_amount"] == "100000.00"

    plan_detail = client.get(f"/api/v1/contracts/{cid}/payment-plans", headers=headers).json()
    target = next(p for p in plan_detail if p["id"] == plan["id"])
    assert target["status"] == "overdue"  # planned_date < today and remaining > 0
    assert target["received_amount"] == "0.00"
    assert target["remaining_amount"] == "40000.00"

    # DB final state: record kept as reversed, not deleted; audit trail present.
    with admin_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT status, reversal_reason, received_amount FROM payment_receipts "
                "WHERE id = :rid"  # noqa: S608
            ),
            {"rid": receipt["id"]},
        ).one()
    assert row.status == "reversed"
    assert row.reversal_reason == "录入错误"
    assert row.received_amount == 30000
    audit = conn_audit_count(admin_engine, tenant_a["tenant_id"], receipt["id"])
    assert audit >= 2  # recorded + reversed


def conn_audit_count(engine, tenant_id, resource_id) -> int:
    with engine.connect() as conn:
        return int(
            conn.execute(
                text(
                    "SELECT count(*) FROM audit_events "
                    "WHERE tenant_id = :tid AND resource_id = :rid"  # noqa: S608
                ),
                {"tid": tenant_id, "rid": resource_id},
            ).scalar_one()
        )
