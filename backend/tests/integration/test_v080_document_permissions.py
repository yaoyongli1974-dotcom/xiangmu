"""v0.8.0 document project-scoped authorization regressions (real PostgreSQL)."""

from __future__ import annotations

import uuid

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def _register(client) -> str:
    email = f"doc-{uuid.uuid4().hex[:10]}@example.com"
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Passw0rd123",
            "full_name": "Doc User",
            "tenant_name": "Other Co",
        },
    )
    assert resp.status_code == 201, resp.text
    return email


def _invite_member(client, tenant_a, email: str, role_codes=("member",)) -> None:
    resp = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": email, "role_codes": list(role_codes)},
    )
    assert resp.status_code in (200, 201), resp.text


def _add_project_member(client, tenant_a, project_id: str, email: str, role_codes) -> dict:
    memberships = client.get(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
    ).json()
    target = next(m for m in memberships if m["email"] == email)
    added = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=tenant_a["headers"],
        json={"user_id": target["user_id"], "role_codes": list(role_codes)},
    )
    assert added.status_code == 201, added.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    return {
        "headers": {"Authorization": f"Bearer {login.json()['access_token']}"},
        "user_id": target["user_id"],
    }


def _upload(client, headers, project_id=None, name="note.txt", content=b"hello txt"):
    data = {"project_id": str(project_id)} if project_id else {}
    return client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": (name, content, "text/plain")},
        data=data,
    )


@pytest.fixture
def projects(client, tenant_a):
    return {
        "a": create_project(client, tenant_a["headers"], code="D-A")["id"],
        "b": create_project(client, tenant_a["headers"], code="D-B")["id"],
    }


def test_project_member_cannot_read_download_or_delete_other_project_files(
    client, tenant_a, tenant_b, projects
):
    base = tenant_a["headers"]
    file_a = _upload(client, base, projects["a"], name="a.txt", content=b"project a secret")
    assert file_a.status_code == 201, file_a.text
    file_b = _upload(client, base, projects["b"], name="b.txt", content=b"project b secret")
    assert file_b.status_code == 201, file_b.text
    file_a_id, file_b_id = file_a.json()["id"], file_b.json()["id"]

    email = _register(client)
    _invite_member(client, tenant_a, email)
    member = _add_project_member(
        client, tenant_a, projects["a"], email, ["project_manager"]
    )
    h = member["headers"]

    # Own project: allowed.
    assert client.get(f"/api/v1/documents/{file_a_id}/download", headers=h).status_code == 200
    listed_a = client.get(
        "/api/v1/documents", headers=h, params={"project_id": projects["a"]}
    )
    assert listed_a.status_code == 200 and listed_a.json()["total"] == 1

    # project_manager holds document.delete on project A only: deleting B's
    # file is a row-level denial (404) and B stays intact.
    assert client.delete(f"/api/v1/documents/{file_b_id}", headers=h).status_code == 404

    # Other project: 404 for list-with-project and download.
    listed_b = client.get(
        "/api/v1/documents", headers=h, params={"project_id": projects["b"]}
    )
    assert listed_b.status_code == 404, listed_b.text
    assert client.get(f"/api/v1/documents/{file_b_id}/download", headers=h).status_code == 404

    # Unscoped list does not leak project B's file and totals match scope.
    unscoped = client.get("/api/v1/documents", headers=h)
    assert unscoped.status_code == 200
    body = unscoped.json()
    ids = {item["id"] for item in body["items"]}
    assert file_a_id in ids and file_b_id not in ids
    assert body["total"] == len(body["items"]) == 1

    # File B is untouched for the tenant owner.
    assert client.get(f"/api/v1/documents/{file_b_id}/download", headers=base).status_code == 200

    # A user with no project membership does not see project files at all.
    other_email = _register(client)
    _invite_member(client, tenant_a, other_email)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": other_email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    plain = {"Authorization": f"Bearer {login.json()['access_token']}"}
    plain_list = client.get("/api/v1/documents", headers=plain)
    assert plain_list.status_code == 200
    assert plain_list.json()["total"] == 0
    assert client.get(f"/api/v1/documents/{file_a_id}/download", headers=plain).status_code == 404
    assert client.get(f"/api/v1/documents/{file_b_id}/download", headers=plain).status_code == 404

    # Cross-tenant still 404.
    assert (
        client.get(
            f"/api/v1/documents/{file_a_id}/download", headers=tenant_b["headers"]
        ).status_code
        == 404
    )


def test_removed_project_member_loses_project_file_access_immediately(
    client, tenant_a, projects
):
    base = tenant_a["headers"]
    file_a = _upload(client, base, projects["a"], name="a.txt", content=b"project a")
    file_id = file_a.json()["id"]

    email = _register(client)
    _invite_member(client, tenant_a, email)
    member = _add_project_member(
        client, tenant_a, projects["a"], email, ["project_manager"]
    )
    h = member["headers"]
    assert client.get(f"/api/v1/documents/{file_id}/download", headers=h).status_code == 200
    assert (
        client.get("/api/v1/documents", headers=h, params={"project_id": projects["a"]}).status_code
        == 200
    )

    removed = client.delete(
        f"/api/v1/projects/{projects['a']}/members/{member['user_id']}",
        headers=base,
    )
    assert removed.status_code in (200, 204), removed.text

    assert client.get(f"/api/v1/documents/{file_id}/download", headers=h).status_code == 404
    assert (
        client.get("/api/v1/documents", headers=h, params={"project_id": projects["a"]}).status_code
        == 404
    )
    assert client.get("/api/v1/documents", headers=h).json()["total"] == 0
    # And cannot upload into the project any more.
    assert _upload(client, h, projects["a"]).status_code == 404


