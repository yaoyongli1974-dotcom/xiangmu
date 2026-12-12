"""Integration: upload validation, download authorization, delete."""

from __future__ import annotations

import hashlib

import pytest
from helpers import create_project
from sqlalchemy import text

from app.core.config import settings

pytestmark = pytest.mark.integration


def _upload(client, headers, name, content, content_type="text/plain", project_id=None):
    data = {"project_id": project_id} if project_id else {}
    return client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": (name, content, content_type)},
        data=data,
    )


def test_upload_download_delete_roundtrip(client, tenant_a, admin_engine):
    project = create_project(client, tenant_a["headers"], code="DOC-P1")
    content = b"hello document world"
    upload = _upload(
        client, tenant_a["headers"], "spec.txt", content, project_id=project["id"]
    )
    assert upload.status_code == 201, upload.text
    body = upload.json()
    assert body["original_name"] == "spec.txt"
    assert body["size_bytes"] == len(content)
    assert body["sha256"] == hashlib.sha256(content).hexdigest()
    assert body["project_id"] == project["id"]

    listed = client.get("/api/v1/documents", headers=tenant_a["headers"])
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    download = client.get(
        f"/api/v1/documents/{body['id']}/download", headers=tenant_a["headers"]
    )
    assert download.status_code == 200
    assert download.content == content
    assert download.headers["x-content-sha256"] == body["sha256"]

    audit = client.get(
        "/api/v1/audit", headers=tenant_a["headers"], params={"action": "document.download"}
    )
    assert audit.json()["total"] == 1

    deleted = client.delete(
        f"/api/v1/documents/{body['id']}", headers=tenant_a["headers"]
    )
    assert deleted.status_code == 204

    missing = client.get(
        f"/api/v1/documents/{body['id']}/download", headers=tenant_a["headers"]
    )
    assert missing.status_code == 404


def test_filename_traversal_is_neutralized(client, tenant_a, admin_engine):
    upload = _upload(
        client, tenant_a["headers"], "../../../etc/passwd", b"not-a-passwd", "text/plain"
    )
    assert upload.status_code == 201, upload.text
    assert upload.json()["original_name"] == "passwd"

    with admin_engine.connect() as connection:
        stored_key = connection.execute(
            text("SELECT stored_key FROM file_objects WHERE id = :id"),
            {"id": upload.json()["id"]},
        ).scalar_one()
    assert ".." not in stored_key
    assert stored_key.startswith(tenant_a["tenant_id"])

    download = client.get(
        f"/api/v1/documents/{upload.json()['id']}/download",
        headers=tenant_a["headers"],
    )
    assert download.status_code == 200
    assert download.content == b"not-a-passwd"


def test_disallowed_mime_and_empty_file(client, tenant_a):
    rejected = _upload(
        client, tenant_a["headers"], "evil.exe", b"MZ", "application/x-msdownload"
    )
    assert rejected.status_code == 415
    assert rejected.json()["code"] == "unsupported_media_type"

    empty = _upload(client, tenant_a["headers"], "empty.txt", b"", "text/plain")
    assert empty.status_code == 422
    assert empty.json()["code"] == "empty_file"


def test_size_limit_is_enforced(client, tenant_a, monkeypatch):
    monkeypatch.setattr(settings, "upload_max_bytes", 5)
    oversized = _upload(client, tenant_a["headers"], "big.txt", b"0123456789", "text/plain")
    assert oversized.status_code == 413
    assert oversized.json()["code"] == "file_too_large"
