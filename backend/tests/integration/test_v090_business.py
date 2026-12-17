"""v0.9.0 contract, payment, cost and enterprise workbench integration tests."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def _active_project(client, headers, code: str) -> dict:
    project = create_project(client, headers, code=code, name=f"Project {code}")
    url = f"/api/v1/projects/{project['id']}/transition"
    for target in ("planned", "active"):
        resp = client.post(url, headers=headers, json={"to_status": target})
        assert resp.status_code == 200, resp.text
    return project


def _invite_member(client, tenant_a, email: str) -> dict:
    resp = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": email, "role_codes": ["member"]},
    )
    assert resp.status_code in (200, 201), resp.text
    memberships = client.get(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
    ).json()
    target = next(m for m in memberships if m["email"] == email)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    return {
        "headers": {"Authorization": f"Bearer {login.json()['access_token']}"},
        "user_id": target["user_id"],
    }


def test_contract_payment_cost_and_enterprise_flow(client, tenant_a, tenant_b, register_user):
    headers = tenant_a["headers"]
    project = _active_project(client, headers, "BIZ-001")
    pid = project["id"]

    # Contract create -> edit draft -> submit -> review.
    contract_resp = client.post(
        f"/api/v1/projects/{pid}/contracts",
        headers=headers,
        json={
            "contract_no": "HT-001",
            "contract_name": "弱电总包合同",
            "contract_type": "construction",
            "counterparty_name": "业主单位",
            "signed_at": "2026-01-10",
            "effective_at": "2026-01-15",
            "original_amount": "100000.00",
            "currency": "CNY",
        },
    )
    assert contract_resp.status_code == 201, contract_resp.text
    contract = contract_resp.json()
    cid = contract["id"]
    assert contract["status"] == "draft"
    assert contract["current_amount"] == "100000.00"

    updated = client.patch(
        f"/api/v1/contracts/{cid}",
        headers=headers,
        json={"contract_name": "弱电总包合同（修订）"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["contract_name"] == "弱电总包合同（修订）"

    assert (
        client.post(f"/api/v1/contracts/{cid}/submit", headers=headers).json()["status"]
        == "submitted"
    )
    reviewed = client.post(
        f"/api/v1/contracts/{cid}/review",
        headers=headers,
        json={"approve": True, "comment": "同意"},
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["status"] == "active"
    versions = client.get(f"/api/v1/contracts/{cid}/versions", headers=headers).json()
    assert len(versions) == 1 and versions[0]["version_no"] == 1
    # Non-draft edits blocked; duplicate review blocked.
    assert (
        client.patch(
            f"/api/v1/contracts/{cid}", headers=headers, json={"original_amount": "1.00"}
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/contracts/{cid}/review", headers=headers, json={"approve": True}
        ).status_code
        == 409
    )

    # Payment plans: cumulative cannot exceed current contract amount.
    future = (date.today() + timedelta(days=30)).isoformat()
    plan1 = client.post(
        f"/api/v1/contracts/{cid}/payment-plans",
        headers=headers,
        json={"installment_name": "首付款", "planned_amount": "60000.00", "planned_date": future},
    )
    assert plan1.status_code == 201, plan1.text
    plan1_id = plan1.json()["id"]
    over_plan = client.post(
        f"/api/v1/contracts/{cid}/payment-plans",
        headers=headers,
        json={"installment_name": "超限", "planned_amount": "50000.00", "planned_date": future},
    )
    assert over_plan.status_code == 409
    plan2 = client.post(
        f"/api/v1/contracts/{cid}/payment-plans",
        headers=headers,
        json={"installment_name": "尾款", "planned_amount": "30000.00", "planned_date": future},
    )
    assert plan2.status_code == 201, plan2.text

    # Receipts: multiple receipts, over-receipt rejection, idempotency.
    r1 = client.post(
        f"/api/v1/contracts/{cid}/receipts",
        headers={**headers, "Idempotency-Key": "receipt-key-1"},
        json={
            "receipt_no": "SK-001",
            "payment_plan_id": plan1_id,
            "received_amount": "20000.00",
            "received_at": date.today().isoformat(),
        },
    )
    assert r1.status_code == 201, r1.text
    r1_id = r1.json()["id"]
    replay = client.post(
        f"/api/v1/contracts/{cid}/receipts",
        headers={**headers, "Idempotency-Key": "receipt-key-1"},
        json={
            "receipt_no": "SK-001",
            "payment_plan_id": plan1_id,
            "received_amount": "20000.00",
            "received_at": date.today().isoformat(),
        },
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == r1_id
    r2 = client.post(
        f"/api/v1/contracts/{cid}/receipts",
        headers=headers,
        json={
            "receipt_no": "SK-002",
            "payment_plan_id": plan1_id,
            "received_amount": "15000.00",
            "received_at": date.today().isoformat(),
        },
    )
    assert r2.status_code == 201, r2.text
    over_receipt = client.post(
        f"/api/v1/contracts/{cid}/receipts",
        headers=headers,
        json={
            "receipt_no": "SK-003",
            "received_amount": "90000.00",
            "received_at": date.today().isoformat(),
        },
    )
    assert over_receipt.status_code == 409
    plans = client.get(f"/api/v1/contracts/{cid}/payment-plans", headers=headers).json()
    p1 = next(p for p in plans if p["id"] == plan1_id)
    assert p1["received_amount"] == "35000.00"
    assert p1["status"] == "partially_received"
    summary = client.get(f"/api/v1/contracts/{cid}/payment-summary", headers=headers).json()
    assert summary["received_amount"] == "35000.00"
    assert summary["outstanding_amount"] == "65000.00"
    # Receipt reversal restores outstanding.
    rev = client.post(
        f"/api/v1/payment-receipts/{r1_id}/reverse",
        headers=headers,
        json={"reason": "银行退回"},
    )
    assert rev.status_code == 200, rev.text
    assert rev.json()["status"] == "reversed"
    assert (
        client.post(
            f"/api/v1/payment-receipts/{r1_id}/reverse", headers=headers, json={"reason": "重复"}
        ).status_code
        == 409
    )

    # Contract change: only approved affects current_amount; versions accumulate.
    change = client.post(
        f"/api/v1/contracts/{cid}/changes",
        headers=headers,
        json={"change_reason": "增加工程量", "amount_delta": "20000.00"},
    )
    assert change.status_code == 201, change.text
    change_id = change.json()["id"]
    assert change.json()["proposed_amount"] == "120000.00"
    assert (
        client.post(f"/api/v1/contract-changes/{change_id}/submit", headers=headers).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/contracts/{cid}", headers=headers).json()["current_amount"]
        == "100000.00"
    )
    approved = client.post(
        f"/api/v1/contract-changes/{change_id}/review",
        headers=headers,
        json={"approve": True, "comment": "确认"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    assert (
        client.get(f"/api/v1/contracts/{cid}", headers=headers).json()["current_amount"]
        == "120000.00"
    )
    assert (
        client.post(
            f"/api/v1/contract-changes/{change_id}/review", headers=headers, json={"approve": True}
        ).status_code
        == 409
    )
    assert len(client.get(f"/api/v1/contracts/{cid}/versions", headers=headers).json()) == 2

    # Negative change approval lowers current amount; conflicts with plans rejected.
    neg = client.post(
        f"/api/v1/contracts/{cid}/changes",
        headers=headers,
        json={"change_reason": "核减", "amount_delta": "-30000.00"},
    ).json()
    client.post(f"/api/v1/contract-changes/{neg['id']}/submit", headers=headers)
    assert (
        client.post(
            f"/api/v1/contract-changes/{neg['id']}/review", headers=headers, json={"approve": True}
        ).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/contracts/{cid}", headers=headers).json()["current_amount"]
        == "90000.00"
    )
    pending = client.post(
        f"/api/v1/contracts/{cid}/changes",
        headers=headers,
        json={"change_reason": "继续核减", "amount_delta": "-10000.00"},
    ).json()
    client.post(f"/api/v1/contract-changes/{pending['id']}/submit", headers=headers)
    conflict = client.post(
        f"/api/v1/contract-changes/{pending['id']}/review", headers=headers, json={"approve": True}
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "change_conflicts_with_payment_plans"

    # Cost: default categories, draft -> submitted -> confirmed, reversal and stats.
    categories = client.get("/api/v1/cost-categories", headers=headers)
    assert categories.status_code == 200, categories.text
    assert len(categories.json()) == 7
    material = next(c for c in categories.json() if c["code"] == "MATERIAL")
    cost1 = client.post(
        f"/api/v1/projects/{pid}/cost-records",
        headers=headers,
        json={
            "contract_id": cid,
            "cost_category_id": material["id"],
            "cost_name": "线缆采购",
            "amount": "40000.00",
            "occurred_at": date.today().isoformat(),
        },
    )
    assert cost1.status_code == 201, cost1.text
    cost1_id = cost1.json()["id"]
    assert cost1.json()["status"] == "draft"
    # Confirmed records are immutable; need submit then confirm.
    assert (
        client.post(f"/api/v1/cost-records/{cost1_id}/confirm", headers=headers).status_code == 409
    )
    assert (
        client.post(f"/api/v1/cost-records/{cost1_id}/submit", headers=headers).json()["status"]
        == "submitted"
    )
    confirmed = client.post(f"/api/v1/cost-records/{cost1_id}/confirm", headers=headers)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"
    assert (
        client.patch(
            f"/api/v1/cost-records/{cost1_id}", headers=headers, json={"amount": "1.00"}
        ).status_code
        == 409
    )
    cost2 = client.post(
        f"/api/v1/projects/{pid}/cost-records",
        headers=headers,
        json={
            "cost_category_code": "LABOR",
            "cost_name": "临时人工",
            "amount": "5000.00",
            "occurred_at": date.today().isoformat(),
        },
    ).json()
    cost_summary = client.get(f"/api/v1/projects/{pid}/cost-summary", headers=headers).json()
    assert cost_summary["confirmed_cost"] == "40000.00"
    assert cost_summary["unconfirmed_cost"] == "5000.00"
    history = client.get(f"/api/v1/cost-records/{cost1_id}/history", headers=headers).json()
    assert [h["action"] for h in history] == ["created", "submitted", "confirmed"]
    reversed_cost = client.post(f"/api/v1/cost-records/{cost2['id']}/submit", headers=headers)
    assert reversed_cost.status_code == 200
    confirm2 = client.post(f"/api/v1/cost-records/{cost2['id']}/confirm", headers=headers)
    assert confirm2.status_code == 200
    rev2 = client.post(
        f"/api/v1/cost-records/{cost2['id']}/reverse",
        headers=headers,
        json={"reason": "误登记"},
    )
    assert rev2.status_code == 200 and rev2.json()["status"] == "reversed"
    assert (
        client.post(
            f"/api/v1/cost-records/{cost2['id']}/reverse", headers=headers, json={"reason": "重复"}
        ).status_code
        == 409
    )

    # Enterprise workbench aggregates real data for the owner (tenant scope).
    enterprise = client.get("/api/v1/workbench/enterprise", headers=headers)
    assert enterprise.status_code == 200, enterprise.text
    data = enterprise.json()
    overview = data["overview"]
    assert overview["scope"] == "tenant"
    assert overview["total_projects"] == 1
    assert overview["active_projects"] == 1
    assert overview["contract_original_amount"] == "100000.00"
    assert overview["contract_change_amount"] == "-10000.00"
    assert overview["contract_current_amount"] == "90000.00"
    assert overview["received_amount"] == "15000.00"
    assert overview["outstanding_amount"] == "75000.00"
    assert overview["confirmed_cost_amount"] == "40000.00"
    assert overview["unconfirmed_cost_amount"] == "0.00"
    assert overview["registered_gross_margin"] == "50000.00"
    assert data["projects"][0]["id"] == pid
    risk_types = {r["risk_type"] for r in data["risks"]}
    assert "pending_contract_change" in risk_types
    business = client.get(f"/api/v1/workbench/projects/{pid}/business", headers=headers)
    assert business.status_code == 200, business.text
    assert business.json()["current_contract_amount"] == "90000.00"
    project_contracts = client.get(f"/api/v1/projects/{pid}/contracts", headers=headers).json()
    assert project_contracts["total"] == 1

    # Ordinary member only sees contracts/costs of projects they belong to.
    email = f"member-{uuid.uuid4().hex[:8]}@example.com"
    register_user(email=email, tenant_name="Member Co", tenant_code=f"m-{uuid.uuid4().hex[:6]}")
    member = _invite_member(client, tenant_a, email)
    other_project = _active_project(client, headers, "BIZ-002")
    other_contract = client.post(
        f"/api/v1/projects/{other_project['id']}/contracts",
        headers=headers,
        json={
            "contract_no": "HT-002",
            "contract_name": "其他合同",
            "contract_type": "service",
            "counterparty_name": "其他业主",
            "original_amount": "50000.00",
        },
    )
    assert other_contract.status_code == 201, other_contract.text
    # Without project membership the member cannot read the project's contract.
    assert client.get(f"/api/v1/contracts/{cid}", headers=member["headers"]).status_code == 404
    # Add member to project BIZ-001 with viewer role.
    add = client.post(
        f"/api/v1/projects/{pid}/members",
        headers=headers,
        json={"user_id": member["user_id"], "role_codes": ["viewer"]},
    )
    assert add.status_code == 201, add.text
    visible = client.get(f"/api/v1/contracts/{cid}", headers=member["headers"])
    assert visible.status_code == 200, visible.text
    assert (
        client.get(
            f"/api/v1/contracts/{other_contract.json()['id']}", headers=member["headers"]
        ).status_code
        == 404
    )
    listed = client.get("/api/v1/contracts", headers=member["headers"]).json()
    assert listed["total"] == 1
    assert client.get("/api/v1/workbench/enterprise", headers=member["headers"]).status_code == 403
    assert (
        client.post(
            f"/api/v1/contracts/{cid}/changes",
            headers=member["headers"],
            json={"change_reason": "无权限", "amount_delta": "1.00"},
        ).status_code
        == 403
    )

    # Cross-tenant isolation.
    other_headers = tenant_b["headers"]
    assert client.get(f"/api/v1/contracts/{cid}", headers=other_headers).status_code == 404
    assert client.get("/api/v1/contracts", headers=other_headers).json()["total"] == 0
    tenant_b_enterprise = client.get("/api/v1/workbench/enterprise", headers=other_headers)
    assert tenant_b_enterprise.status_code == 200
    assert tenant_b_enterprise.json()["overview"]["total_projects"] == 0
    assert tenant_b_enterprise.json()["overview"]["contract_current_amount"] == "0.00"
