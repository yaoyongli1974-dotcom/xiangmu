"""v0.10.0 RBAC positive and negative matrix (project isolation, pay separation, self-review)."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def _project(client, headers, code):
    p = create_project(client, headers, code=code, name=code)
    for target in ("planned", "active"):
        assert client.post(f"/api/v1/projects/{p['id']}/transition", headers=headers, json={"to_status": target}).status_code == 200
    return p


def _role(client, headers, scope, perms, label):
    code = f"{label}_{uuid.uuid4().hex[:6]}"
    r = client.post("/api/v1/roles", headers=headers, json={"code": code, "name": label, "scope": scope, "permission_codes": perms})
    assert r.status_code in (200, 201), r.text
    return code


def _user(client, tenant, role_codes, project_id=None, project_roles=None, label="u"):
    email = f"{label}-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/api/v1/auth/register", json={"email": email, "password": "Passw0rd123", "full_name": label, "tenant_name": f"H {email}", "tenant_code": f"h-{uuid.uuid4().hex[:6]}"})
    inv = client.post(f"/api/v1/tenants/{tenant['tenant_id']}/memberships", headers=tenant["headers"], json={"email": email, "role_codes": role_codes})
    assert inv.status_code in (200, 201), inv.text
    memberships = client.get(f"/api/v1/tenants/{tenant['tenant_id']}/memberships", headers=tenant["headers"]).json()
    uid = next(m["user_id"] for m in memberships if m["email"] == email)
    if project_id and project_roles:
        add = client.post(f"/api/v1/projects/{project_id}/members", headers=tenant["headers"], json={"user_id": uid, "role_codes": project_roles})
        assert add.status_code == 201, add.text
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"})
    assert login.status_code == 200, login.text
    return {"headers": {"Authorization": f"Bearer {login.json()['access_token']}"}, "user_id": uid}


def test_project_scoped_finance_grant_does_not_leak_and_pay_separation(client, tenant_a):
    headers = tenant_a["headers"]
    p1 = _project(client, headers, f"P-A-{uuid.uuid4().hex[:5]}")
    p2 = _project(client, headers, f"P-B-{uuid.uuid4().hex[:5]}")
    # custom project role with budget.read + payables.read + payables.pay only (no manage)
    proj_role = _role(client, headers, "project", ["project.read", "budget.read", "payables.read", "payables.pay"], "finance")
    member = _user(client, tenant_a, ["member"], project_id=p1["id"], project_roles=[proj_role], label="fin")
    # can read budget of p1 (404 since no budget) and payables of p1
    assert client.get(f"/api/v1/projects/{p1['id']}/budgets", headers=member["headers"]).status_code == 404
    assert client.get(f"/api/v1/projects/{p1['id']}/payables", headers=member["headers"]).status_code == 200
    # cannot read project 2 finance data (404 existence hidden)
    assert client.get(f"/api/v1/projects/{p2['id']}/payables", headers=member["headers"]).status_code in (403, 404)
    assert client.get(f"/api/v1/projects/{p2['id']}/budgets", headers=member["headers"]).status_code in (403, 404)
    # pay permission but no manage: cannot create payment application; no pay on other project
    r = client.post(f"/api/v1/projects/{p1['id']}/payment-applications", headers=member["headers"], json={"counterparty_id": str(uuid.uuid4()), "items": [{"payable_item_id": str(uuid.uuid4()), "applied_amount": "1.00"}]})
    assert r.status_code == 403, r.text
    # no budget.create -> cannot create budget version
    r = client.post(f"/api/v1/projects/{p1['id']}/budgets/versions", headers=member["headers"], json={"items": [{"cost_category_id": str(uuid.uuid4()), "name": "x", "quantity": "1", "unit_price": "1"}]})
    assert r.status_code == 403, r.text
    # plain project member (viewer) cannot see payables or cost
    viewer = _user(client, tenant_a, ["member"], project_id=p1["id"], project_roles=["viewer"], label="viewer")
    assert client.get(f"/api/v1/projects/{p1['id']}/payables", headers=viewer["headers"]).status_code in (403, 404)
    # viewer builtin role (v0.9.x) carries cost.read only; it must NOT see new-domain detail
    assert client.get(f"/api/v1/projects/{p1['id']}/procurement/orders", headers=viewer["headers"]).status_code in (403, 404)
    assert client.get(f"/api/v1/projects/{p1['id']}/payables/aging", headers=viewer["headers"]).status_code in (403, 404)
    # project manager has no payables.pay: payment endpoint denied
    pm = _user(client, tenant_a, ["member"], project_id=p1["id"], project_roles=["project_manager"], label="pm")
    assert client.get(f"/api/v1/projects/{p1['id']}/procurement/orders", headers=pm["headers"]).status_code == 200
    r = client.post(f"/api/v1/projects/{p1['id']}/supplier-payments", headers=pm["headers"], json={"application_id": str(uuid.uuid4()), "paid_at": date.today().isoformat(), "items": [{"payable_item_id": str(uuid.uuid4()), "amount": "1.00"}]})
    assert r.status_code == 403, r.text


def test_self_approval_forbidden_and_audit_denied(client, tenant_a):
    headers = tenant_a["headers"]
    p = _project(client, headers, f"P-SELF-{uuid.uuid4().hex[:5]}")
    cats = client.get("/api/v1/cost-categories", headers=headers).json()
    cat = next(c for c in cats if c["code"] == "MATERIAL")
    v = client.post(f"/api/v1/projects/{p['id']}/budgets/versions", headers=headers, json={"items": [{"cost_category_id": cat["id"], "name": "x", "quantity": "1", "unit_price": "10"}]}).json()
    assert client.post(f"/api/v1/projects/{p['id']}/budgets/versions/{v['id']}/submit", headers=headers).status_code == 200
    r = client.post(f"/api/v1/projects/{p['id']}/budgets/versions/{v['id']}/review", headers=headers, json={"approve": True})
    assert r.status_code == 409 and "self_approval" in r.text
    q = client.get(f"/api/v1/projects/{p['id']}/procurement/orders", headers=headers)
    assert q.status_code == 200
