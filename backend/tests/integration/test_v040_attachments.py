"""Integration: evidence attachments across business objects."""

from __future__ import annotations

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def _upload(client, headers, project_id, name="site.jpg", content=b"\xff\xd8\xff\xe0jpegdata"):
    return client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": (name, content, "image/jpeg")},
        data={"project_id": project_id},
    )


def test_attachment_lifecycle_and_guards(client, tenant_a, tenant_b):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="ATT-P")
    other = create_project(client, headers, code="ATT-OTHER")
    task = client.post(
        f"/api/v1/projects/{project['id']}/tasks",
        headers=headers,
        json={"code": "ATT-T", "name": "Install"},
    ).json()
    file = _upload(client, headers, project["id"])
    assert file.status_code == 201, file.text
    file_id = file.json()["id"]

    attached = client.post(
        f"/api/v1/projects/{project['id']}/attachments",
        headers=headers,
        json={
            "entity_type": "construction_task",
            "entity_id": task["id"],
            "file_id": file_id,
            "evidence_kind": "site_photo",
            "note": "tray installed",
        },
    )
    assert attached.status_code == 201, attached.text
    assert attached.json()["file_name"] == "site.jpg"
    assert attached.json()["evidence_kind"] == "site_photo"

    listed = client.get(
        f"/api/v1/projects/{project['id']}/attachments",
        headers=headers,
        params={"entity_type": "construction_task", "entity_id": task["id"]},
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    duplicate = client.post(
        f"/api/v1/projects/{project['id']}/attachments",
        headers=headers,
        json={
            "entity_type": "construction_task",
            "entity_id": task["id"],
            "file_id": file_id,
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "attachment_exists"

    # A file uploaded for another project cannot be attached here.
    other_file = _upload(client, headers, other["id"], name="other.jpg")
    mismatch = client.post(
        f"/api/v1/projects/{project['id']}/attachments",
        headers=headers,
        json={
            "entity_type": "construction_task",
            "entity_id": task["id"],
            "file_id": other_file.json()["id"],
        },
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["code"] == "file_project_mismatch"

    # Unknown business object.
    missing = client.post(
        f"/api/v1/projects/{project['id']}/attachments",
        headers=headers,
        json={
            "entity_type": "quality_issue",
            "entity_id": "00000000-0000-0000-0000-000000000000",
            "file_id": file_id,
        },
    )
    assert missing.status_code == 422
    assert missing.json()["code"] == "entity_not_found"

    # Cross-tenant access is not found.
    denied = client.get(
        f"/api/v1/projects/{project['id']}/attachments", headers=tenant_b["headers"]
    )
    assert denied.status_code == 404

    deleted = client.delete(
        f"/api/v1/attachments/{attached.json()['id']}", headers=headers
    )
    assert deleted.status_code == 204
    listed = client.get(
        f"/api/v1/projects/{project['id']}/attachments", headers=headers
    )
    assert listed.json() == []