def test_public_document_authorization_and_viewer_project_role(client, tenant_a, projects):
    base = tenant_a["headers"]
    public = _upload(client, base, None, name="public.txt", content=b"tenant public")
    assert public.status_code == 201, public.text
    public_id = public.json()["id"]
    assert public.json()["project_id"] is None
    proj_file = _upload(client, base, projects["a"])
    assert proj_file.status_code == 201, proj_file.text
    proj_id = proj_file.json()["id"]

    # Plain tenant member: can read/download public file, cannot delete it.
    email = _register(client)
    _invite_member(client, tenant_a, email)
    _add_project_member(client, tenant_a, projects["a"], email, ["viewer"])
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    viewer = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # Public + own project file both visible without project_id.
    listing = client.get("/api/v1/documents", headers=viewer)
    assert listing.status_code == 200
    ids = {item["id"] for item in listing.json()["items"]}
    assert {public_id, proj_id} <= ids
    assert client.get(f"/api/v1/documents/{public_id}/download", headers=viewer).status_code == 200
    assert client.get(f"/api/v1/documents/{proj_id}/download", headers=viewer).status_code == 200
    # Viewer (tenant member role + project viewer role) has no document.delete.
    assert client.delete(f"/api/v1/documents/{public_id}", headers=viewer).status_code == 403
    # Viewer can upload a tenant-public file (tenant member grants upload), but
    # not into a project it only views? document.upload is in the tenant member
    # role, so the merged check permits upload into its own project too.
    v_upload = _upload(client, viewer, None, name="v.txt", content=b"viewer upload")
    assert v_upload.status_code == 201, v_upload.text
    assert _upload(client, viewer, projects["b"]).status_code == 404

    # A project-only role grant does not give public-file access to a user
    # without tenant document permission. (create a custom project role with
    # document.read and assign to a user who has a tenant role lacking doc read.)
    custom = client.post(
        "/api/v1/roles",
        headers=base,
        json={
            "code": "doc_reader_only",
            "name": "Project Doc Reader",
            "scope": "project",
            "permission_codes": ["document.read", "document.download"],
        },
    )
    assert custom.status_code in (200, 201), custom.text
    # Build a tenant role that has no document.* permission at all.
    no_doc = client.post(
        "/api/v1/roles",
        headers=base,
        json={
            "code": "no_doc_role",
            "name": "No Document Role",
            "scope": "tenant",
            "permission_codes": ["tenant.read", "project.read"],
        },
    )
    assert no_doc.status_code in (200, 201), no_doc.text
    email2 = _register(client)
    _invite_member(client, tenant_a, email2, role_codes=["no_doc_role"])
    _add_project_member(client, tenant_a, projects["a"], email2, ["doc_reader_only"])
    login2 = client.post(
        "/api/v1/auth/login",
        json={"email": email2, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    nodoc = {"Authorization": f"Bearer {login2.json()['access_token']}"}
    # The project role grants document.read/download on project A files, but
    # not on tenant-public files (no tenant-level grant) — public file remains
    # 403 and the unscoped list excludes it while still showing project A.
    assert client.get(f"/api/v1/documents/{public_id}/download", headers=nodoc).status_code == 403
    nodoc_list = client.get("/api/v1/documents", headers=nodoc)
    assert nodoc_list.status_code == 200
    nodoc_ids = {item["id"] for item in nodoc_list.json()["items"]}
    assert proj_id in nodoc_ids
    assert public_id not in nodoc_ids
    assert client.get(f"/api/v1/documents/{proj_id}/download", headers=nodoc).status_code == 200

    # Owner can delete unreferenced public file.
    assert client.delete(f"/api/v1/documents/{public_id}", headers=base).status_code == 204


def test_unauthorised_project_document_access_is_audited(client, tenant_a, projects):
    base = tenant_a["headers"]
    file_b = _upload(client, base, projects["b"], name="b.txt", content=b"b")
    file_b_id = file_b.json()["id"]

    email = _register(client)
    _invite_member(client, tenant_a, email)
    member = _add_project_member(
        client, tenant_a, projects["a"], email, ["project_manager"]
    )

    assert (
        client.get(
            f"/api/v1/documents/{file_b_id}/download", headers=member["headers"]
        ).status_code
        == 404
    )
    audit = client.get(
        "/api/v1/audit",
        headers=base,
        params={"action": "security.denied"},
    )
    assert audit.status_code == 200
    denied = [
        item
        for item in audit.json()["items"]
        if item["event_metadata"].get("project_id") == projects["b"]
    ]
    assert denied, audit.text
    assert denied[0]["event_metadata"]["permission"] == "document.download"
