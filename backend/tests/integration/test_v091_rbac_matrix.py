"""v0.9.1 financial permission-boundary matrix (RBAC positive/negative coverage).

Policy locked in by these tests (see docs/releases/v0.9.1/RBAC_VERIFICATION_REPORT.md):

* A *tenant-scope* financial grant (builtin roles ``tenant_owner`` /
  ``tenant_admin`` / ``member``) authorises the caller's **own active project
  memberships** only — never the whole tenant.
* A financial grant earned through a *project-scope* role authorises **that
  project only** (v0.9.1 hardening of audit finding F-091-09): a further bare
  membership without a role no longer widens the query.
* Read / manage / review / confirm are separate capabilities.
* ``business.read`` aggregates and never exposes financial details.
* Cross-tenant requests are refused with the same shape as missing resources.
"""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration

READ_ROUTES = (
    "/api/v1/contracts/{contract_id}",
    "/api/v1/contracts/{contract_id}/versions",
    "/api/v1/contracts/{contract_id}/changes",
    "/api/v1/contracts/{contract_id}/payment-plans",
    "/api/v1/contracts/{contract_id}/receipts",
    "/api/v1/contracts/{contract_id}/payment-summary",
    "/api/v1/projects/{project_id}/cost-records",
    "/api/v1/projects/{project_id}/cost-summary",
)

WRITE_ROUTES = (
    ("post", "/api/v1/contracts/{contract_id}/submit", {}),
    ("post", "/api/v1/contracts/{contract_id}/review", {"json": {"approve": True}}),
    (
        "post",
        "/api/v1/contracts/{contract_id}/changes",
        {"json": {"change_reason": "越权", "amount_delta": "1.00"}},
    ),
    (
        "post",
        "/api/v1/contracts/{contract_id}/payment-plans",
        {
            "json": {
                "installment_name": "越权计划",
                "planned_amount": "1.00",
                "planned_date": "2030-01-01",
            }
        },
    ),
    (
        "post",
        "/api/v1/contracts/{contract_id}/receipts",
        {
            "json": {
                "receipt_no": "SK-DENY",
                "received_amount": "1.00",
                "received_at": "2026-01-01",
            }
        },
    ),
    (
        "post",
        "/api/v1/projects/{project_id}/cost-records",
        {
            "json": {
                "cost_category_code": "LABOR",
                "cost_name": "越权成本",
                "amount": "1.00",
                "occurred_at": "2026-01-01",
            }
        },
    ),
    ("post", "/api/v1/cost-records/{record_id}/submit", {}),
    ("post", "/api/v1/cost-records/{record_id}/confirm", {}),
    ("post", "/api/v1/cost-records/{record_id}/reverse", {"json": {"reason": "越权冲销"}}),
)


def _fill(template: str, *, contract_id: str, project_id: str, record_id: str) -> str:
    return template.format(contract_id=contract_id, project_id=project_id, record_id=record_id)


def _active_project(client, headers, code: str) -> dict:
    project = create_project(client, headers, code=code, name=f"RBAC {code}")
    for target in ("planned", "active"):
        resp = client.post(
            f"/api/v1/projects/{project['id']}/transition",
            headers=headers,
            json={"to_status": target},
        )
        assert resp.status_code == 200, resp.text
    return project


def _active_contract(client, headers, project_id: str, no: str, amount: str = "100000.00") -> dict:
    contract = client.post(
        f"/api/v1/projects/{project_id}/contracts",
        headers=headers,
        json={
            "contract_no": no,
            "contract_name": f"合同 {no}",
            "contract_type": "construction",
            "counterparty_name": "业主单位",
            "signed_at": "2026-01-10",
            "original_amount": amount,
        },
    )
    assert contract.status_code == 201, contract.text
    cid = contract.json()["id"]
    assert client.post(f"/api/v1/contracts/{cid}/submit", headers=headers).status_code == 200
    reviewed = client.post(
        f"/api/v1/contracts/{cid}/review", headers=headers, json={"approve": True}
    )
    assert reviewed.status_code == 200, reviewed.text
    return contract.json()


