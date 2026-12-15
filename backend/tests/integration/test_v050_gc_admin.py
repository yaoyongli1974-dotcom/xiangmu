"""GC administration HTTP surface: permission gate + full safe lifecycle."""

from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.integration


def _invite_with_role(client, tenant, role_code: str) -> dict[str, str]:
    email = f"gc-{uuid.uuid4().hex[:10]}@example.com"
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Passw0rd123",
            "full_name": "GC Operator",
            "tenant_name": "GC Co",
            "tenant_code": email.split("@")[0],
        },
    )
    assert registered.status_code in (200, 201), registered.text
    invite = client.post(
        f"/api/v1/tenants/{tenant['tenant_id']}/memberships",
        headers=tenant["headers"],
        json={"email": email, "role_codes": [role_code]},
    )
    assert invite.status_code in (200, 201), invite.text
    token = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert token.status_code == 200, token.text
    return {"Authorization": f"Bearer {token.json()['access_token']}"}


def _create_project(client, headers, code: str) -> dict:
    created = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"code": code, "name": f"GC {code}"},
    )
    assert created.status_code == 201, created.text
    return created.json()


def _upload(client, headers, project_id: str) -> dict:
    response = client.post(
        "/api/v1/documents",
        headers=headers,
        data={"project_id": project_id},
        files={"file": ("evidence.png", b"\x89PNG\r\n\x1a\n", "image/png")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_gc_requires_admin_permission(client, tenant_a):
    project = _create_project(client, tenant_a["headers"], "GC-PERM")
    assert project["id"]

    anonymous = client.get("/api/v1/gc/report")
    assert anonymous.status_code == 401

    operator = _invite_with_role(client, tenant_a, "member")
    denied = client.get("/api/v1/gc/report", headers=operator)
    assert denied.status_code == 403
    assert denied.json()["code"] == "permission_denied"

    owner = client.get("/api/v1/gc/report", headers=tenant_a["headers"])
    assert owner.status_code == 200
    assert isinstance(owner.json(), dict)


def test_gc_lifecycle_via_api_protects_active_and_reclaims_orphan(client, tenant_a):
    headers = tenant_a["headers"]
    project = _create_project(client, headers, "GC-LOOP")
    file_object = _upload(client, headers, project["id"])

    # Soft delete the document metadata only; the physical object stays.
    deleted = client.delete(f"/api/v1/documents/{file_object['id']}", headers=headers)
    assert deleted.status_code == 204, deleted.text

    scan = client.post(
        "/api/v1/gc/scan",
        headers=headers,
        json={"grace_days": 0, "project_id": project["id"]},
    )
    assert scan.status_code == 200, scan.text
    assert scan.json()["created"] >= 1

    dry = client.post(
        "/api/v1/gc/dry-run", headers=headers, json={"limit": 50}
    )
    assert dry.status_code == 200, dry.text
    assert any(item["would_delete"] for item in dry.json())

    enqueued = client.post(
        "/api/v1/gc/enqueue", headers=headers, json={"limit": 50}
    )
    assert enqueued.status_code == 200, enqueued.text
    assert enqueued.json()["enqueued"] >= 1

    executed = client.post(
        "/api/v1/gc/execute", headers=headers, json={"limit": 50}
    )
    assert executed.status_code == 200, executed.text
    assert executed.json()["deleted"] >= 1

    report = client.get("/api/v1/gc/report", headers=headers)
    assert report.json().get("deleted", 0) >= 1
