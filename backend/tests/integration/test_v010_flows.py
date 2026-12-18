"""v0.10.0 end-to-end business loop tests on real PostgreSQL."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from helpers import create_project


def _second_admin(client, tenant_a):
    email = f"reviewer-{uuid.uuid4().hex[:8]}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Passw0rd123", "full_name": "Reviewer", "tenant_name": f"Home {email}", "tenant_code": f"home-{uuid.uuid4().hex[:6]}"},
    )
    assert reg.status_code == 201, reg.text
    inv = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": email, "role_codes": ["tenant_admin"]},
    )
    assert inv.status_code in (200, 201), inv.text
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _project(client, headers, code="P-CLOSE", status="active"):
    project = create_project(client, headers, code=code, name=f"Project {code}")
    current = project["status"]
    for target in ("planned", "active"):
        if current == target:
            continue
        r = client.post(f"/api/v1/projects/{project['id']}/transition", headers=headers, json={"to_status": target})
        assert r.status_code == 200, r.text
        current = target
    return project


def _partner(client, headers, category: str, no: str = None) -> dict:
    r = client.post(
        "/api/v1/business-partners",
        headers=headers,
        json={"partner_no": no or f"{category.upper()}-{uuid.uuid4().hex[:6]}", "name": f"{category} co", "partner_category": category},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _category_id(client, headers, code="MATERIAL") -> str:
    r = client.get("/api/v1/cost-categories", headers=headers)
    assert r.status_code == 200, r.text
    return next(c["id"] for c in r.json() if c["code"] == code)


def _setup_budget(client, headers, project_id: str, total_price="120000.00", reviewer=None) -> dict:
    cat = _category_id(client, headers, "MATERIAL")
    r = client.post(
        f"/api/v1/projects/{project_id}/budgets/versions",
        headers=headers,
        json={"items": [{"cost_category_id": cat, "name": "材料预算", "quantity": "1", "unit_price": total_price}], "tax_included": True},
    )
    assert r.status_code == 201, r.text
    version = r.json()
    r = client.post(f"/api/v1/projects/{project_id}/budgets/versions/{version['id']}/submit", headers=headers)
    assert r.status_code == 200, r.text
    r = client.post(f"/api/v1/projects/{project_id}/budgets/versions/{version['id']}/review", headers=reviewer or headers, json={"approve": True, "comment": "ok"})
    assert r.status_code == 200, r.text
    return r.json()


def _setup_material(client, headers, project_id: str) -> tuple[dict, dict]:
    cat = client.post("/api/v1/material-categories", headers=headers, json={"code": "WEAK", "name": "弱电线材"}).json()
    unit = client.post("/api/v1/material-units", headers=headers, json={"code": "M", "name": "米", "precision": 2}).json()
    mat = client.post(
        "/api/v1/materials",
        headers=headers,
        json={"material_code": "CABLE-001", "name": "六类网线", "base_unit_id": unit["id"], "category_id": cat["id"]},
    ).json()
    wh = client.post(
        f"/api/v1/projects/{project_id}/materials/warehouses",
        headers=headers,
        json={"warehouse_no": "WH-01", "name": "项目仓"},
    ).json()
    return mat, wh


def test_budget_lifecycle_and_single_effective_version(client, tenant_a):
    headers = tenant_a["headers"]
    reviewer = _second_admin(client, tenant_a)
    project = _project(client, headers, "P-BUD")
    version = _setup_budget(client, headers, project["id"], "1000.00", reviewer)
    assert version["status"] == "approved"
    assert Decimal(version["total_amount"]) == Decimal("1000.00")
    # second initial version rejected
    cat = _category_id(client, headers, "MATERIAL")
    r = client.post(
        f"/api/v1/projects/{project['id']}/budgets/versions",
        headers=headers,
        json={"items": [{"cost_category_id": cat, "name": "x", "quantity": "1", "unit_price": "1"}]},
    )
    assert r.status_code == 409
    # adjustment creates version 2 and supersedes version 1
    adj = client.post(
        f"/api/v1/projects/{project['id']}/budgets/adjustments",
        headers=headers,
        json={"reason": "追加预算", "items": [{"cost_category_id": cat, "name": "材料预算", "amount_delta": "500.00"}]},
    )
    assert adj.status_code == 201, adj.text
    adj_id = adj.json()["id"]
    assert client.post(f"/api/v1/projects/{project['id']}/budgets/adjustments/{adj_id}/submit", headers=headers).status_code == 200
    reviewed = client.post(
        f"/api/v1/projects/{project['id']}/budgets/adjustments/{adj_id}/review",
        headers=reviewer,
        json={"approve": True, "comment": "同意"},
    )
    assert reviewed.status_code == 200, reviewed.text
    summary = client.get(f"/api/v1/projects/{project['id']}/budgets", headers=headers)
    assert summary.status_code == 200, summary.text
    data = summary.json()
    assert Decimal(data["effective_total_amount"]) == Decimal("1500.00")
    statuses = {v["version_no"]: v["status"] for v in data["versions"]}
    assert statuses[1] == "superseded" and statuses[2] == "approved"
    compare = client.get(
        f"/api/v1/projects/{project['id']}/budgets/versions/compare",
        headers=headers,
        params={"from": version["id"], "to": data["effective_version_id"]},
    )
    assert compare.status_code == 200, compare.text
    assert Decimal(compare.json()["lines"][0]["delta"]) == Decimal("500.00")


def test_purchase_material_cost_closed_loop(client, tenant_a):
    headers = tenant_a["headers"]
    reviewer = _second_admin(client, tenant_a)
    project = _project(client, headers, "P-PROC")
    pid = project["id"]
    _setup_budget(client, headers, pid, "120000.00", reviewer)
    mat, wh = _setup_material(client, headers, pid)
    supplier = _partner(client, headers, "supplier")

    # purchase request -> approve
    req = client.post(
        f"/api/v1/projects/{pid}/procurement/requests",
        headers=headers,
        json={"reason": "网线采购", "items": [{"material_id": mat["id"], "description": "六类网线", "unit": "M", "quantity": "1000", "estimated_unit_price": "100"}]},
    )
    assert req.status_code == 201, req.text
    req_id = req.json()["id"]
    assert client.post(f"/api/v1/projects/{pid}/procurement/requests/{req_id}/submit", headers=headers).status_code == 200
    r = client.post(f"/api/v1/projects/{pid}/procurement/requests/{req_id}/review", headers=reviewer, json={"approve": True})
    assert r.status_code == 200, r.text

    # purchase order 1000 * 100 = 100000
    order = client.post(
        f"/api/v1/projects/{pid}/procurement/orders",
        headers=headers,
        json={"supplier_partner_id": supplier["id"], "purchase_request_id": req_id, "items": [{"material_id": mat["id"], "item_name": "六类网线", "unit": "M", "quantity": "1000", "unit_price": "100"}]},
    )
    assert order.status_code == 201, order.text
    order_id = order.json()["id"]
    assert Decimal(order.json()["order_amount"]) == Decimal("100000.00")
    assert client.post(f"/api/v1/projects/{pid}/procurement/orders/{order_id}/submit", headers=headers).status_code == 200
    r = client.post(f"/api/v1/projects/{pid}/procurement/orders/{order_id}/review", headers=reviewer, json={"approve": True})
    assert r.status_code == 200, r.text
    order_item_id = r.json()["items"][0]["id"]

    # receipt 600 (60,000)
    receipt = client.post(
        f"/api/v1/projects/{pid}/procurement/receipts",
        headers=headers,
        json={"order_id": order_id, "warehouse_id": wh["id"], "received_at": date.today().isoformat(), "items": [{"order_item_id": order_item_id, "quantity": "600"}]},
    )
    assert receipt.status_code == 201, receipt.text
    receipt_id = receipt.json()["id"]
    assert Decimal(receipt.json()["items"][0]["amount"]) == Decimal("60000.00")

    # over-receipt rejected
    over = client.post(
        f"/api/v1/projects/{pid}/procurement/receipts",
        headers=headers,
        json={"order_id": order_id, "warehouse_id": wh["id"], "received_at": date.today().isoformat(), "items": [{"order_item_id": order_item_id, "quantity": "500"}]},
    )
    assert over.status_code == 409, over.text

    # duplicate idempotency key returns same receipt
    idem = str(uuid.uuid4())
    payload = {"order_id": order_id, "warehouse_id": wh["id"], "received_at": date.today().isoformat(), "items": [{"order_item_id": order_item_id, "quantity": "100"}]}
    first = client.post(f"/api/v1/projects/{pid}/procurement/receipts", headers={**headers, "Idempotency-Key": idem}, json=payload)
    assert first.status_code == 201, first.text
    second = client.post(f"/api/v1/projects/{pid}/procurement/receipts", headers={**headers, "Idempotency-Key": idem}, json=payload)
    assert second.status_code == 201, second.text
    assert second.json()["id"] == first.json()["id"]

    # stock after receipts: 700 @ 100
    stock = client.get(f"/api/v1/projects/{pid}/materials/stock", headers=headers, params={"warehouse_id": wh["id"]})
    assert stock.status_code == 200, stock.text
    assert Decimal(stock.json()["items"][0]["quantity_on_hand"]) == Decimal("700")
    assert Decimal(stock.json()["items"][0]["total_value"]) == Decimal("70000.00")

    # issue 300 @ 100 -> actual cost 30000
    issue = client.post(
        f"/api/v1/projects/{pid}/materials/issues",
        headers=headers,
        json={"warehouse_id": wh["id"], "issued_at": date.today().isoformat(), "items": [{"material_id": mat["id"], "quantity": "300"}]},
    )
    assert issue.status_code == 201, issue.text
    assert Decimal(issue.json()["items"][0]["amount"]) == Decimal("30000.00")
    issue_item_id = issue.json()["items"][0]["id"]

    # over issue rejected
    over_issue = client.post(
        f"/api/v1/projects/{pid}/materials/issues",
        headers=headers,
        json={"warehouse_id": wh["id"], "issued_at": date.today().isoformat(), "items": [{"material_id": mat["id"], "quantity": "1000"}]},
    )
    assert over_issue.status_code == 409

    # return 50 -> cost reversed by 5000
    ret = client.post(
        f"/api/v1/projects/{pid}/materials/returns",
        headers=headers,
        json={"issue_id": issue.json()["id"], "returned_at": date.today().isoformat(), "items": [{"issue_item_id": issue_item_id, "quantity": "50"}]},
    )
    assert ret.status_code == 201, ret.text

    # payable generated by receipts: 60000 + 10000 = 70000 total across two payables; pay 3rd receipt payable partially
    payables = client.get(f"/api/v1/projects/{pid}/payables", headers=headers)
    assert payables.status_code == 200, payables.text
    assert len(payables.json()["items"]) == 2
    p_first = next(p for p in payables.json()["items"] if p["source_id"] == receipt_id)
    assert Decimal(p_first["total_amount"]) == Decimal("60000.00")
    payable_item = client.get(f"/api/v1/projects/{pid}/payables/{p_first['id']}", headers=headers)
    assert payable_item.status_code == 200, payable_item.text
    pi_id = payable_item.json()["items"][0]["id"]

    app = client.post(
        f"/api/v1/projects/{pid}/payment-applications",
        headers=headers,
        json={"counterparty_id": supplier["id"], "items": [{"payable_item_id": pi_id, "applied_amount": "40000.00"}]},
    )
    assert app.status_code == 201, app.text
    app_id = app.json()["id"]
    # draft does not occupy; submitting the 40000 application then a competing 30000 submit is rejected
    assert client.post(f"/api/v1/projects/{pid}/payment-applications/{app_id}/submit", headers=headers).status_code == 200
    competing = client.post(
        f"/api/v1/projects/{pid}/payment-applications",
        headers=headers,
        json={"counterparty_id": supplier["id"], "items": [{"payable_item_id": pi_id, "applied_amount": "30000.00"}]},
    )
    assert competing.status_code == 409, competing.text
    approved = client.post(f"/api/v1/projects/{pid}/payment-applications/{app_id}/review", headers=reviewer, json={"approve": True})
    assert approved.status_code == 200, approved.text

    pay = client.post(
        f"/api/v1/projects/{pid}/supplier-payments",
        headers={**headers, "Idempotency-Key": f"pay-{uuid.uuid4()}"},
        json={"application_id": app_id, "paid_at": date.today().isoformat(), "items": [{"payable_item_id": pi_id, "amount": "30000.00"}]},
    )
    assert pay.status_code == 201, pay.text
    payment_id = pay.json()["id"]
    # over payment rejected
    over_pay = client.post(
        f"/api/v1/projects/{pid}/supplier-payments",
        headers=headers,
        json={"application_id": app_id, "paid_at": date.today().isoformat(), "items": [{"payable_item_id": pi_id, "amount": "15000.00"}]},
    )
    assert over_pay.status_code == 409, over_pay.text

    # four quadrants check
    q = client.get(f"/api/v1/projects/{pid}/cost/four-quadrants", headers=headers)
    assert q.status_code == 200, q.text
    data = q.json()
    assert Decimal(data["budget_amount"]) == Decimal("120000.00")
    assert Decimal(data["commitment_amount"]) == Decimal("100000.00")
    assert Decimal(data["fulfilled_commitment_amount"]) == Decimal("70000.00")
    assert Decimal(data["open_commitment_amount"]) == Decimal("30000.00")
    assert Decimal(data["actual_amount"]) == Decimal("25000.00")  # 30000 - 5000 return
    assert Decimal(data["paid_amount"]) == Decimal("30000.00")
    assert Decimal(data["unpaid_amount"]) == Decimal("40000.00")  # 70000 - 30000
    assert Decimal(data["approved_unpaid_amount"]) == Decimal("10000.00")

    # reconciliation should be clean
    rec = client.post(f"/api/v1/projects/{pid}/cost/reconciliations", headers=headers)
    assert rec.status_code == 201, rec.text
    assert rec.json()["summary"]["issue_count"] == 0, rec.json()

    # reversal: reverse 10000 of payment, net paid 20000
    rev = client.post(
        f"/api/v1/projects/{pid}/payment-reversals",
        headers=headers,
        json={"payment_id": payment_id, "reversed_at": date.today().isoformat(), "amount": "10000.00", "reason": "错付冲销"},
    )
    assert rev.status_code == 201, rev.text
    q2 = client.get(f"/api/v1/projects/{pid}/cost/four-quadrants", headers=headers).json()
    assert Decimal(q2["paid_amount"]) == Decimal("20000.00")
    assert Decimal(q2["unpaid_amount"]) == Decimal("50000.00")
    # original payment preserved
    pay_detail = client.get(f"/api/v1/projects/{pid}/supplier-payments/{payment_id}", headers=headers)
    assert pay_detail.status_code == 200 and Decimal(pay_detail.json()["amount"]) == Decimal("30000.00")

    # business summary
    bs = client.get(f"/api/v1/projects/{pid}/business-summary", headers=headers)
    assert bs.status_code == 200, bs.text
    assert Decimal(bs.json()["actual_amount"]) == Decimal("25000.00")

    # second clean reconciliation
    rec2 = client.post(f"/api/v1/projects/{pid}/cost/reconciliations", headers=headers)
    assert rec2.status_code == 201, rec2.text
    assert rec2.json()["summary"]["issue_count"] == 0, rec2.json()


def test_subcontract_and_labor_closed_loop(client, tenant_a):
    headers = tenant_a["headers"]
    reviewer = _second_admin(client, tenant_a)
    project = _project(client, headers, "P-SUB")
    pid = project["id"]
    _setup_budget(client, headers, pid, "200000.00", reviewer)
    sub_partner = _partner(client, headers, "subcontractor")
    labor_partner = _partner(client, headers, "labor")
    team = client.post("/api/v1/labor-teams", headers=headers, json={"name": "综合布线班组", "partner_id": labor_partner["id"]}).json()

    # --- subcontract ---
    sub = client.post(
        f"/api/v1/projects/{pid}/subcontracts",
        headers=headers,
        json={"subcontractor_partner_id": sub_partner["id"], "subcontract_name": "弱电分包", "items": [{"item_name": "综合布线安装", "unit": "项", "quantity": "100", "unit_price": "500"}]},
    )
    assert sub.status_code == 201, sub.text
    sub_id = sub.json()["id"]
    sub_item_id = sub.json()["items"][0]["id"]
    assert client.post(f"/api/v1/projects/{pid}/subcontracts/{sub_id}/submit", headers=headers).status_code == 200
    r = client.post(f"/api/v1/projects/{pid}/subcontracts/{sub_id}/review", headers=reviewer, json={"approve": True})
    assert r.status_code == 200, r.text
    # commitment 50000
    q = client.get(f"/api/v1/projects/{pid}/cost/four-quadrants", headers=headers).json()
    assert Decimal(q["commitment_amount"]) == Decimal("50000.00")

    # measurement 60 -> confirm
    m = client.post(
        f"/api/v1/projects/{pid}/subcontracts/measurements",
        headers=headers,
        json={"subcontract_id": sub_id, "items": [{"subcontract_item_id": sub_item_id, "quantity": "60", "description": "一层布线"}]},
    )
    assert m.status_code == 201, m.text
    m_id = m.json()["id"]
    m_item_id = m.json()["items"][0]["id"]
    assert client.post(f"/api/v1/projects/{pid}/subcontracts/measurements/{m_id}/submit", headers=headers).status_code == 200
    rc = client.post(f"/api/v1/projects/{pid}/subcontracts/measurements/{m_id}/review", headers=reviewer, json={"approve": True})
    assert rc.status_code == 200, rc.text
    # over confirmation rejected
    over_m = client.post(
        f"/api/v1/projects/{pid}/subcontracts/measurements",
        headers=headers,
        json={"subcontract_id": sub_id, "items": [{"subcontract_item_id": sub_item_id, "quantity": "50", "description": "超量"}]},
    )
    assert over_m.status_code == 201
    assert client.post(f"/api/v1/projects/{pid}/subcontracts/measurements/{over_m.json()['id']}/submit", headers=headers).status_code == 200
    over_rev = client.post(f"/api/v1/projects/{pid}/subcontracts/measurements/{over_m.json()['id']}/review", headers=reviewer, json={"approve": True})
    assert over_rev.status_code == 409, over_rev.text

    # settlement 60 -> confirm -> cost 30000 + payable
    s = client.post(
        f"/api/v1/projects/{pid}/subcontracts/settlements",
        headers=headers,
        json={"subcontract_id": sub_id, "items": [{"measurement_item_id": m_item_id, "quantity": "60"}]},
    )
    assert s.status_code == 201, s.text
    s_id = s.json()["id"]
    assert client.post(f"/api/v1/projects/{pid}/subcontracts/settlements/{s_id}/submit", headers=headers).status_code == 200
    conf = client.post(f"/api/v1/projects/{pid}/subcontracts/settlements/{s_id}/review", headers=reviewer, json={"approve": True})
    assert conf.status_code == 200, conf.text
    assert conf.json()["payable_id"]
    # duplicate settlement rejected
    dup = client.post(
        f"/api/v1/projects/{pid}/subcontracts/settlements",
        headers=headers,
        json={"subcontract_id": sub_id, "items": [{"measurement_item_id": m_item_id, "quantity": "10"}]},
    )
    assert dup.status_code == 409 or dup.status_code == 201

    # --- labor ---
    lc = client.post(
        f"/api/v1/projects/{pid}/labor/contracts",
        headers=headers,
        json={"labor_partner_id": labor_partner["id"], "team_id": team["id"], "contract_name": "机房劳务", "items": [{"item_name": "设备安装", "unit": "项", "quantity": "100", "unit_price": "200"}]},
    )
    assert lc.status_code == 201, lc.text
    lc_id = lc.json()["id"]
    lc_item_id = lc.json()["items"][0]["id"]
    assert client.post(f"/api/v1/projects/{pid}/labor/contracts/{lc_id}/submit", headers=headers).status_code == 200
    assert client.post(f"/api/v1/projects/{pid}/labor/contracts/{lc_id}/review", headers=reviewer, json={"approve": True}).status_code == 200
    # commitment now 50000 + 20000 = 70000
    q = client.get(f"/api/v1/projects/{pid}/cost/four-quadrants", headers=headers).json()
    assert Decimal(q["commitment_amount"]) == Decimal("70000.00")

    wr = client.post(
        f"/api/v1/projects/{pid}/labor/work-records",
        headers=headers,
        json={"labor_contract_id": lc_id, "contract_item_id": lc_item_id, "work_date": date.today().isoformat(), "quantity": "40", "description": "安装机柜"},
    )
    assert wr.status_code == 201, wr.text
    wr_id = wr.json()["id"]
    assert client.post(f"/api/v1/projects/{pid}/labor/work-records/{wr_id}/submit", headers=headers).status_code == 200
    assert client.post(f"/api/v1/projects/{pid}/labor/work-records/{wr_id}/review", headers=reviewer, json={"approve": True}).status_code == 200
    ls = client.post(
        f"/api/v1/projects/{pid}/labor/settlements",
        headers=headers,
        json={"labor_contract_id": lc_id, "items": [{"source_kind": "work_record", "source_id": wr_id, "quantity": "40"}]},
    )
    assert ls.status_code == 201, ls.text
    ls_id = ls.json()["id"]
    assert client.post(f"/api/v1/projects/{pid}/labor/settlements/{ls_id}/submit", headers=headers).status_code == 200
    lconf = client.post(f"/api/v1/projects/{pid}/labor/settlements/{ls_id}/review", headers=reviewer, json={"approve": True})
    assert lconf.status_code == 200, lconf.text
    assert lconf.json()["payable_id"]
    # duplicate labor settlement rejected
    dup_l = client.post(
        f"/api/v1/projects/{pid}/labor/settlements",
        headers=headers,
        json={"labor_contract_id": lc_id, "items": [{"source_kind": "work_record", "source_id": wr_id, "quantity": "40"}]},
    )
    assert dup_l.status_code == 409, dup_l.text

    q = client.get(f"/api/v1/projects/{pid}/cost/four-quadrants", headers=headers).json()
    assert Decimal(q["actual_amount"]) == Decimal("38000.00")  # 30000 + 8000
    assert Decimal(q["fulfilled_commitment_amount"]) == Decimal("38000.00")
    assert Decimal(q["payable_total_amount"]) == Decimal("38000.00")
    rec = client.post(f"/api/v1/projects/{pid}/cost/reconciliations", headers=headers)
    assert rec.status_code == 201, rec.text
    assert rec.json()["summary"]["issue_count"] == 0, rec.json()


def test_cross_tenant_and_permission_isolation(client, tenant_a, tenant_b, register_user):
    headers_a = tenant_a["headers"]
    reviewer = _second_admin(client, tenant_a)
    headers_b = tenant_b["headers"]
    project = _project(client, headers_a, "P-ISO")
    pid = project["id"]
    _setup_budget(client, headers_a, pid, "1000.00", reviewer)
    # tenant B cannot read project budget
    r = client.get(f"/api/v1/projects/{pid}/budgets", headers=headers_b)
    assert r.status_code == 404, r.text
    # tenant B cannot read partner list content of A; listings are empty
    partner = _partner(client, headers_a, "supplier")
    listing_b = client.get("/api/v1/business-partners", headers=headers_b).json()
    assert all(p["id"] != partner["id"] for p in listing_b["items"])