def _cost_record(client, headers, project_id: str, amount: str = "1000.00") -> dict:
    record = client.post(
        f"/api/v1/projects/{project_id}/cost-records",
        headers=headers,
        json={
            "cost_category_code": "LABOR",
            "cost_name": "人工成本",
            "amount": amount,
            "occurred_at": date.today().isoformat(),
        },
    )
    assert record.status_code == 201, record.text
    return record.json()


def _plan_and_receipt(client, headers, contract_id: str, *, no: str, amount: str) -> dict:
    plan = client.post(
        f"/api/v1/contracts/{contract_id}/payment-plans",
        headers=headers,
        json={
            "installment_name": "进度款",
            "planned_amount": amount,
            "planned_date": date.today().isoformat(),
        },
    )
    assert plan.status_code == 201, plan.text
    receipt = client.post(
        f"/api/v1/contracts/{contract_id}/receipts",
        headers=headers,
        json={
            "receipt_no": no,
            "payment_plan_id": plan.json()["id"],
            "received_amount": amount,
            "received_at": date.today().isoformat(),
        },
    )
    assert receipt.status_code == 201, receipt.text
    return plan.json()


def _create_role(client, headers, *, scope: str, permission_codes: list[str], label: str) -> str:
    code = f"{label}_{uuid.uuid4().hex[:6]}"
    resp = client.post(
        "/api/v1/roles",
        headers=headers,
        json={"code": code, "name": label, "scope": scope, "permission_codes": permission_codes},
    )
    assert resp.status_code in (200, 201), resp.text
    return code


def _register_home(client, email: str) -> None:
    """User accounts are global, so the caller first gets its own home tenant."""
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Passw0rd123",
            "full_name": "RBAC Caller",
            "tenant_name": f"Home {email}",
            "tenant_code": f"home-{uuid.uuid4().hex[:6]}",
        },
    )
    assert resp.status_code == 201, resp.text


def _invite(client, tenant_a, email: str, role_codes: list[str]) -> dict:
    resp = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": email, "role_codes": role_codes},
    )
    assert resp.status_code in (200, 201), resp.text
    memberships = client.get(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships", headers=tenant_a["headers"]
    ).json()
    user_id = next(m["user_id"] for m in memberships if m["email"] == email)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    return {
        "headers": {"Authorization": f"Bearer {login.json()['access_token']}"},
        "user_id": user_id,
    }


def _caller(client, tenant_a, label: str, *, tenant_role_codes: list[str]) -> dict:
    email = f"{label}-{uuid.uuid4().hex[:8]}@example.com"
    _register_home(client, email)
    return _invite(client, tenant_a, email, tenant_role_codes)


def _add_member(client, tenant_a, project_id: str, user_id: str, role_codes: list[str]) -> None:
    resp = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=tenant_a["headers"],
        json={"user_id": user_id, "role_codes": role_codes},
    )
    assert resp.status_code == 201, resp.text


def _get(client, headers, template: str, **ids) -> object:
    return client.get(_fill(template, **ids), headers=headers)


def _post(client, headers, template: str, *, extra: dict | None = None, **ids):
    return client.post(_fill(template, **ids), headers=headers, **(extra or {}))


def test_tenant_member_with_membership_reads_own_projects_only(client, tenant_a):
    """`member` (tenant scope) reads its projects' details and writes nothing."""
    headers = tenant_a["headers"]
    mine = _active_project(client, headers, "RBAC-MINE")
    others = _active_project(client, headers, "RBAC-OTHER")
    mine_contract = _active_contract(client, headers, mine["id"], "HT-MINE")
    other_contract = _active_contract(client, headers, others["id"], "HT-OTHER")
    mine_record = _cost_record(client, headers, mine["id"])
    _plan_and_receipt(client, headers, mine_contract["id"], no="SK-MINE", amount="40000.00")

    caller = _caller(client, tenant_a, "member", tenant_role_codes=["member"])
    _add_member(client, tenant_a, mine["id"], caller["user_id"], [])
    ids = {
        "contract_id": mine_contract["id"],
        "project_id": mine["id"],
        "record_id": mine_record["id"],
    }

    for template in READ_ROUTES:
        response = _get(client, caller["headers"], template, **ids)
        assert response.status_code == 200, (template, response.text)
    for method, template, extra in WRITE_ROUTES:
        response = client.request(
            method, _fill(template, **ids), headers=caller["headers"], **(extra)
        )
        assert response.status_code == 403, (template, response.text)
        assert response.json()["code"] == "permission_denied"

    # No enterprise aggregation; the other project stays invisible.
    assert client.get("/api/v1/workbench/enterprise", headers=caller["headers"]).status_code == 403
    other_detail = client.get(
        f"/api/v1/contracts/{other_contract['id']}", headers=caller["headers"]
    )
    assert other_detail.status_code == 404
    listed = client.get("/api/v1/contracts", headers=caller["headers"]).json()
    assert [c["id"] for c in listed["items"]] == [mine_contract["id"]]
    assert client.get("/api/v1/contract-changes", headers=caller["headers"]).json()["items"] == []
    # Cost categories are tenant master data: readable, not writable.
    assert client.get("/api/v1/cost-categories", headers=caller["headers"]).status_code == 200
    denied_category = client.post(
        "/api/v1/cost-categories",
        headers=caller["headers"],
        json={"code": "X-MEMBER", "name": "越权类别"},
    )
    assert denied_category.status_code == 403


