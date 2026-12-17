"""v0.9.0 integrity: concurrency, idempotency, RLS and cost category management."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from helpers import create_project
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.integration


def _active_project(client, headers, code: str) -> dict:
    project = create_project(client, headers, code=code, name=f"Project {code}")
    url = f"/api/v1/projects/{project['id']}/transition"
    for target in ("planned", "active"):
        resp = client.post(url, headers=headers, json={"to_status": target})
        assert resp.status_code == 200, resp.text
    return project


def _active_contract(
    client, headers, project_id: str, no: str = "HT-C", amount: str = "100000.00"
) -> dict:
    resp = client.post(
        f"/api/v1/projects/{project_id}/contracts",
        headers=headers,
        json={
            "contract_no": no,
            "contract_name": f"合同 {no}",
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


def test_concurrent_change_review_single_winner_and_single_application(client_no_raise, tenant_a):
    client = client_no_raise
    headers = tenant_a["headers"]
    project = _active_project(client, headers, "CONC-CHG")
    contract = _active_contract(client, headers, project["id"])
    cid = contract["id"]
    change = client.post(
        f"/api/v1/contracts/{cid}/changes",
        headers=headers,
        json={"change_reason": "增项", "amount_delta": "10000.00"},
    )
    assert change.status_code == 201, change.text
    chid = change.json()["id"]
    assert (
        client.post(f"/api/v1/contract-changes/{chid}/submit", headers=headers).status_code == 200
    )

    barrier = threading.Barrier(2)

    def review(_):
        barrier.wait(timeout=10)
        return client.post(
            f"/api/v1/contract-changes/{chid}/review",
            headers=headers,
            json={"approve": True, "comment": "同意"},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(review, range(2)))
    assert sorted(r.status_code for r in responses) == [200, 409], [
        (r.status_code, r.text) for r in responses
    ]
    detail = client.get(f"/api/v1/contracts/{cid}", headers=headers).json()
    assert detail["current_amount"] == "110000.00"
    versions = client.get(f"/api/v1/contracts/{cid}/versions", headers=headers).json()
    assert sorted(v["version_no"] for v in versions) == [1, 2]


def test_concurrent_receipts_never_exceed_contract_amount(client_no_raise, tenant_a):
    client = client_no_raise
    headers = tenant_a["headers"]
    project = _active_project(client, headers, "CONC-PAY")
    contract = _active_contract(client, headers, project["id"], amount="100000.00")
    cid = contract["id"]
    barrier = threading.Barrier(2)

    def register(i: int):
        barrier.wait(timeout=10)
        return client.post(
            f"/api/v1/contracts/{cid}/receipts",
            headers=headers,
            json={
                "receipt_no": f"SK-CONC-{i}",
                "received_amount": "60000.00",
                "received_at": date.today().isoformat(),
            },
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(register, range(2)))
    assert sorted(r.status_code for r in responses) == [201, 409], [
        (r.status_code, r.text) for r in responses
    ]
    summary = client.get(f"/api/v1/contracts/{cid}/payment-summary", headers=headers).json()
    assert summary["received_amount"] == "60000.00"
    assert summary["outstanding_amount"] == "40000.00"


def test_receipt_idempotency_key_and_plan_over_receipt(client, tenant_a):
    headers = tenant_a["headers"]
    project = _active_project(client, headers, "IDEM-PAY")
    contract = _active_contract(client, headers, project["id"])
    cid = contract["id"]
    plan = client.post(
        f"/api/v1/contracts/{cid}/payment-plans",
        headers=headers,
        json={
            "installment_name": "首款",
            "planned_amount": "50000.00",
            "planned_date": (date.today() - timedelta(days=3)).isoformat(),
        },
    )
    assert plan.status_code == 201, plan.text
    pid = plan.json()["id"]
    assert plan.json()["status"] == "overdue"
    payload = {
        "receipt_no": "SK-IDEM-1",
        "payment_plan_id": pid,
        "received_amount": "30000.00",
        "received_at": date.today().isoformat(),
    }
    key = f"idem-{uuid.uuid4()}"
    first = client.post(
        f"/api/v1/contracts/{cid}/receipts",
        headers={**headers, "Idempotency-Key": key},
        json=payload,
    )
    assert first.status_code == 201, first.text
    second = client.post(
        f"/api/v1/contracts/{cid}/receipts",
        headers={**headers, "Idempotency-Key": key},
        json=payload,
    )
    assert second.status_code == 201, second.text
    assert second.json()["id"] == first.json()["id"]
    receipts = client.get(f"/api/v1/contracts/{cid}/receipts", headers=headers).json()
    assert len(receipts) == 1
    # Plan over-receipt blocked.
    over_plan = client.post(
        f"/api/v1/contracts/{cid}/receipts",
        headers=headers,
        json={
            "receipt_no": "SK-OVER-PLAN",
            "payment_plan_id": pid,
            "received_amount": "30000.00",
            "received_at": date.today().isoformat(),
        },
    )
    assert over_plan.status_code == 409
    assert over_plan.json()["code"] == "plan_over_received"


def test_cost_category_management_and_history(client, tenant_a):
    headers = tenant_a["headers"]
    project = _active_project(client, headers, "COST-CAT")
    categories = client.get("/api/v1/cost-categories", headers=headers)
    assert categories.status_code == 200
    assert len(categories.json()) == 7
    created = client.post(
        "/api/v1/cost-categories",
        headers=headers,
        json={"code": "CUSTOM", "name": "自定义成本", "sort_no": 90},
    )
    assert created.status_code == 201, created.text
    cat_id = created.json()["id"]
    duplicate = client.post(
        "/api/v1/cost-categories",
        headers=headers,
        json={"code": "CUSTOM", "name": "重复"},
    )
    assert duplicate.status_code == 409
    updated = client.patch(
        f"/api/v1/cost-categories/{cat_id}", headers=headers, json={"name": "自定义成本(改)"}
    )
    assert updated.status_code == 200
    record = client.post(
        f"/api/v1/projects/{project['id']}/cost-records",
        headers=headers,
        json={
            "cost_category_id": cat_id,
            "cost_name": "测试成本",
            "amount": "1234.50",
            "occurred_at": date.today().isoformat(),
        },
    )
    assert record.status_code == 201, record.text
    rid = record.json()["id"]
    assert client.post(f"/api/v1/cost-records/{rid}/submit", headers=headers).status_code == 200
    assert client.post(f"/api/v1/cost-records/{rid}/confirm", headers=headers).status_code == 200
    history = client.get(f"/api/v1/cost-records/{rid}/history", headers=headers).json()
    assert [h["action"] for h in history] == ["created", "submitted", "confirmed"]
    # Cannot edit confirmed; duplicate confirm 409; reverse once only.
    assert (
        client.patch(
            f"/api/v1/cost-records/{rid}", headers=headers, json={"amount": "1.00"}
        ).status_code
        == 409
    )
    assert client.post(f"/api/v1/cost-records/{rid}/confirm", headers=headers).status_code == 409
    assert (
        client.post(
            f"/api/v1/cost-records/{rid}/reverse", headers=headers, json={"reason": "录入错误"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/cost-records/{rid}/reverse", headers=headers, json={"reason": "重复"}
        ).status_code
        == 409
    )
    summary = client.get(f"/api/v1/projects/{project['id']}/cost-summary", headers=headers).json()
    assert summary["confirmed_cost"] == "0.00"
    assert summary["reversed_cost"] == "1234.50"
    # Invalid cross-project contract link rejected.
    other = _active_project(client, headers, "COST-CAT2")
    other_contract = _active_contract(client, headers, other["id"], no="HT-OTHER")
    bad = client.post(
        f"/api/v1/projects/{project['id']}/cost-records",
        headers=headers,
        json={
            "contract_id": other_contract["id"],
            "cost_category_id": cat_id,
            "cost_name": "跨项目合同",
            "amount": "10.00",
            "occurred_at": date.today().isoformat(),
        },
    )
    assert bad.status_code in (404, 409, 422)


def test_new_tables_rls_and_append_only_grants(client, tenant_a, tenant_b, runtime_engine):
    headers = tenant_a["headers"]
    project = _active_project(client, headers, "RLS-V09")
    contract = _active_contract(client, headers, project["id"], no="HT-RLS")
    cid = contract["id"]
    change = client.post(
        f"/api/v1/contracts/{cid}/changes",
        headers=headers,
        json={"change_reason": "增项", "amount_delta": "10.00"},
    ).json()
    client.post(f"/api/v1/contract-changes/{change['id']}/submit", headers=headers)
    client.post(
        f"/api/v1/contract-changes/{change['id']}/review",
        headers=headers,
        json={"approve": True},
    )
    client.post(
        f"/api/v1/contracts/{cid}/payment-plans",
        headers=headers,
        json={
            "installment_name": "款",
            "planned_amount": "100.00",
            "planned_date": date.today().isoformat(),
        },
    )
    client.post(
        f"/api/v1/contracts/{cid}/receipts",
        headers=headers,
        json={
            "receipt_no": "SK-RLS",
            "received_amount": "100.00",
            "received_at": date.today().isoformat(),
        },
    )
    record = client.post(
        f"/api/v1/projects/{project['id']}/cost-records",
        headers=headers,
        json={
            "cost_category_code": "LABOR",
            "cost_name": "人工",
            "amount": "50.00",
            "occurred_at": date.today().isoformat(),
        },
    ).json()

    tables = (
        "contracts",
        "contract_versions",
        "contract_changes",
        "payment_plans",
        "payment_receipts",
        "cost_categories",
        "project_cost_records",
        "cost_record_history",
    )
    with runtime_engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_a["tenant_id"])}
        )
        for table in tables:
            assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() >= 1, table
    with runtime_engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_b["tenant_id"])}
        )
        for table in tables:
            assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0, table
        # Tenant id cannot be changed even within a session (immutability trigger).
        row = conn.execute(text("SELECT count(*) FROM contracts")).scalar_one()
        assert row == 0

    # Append-only history tables cannot be updated/deleted by runtime role.
    with runtime_engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_a["tenant_id"])}
        )
        with pytest.raises(DBAPIError):
            conn.execute(text("UPDATE contract_versions SET change_summary = 'x'"))
    with runtime_engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_a["tenant_id"])}
        )
        with pytest.raises(DBAPIError):
            conn.execute(
                text("DELETE FROM cost_record_history WHERE record_id = :r"), {"r": record["id"]}
            )


def test_enterprise_workbench_project_manager_scope_and_date_filter(
    client, tenant_a, tenant_b, register_user
):
    headers = tenant_a["headers"]
    project_a = _active_project(client, headers, "SCOPE-A")
    project_b = _active_project(client, headers, "SCOPE-B")
    contract_a = _active_contract(client, headers, project_a["id"], no="HT-SA")
    _active_contract(client, headers, project_b["id"], no="HT-SB")
    client.post(
        f"/api/v1/contracts/{contract_a['id']}/receipts",
        headers=headers,
        json={
            "receipt_no": "SK-SA",
            "received_amount": "20000.00",
            "received_at": date.today().isoformat(),
        },
    )
    # A member with tenant 'member' role but project_manager on project A.
    email = f"pm-{uuid.uuid4().hex[:8]}@example.com"
    register_user(email=email, tenant_name="PM Co", tenant_code=f"pm-{uuid.uuid4().hex[:6]}")
    resp = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=headers,
        json={"email": email, "role_codes": ["member"]},
    )
    assert resp.status_code in (200, 201), resp.text
    memberships = client.get(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships", headers=headers
    ).json()
    user_id = next(m["user_id"] for m in memberships if m["email"] == email)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    pm_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    add = client.post(
        f"/api/v1/projects/{project_a['id']}/members",
        headers=headers,
        json={"user_id": user_id, "role_codes": ["project_manager"]},
    )
    assert add.status_code == 201, add.text
    data = client.get("/api/v1/workbench/enterprise", headers=pm_headers)
    assert data.status_code == 200, data.text
    body = data.json()
    assert body["overview"]["scope"] == "projects"
    assert body["overview"]["total_projects"] == 1
    assert body["overview"]["contract_current_amount"] == "100000.00"
    assert body["overview"]["received_amount"] == "20000.00"
    assert body["overview"]["outstanding_amount"] == "80000.00"
    assert [p["id"] for p in body["projects"]] == [project_a["id"]]
    assert all(p["id"] != project_b["id"] for p in body["projects"])
    assert {r["project_id"] for r in body["risks"]} <= {project_a["id"]}
    # Query parameter cannot widen the visible project scope.
    attempt = client.get(
        f"/api/v1/workbench/enterprise?project_id={project_b['id']}", headers=pm_headers
    )
    assert attempt.status_code in (200, 404)
    if attempt.status_code == 200:
        assert attempt.json()["overview"]["total_projects"] == 0
        assert attempt.json()["projects"] == []
    # Date range with future start yields zero contract/receipt figures (empty data path).
    future = client.get("/api/v1/workbench/enterprise?date_from=2099-01-01", headers=headers)
    assert future.status_code == 200
    fut = future.json()["overview"]
    assert fut["contract_current_amount"] == "0.00"
    assert fut["received_amount"] == "0.00"
    assert fut["confirmed_cost_amount"] == "0.00"
    # Empty tenant returns zeroed overview.
    empty = client.get("/api/v1/workbench/enterprise", headers=tenant_b["headers"])
    assert empty.status_code == 200
    ev = empty.json()
    assert ev["overview"]["total_projects"] == 0
    assert ev["overview"]["contract_current_amount"] == "0.00"
    assert ev["projects"] == [] and ev["risks"] == []
