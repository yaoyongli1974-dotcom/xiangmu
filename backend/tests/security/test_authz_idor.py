"""Authorization / IDOR: cross-tenant object references must not be usable."""

from __future__ import annotations

import pytest
from helpers import create_project

pytestmark = pytest.mark.security


@pytest.fixture
def scenario(client, tenant_a, tenant_b):
    project = create_project(client, tenant_a["headers"], code="A-P1")
    upload = client.post(
        "/api/v1/documents",
        headers=tenant_a["headers"],
        files={"file": ("secret.txt", b"tenant-a-only", "text/plain")},
    )
    assert upload.status_code == 201, upload.text
    return {"project": project, "file": upload.json()}


def test_other_tenant_cannot_read_or_mutate_project(client, tenant_b, scenario):
    project_id = scenario["project"]["id"]
    for method, url, payload in (
        ("get", f"/api/v1/projects/{project_id}", None),
        ("patch", f"/api/v1/projects/{project_id}", {"name": "Hijacked"}),
        ("delete", f"/api/v1/projects/{project_id}", None),
        ("post", f"/api/v1/projects/{project_id}/archive", None),
        ("get", f"/api/v1/projects/{project_id}/members", None),
    ):
        response = client.request(
            method.upper(), url, headers=tenant_b["headers"], json=payload
        )
        assert response.status_code == 404, (method, url, response.text)


def test_other_tenant_cannot_touch_tenant_endpoints(client, tenant_a, tenant_b):
    tid = tenant_a["tenant_id"]
    assert (
        client.get(f"/api/v1/tenants/{tid}", headers=tenant_b["headers"]).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/tenants/{tid}/memberships", headers=tenant_b["headers"]
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/tenants/{tid}",
            json={"name": "Hijacked"},
            headers=tenant_b["headers"],
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/tenants/{tid}/memberships",
            json={"email": "evil@example.com"},
            headers=tenant_b["headers"],
        ).status_code
        == 403
    )


def test_other_tenant_cannot_download_file(client, tenant_b, scenario):
    response = client.get(
        f"/api/v1/documents/{scenario['file']['id']}/download",
        headers=tenant_b["headers"],
    )
    assert response.status_code == 404


def test_other_tenant_sees_empty_lists_and_audit(client, tenant_a, tenant_b, scenario):
    response = client.get("/api/v1/projects", headers=tenant_b["headers"])
    assert response.status_code == 200
    assert response.json()["total"] == 0

    response = client.get("/api/v1/audit", headers=tenant_b["headers"])
    assert response.status_code == 200
    body = response.json()
    resource_ids = {item.get("resource_id") for item in body["items"]}
    assert scenario["project"]["id"] not in resource_ids
    assert scenario["file"]["id"] not in resource_ids
    assert all(item["tenant_id"] == tenant_b["tenant_id"] for item in body["items"])


def test_tenant_id_in_body_is_ignored(client, tenant_a, tenant_b):
    response = client.post(
        "/api/v1/projects",
        headers=tenant_a["headers"],
        json={
            "code": "SPOOF-1",
            "name": "Spoof",
            "tenant_id": tenant_b["tenant_id"],
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["tenant_id"] == tenant_a["tenant_id"]


def test_cannot_add_user_from_other_tenant(client, tenant_b, tenant_a):
    project = create_project(client, tenant_b["headers"], code="B-P1")
    response = client.post(
        f"/api/v1/projects/{project['id']}/members",
        headers=tenant_b["headers"],
        json={"user_id": tenant_a["user_id"]},
    )
    assert response.status_code == 422, response.text