def test_project_manager_financial_scope_is_project_scoped(client, tenant_a):
    """Project manager runs the financial loop on granted projects and nothing else."""
    headers = tenant_a["headers"]
    own = _active_project(client, headers, "RBAC-PM-A")
    other = _active_project(client, headers, "RBAC-PM-B")
    own_contract = _active_contract(client, headers, own["id"], "HT-PM-A")
    other_contract = _active_contract(client, headers, other["id"], "HT-PM-B")
    own_record = _cost_record(client, headers, own["id"])

    caller = _caller(client, tenant_a, "pm", tenant_role_codes=["member"])
    _add_member(client, tenant_a, own["id"], caller["user_id"], ["project_manager"])

    plan = client.post(
        f"/api/v1/contracts/{own_contract['id']}/payment-plans",
        headers=caller["headers"],
        json={
            "installment_name": "进度款",
            "planned_amount": "30000.00",
            "planned_date": date.today().isoformat(),
        },
    )
    assert plan.status_code == 201, plan.text
    receipt = client.post(
        f"/api/v1/contracts/{own_contract['id']}/receipts",
        headers=caller["headers"],
        json={
            "receipt_no": "SK-PM",
            "payment_plan_id": plan.json()["id"],
            "received_amount": "20000.00",
            "received_at": date.today().isoformat(),
        },
    )
    assert receipt.status_code == 201, receipt.text
    change = client.post(
        f"/api/v1/contracts/{own_contract['id']}/changes",
        headers=caller["headers"],
        json={"change_reason": "增项", "amount_delta": "10000.00"},
    )
    assert change.status_code == 201, change.text
    submitted = client.post(
        f"/api/v1/contract-changes/{change.json()['id']}/submit", headers=caller["headers"]
    )
    assert submitted.status_code == 200, submitted.text
    approved = client.post(
        f"/api/v1/contract-changes/{change.json()['id']}/review",
        headers=caller["headers"],
        json={"approve": True},
    )
    assert approved.status_code == 200, approved.text
    detail = client.get(f"/api/v1/contracts/{own_contract['id']}", headers=caller["headers"])
    assert detail.json()["current_amount"] == "110000.00"
    assert client.post(f"/api/v1/cost-records/{own_record['id']}/submit", headers=caller["headers"])
    confirmed = client.post(
        f"/api/v1/cost-records/{own_record['id']}/confirm", headers=caller["headers"]
    )
    assert confirmed.status_code == 200, confirmed.text

    # Negative: no membership on the other project at all.
    hidden = client.get(f"/api/v1/contracts/{other_contract['id']}", headers=caller["headers"])
    assert hidden.status_code == 404
    listed = client.get("/api/v1/contracts", headers=caller["headers"]).json()
    assert [c["id"] for c in listed["items"]] == [own_contract["id"]]
    sneaky = client.get(
        "/api/v1/contracts", headers=caller["headers"], params={"project_id": other["id"]}
    )
    assert sneaky.status_code == 200 and sneaky.json()["items"] == []
    cost_attempt = client.get(
        f"/api/v1/projects/{other['id']}/cost-records", headers=caller["headers"]
    )
    assert cost_attempt.status_code in (403, 404)

    enterprise = client.get("/api/v1/workbench/enterprise", headers=caller["headers"])
    assert enterprise.status_code == 200, enterprise.text
    overview = enterprise.json()["overview"]
    assert overview["scope"] == "projects"
    assert overview["total_projects"] == 1
    assert overview["contract_current_amount"] == "110000.00"
    assert overview["received_amount"] == "20000.00"
    assert overview["outstanding_amount"] == "90000.00"
    assert [p["id"] for p in enterprise.json()["projects"]] == [own["id"]]
    assert {r["project_id"] for r in enterprise.json()["risks"]} <= {own["id"]}


