"""v0.3.0 cross-tenant and RBAC attack coverage for engineering/equipment endpoints.

Every business API enforces server-side authorization; the frontend hiding buttons
is never a control. These tests tamper with cross-tenant IDs and RBAC boundaries.
"""

from __future__ import annotations

import pytest
from helpers import create_project

pytestmark = pytest.mark.security


@pytest.fixture
def scenario(client, tenant_a):
    project = create_project(client, tenant_a["headers"], code="V3-P1")
    pid = project["id"]
    system = client.post(
        f"/api/v1/projects/{pid}/systems",
        headers=tenant_a["headers"],
        json={"code": "ELV", "name": "弱电"},
    )
    assert system.status_code == 201, system.text
    equipment = client.post(
        f"/api/v1/projects/{pid}/equipment",
        headers=tenant_a["headers"],
        json={"code": "E1", "name": "设备1"},
    )
    assert equipment.status_code == 201, equipment.text
    point = client.post(
        f"/api/v1/projects/{pid}/points",
        headers=tenant_a["headers"],
        json={"code": "P1", "name": "点位1"},
    )
    assert point.status_code == 201, point.text
    record = client.post(
        f"/api/v1/projects/{pid}/construction-records",
        headers=tenant_a["headers"],
        json={"content": "记录", "point_id": point.json()["id"]},
    )
    assert record.status_code == 201, record.text
    return {
        "project": project,
        "system": system.json(),
        "equipment": equipment.json(),
        "point": point.json(),
        "record": record.json(),
    }


def test_other_tenant_cannot_read_project_systems(client, tenant_a, tenant_b, scenario):
    pid = scenario["project"]["id"]
    # Tenant B cannot even see the project, so the tree 404s.
    resp = client.get(f"/api/v1/projects/{pid}/systems", headers=tenant_b["headers"])
    assert resp.status_code in (403, 404), resp.text


def test_other_tenant_cannot_create_system_under_foreign_project(
    client, tenant_b, scenario
):
    pid = scenario["project"]["id"]
    resp = client.post(
        f"/api/v1/projects/{pid}/systems",
        headers=tenant_b["headers"],
        json={"code": "HACK", "name": "hack"},
    )
    assert resp.status_code in (403, 404), resp.text


def test_other_tenant_cannot_read_or_mutate_equipment(client, tenant_b, scenario):
    eid = scenario["equipment"]["id"]
    assert (
        client.get(f"/api/v1/equipment/{eid}", headers=tenant_b["headers"]).status_code
        in (403, 404)
    )
    assert (
        client.patch(
            f"/api/v1/equipment/{eid}",
            headers=tenant_b["headers"],
            json={"name": "hacked"},
        ).status_code
        in (403, 404)
    )


def test_other_tenant_cannot_read_or_mutate_point(client, tenant_b, scenario):
    ptid = scenario["point"]["id"]
    assert (
        client.get(f"/api/v1/points/{ptid}", headers=tenant_b["headers"]).status_code
        in (403, 404)
    )
    assert (
        client.patch(
            f"/api/v1/points/{ptid}",
            headers=tenant_b["headers"],
            json={"name": "hacked"},
        ).status_code
        in (403, 404)
    )


def test_other_tenant_cannot_mutate_construction_record(client, tenant_b, scenario):
    rid = scenario["record"]["id"]
    resp = client.patch(
        f"/api/v1/construction-records/{rid}",
        headers=tenant_b["headers"],
        json={"progress": 100},
    )
    assert resp.status_code in (403, 404), resp.text


def test_cross_tenant_binding_rejected(client, tenant_a, tenant_b, scenario):
    # Tenant B builds its own project + equipment and tries to bind to tenant A's point.
    project_b = create_project(client, tenant_b["headers"], code="V3-B1")
    eq_b = client.post(
        f"/api/v1/projects/{project_b['id']}/equipment",
        headers=tenant_b["headers"],
        json={"code": "E1", "name": "设备B"},
    )
    assert eq_b.status_code == 201, eq_b.text
    resp = client.post(
        f"/api/v1/equipment/{eq_b.json()['id']}/bindings",
        headers=tenant_b["headers"],
        json={"equipment_id": eq_b.json()["id"], "point_id": scenario["point"]["id"]},
    )
    assert resp.status_code in (403, 404, 422), resp.text


def test_plain_member_denied_management(client, tenant_a, tenant_b, scenario):
    """A tenant member without management perms cannot mutate equipment."""
    # Invite tenant_b's user into tenant_a as a plain 'member'.
    invite = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": tenant_b["email"], "role_codes": ["member"]},
    )
    assert invite.status_code == 201, invite.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": tenant_b["email"], "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    member_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    pid = scenario["project"]["id"]

    # member has project.read but no equipment.manage / equipment.system.manage
    assert (
        client.post(
            f"/api/v1/projects/{pid}/equipment",
            headers=member_headers,
            json={"code": "NM", "name": "no"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/projects/{pid}/systems",
            headers=member_headers,
            json={"code": "NM", "name": "no"},
        ).status_code
        == 403
    )
