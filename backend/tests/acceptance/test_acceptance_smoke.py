"""Acceptance smoke: a realistic tenant journey through the public API."""

from __future__ import annotations

import pytest
from helpers import create_org, create_project

pytestmark = pytest.mark.acceptance


def test_acceptance_journey(client):
    register = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@acme.example",
            "password": "Passw0rd123",
            "full_name": "Acme Owner",
            "tenant_name": "Acme Integrators",
            "tenant_code": "acme",
        },
    )
    assert register.status_code == 201, register.text
    data = register.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}

    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200

    org = create_org(client, headers, code="HQ", name="Acme HQ")
    child = create_org(client, headers, code="PMO", name="PMO", parent_id=org["id"])
    assert child["path"] == "HQ/PMO"

    project = create_project(client, headers, code="ACME-001", name="Smart Building")
    # Walk the project through the v0.2.0 lifecycle: draft -> planned -> active
    # -> completed -> archived.
    for target in ("planned", "active", "completed"):
        resp = client.post(
            f"/api/v1/projects/{project['id']}/transition",
            json={"to_status": target},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == target
    archived = client.post(
        f"/api/v1/projects/{project['id']}/archive", headers=headers
    )
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"

    upload = client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": ("handover.txt", b"as-built handover", "text/plain")},
        data={"project_id": project["id"]},
    )
    assert upload.status_code == 201, upload.text

    download = client.get(
        f"/api/v1/documents/{upload.json()['id']}/download", headers=headers
    )
    assert download.content == b"as-built handover"

    audit = client.get("/api/v1/audit", headers=headers)
    assert audit.status_code == 200
    actions = {item["action"] for item in audit.json()["items"]}
    assert {
        "tenant.create",
        "auth.register",
        "org.create",
        "project.create",
        "project.archive",
        "document.upload",
        "document.download",
    } <= actions

    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