def test_project_grant_does_not_reach_other_projects(client, tenant_a):
    """F-091-09: a financial grant earned on project A cannot read project B."""
    headers = tenant_a["headers"]
    granted = _active_project(client, headers, "RBAC-GRANT-A")
    unauthorised = _active_project(client, headers, "RBAC-BARE-B")
    granted_contract = _active_contract(client, headers, granted["id"], "HT-GRANT-A")
    bare_contract = _active_contract(client, headers, unauthorised["id"], "HT-BARE-B")
    _plan_and_receipt(client, headers, granted_contract["id"], no="SK-GRANT", amount="25000.00")

    finance_role = _create_role(
        client,
        headers,
        scope="project",
        permission_codes=[
            "project.read",
            "contract.read",
            "contract.manage",
            "payment.read",
            "payment.manage",
            "cost.read",
            "cost.manage",
            "business.read",
        ],
        label="finance_officer",
    )
    # Tenant role without any financial permission: only the project grant counts.
    home_role = _create_role(
        client, headers, scope="tenant", permission_codes=["tenant.read"], label="plain_home"
    )
    caller = _caller(client, tenant_a, "officer", tenant_role_codes=[home_role])
    _add_member(client, tenant_a, granted["id"], caller["user_id"], [finance_role])
    _add_member(client, tenant_a, unauthorised["id"], caller["user_id"], [])

    detail = client.get(f"/api/v1/contracts/{granted_contract['id']}", headers=caller["headers"])
    assert detail.status_code == 200
    # Same tenant but unauthorised project: the row dependency answers 403
    # (a cross-tenant id answers 404, see test_cross_tenant_...). Either way no
    # contract, amount or payment data is returned.
    hidden = client.get(f"/api/v1/contracts/{bare_contract['id']}", headers=caller["headers"])
    assert hidden.status_code in (403, 404)
    assert hidden.json().get("contract_no") is None
    summary_attempt = client.get(
        f"/api/v1/contracts/{bare_contract['id']}/payment-summary", headers=caller["headers"]
    )
    assert summary_attempt.status_code in (403, 404)
    write_attempt = client.post(
        f"/api/v1/contracts/{bare_contract['id']}/receipts",
        headers=caller["headers"],
        json={
            "receipt_no": "SK-BARE",
            "received_amount": "1.00",
            "received_at": date.today().isoformat(),
        },
    )
    assert write_attempt.status_code in (403, 404)
    cost_attempt = client.get(
        f"/api/v1/projects/{unauthorised['id']}/cost-records", headers=caller["headers"]
    )
    assert cost_attempt.status_code == 403

    listed = client.get("/api/v1/contracts", headers=caller["headers"]).json()
    assert [c["id"] for c in listed["items"]] == [granted_contract["id"]]
    enterprise = client.get("/api/v1/workbench/enterprise", headers=caller["headers"])
    assert enterprise.status_code == 200, enterprise.text
    body = enterprise.json()
    assert body["overview"]["scope"] == "projects"
    assert body["overview"]["contract_current_amount"] == "100000.00"
    assert body["overview"]["received_amount"] == "25000.00"
    assert [p["id"] for p in body["projects"]] == [granted["id"]]
    assert {r["project_id"] for r in body["risks"]} <= {granted["id"]}


