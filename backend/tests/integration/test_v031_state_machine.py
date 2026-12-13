"""Integration: v0.3.1 engineering object state machine + concurrency + history."""

from __future__ import annotations

import pytest
from helpers import create_project
from sqlalchemy import text

from app.modules.equipment.schemas import (
    CONSTRUCTION_RECORD_TRANSITIONS,
    EQUIPMENT_TRANSITIONS,
    POINT_TRANSITIONS,
    can_transition,
)

pytestmark = pytest.mark.integration


def _equipment(client, headers, pid, code="E1"):
    resp = client.post(f"/api/v1/projects/{pid}/equipment",
                       json={"code": code, "name": "设备"}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _point(client, headers, pid, code="P1"):
    resp = client.post(f"/api/v1/projects/{pid}/points",
                       json={"code": code, "name": "点位"}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _transition(client, kind, obj_id, to_status, headers, reason=None):
    payload = {"to_status": to_status}
    if reason is not None:
        payload["reason"] = reason
    return client.post(f"/api/v1/{kind}/{obj_id}/transitions", json=payload, headers=headers)


# --- transition matrix unit checks -------------------------------------------

def test_transition_tables_are_consistent():
    assert can_transition(EQUIPMENT_TRANSITIONS, "planned", "ordered")
    assert not can_transition(EQUIPMENT_TRANSITIONS, "accepted", "planned")
    assert can_transition(POINT_TRANSITIONS, "open", "installed")
    assert not can_transition(POINT_TRANSITIONS, "tested", "open")
    assert can_transition(CONSTRUCTION_RECORD_TRANSITIONS, "recorded", "completed")
    assert not can_transition(CONSTRUCTION_RECORD_TRANSITIONS, "completed", "recorded")


# --- legal / illegal transitions ---------------------------------------------

def test_equipment_legal_transition(client, tenant_a):
    p = create_project(client, tenant_a["headers"], code="SM-EQ")
    eq = _equipment(client, tenant_a["headers"], p["id"])
    resp = _transition(
        client, "equipment", eq["id"], "ordered", tenant_a["headers"], reason="已下单"
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body == {
        "object_type": "equipment",
        "object_id": eq["id"],
        "from_status": "planned",
        "to_status": "ordered",
        "status": "ordered",
    }


def test_equipment_illegal_transition(client, tenant_a):
    p = create_project(client, tenant_a["headers"], code="SM-EQ2")
    eq = _equipment(client, tenant_a["headers"], p["id"])
    # planned -> accepted is legal; but accepted -> planned is not.
    assert _transition(
        client, "equipment", eq["id"], "accepted", tenant_a["headers"]
    ).status_code == 200
    resp = _transition(client, "equipment", eq["id"], "planned", tenant_a["headers"])
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "illegal_transition"


def test_equipment_noop_transition(client, tenant_a):
    p = create_project(client, tenant_a["headers"], code="SM-EQ3")
    eq = _equipment(client, tenant_a["headers"], p["id"])
    resp = _transition(client, "equipment", eq["id"], "planned", tenant_a["headers"])
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "status_noop"


def test_patch_cannot_change_status(client, tenant_a):
    p = create_project(client, tenant_a["headers"], code="SM-PAT")
    eq = _equipment(client, tenant_a["headers"], p["id"])
    # status is not an accepted field on PATCH; an unknown field is ignored, so
    # the object keeps its state and the status-machine bypass is impossible.
    resp = client.patch(f"/api/v1/equipment/{eq['id']}", json={"status": "accepted"},
                        headers=tenant_a["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "planned"


def test_point_transition_and_history(client, tenant_a, admin_engine):
    p = create_project(client, tenant_a["headers"], code="SM-PT")
    pt = _point(client, tenant_a["headers"], p["id"])
    assert _transition(
        client, "points", pt["id"], "in_progress", tenant_a["headers"]
    ).status_code == 200
    resp = _transition(
        client, "points", pt["id"], "installed", tenant_a["headers"], reason="安装完成"
    )
    assert resp.status_code == 200, resp.text

    with admin_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT from_status, to_status, reason FROM engineering_status_history "
                "WHERE object_type='point' AND object_id=:o ORDER BY created_at"
            ),
            {"o": pt["id"]},
        ).mappings().all()
    assert [dict(r) for r in rows] == [
        {"from_status": "open", "to_status": "in_progress", "reason": None},
        {"from_status": "in_progress", "to_status": "installed", "reason": "安装完成"},
    ]


def test_record_complete_sets_progress_100(client, tenant_a):
    p = create_project(client, tenant_a["headers"], code="SM-REC")
    rec = client.post(f"/api/v1/projects/{p['id']}/construction-records",
                      json={"content": "记录", "progress": 40}, headers=tenant_a["headers"]).json()
    resp = _transition(client, "construction-records", rec["id"], "completed", tenant_a["headers"])
    assert resp.status_code == 200, resp.text
    listed = client.get(f"/api/v1/projects/{p['id']}/construction-records",
                        headers=tenant_a["headers"]).json()
    assert listed["items"][0]["progress"] == 100


# --- atomicity: illegal transition leaves no history / no audit --------------

def test_illegal_transition_atomic(client, tenant_a, admin_engine):
    p = create_project(client, tenant_a["headers"], code="SM-ATOM")
    eq = _equipment(client, tenant_a["headers"], p["id"])
    assert _transition(
        client, "equipment", eq["id"], "accepted", tenant_a["headers"]
    ).status_code == 200
    # Illegal accepted -> planned: must not write history nor audit.
    assert _transition(
        client, "equipment", eq["id"], "planned", tenant_a["headers"]
    ).status_code == 422
    with admin_engine.connect() as conn:
        n_hist = conn.execute(
            text("SELECT count(*) FROM engineering_status_history WHERE object_id=:o"),
            {"o": eq["id"]},
        ).scalar_one()
        n_audit = conn.execute(
            text(
                "SELECT count(*) FROM audit_events "
                "WHERE resource_id=:r AND action='equipment.status.change'"
            ),
            {"r": eq["id"]},
        ).scalar_one()
    assert n_hist == 1
    assert n_audit == 1


# --- cross-tenant isolation ---------------------------------------------------

def test_transition_cross_tenant_not_found(client, tenant_a, tenant_b):
    p = create_project(client, tenant_a["headers"], code="SM-XT")
    eq = _equipment(client, tenant_a["headers"], p["id"])
    resp = _transition(client, "equipment", eq["id"], "ordered", tenant_b["headers"])
    assert resp.status_code in (403, 404), resp.text


# --- authorization ------------------------------------------------------------

def test_transition_requires_permission(client, tenant_a):
    p = create_project(client, tenant_a["headers"], code="SM-RBAC")
    eq = _equipment(client, tenant_a["headers"], p["id"])
    # Tenant owner has equipment.manage; simulate a caller without a token.
    resp = client.post(f"/api/v1/equipment/{eq['id']}/transitions", json={"to_status": "ordered"})
    assert resp.status_code == 401, resp.text


# --- concurrency: simultaneous identical transition applied once -------------

def test_concurrent_transition_no_lost_update(client, tenant_a, admin_engine):
    import concurrent.futures

    p = create_project(client, tenant_a["headers"], code="SM-CONC")
    eq = _equipment(client, tenant_a["headers"], p["id"])

    def fire(_):
        return _transition(client, "equipment", eq["id"], "ordered", tenant_a["headers"])

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(fire, range(2)))
    statuses = sorted(r.status_code for r in results)
    # Exactly one succeeds; the other sees a noop/conflict or stale-state error.
    assert statuses.count(200) == 1, [r.text for r in results]
    with admin_engine.connect() as conn:
        n_hist = conn.execute(
            text("SELECT count(*) FROM engineering_status_history WHERE object_id=:o"),
            {"o": eq["id"]},
        ).scalar_one()
    assert n_hist == 1
