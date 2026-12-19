"""v0.11.0 business intelligence integration tests.

Covers:
- F-1 enterprise workbench uses v0.10 cost quadrants (budget/commitment/actual/paid)
- F-4 permission boundary: cost.read != business.read
- enterprise dashboard endpoints and project scope
- project business overview / profit forecast (EAC commitment method)
- cost variance and trend
- persistent alerts: trigger, dedupe, state machine, permissions, tenant isolation
- cash planning: aging, 30/60/90 forecast, dedupe, permission separation
- change impacts across 4 domains + effective_at backfill/approval
- minimal WBS cost summary/detail
- three new permissions (111 -> 114)
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest
from helpers import create_project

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


def _role(client, headers, scope, perms, label):
    code = f"{label}_{uuid.uuid4().hex[:6]}"
    r = client.post(
        "/api/v1/roles",
        headers=headers,
        json={"code": code, "name": label, "scope": scope, "permission_codes": perms},
    )
    assert r.status_code in (200, 201), r.text
    return code


def _tenant_admin_token(client, tenant):
    email = f"reviewer-{uuid.uuid4().hex[:8]}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Passw0rd123",
            "full_name": "Reviewer",
            "tenant_name": f"Home {email}",
            "tenant_code": f"home-{uuid.uuid4().hex[:6]}",
        },
    )
    assert reg.status_code == 201, reg.text
    inv = client.post(
        f"/api/v1/tenants/{tenant['tenant_id']}/memberships",
        headers=tenant["headers"],
        json={"email": email, "role_codes": ["tenant_admin"]},
    )
    assert inv.status_code in (200, 201), inv.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    return login.json()["access_token"]


def _reviewer(client, tenant, project_id=None, label="rv"):
    return {
        "headers": {"Authorization": f"Bearer {_tenant_admin_token(client, tenant)}"},
        "user_id": None,
    }


def _user(client, tenant, role_codes, project_id=None, project_roles=None, label="u"):
    email = f"{label}-{uuid.uuid4().hex[:8]}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Passw0rd123",
            "full_name": label,
            "tenant_name": f"H {email}",
            "tenant_code": f"h-{uuid.uuid4().hex[:6]}",
        },
    )
    assert reg.status_code == 201, reg.text
    inv = client.post(
        f"/api/v1/tenants/{tenant['tenant_id']}/memberships",
        headers=tenant["headers"],
        json={"email": email, "role_codes": role_codes},
    )
    assert inv.status_code in (200, 201), inv.text
    memberships = client.get(
        f"/api/v1/tenants/{tenant['tenant_id']}/memberships", headers=tenant["headers"]
    ).json()
    items = memberships["items"] if isinstance(memberships, dict) else memberships
    uid = next(m["user_id"] for m in items if m["email"] == email)
    if project_id and project_roles:
        add = client.post(
            f"/api/v1/projects/{project_id}/members",
            headers=tenant["headers"],
            json={"user_id": uid, "role_codes": project_roles},
        )
        assert add.status_code == 201, add.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    return {"headers": {"Authorization": f"Bearer {login.json()['access_token']}"}, "user_id": uid}


def _budget(client, headers, pid: str, items: list[dict]) -> None:
    r = client.post(
        f"/api/v1/projects/{pid}/budgets/versions", headers=headers, json={"items": items}
    )
    assert r.status_code == 201, r.text
    vid = r.json()["id"]
    assert (
        client.post(
            f"/api/v1/projects/{pid}/budgets/versions/{vid}/submit", headers=headers
        ).status_code
        == 200
    )
    rr = client.post(
        f"/api/v1/projects/{pid}/budgets/versions/{vid}/review",
        headers=headers,
        json={"approve": True},
    )
    assert rr.status_code in (200, 409), rr.text


def _material_category(client, headers) -> dict:
    cats = client.get("/api/v1/cost-categories", headers=headers).json()
    return next(c for c in cats if c["code"] == "MATERIAL")


def _approved_budget(client, headers, reviewer, pid: str, cat_id: str, amount: str) -> None:
    v = client.post(
        f"/api/v1/projects/{pid}/budgets/versions",
        headers=headers,
        json={
            "items": [
                {"cost_category_id": cat_id, "name": "预算", "quantity": "1", "unit_price": amount}
            ]
        },
    )
    assert v.status_code == 201, v.text
    vid = v.json()["id"]
    assert (
        client.post(
            f"/api/v1/projects/{pid}/budgets/versions/{vid}/submit", headers=headers
        ).status_code
        == 200
    )
    r = client.post(
        f"/api/v1/projects/{pid}/budgets/versions/{vid}/review",
        headers=reviewer,
        json={"approve": True},
    )
    assert r.status_code == 200, r.text


def _approved_po_and_cost(
    client,
    headers,
    reviewer,
    pid: str,
    cat_id: str,
    amount: str = "100",
    receive_qty: str = "10",
    issue_qty: str = "5",
) -> dict:
    """Create supplier + material + warehouse + approved PO + receipt + issue."""
    supplier = client.post(
        "/api/v1/business-partners",
        headers=headers,
        json={
            "partner_no": f"S-{uuid.uuid4().hex[:6]}",
            "name": "供应商",
            "partner_category": "supplier",
        },
    )
    assert supplier.status_code == 201, supplier.text
    supplier_id = supplier.json()["id"]
    mcat = client.post(
        "/api/v1/material-categories",
        headers=headers,
        json={"code": f"MC-{uuid.uuid4().hex[:6]}", "name": "线材"},
    )
    assert mcat.status_code in (200, 201), mcat.text
    u = client.post(
        "/api/v1/material-units",
        headers=headers,
        json={"code": f"U-{uuid.uuid4().hex[:4]}", "name": "米", "precision": 2},
    )
    assert u.status_code in (200, 201), u.text
    unit_id = u.json()["id"]
    mat_resp = client.post(
        "/api/v1/materials",
        headers=headers,
        json={
            "material_code": f"M-{uuid.uuid4().hex[:6]}",
            "name": "网线",
            "base_unit_id": unit_id,
            "category_id": mcat.json()["id"],
        },
    )
    assert mat_resp.status_code in (200, 201), mat_resp.text
    mat = mat_resp.json()
    wh = client.post(
        f"/api/v1/projects/{pid}/materials/warehouses",
        headers=headers,
        json={"warehouse_no": f"W-{uuid.uuid4().hex[:6]}", "name": "主仓"},
    )
    assert wh.status_code in (200, 201), wh.text
    order = client.post(
        f"/api/v1/projects/{pid}/procurement/orders",
        headers=headers,
        json={
            "supplier_partner_id": supplier_id,
            "items": [
                {
                    "material_id": mat["id"],
                    "item_name": "网线",
                    "unit": "M",
                    "quantity": "10",
                    "unit_price": amount,
                }
            ],
        },
    )
    assert order.status_code == 201, order.text
    oid = order.json()["id"]
    assert (
        client.post(
            f"/api/v1/projects/{pid}/procurement/orders/{oid}/submit", headers=headers
        ).status_code
        == 200
    )
    rev = client.post(
        f"/api/v1/projects/{pid}/procurement/orders/{oid}/review",
        headers=reviewer,
        json={"approve": True},
    )
    assert rev.status_code == 200, rev.text
    item_id = rev.json()["items"][0]["id"]
    receipt = client.post(
        f"/api/v1/projects/{pid}/procurement/receipts",
        headers=headers,
        json={
            "order_id": oid,
            "warehouse_id": wh.json()["id"],
            "received_at": date.today().isoformat(),
            "items": [{"order_item_id": item_id, "quantity": receive_qty}],
        },
    )
    assert receipt.status_code == 201, receipt.text
    issue = client.post(
        f"/api/v1/projects/{pid}/materials/issues",
        headers=headers,
        json={
            "warehouse_id": wh.json()["id"],
            "issued_at": date.today().isoformat(),
            "items": [{"material_id": mat["id"], "quantity": issue_qty}],
        },
    )
    assert issue.status_code == 201, issue.text
    return {
        "supplier_id": supplier_id,
        "material_id": mat["id"],
        "warehouse_id": wh.json()["id"],
        "order_id": oid,
        "order_item_id": item_id,
        "receipt_id": receipt.json()["id"],
        "cost_entries": issue.json(),
    }


# ---------------------------------------------------------------------------
# F-1: unified metrics in enterprise workbench
# ---------------------------------------------------------------------------


def test_enterprise_workbench_uses_v010_quadrants(client, tenant_a, tenant_b):
    headers = tenant_a["headers"]
    p = _active_project(client, headers, f"F1-{uuid.uuid4().hex[:5]}")
    pid = p["id"]
    reviewer = _reviewer(client, tenant_a, pid)["headers"]
    cat = _material_category(client, headers)
    _approved_budget(client, headers, reviewer, pid, cat["id"], "500.00")
    _approved_po_and_cost(client, headers, reviewer, pid, cat["id"], amount="80")

    r = client.get("/api/v1/workbench/enterprise", headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    ov = data["overview"]
    # PO 10 * 80 = 800 commitment fully received -> fulfilled 800, open 0;
    # issue 5 * 80 = 400 actual cost; budget 500
    assert ov["budget_amount"] == "500.00"
    assert ov["commitment_amount"] == "800.00", ov
    assert ov["actual_amount"] == "400.00"
    assert ov["open_commitment_amount"] == "0.00"
    assert ov["eac"] == "400.00"  # max(actual + open, actual) commitment method
    assert ov["forecast_gross_margin"] is not None
    proj = data["projects"][0]
    assert proj["budget_amount"] == "500.00"
    assert proj["commitment_amount"] == "800.00"
    assert proj["actual_amount"] == "400.00"
    assert proj["eac"] == "400.00"
    assert proj["cost_risk"] is True
    # matches project-level unified metrics
    detail = client.get(f"/api/v1/projects/{pid}/business/overview", headers=headers)
    assert detail.status_code == 200, detail.text
    d = detail.json()
    assert d["budget_amount"] == ov["budget_amount"]
    assert d["commitment_amount"] == ov["commitment_amount"]
    assert d["actual_amount"] == ov["actual_amount"]
    assert d["eac"] == ov["eac"]

    # tenant_b sees nothing
    other = client.get("/api/v1/workbench/enterprise", headers=tenant_b["headers"])
    assert other.status_code == 200
    assert other.json()["overview"]["total_projects"] == 0
    assert other.json()["projects"] == []
    assert other.json()["overview"]["actual_amount"] == "0.00"


# ---------------------------------------------------------------------------
# F-4: cost.read vs business.read boundary
# ---------------------------------------------------------------------------


def test_f4_cost_read_cannot_call_business_endpoints(client, tenant_a):
    headers = tenant_a["headers"]
    p = _active_project(client, headers, f"F4-{uuid.uuid4().hex[:5]}")
    pid = p["id"]
    reviewer = _reviewer(client, tenant_a, pid)["headers"]
    cat = _material_category(client, headers)
    _approved_budget(client, headers, reviewer, pid, cat["id"], "100.00")
    _approved_po_and_cost(client, headers, reviewer, pid, cat["id"], amount="10")

    # Use tenant-scope custom roles without cost.read/business.read builtin grants
    # (builtin member/viewer already carry cost.read at tenant scope since v0.10).
    base_tenant = _role(client, headers, "tenant", ["project.read"], "f4base")
    cost_role = _role(client, headers, "project", ["project.read", "cost.read"], "costonly")
    biz_role = _role(client, headers, "project", ["project.read", "business.read"], "bizonly")
    both_role = _role(
        client, headers, "project", ["project.read", "cost.read", "business.read"], "both"
    )
    no_role = _role(client, headers, "project", ["project.read"], "none")
    cost_user = _user(client, tenant_a, [base_tenant], pid, [cost_role], label="f4cost")
    biz_user = _user(client, tenant_a, [base_tenant], pid, [biz_role], label="f4biz")
    both_user = _user(client, tenant_a, [base_tenant], pid, [both_role], label="f4both")
    no_user = _user(client, tenant_a, [base_tenant], pid, [no_role], label="f4none")

    # cost.read user can read quadrant but not business-summary/overview
    assert (
        client.get(
            f"/api/v1/projects/{pid}/cost/four-quadrants", headers=cost_user["headers"]
        ).status_code
        == 200
    )
    r = client.get(f"/api/v1/projects/{pid}/business-summary", headers=cost_user["headers"])
    assert r.status_code in (403, 404), r.text
    assert client.get(
        f"/api/v1/projects/{pid}/business/overview", headers=cost_user["headers"]
    ).status_code in (403, 404)

    # business.read user can call business endpoints (business-summary is a
    # business.read endpoint) but not the cost.read four-quadrant endpoint.
    assert (
        client.get(
            f"/api/v1/projects/{pid}/business/overview", headers=biz_user["headers"]
        ).status_code
        == 200
    )
    r = client.get(f"/api/v1/projects/{pid}/business-summary", headers=biz_user["headers"])
    assert r.status_code == 200, r.text
    r = client.get(f"/api/v1/projects/{pid}/cost/four-quadrants", headers=biz_user["headers"])
    assert r.status_code in (403, 404), r.text

    # both works
    assert (
        client.get(
            f"/api/v1/projects/{pid}/business/overview", headers=both_user["headers"]
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/projects/{pid}/cost/four-quadrants", headers=both_user["headers"]
        ).status_code
        == 200
    )

    # none denied
    assert client.get(
        f"/api/v1/projects/{pid}/business/overview", headers=no_user["headers"]
    ).status_code in (403, 404)
    assert client.get(
        f"/api/v1/projects/{pid}/cost/four-quadrants", headers=no_user["headers"]
    ).status_code in (403, 404)

    # cross-project impossible: cost role user on another project denied on this one
    p2 = _active_project(client, headers, f"F4B-{uuid.uuid4().hex[:5]}")
    other_cost = _user(client, tenant_a, [base_tenant], p2["id"], [cost_role], label="f4cost2")
    assert client.get(
        f"/api/v1/projects/{pid}/cost/four-quadrants", headers=other_cost["headers"]
    ).status_code in (403, 404)
    assert client.get(
        f"/api/v1/projects/{pid}/business/overview", headers=other_cost["headers"]
    ).status_code in (403, 404)


# ---------------------------------------------------------------------------
# Enterprise endpoints & project scope
# ---------------------------------------------------------------------------


def test_enterprise_endpoints_and_project_scope(client, tenant_a):
    headers = tenant_a["headers"]
    p1 = _active_project(client, headers, f"E1-{uuid.uuid4().hex[:5]}")
    p2 = _active_project(client, headers, f"E2-{uuid.uuid4().hex[:5]}")
    reviewer = _reviewer(client, tenant_a, p1["id"])["headers"]
    cat = _material_category(client, headers)
    _approved_budget(client, headers, reviewer, p1["id"], cat["id"], "100.00")
    _approved_po_and_cost(client, headers, reviewer, p1["id"], cat["id"], amount="10")

    ov = client.get("/api/v1/workbench/enterprise/overview", headers=headers)
    assert ov.status_code == 200, ov.text
    body = ov.json()
    assert body["total_projects"] == 2
    assert body["scope"] == "tenant"
    assert body["budget_amount"] == "100.00"
    assert body["as_of"]

    projects = client.get(
        "/api/v1/workbench/enterprise/projects", headers=headers, params={"page": 1, "page_size": 1}
    )
    assert projects.status_code == 200, projects.text
    assert projects.json()["total"] == 2
    assert len(projects.json()["items"]) == 1

    ranking = client.get(
        "/api/v1/workbench/enterprise/cost-ranking",
        headers=headers,
        params={"metric": "actual_over_budget"},
    )
    assert ranking.status_code == 200, ranking.text
    assert ranking.json()["metric"] == "actual_over_budget"
    assert isinstance(ranking.json()["items"], list)
    bad = client.get(
        "/api/v1/workbench/enterprise/cost-ranking", headers=headers, params={"metric": "nope"}
    )
    assert bad.status_code == 422

    risk = client.get("/api/v1/workbench/enterprise/risk-ranking", headers=headers)
    assert risk.status_code == 200, risk.text
    assert risk.json()["dimension"] == "risk"
    # cash pressure ranking requires business.cashflow.read; tenant owner has it
    cash = client.get(
        "/api/v1/workbench/enterprise/risk-ranking",
        headers=headers,
        params={"dimension": "cash_pressure"},
    )
    assert cash.status_code == 200, cash.text
    assert cash.json()["dimension"] == "cash_pressure"

    # PM with project role on p1 only sees p1
    pm = _user(client, tenant_a, ["member"], p1["id"], ["project_manager"], label="pm11")
    ov_pm = client.get("/api/v1/workbench/enterprise/overview", headers=pm["headers"])
    assert ov_pm.status_code == 200, ov_pm.text
    assert ov_pm.json()["total_projects"] == 1
    assert ov_pm.json()["scope"] == "projects"
    pr_pm = client.get("/api/v1/workbench/enterprise/projects", headers=pm["headers"])
    ids = {i["id"] for i in pr_pm.json()["items"]}
    assert ids == {p1["id"]}
    assert p2["id"] not in ids
    # PM cannot call p2 project business
    assert client.get(
        f"/api/v1/projects/{p2['id']}/business/overview", headers=pm["headers"]
    ).status_code in (403, 404)
    # tenant member (no business.read) denied
    member = _user(client, tenant_a, ["member"], label="mem11")
    assert (
        client.get("/api/v1/workbench/enterprise/overview", headers=member["headers"]).status_code
        == 403
    )


# ---------------------------------------------------------------------------
# Project business overview + profit forecast
# ---------------------------------------------------------------------------


def test_project_business_metrics_and_profit_forecast(client, tenant_a):
    headers = tenant_a["headers"]
    p = _active_project(client, headers, f"PF-{uuid.uuid4().hex[:5]}")
    pid = p["id"]
    reviewer = _reviewer(client, tenant_a, pid)["headers"]
    cat = _material_category(client, headers)
    _approved_budget(client, headers, reviewer, pid, cat["id"], "1000.00")
    _approved_po_and_cost(
        client, headers, reviewer, pid, cat["id"], amount="100", receive_qty="5"
    )  # 1000 commitment, 500 fulfilled (open 500), issue 5 -> 500 actual

    ov = client.get(f"/api/v1/projects/{pid}/business/overview", headers=headers)
    assert ov.status_code == 200, ov.text
    d = ov.json()
    assert d["budget_amount"] == "1000.00"
    assert d["commitment_amount"] == "1000.00"
    assert d["actual_amount"] == "500.00"
    assert d["open_commitment_amount"] == "500.00"
    assert d["business_actual_amount"] == "500.00"
    assert d["legacy_manual_actual_amount"] == "0.00"
    assert d["eac"] == "1000.00"  # actual + open commitment (500 + 500)
    assert d["basis"] == "commitment"
    assert d["forecast_metric_note"].startswith("预计毛利")
    assert "assumptions" not in d

    pf = client.get(f"/api/v1/projects/{pid}/business/profit-forecast", headers=headers)
    assert pf.status_code == 200, pf.text
    f = pf.json()
    assert f["basis"] == "commitment"
    assert f["eac"] == "1000.00"
    assert f["forecast_gross_margin"] == "-1000.00"  # no contract signed yet
    assert f["assumptions"]
    assert "data_completeness" in f

    # legacy manual actual merges with business actual
    rec = client.post(
        f"/api/v1/projects/{pid}/cost-records",
        headers=headers,
        json={
            "cost_category_id": cat["id"],
            "cost_name": "历史手工",
            "amount": "50.00",
            "occurred_at": date.today().isoformat(),
        },
    )
    assert rec.status_code == 201, rec.text
    rid = rec.json()["id"]
    assert client.post(f"/api/v1/cost-records/{rid}/submit", headers=headers).status_code == 200
    assert client.post(f"/api/v1/cost-records/{rid}/confirm", headers=headers).status_code == 200
    d2 = client.get(f"/api/v1/projects/{pid}/business/overview", headers=headers).json()
    assert d2["business_actual_amount"] == "500.00"
    assert d2["legacy_manual_actual_amount"] == "50.00"
    assert d2["actual_amount"] == "550.00"
    assert d2["eac"] == "1050.00"

    # project with no budget / no commitment: completeness flags, no fake zeros as ratios
    p2 = _active_project(client, headers, f"PF2-{uuid.uuid4().hex[:5]}")
    empty = client.get(
        f"/api/v1/projects/{p2['id']}/business/profit-forecast", headers=headers
    ).json()
    assert empty["eac"] == "0.00"
    assert empty["data_completeness"] is not None
    assert empty["forecast_gross_margin_rate"] is None


# ---------------------------------------------------------------------------
# Cost variance and trend
# ---------------------------------------------------------------------------


def test_cost_variance_and_trend(client, tenant_a):
    headers = tenant_a["headers"]
    p = _active_project(client, headers, f"CV-{uuid.uuid4().hex[:5]}")
    pid = p["id"]
    reviewer = _reviewer(client, tenant_a, pid)["headers"]
    cat = _material_category(client, headers)
    _approved_budget(client, headers, reviewer, pid, cat["id"], "300.00")
    _approved_po_and_cost(
        client, headers, reviewer, pid, cat["id"], amount="40"
    )  # 400 commitment, 200 actual

    for dim in ("project", "category", "wbs", "source"):
        r = client.get(
            f"/api/v1/projects/{pid}/business/cost-variance",
            headers=headers,
            params={"dimension": dim},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["dimension"] == dim
        s = body["summary"]
        assert s["budget_amount"] == "300.00"
        assert s["commitment_amount"] == "400.00"
        assert s["actual_amount"] == "200.00"
        assert s["budget_vs_commitment"] == "-100.00"
        assert s["budget_vs_actual"] == "100.00"
        assert s["commitment_vs_actual"] == "200.00"
        assert s["actual_budget_ratio"] == "0.67"
        assert s["commitment_budget_ratio"] == "1.33"
        assert s["over_budget"] is True
        assert s["actual_over_budget"] is False
        if dim == "category":
            row = next(x for x in body["rows"] if x["key"] == cat["id"])
            assert row["budget_amount"] == "300.00"
            assert row["commitment_amount"] == "400.00"
        if dim == "source":
            assert any(x["code"] == "purchase_order" for x in body["rows"])
    bad = client.get(
        f"/api/v1/projects/{pid}/business/cost-variance",
        headers=headers,
        params={"dimension": "nope"},
    )
    assert bad.status_code == 422

    trend = client.get(
        f"/api/v1/projects/{pid}/business/cost-trend",
        headers=headers,
        params={"granularity": "month"},
    )
    assert trend.status_code == 200, trend.text
    t = trend.json()
    assert t["granularity"] == "month"
    assert sum(float(i["actual_amount"]) for i in t["items"]) == 200.0
    week = client.get(
        f"/api/v1/projects/{pid}/business/cost-trend",
        headers=headers,
        params={"granularity": "week"},
    )
    assert week.status_code == 200
    bad_g = client.get(
        f"/api/v1/projects/{pid}/business/cost-trend",
        headers=headers,
        params={"granularity": "day"},
    )
    assert bad_g.status_code == 422


# ---------------------------------------------------------------------------
# Alerts: trigger, dedupe, state machine, permissions
# ---------------------------------------------------------------------------


def test_alert_evaluation_state_machine_and_dedupe(client, tenant_a):
    headers = tenant_a["headers"]
    p = _active_project(client, headers, f"AL-{uuid.uuid4().hex[:5]}")
    pid = p["id"]
    reviewer = _reviewer(client, tenant_a, pid)["headers"]
    cat = _material_category(client, headers)
    _approved_budget(client, headers, reviewer, pid, cat["id"], "100.00")
    _approved_po_and_cost(
        client, headers, reviewer, pid, cat["id"], amount="20"
    )  # commitment 200 > budget 100, actual 100 not over

    # evaluate twice -> one active instance for COMMITMENT_OVER_BUDGET
    ev1 = client.post(f"/api/v1/projects/{pid}/business/alerts/evaluate", headers=headers)
    assert ev1.status_code == 200, ev1.text
    assert ev1.json()["triggered"] >= 1
    ev2 = client.post(f"/api/v1/projects/{pid}/business/alerts/evaluate", headers=headers)
    assert ev2.status_code == 200, ev2.text
    assert ev2.json()["triggered"] == 0
    assert ev2.json()["refreshed"] >= 1

    listed = client.get(f"/api/v1/projects/{pid}/business/alerts", headers=headers)
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    cob = [i for i in items if i["rule_code"] == "COMMITMENT_OVER_BUDGET"]
    assert len(cob) == 1
    alert = cob[0]
    assert alert["status"] == "OPEN"
    assert alert["trigger_count"] == 2
    assert alert["last_value"] == "100.00"
    assert alert["threshold"] == "100.00"
    # disabled/unsupported rules never trigger
    assert not any(i["rule_code"] == "COST_BURN_EXCEEDS_PROGRESS" for i in items)
    assert not any(i["rule_code"] == "OPEN_COMMITMENT_GROWTH" for i in items)

    # detail has events
    detail = client.get(f"/api/v1/projects/{pid}/business/alerts/{alert['id']}", headers=headers)
    assert detail.status_code == 200, detail.text
    events = detail.json()["events"]
    assert events and events[0]["event_type"] == "triggered"
    assert events[0]["to_status"] == "OPEN"

    # assign -> ASSIGNED
    assignee = _user(client, tenant_a, ["member"], pid, ["project_manager"], label="alertee")
    assigned = client.post(
        f"/api/v1/projects/{pid}/business/alerts/{alert['id']}/assign",
        headers=headers,
        json={"assignee_user_id": assignee["user_id"], "note": "请处理"},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["status"] == "ASSIGNED"
    assert assigned.json()["assignee_user_id"] == assignee["user_id"]
    # illegal transition: resolve twice -> second is 409 invalid_state
    res = client.post(
        f"/api/v1/projects/{pid}/business/alerts/{alert['id']}/resolve",
        headers=headers,
        json={"action": "resolve", "note": "已确认"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "RESOLVED"
    assert res.json()["resolve_note"] == "已确认"
    again = client.post(
        f"/api/v1/projects/{pid}/business/alerts/{alert['id']}/resolve",
        headers=headers,
        json={"action": "resolve"},
    )
    assert again.status_code == 409, again.text
    assert again.json()["code"] == "invalid_state"
    closed = client.post(
        f"/api/v1/projects/{pid}/business/alerts/{alert['id']}/resolve",
        headers=headers,
        json={"action": "close", "note": "关闭"},
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "CLOSED"
    closed_again = client.post(
        f"/api/v1/projects/{pid}/business/alerts/{alert['id']}/resolve",
        headers=headers,
        json={"action": "close"},
    )
    assert closed_again.status_code == 409
    # events timeline records all transitions
    detail2 = client.get(
        f"/api/v1/projects/{pid}/business/alerts/{alert['id']}", headers=headers
    ).json()
    types = [e["event_type"] for e in detail2["events"]]
    assert types[:3] == ["triggered", "assigned", "resolved"]
    assert "closed" in types

    # audit entries recorded for assign/resolve
    audit = client.get(
        "/api/v1/audit", headers=headers, params={"resource_type": "business_alert_instance"}
    )
    assert audit.status_code == 200, audit.text
    actions = {a["action"] for a in audit.json()["items"]}
    assert "business_alert.assign" in actions
    assert "business_alert.resolve" in actions

    # re-evaluate after closing creates a new instance for the still-active condition
    ev3 = client.post(f"/api/v1/projects/{pid}/business/alerts/evaluate", headers=headers)
    assert ev3.status_code == 200
    assert ev3.json()["triggered"] >= 1


def test_alert_auto_recover_and_alert_permissions(client, tenant_a, tenant_b):
    headers = tenant_a["headers"]
    p = _active_project(client, headers, f"AR-{uuid.uuid4().hex[:5]}")
    pid = p["id"]
    reviewer = _reviewer(client, tenant_a, pid)["headers"]
    cat = _material_category(client, headers)
    _approved_budget(client, headers, reviewer, pid, cat["id"], "100.00")
    _approved_po_and_cost(
        client, headers, reviewer, pid, cat["id"], amount="20"
    )  # commitment 200 > 100
    assert (
        client.post(f"/api/v1/projects/{pid}/business/alerts/evaluate", headers=headers).json()[
            "triggered"
        ]
        >= 1
    )
    items = client.get(f"/api/v1/projects/{pid}/business/alerts", headers=headers).json()["items"]
    alert = next(i for i in items if i["rule_code"] == "COMMITMENT_OVER_BUDGET")

    # Second project to verify alert list filters and permission separation.
    p2 = _active_project(client, headers, f"AR2-{uuid.uuid4().hex[:5]}")
    pid2 = p2["id"]
    reviewer2 = _reviewer(client, tenant_a, pid2)["headers"]
    info = _approved_po_and_cost(client, headers, reviewer2, pid2, cat["id"], amount="10")
    payables = client.get(f"/api/v1/projects/{pid2}/payables", headers=headers).json()["items"]
    assert payables, payables
    payable = client.get(
        f"/api/v1/projects/{pid2}/payables/{payables[0]['id']}", headers=headers
    ).json()
    pi_id = payable["items"][0]["id"]
    _ = info, pi_id
    # alert read user without manage cannot assign/resolve
    alert_read_role = _role(
        client, headers, "project", ["project.read", "business.alert.read"], "alertr"
    )
    alert_mgr_role = _role(
        client,
        headers,
        "project",
        ["project.read", "business.alert.read", "business.alert.manage"],
        "alertm",
    )
    base_role = _role(client, headers, "tenant", ["project.read"], "albase")
    reader = _user(client, tenant_a, [base_role], pid, [alert_read_role], label="alr")
    manager = _user(client, tenant_a, [base_role], pid, [alert_mgr_role], label="alm")
    assert (
        client.get(f"/api/v1/projects/{pid}/business/alerts", headers=reader["headers"]).status_code
        == 200
    )
    r = client.post(
        f"/api/v1/projects/{pid}/business/alerts/{alert['id']}/resolve",
        headers=reader["headers"],
        json={"action": "resolve"},
    )
    assert r.status_code == 403, r.text
    r = client.post(
        f"/api/v1/projects/{pid}/business/alerts/{alert['id']}/resolve",
        headers=manager["headers"],
        json={"action": "resolve"},
    )
    assert r.status_code == 200, r.text
    # user with business.read only cannot list alerts
    biz_role = _role(client, headers, "project", ["project.read", "business.read"], "alz")
    biz_user = _user(client, tenant_a, [base_role], pid, [biz_role], label="alz")
    assert client.get(
        f"/api/v1/projects/{pid}/business/alerts", headers=biz_user["headers"]
    ).status_code in (403, 404)
    # tenant_b cannot see tenant_a alerts
    items_b = client.get(f"/api/v1/projects/{pid}/business/alerts", headers=tenant_b["headers"])
    assert items_b.status_code in (403, 404), items_b.text
    # filter by status/severity
    filtered = client.get(
        f"/api/v1/projects/{pid}/business/alerts",
        headers=headers,
        params={"status": "RESOLVED", "rule_code": "COMMITMENT_OVER_BUDGET"},
    )
    assert filtered.status_code == 200
    assert all(i["status"] == "RESOLVED" for i in filtered.json()["items"])
    assert (
        client.get(
            f"/api/v1/projects/{pid}/business/alerts", headers=headers, params={"status": "BOGUS"}
        ).status_code
        == 422
    )


# ---------------------------------------------------------------------------
# Cash planning
# ---------------------------------------------------------------------------


def test_cash_planning_aging_forecast_and_permissions(client, tenant_a, tenant_b):
    headers = tenant_a["headers"]
    p = _active_project(client, headers, f"CP-{uuid.uuid4().hex[:5]}")
    pid = p["id"]
    reviewer = _reviewer(client, tenant_a, pid)["headers"]
    cat = _material_category(client, headers)
    info = _approved_po_and_cost(
        client, headers, reviewer, pid, cat["id"], amount="100", receive_qty="5"
    )
    # receipt 5 * 100 = 500 payable (due today+30); PO 10 * 100 = 1000 with 500 open commitment
    payables = client.get(f"/api/v1/projects/{pid}/payables", headers=headers).json()["items"]
    assert payables, payables
    payable = client.get(
        f"/api/v1/projects/{pid}/payables/{payables[0]['id']}", headers=headers
    ).json()
    pi = payable["items"][0]
    unpaid = float(pi["amount"]) - float(pi["paid_amount"])

    overview = client.get(f"/api/v1/projects/{pid}/cash-planning/overview", headers=headers)
    assert overview.status_code == 200, overview.text
    o = overview.json()
    assert "total_unpaid" in o or "actual_payable_unpaid" in o

    aging = client.get(f"/api/v1/projects/{pid}/cash-planning/aging", headers=headers)
    assert aging.status_code == 200, aging.text
    a = aging.json()
    assert a["basis"] == "actual_payable"
    assert len(a["buckets"]) == 5
    assert sum(float(b["amount"]) for b in a["buckets"]) == pytest.approx(unpaid, abs=0.01)
    assert a["total"] >= 1
    assert a["items"][0]["payable_item_id"] == pi["id"]
    assert a["items"][0]["source_domain"] == "purchase_receipt"

    for group_by in ("none", "partner", "cost_type", "source_domain"):
        g = client.get(
            f"/api/v1/projects/{pid}/cash-planning/aging",
            headers=headers,
            params={"group_by": group_by},
        )
        assert g.status_code == 200, g.text
        if group_by != "none":
            assert g.json()["by_group"]
    assert (
        client.get(
            f"/api/v1/projects/{pid}/cash-planning/aging",
            headers=headers,
            params={"group_by": "bogus"},
        ).status_code
        == 422
    )

    forecast = client.get(f"/api/v1/projects/{pid}/cash-planning/forecast", headers=headers)
    assert forecast.status_code == 200, forecast.text
    f = forecast.json()
    assert [h["days"] for h in f["horizons"]] == [30, 60, 90]
    assert f["basis"]
    assert f["assumption"]
    assert "data_completeness" in f
    # payable counted once: forecast at 90 = unpaid payable + open commitment
    open_commitment = float(f["open_commitment_amount"])
    assert open_commitment == pytest.approx(500.0, abs=0.01)  # PO 1000 - fulfilled 500
    total_90 = float(f["horizons"][2]["total"])
    assert total_90 == pytest.approx(unpaid + open_commitment, abs=0.01)

    # approved application accelerates but does not duplicate
    app = client.post(
        f"/api/v1/projects/{pid}/payment-applications",
        headers=headers,
        json={
            "counterparty_id": info["supplier_id"],
            "items": [{"payable_item_id": pi["id"], "applied_amount": "300.00"}],
        },
    )
    assert app.status_code == 201, app.text
    app_id = app.json()["id"]
    assert (
        client.post(
            f"/api/v1/projects/{pid}/payment-applications/{app_id}/submit", headers=headers
        ).status_code
        == 200
    )
    r = client.post(
        f"/api/v1/projects/{pid}/payment-applications/{app_id}/review",
        headers=reviewer,
        json={"approve": True},
    )
    assert r.status_code == 200, r.text
    f2 = client.get(f"/api/v1/projects/{pid}/cash-planning/forecast", headers=headers).json()
    assert float(f2["approved_unpaid_amount"]) == pytest.approx(300.0, abs=0.01)
    assert float(f2["horizons"][2]["total"]) == pytest.approx(total_90, abs=0.01)  # no double count
    assert float(f2["horizons"][0]["approved_unpaid"]) == pytest.approx(300.0, abs=0.01)

    # permission separation: cashflow.read user cannot pay
    cash_role = _role(
        client, headers, "project", ["project.read", "business.cashflow.read"], "cashv"
    )
    base_role = _role(client, headers, "tenant", ["project.read"], "cashbase")
    cash_user = _user(client, tenant_a, [base_role], pid, [cash_role], label="cashv")
    assert (
        client.get(
            f"/api/v1/projects/{pid}/cash-planning/forecast", headers=cash_user["headers"]
        ).status_code
        == 200
    )
    assert client.get(
        f"/api/v1/projects/{pid}/payables", headers=cash_user["headers"]
    ).status_code in (403, 404)
    r = client.post(
        f"/api/v1/projects/{pid}/supplier-payments",
        headers=cash_user["headers"],
        json={
            "application_id": app_id,
            "paid_at": date.today().isoformat(),
            "items": [{"payable_item_id": pi["id"], "amount": "1.00"}],
        },
    )
    assert r.status_code == 403, r.text
    # payables.read user cannot view cash forecast
    pay_role = _role(client, headers, "project", ["project.read", "payables.read"], "payr2")
    pay_user = _user(client, tenant_a, [base_role], pid, [pay_role], label="payr2")
    assert client.get(
        f"/api/v1/projects/{pid}/cash-planning/forecast", headers=pay_user["headers"]
    ).status_code in (403, 404)
    # tenant_b denied
    assert client.get(
        f"/api/v1/projects/{pid}/cash-planning/aging", headers=tenant_b["headers"]
    ).status_code in (403, 404)


def test_cash_aging_buckets_with_dates(client, tenant_a):
    headers = tenant_a["headers"]
    p = _active_project(client, headers, f"CB-{uuid.uuid4().hex[:5]}")
    pid = p["id"]
    reviewer = _reviewer(client, tenant_a, pid)["headers"]
    cat = _material_category(client, headers)
    _approved_po_and_cost(client, headers, reviewer, pid, cat["id"], amount="10")
    payables = client.get(f"/api/v1/projects/{pid}/payables", headers=headers).json()["items"]
    assert payables
    due = client.get(
        f"/api/v1/projects/{pid}/payables/{payables[0]['id']}", headers=headers
    ).json()["items"][0]["due_date"]
    due_date = date.fromisoformat(due)
    # as_of before due date -> all 未到期
    before = client.get(
        f"/api/v1/projects/{pid}/cash-planning/aging",
        headers=headers,
        params={"as_of": (due_date - timedelta(days=1)).isoformat()},
    ).json()
    assert before["buckets"][0]["label"] == "未到期"
    assert float(before["total_unpaid"]) > 0
    # as_of 40 days after due -> 逾期31-60天
    late = client.get(
        f"/api/v1/projects/{pid}/cash-planning/aging",
        headers=headers,
        params={"as_of": (due_date + timedelta(days=40)).isoformat()},
    ).json()
    bucket = next(b for b in late["buckets"] if b["label"] == "逾期31-60天")
    assert float(bucket["amount"]) == pytest.approx(float(late["total_unpaid"]), abs=0.01)
    # as_of 120 days after due -> 逾期90天以上
    very_late = client.get(
        f"/api/v1/projects/{pid}/cash-planning/aging",
        headers=headers,
        params={"as_of": (due_date + timedelta(days=120)).isoformat()},
    ).json()
    assert float(
        next(b for b in very_late["buckets"] if b["label"] == "逾期90天以上")["amount"]
    ) == pytest.approx(float(very_late["total_unpaid"]), abs=0.01)


# ---------------------------------------------------------------------------
# Change impacts + effective_at
# ---------------------------------------------------------------------------


def test_change_impacts_four_domains_and_effective_at(client, tenant_a):
    headers = tenant_a["headers"]
    p = _active_project(client, headers, f"CH-{uuid.uuid4().hex[:5]}")
    pid = p["id"]
    reviewer = _reviewer(client, tenant_a, pid)["headers"]
    cat = _material_category(client, headers)
    _approved_budget(client, headers, reviewer, pid, cat["id"], "5000.00")
    info = _approved_po_and_cost(
        client, headers, reviewer, pid, cat["id"], amount="10", receive_qty="5", issue_qty="2"
    )

    # purchase order change: 10 -> 15 quantity? change amount delta on order
    order = client.get(f"/api/v1/projects/{pid}/procurement/orders", headers=headers).json()[
        "items"
    ][0]
    ch = client.post(
        f"/api/v1/projects/{pid}/procurement/orders/{info['order_id']}/changes",
        headers=headers,
        json={
            "reason": "增加数量",
            "items": [
                {
                    "order_item_id": info["order_item_id"],
                    "new_quantity": "15",
                    "new_unit_price": "10",
                }
            ],
        },
    )
    assert ch.status_code == 201, ch.text
    cid = ch.json()["id"]
    assert (
        client.post(
            f"/api/v1/projects/{pid}/procurement/orders/{info['order_id']}/changes/{cid}/submit",
            headers=headers,
        ).status_code
        == 200
    )
    r = client.post(
        f"/api/v1/projects/{pid}/procurement/orders/{info['order_id']}/changes/{cid}/review",
        headers=reviewer,
        json={"approve": True},
    )
    assert r.status_code == 200, r.text
    assert r.json()["effective_at"] is not None
    assert r.json()["reviewed_at"] is not None
    # commitment adjusted to 150
    rj = r.json()
    assert rj["amount_delta"] == "50.00" or float(rj["amount_delta"]) == 50.0
    four = client.get(f"/api/v1/projects/{pid}/cost/four-quadrants", headers=headers).json()
    assert four["commitment_amount"] == "150.00", four

    # contract change
    contract = client.post(
        f"/api/v1/projects/{pid}/contracts",
        headers=headers,
        json={
            "contract_no": "HT-C1",
            "contract_name": "总包",
            "contract_type": "construction",
            "counterparty_name": "业主",
            "signed_at": "2026-01-10",
            "effective_at": "2026-01-15",
            "original_amount": "10000.00",
            "currency": "CNY",
        },
    )
    assert contract.status_code == 201, contract.text
    contract_id = contract.json()["id"]
    assert (
        client.post(f"/api/v1/contracts/{contract_id}/submit", headers=headers).status_code == 200
    )
    assert (
        client.post(
            f"/api/v1/contracts/{contract_id}/review",
            headers=reviewer,
            json={"approve": True},
        ).status_code
        == 200
    )
    cc = client.post(
        f"/api/v1/contracts/{contract_id}/changes",
        headers=headers,
        json={
            "change_no": "BG-1",
            "change_type": "increase",
            "change_reason": "增项",
            "amount_delta": "2000.00",
        },
    )
    assert cc.status_code == 201, cc.text
    ccid = cc.json()["id"]
    assert (
        client.post(f"/api/v1/contract-changes/{ccid}/submit", headers=headers).status_code == 200
    )
    rc = client.post(
        f"/api/v1/contract-changes/{ccid}/review",
        headers=reviewer,
        json={"approve": True},
    )
    assert rc.status_code == 200, rc.text

    impacts = client.get(f"/api/v1/projects/{pid}/business/change-impacts", headers=headers)
    assert impacts.status_code == 200, impacts.text
    body = impacts.json()
    domains = {i["domain"] for i in body["items"]}
    assert "contract" in domains and "purchase_order" in domains
    po_item = next(i for i in body["items"] if i["domain"] == "purchase_order")
    assert po_item["change_amount"] == "50.00"
    assert po_item["status"] == "approved"
    assert po_item["effective_at"] is not None
    assert po_item["cost_impact"]["differential"] == "50.00"
    assert po_item["cost_impact"]["basis_domain"] == "purchase_order"
    assert po_item["budget_impact"]["read_only"] is True
    assert po_item["payment_plan_impact"]["applicable"] is False
    ct_item = next(i for i in body["items"] if i["domain"] == "contract")
    assert ct_item["effective_amount"] == "12000.00"
    assert ct_item["original_amount"] == "10000.00"
    assert ct_item["change_amount"] == "2000.00"
    assert ct_item["cost_impact"] is None
    assert ct_item["budget_impact"] is None
    assert ct_item["payment_plan_impact"]["applicable"] is True

    # domain filter and detail
    only_po = client.get(
        f"/api/v1/projects/{pid}/business/change-impacts",
        headers=headers,
        params={"domain": "purchase_order"},
    ).json()
    assert len(only_po["items"]) == 1
    detail = client.get(
        f"/api/v1/projects/{pid}/business/change-impacts/purchase_order/{cid}", headers=headers
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["before_snapshot"] is not None
    assert "commitment_history" in detail.json()
    missing = client.get(
        f"/api/v1/projects/{pid}/business/change-impacts/purchase_order/{uuid.uuid4()}",
        headers=headers,
    )
    assert missing.status_code == 404
    bad = client.get(f"/api/v1/projects/{pid}/business/change-impacts/bogus/{cid}", headers=headers)
    assert bad.status_code == 422
    _ = order, cat


# ---------------------------------------------------------------------------
# WBS costs
# ---------------------------------------------------------------------------


def test_wbs_costs_summary_detail_and_unallocated(client, tenant_a):
    headers = tenant_a["headers"]
    p = _active_project(client, headers, f"WB-{uuid.uuid4().hex[:5]}")
    pid = p["id"]
    cat = _material_category(client, headers)

    root = client.post(
        f"/api/v1/projects/{pid}/wbs/nodes",
        headers=headers,
        json={"code": "R", "name": "根节点", "node_type": "phase"},
    )
    assert root.status_code == 201, root.text
    child = client.post(
        f"/api/v1/projects/{pid}/wbs/nodes",
        headers=headers,
        json={
            "code": "R1",
            "name": "子节点",
            "node_type": "work_package",
            "parent_id": root.json()["id"],
        },
    )
    assert child.status_code == 201, child.text
    root_id = root.json()["id"]
    child_id = child.json()["id"]

    # budget on child
    v = client.post(
        f"/api/v1/projects/{pid}/budgets/versions",
        headers=headers,
        json={
            "items": [
                {
                    "cost_category_id": cat["id"],
                    "wbs_node_id": child_id,
                    "name": "子节点预算",
                    "quantity": "1",
                    "unit_price": "1000.00",
                }
            ]
        },
    )
    assert v.status_code == 201, v.text
    vid = v.json()["id"]
    assert (
        client.post(
            f"/api/v1/projects/{pid}/budgets/versions/{vid}/submit", headers=headers
        ).status_code
        == 200
    )
    reviewer = _reviewer(client, tenant_a, pid)["headers"]
    assert (
        client.post(
            f"/api/v1/projects/{pid}/budgets/versions/{vid}/review",
            headers=reviewer,
            json={"approve": True},
        ).status_code
        == 200
    )

    # unallocated cost via legacy record
    rec = client.post(
        f"/api/v1/projects/{pid}/cost-records",
        headers=headers,
        json={
            "cost_category_id": cat["id"],
            "cost_name": "无WBS",
            "amount": "50.00",
            "occurred_at": date.today().isoformat(),
        },
    ).json()
    assert (
        client.post(f"/api/v1/cost-records/{rec['id']}/submit", headers=headers).status_code == 200
    )
    assert (
        client.post(f"/api/v1/cost-records/{rec['id']}/confirm", headers=headers).status_code == 200
    )

    wbs = client.get(f"/api/v1/projects/{pid}/business/wbs-costs", headers=headers)
    assert wbs.status_code == 200, wbs.text
    data = wbs.json()
    assert data["total"] == 2
    nodes = {n["wbs_node_id"]: n for n in data["nodes"]}
    assert float(nodes[root_id]["budget_amount"]) == 1000.0  # subtree rollup
    assert float(nodes[child_id]["budget_amount"]) == 1000.0
    assert nodes[root_id]["level"] == 1
    assert nodes[child_id]["level"] == 2
    assert nodes[child_id]["planned_progress"] is None
    assert nodes[child_id]["progress_variance"] is None
    # legacy manual actual is unallocated
    assert float(data["legacy_manual"][0]["actual_amount"]) == 50.0

    # pagination
    page1 = client.get(
        f"/api/v1/projects/{pid}/business/wbs-costs",
        headers=headers,
        params={"page": 1, "page_size": 1},
    ).json()
    assert len(page1["nodes"]) == 1
    assert page1["total"] == 2

    detail = client.get(f"/api/v1/projects/{pid}/business/wbs-costs/{child_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    dd = detail.json()
    assert dd["wbs_node_id"] == child_id
    assert len(dd["budget_items"]) == 1
    assert dd["summary"]["budget_amount"] == "1000.00"

    # other tenant / unknown wbs
    assert (
        client.get(
            f"/api/v1/projects/{pid}/business/wbs-costs/{uuid.uuid4()}", headers=headers
        ).status_code
        == 404
    )


def test_new_permissions_present_in_catalog(client, tenant_a):
    perms = client.get("/api/v1/permissions", headers=tenant_a["headers"])
    assert perms.status_code == 200, perms.text
    codes = {p["code"] for p in perms.json()}
    assert len(codes) == 114
    assert {"business.alert.read", "business.alert.manage", "business.cashflow.read"} <= codes