def test_business_read_aggregates_without_detail_access(client, tenant_a):
    """`business.read` alone shows aggregated figures and no financial detail."""
    headers = tenant_a["headers"]
    project = _active_project(client, headers, "RBAC-BIZ")
    contract = _active_contract(client, headers, project["id"], "HT-BIZ")
    _cost_record(client, headers, project["id"])
    _plan_and_receipt(client, headers, contract["id"], no="SK-BIZ", amount="15000.00")

    biz_role = _create_role(
        client,
        headers,
        scope="project",
        permission_codes=["project.read", "business.read"],
        label="biz_reader",
    )
    home_role = _create_role(
        client, headers, scope="tenant", permission_codes=["tenant.read"], label="biz_home"
    )
    caller = _caller(client, tenant_a, "biz", tenant_role_codes=[home_role])
    _add_member(client, tenant_a, project["id"], caller["user_id"], [biz_role])

    enterprise = client.get("/api/v1/workbench/enterprise", headers=caller["headers"])
    assert enterprise.status_code == 200, enterprise.text
    overview = enterprise.json()["overview"]
    assert overview["contract_current_amount"] == "100000.00"
    assert overview["received_amount"] == "15000.00"
    assert overview["outstanding_amount"] == "85000.00"
    assert overview["confirmed_cost_amount"] == "0.00"
    assert overview["unconfirmed_cost_amount"] == "1000.00"
    assert overview["registered_gross_margin"] == "100000.00"
    project_business = client.get(
        f"/api/v1/workbench/projects/{project['id']}/business", headers=caller["headers"]
    )
    assert project_business.status_code == 403
    for template in (
        "/api/v1/contracts/{contract_id}",
        "/api/v1/contracts/{contract_id}/payment-plans",
        "/api/v1/contracts/{contract_id}/receipts",
        "/api/v1/contracts/{contract_id}/payment-summary",
        "/api/v1/projects/{project_id}/cost-records",
        "/api/v1/projects/{project_id}/cost-summary",
    ):
        response = _get(
            client,
            caller["headers"],
            template,
            contract_id=contract["id"],
            project_id=project["id"],
            record_id="0" * 36,
        )
        assert response.status_code in (403, 404), template


def test_read_manage_confirm_capabilities_are_separate(client, tenant_a):
    """payment.manage without cost.confirm (and the reverse) is enforced per capability."""
    headers = tenant_a["headers"]
    project = _active_project(client, headers, "RBAC-CAP")
    contract = _active_contract(client, headers, project["id"], "HT-CAP")
    record = _cost_record(client, headers, project["id"])

    pay_role = _create_role(
        client,
        headers,
        scope="project",
        permission_codes=["project.read", "contract.read", "payment.read", "payment.manage"],
        label="pay_only",
    )
    cost_role = _create_role(
        client,
        headers,
        scope="project",
        permission_codes=["project.read", "cost.read", "cost.manage", "cost.confirm"],
        label="cost_only",
    )
    home_role = _create_role(
        client, headers, scope="tenant", permission_codes=["tenant.read"], label="cap_home"
    )

    payer = _caller(client, tenant_a, "payer", tenant_role_codes=[home_role])
    _add_member(client, tenant_a, project["id"], payer["user_id"], [pay_role])
    spender = _caller(client, tenant_a, "spender", tenant_role_codes=[home_role])
    _add_member(client, tenant_a, project["id"], spender["user_id"], [cost_role])

    plan = client.post(
        f"/api/v1/contracts/{contract['id']}/payment-plans",
        headers=payer["headers"],
        json={
            "installment_name": "进度款",
            "planned_amount": "50000.00",
            "planned_date": date.today().isoformat(),
        },
    )
    assert plan.status_code == 201, plan.text
    receipts = client.get(f"/api/v1/contracts/{contract['id']}/receipts", headers=payer["headers"])
    assert receipts.status_code == 200
    change_denied = client.post(
        f"/api/v1/contracts/{contract['id']}/changes",
        headers=payer["headers"],
        json={"change_reason": "越权", "amount_delta": "1.00"},
    )
    assert change_denied.status_code == 403
    cost_denied = client.post(
        f"/api/v1/projects/{project['id']}/cost-records",
        headers=payer["headers"],
        json={
            "cost_category_code": "LABOR",
            "cost_name": "越权成本",
            "amount": "1.00",
            "occurred_at": date.today().isoformat(),
        },
    )
    assert cost_denied.status_code == 403

    submitted = client.post(
        f"/api/v1/cost-records/{record['id']}/submit", headers=spender["headers"]
    )
    assert submitted.status_code == 200, submitted.text
    confirmed = client.post(
        f"/api/v1/cost-records/{record['id']}/confirm", headers=spender["headers"]
    )
    assert confirmed.status_code == 200, confirmed.text
    reversed_record = client.post(
        f"/api/v1/cost-records/{record['id']}/reverse",
        headers=spender["headers"],
        json={"reason": "误登记"},
    )
    assert reversed_record.status_code == 200, reversed_record.text
    receipt_denied = client.post(
        f"/api/v1/contracts/{contract['id']}/receipts",
        headers=spender["headers"],
        json={
            "receipt_no": "SK-CAP",
            "received_amount": "1.00",
            "received_at": date.today().isoformat(),
        },
    )
    assert receipt_denied.status_code == 403
    review_denied = client.post(
        f"/api/v1/contracts/{contract['id']}/review",
        headers=spender["headers"],
        json={"approve": True},
    )
    assert review_denied.status_code == 403
    summary = client.get(
        f"/api/v1/projects/{project['id']}/cost-summary", headers=spender["headers"]
    )
    assert summary.status_code == 200
    assert summary.json()["confirmed_cost"] == "0.00"
    assert summary.json()["reversed_cost"] == "1000.00"


def test_review_requires_contract_review_permission(client, tenant_a):
    """Drafting and submitting does not imply the ability to approve."""
    headers = tenant_a["headers"]
    project = _active_project(client, headers, "RBAC-REV")
    draft = client.post(
        f"/api/v1/projects/{project['id']}/contracts",
        headers=headers,
        json={
            "contract_no": "HT-REV",
            "contract_name": "待审核合同",
            "contract_type": "construction",
            "counterparty_name": "业主单位",
            "original_amount": "80000.00",
        },
    )
    assert draft.status_code == 201, draft.text
    draft_id = draft.json()["id"]
    drafter_role = _create_role(
        client,
        headers,
        scope="project",
        permission_codes=["project.read", "contract.read", "contract.manage"],
        label="drafter",
    )
    home_role = _create_role(
        client, headers, scope="tenant", permission_codes=["tenant.read"], label="rev_home"
    )
    caller = _caller(client, tenant_a, "drafter", tenant_role_codes=[home_role])
    _add_member(client, tenant_a, project["id"], caller["user_id"], [drafter_role])

    assert client.get(f"/api/v1/contracts/{draft_id}", headers=caller["headers"]).status_code == 200
    patched = client.patch(
        f"/api/v1/contracts/{draft_id}",
        headers=caller["headers"],
        json={"contract_name": "起草修改"},
    )
    assert patched.status_code == 200, patched.text
    submitted = client.post(f"/api/v1/contracts/{draft_id}/submit", headers=caller["headers"])
    assert submitted.status_code == 200, submitted.text
    denied = client.post(
        f"/api/v1/contracts/{draft_id}/review", headers=caller["headers"], json={"approve": True}
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "permission_denied"
    still_pending = client.get(f"/api/v1/contracts/{draft_id}", headers=caller["headers"])
    assert still_pending.json()["status"] == "submitted"


def test_cross_tenant_financial_access_is_denied(client, tenant_a, tenant_b):
    headers = tenant_a["headers"]
    project = _active_project(client, headers, "RBAC-X")
    contract = _active_contract(client, headers, project["id"], "HT-X")
    _cost_record(client, headers, project["id"])
    other = tenant_b["headers"]
    assert client.get(f"/api/v1/contracts/{contract['id']}", headers=other).status_code == 404
    assert client.get("/api/v1/contracts", headers=other).json()["items"] == []
    assert client.get("/api/v1/contract-changes", headers=other).json()["items"] == []
    cost_attempt = client.get(f"/api/v1/projects/{project['id']}/cost-records", headers=other)
    assert cost_attempt.status_code in (403, 404)
    enterprise = client.get("/api/v1/workbench/enterprise", headers=other)
    assert enterprise.status_code == 200
    assert enterprise.json()["overview"]["contract_current_amount"] == "0.00"
    assert enterprise.json()["projects"] == []
