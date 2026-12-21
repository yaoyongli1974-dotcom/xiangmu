"""v0.8.1 gate regressions: document search/cursor, workbench scope, tmp cleanup."""

from __future__ import annotations

import os
import time
import uuid
from datetime import date, timedelta

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration


def _register(client) -> str:
    email = f"gate-{uuid.uuid4().hex[:10]}@example.com"
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Passw0rd123",
            "full_name": "Gate User",
            "tenant_name": "Other Gate Co",
        },
    )
    assert resp.status_code == 201, resp.text
    return email


def _invite(client, tenant_a, email: str, role_codes=("member",)) -> dict:
    resp = client.post(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
        json={"email": email, "role_codes": list(role_codes)},
    )
    assert resp.status_code in (200, 201), resp.text
    memberships = client.get(
        f"/api/v1/tenants/{tenant_a['tenant_id']}/memberships",
        headers=tenant_a["headers"],
    ).json()
    target = next(m for m in memberships if m["email"] == email)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Passw0rd123", "tenant_code": "alpha"},
    )
    assert login.status_code == 200, login.text
    return {
        "headers": {"Authorization": f"Bearer {login.json()['access_token']}"},
        "user_id": target["user_id"],
    }


def _add_project_member(client, tenant_a, project_id, user_id, role_codes) -> None:
    resp = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=tenant_a["headers"],
        json={"user_id": user_id, "role_codes": list(role_codes)},
    )
    assert resp.status_code == 201, resp.text


def _upload(client, headers, name, project_id=None):
    data = {"project_id": str(project_id)} if project_id else {}
    return client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": (name, b"text payload", "text/plain")},
        data=data,
    )


def test_documents_server_search_cursor_and_scope(client, tenant_a, tenant_b):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="GATE-DOC")
    pid = project["id"]
    created = []
    for name in ["alpha-report.txt", "alpha-plan.txt", "beta-note.txt", "gamma.txt"]:
        resp = _upload(client, headers, name, project_id=pid)
        assert resp.status_code == 201, resp.text
        created.append(resp.json()["id"])
    public = _upload(client, headers, "alpha-public.txt", project_id=None)
    assert public.status_code == 201, public.text

    # Server-side keyword search across all pages (page_size=1 forces paging).
    first = client.get(
        "/api/v1/documents",
        headers=headers,
        params={"project_id": pid, "keyword": "alpha", "page_size": 1},
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["total"] == 2
    assert len(body["items"]) == 1
    assert body["items"][0]["original_name"].startswith("alpha-")
    assert body["next_cursor"]

    second = client.get(
        "/api/v1/documents",
        headers=headers,
        params={
            "project_id": pid,
            "keyword": "alpha",
            "page_size": 1,
            "cursor": body["next_cursor"],
        },
    )
    assert second.status_code == 200, second.text
    body2 = second.json()
    assert body2["total"] == 2
    assert len(body2["items"]) == 1
    assert body2["items"][0]["id"] != body["items"][0]["id"]
    assert body2["next_cursor"] is None

    # Stable cursor traversal without duplicates/omissions for the full project.
    seen: list[str] = []
    cursor = None
    while True:
        params = {"project_id": pid, "page_size": 2}
        if cursor:
            params["cursor"] = cursor
        resp = client.get("/api/v1/documents", headers=headers, params=params)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        seen.extend(item["id"] for item in data["items"])
        cursor = data["next_cursor"]
        if not cursor:
            break
    assert len(seen) == len(set(seen)) == 4
    assert set(seen) == set(created)

    # Status/type filters are applied server-side.
    typed = client.get(
        "/api/v1/documents",
        headers=headers,
        params={"project_id": pid, "content_type": "text/plain", "status": "active"},
    )
    assert typed.status_code == 200
    assert typed.json()["total"] == 4
    assert (
        client.get(
            "/api/v1/documents",
            headers=headers,
            params={"project_id": pid, "status": "deleted"},
        ).json()["total"]
        == 0
    )

    # Public-only scope excludes project files; project scope requires membership.
    only_public = client.get(
        "/api/v1/documents", headers=headers, params={"scope": "public"}
    )
    assert only_public.status_code == 200
    pub_ids = [item["id"] for item in only_public.json()["items"]]
    assert pub_ids == [public.json()["id"]]

    email = _register(client)
    member = _invite(client, tenant_a, email, role_codes=["member"])
    _add_project_member(client, tenant_a, pid, member["user_id"], ["project_manager"])
    # A member cannot search another project's files (404), and a public-only
    # query still works without project access.
    other_project = create_project(client, headers, code="GATE-DOC-2")
    secret = _upload(client, headers, "alpha-secret.txt", project_id=other_project["id"])
    assert secret.status_code == 201
    denied = client.get(
        "/api/v1/documents",
        headers=member["headers"],
        params={"project_id": other_project["id"], "keyword": "alpha"},
    )
    assert denied.status_code == 404
    scoped = client.get(
        "/api/v1/documents",
        headers=member["headers"],
        params={"project_id": pid, "keyword": "alpha"},
    )
    assert scoped.status_code == 200
    assert scoped.json()["total"] == 2

    # Cross-tenant access remains 404; malformed cursor is rejected.
    assert (
        client.get(
            "/api/v1/documents",
            headers=tenant_b["headers"],
            params={"project_id": pid, "keyword": "alpha"},
        ).status_code
        == 404
    )
    bad = client.get(
        "/api/v1/documents",
        headers=headers,
        params={"cursor": "not-a-cursor"},
    )
    assert bad.status_code == 422
    assert bad.json()["code"] == "invalid_cursor"


def test_workbench_scope_for_admins_members_and_unrelated_members(client, tenant_a, tenant_b):
    headers = tenant_a["headers"]
    project_a = create_project(client, headers, code="WB-A", name="Project A Visible")
    project_b = create_project(client, headers, code="WB-B", name="Project B Secret")
    # Upcoming milestones are filtered to [today, today + 30 days]; derive the
    # fixture date from the test run date so it never expires.
    upcoming_target_date = (date.today() + timedelta(days=15)).isoformat()
    for pid, code in ((project_a["id"], "TA"), (project_b["id"], "TB")):
        task = client.post(
            f"/api/v1/projects/{pid}/tasks",
            headers=headers,
            json={"code": f"{code}-OVERDUE", "name": "overdue", "due_date": "2020-01-01"},
        )
        assert task.status_code == 201, task.text
        issue = client.post(
            f"/api/v1/projects/{pid}/issues",
            headers=headers,
            json={"code": f"{code}-ISSUE", "title": "issue", "kind": "issue"},
        )
        assert issue.status_code == 201, issue.text
        milestone = client.post(
            f"/api/v1/projects/{pid}/milestones",
            headers=headers,
            json={
                "code": f"{code}-M",
                "name": f"{code} milestone",
                "target_date": upcoming_target_date,
            },
        )
        assert milestone.status_code == 201, milestone.text

    # Tenant owner/admin sees tenant-wide aggregates.
    admin = client.get("/api/v1/workbench/summary", headers=headers)
    assert admin.status_code == 200
    data = admin.json()
    assert data["scope"] == "tenant"
    assert data["total_projects"] == 2
    assert data["overdue_tasks"] == 2
    assert data["pending_issues"] == 2
    assert data["upcoming_milestones"] == 2
    assert {p["code"] for p in data["recent_projects"]} == {"WB-A", "WB-B"}

    # Invited member with project membership on A only sees A (via project role
    # grant of workbench.read).
    email = _register(client)
    member = _invite(client, tenant_a, email, role_codes=["member"])
    _add_project_member(client, tenant_a, project_a["id"], member["user_id"], ["project_manager"])
    own = client.get("/api/v1/workbench/summary", headers=member["headers"])
    assert own.status_code == 200, own.text
    own_data = own.json()
    assert own_data["scope"] == "projects"
    assert own_data["total_projects"] == 1
    assert own_data["overdue_tasks"] == 1
    assert own_data["pending_issues"] == 1
    assert own_data["upcoming_milestones"] == 1
    assert [p["code"] for p in own_data["recent_projects"]] == ["WB-A"]
    assert "Project B Secret" not in own.text
    # Query parameters cannot escape the server-side scope.
    bypass = client.get(
        "/api/v1/workbench/summary",
        headers=member["headers"],
        params={"project_id": project_b["id"], "all": "true"},
    )
    assert bypass.status_code == 200
    assert bypass.json()["total_projects"] == 1
    assert "Project B Secret" not in bypass.text

    # A tenant-level workbench.read role with no project memberships sees zero
    # projects (no names/counts leaked).
    custom = client.post(
        "/api/v1/roles",
        headers=headers,
        json={
            "code": "wb_reader",
            "name": "Workbench reader",
            "scope": "tenant",
            "permission_codes": ["tenant.read", "workbench.read"],
        },
    )
    assert custom.status_code in (200, 201), custom.text
    email2 = _register(client)
    reader = _invite(client, tenant_a, email2, role_codes=["wb_reader"])
    empty = client.get("/api/v1/workbench/summary", headers=reader["headers"])
    assert empty.status_code == 200
    assert empty.json()["total_projects"] == 0
    assert empty.json()["overdue_tasks"] == 0
    assert empty.json()["recent_projects"] == []

    # Plain tenant member without workbench.read is denied.
    email3 = _register(client)
    plain = _invite(client, tenant_a, email3, role_codes=["member"])
    denied = client.get("/api/v1/workbench/summary", headers=plain["headers"])
    assert denied.status_code == 403

    # Cross-tenant isolation: tenant B has no projects here.
    other = client.get("/api/v1/workbench/summary", headers=tenant_b["headers"])
    assert other.status_code == 200
    assert other.json()["total_projects"] == 0


def test_tenant_reconcile_cleans_only_own_stale_tmp_and_preserves_uploads(
    client, tenant_a, tenant_b, admin_engine
):
    from sqlalchemy import text

    from app.modules.documents.storage import get_storage

    storage = get_storage()
    tmp_root = storage.tmp
    ta = tenant_a["tenant_id"]
    tb = tenant_b["tenant_id"]
    for scope in (ta, tb, "shared-scope"):
        (tmp_root / scope).mkdir(parents=True, exist_ok=True)

    stale_a = tmp_root / ta / "stale-a.part"
    stale_b = tmp_root / tb / "stale-b.part"
    leased_b = tmp_root / tb / "leased-b.part"
    leased_b_lease = leased_b.with_suffix(".lease")
    shared_stale = tmp_root / "shared-scope" / "shared.part"
    stale_a.write_bytes(b"stale a")
    stale_b.write_bytes(b"stale b")
    leased_b.write_bytes(b"in flight b")
    leased_b_lease.write_text("123", encoding="utf-8")
    shared_stale.write_bytes(b"shared")
    old = time.time() - 7200
    for path in (stale_a, stale_b, leased_b, shared_stale):
        os.utime(path, (old, old))
    os.utime(leased_b_lease, (time.time(), time.time()))

    # Also create a real committed document for tenant A to ensure cleanup
    # never touches formal objects.
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="GATE-TMP")
    uploaded = _upload(client, headers, "formal.txt", project_id=project["id"])
    assert uploaded.status_code == 201
    with admin_engine.connect() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(ta)}
        )
        key = conn.execute(
            text("SELECT stored_key FROM file_objects WHERE id = :i"),
            {"i": uploaded.json()["id"]},
        ).scalar_one()

    # Dry-run report for tenant A must not list tenant B / shared tmp files.
    dry = client.post(
        "/api/v1/gc/reconcile",
        headers=headers,
        json={"repair": False, "stale_tmp_seconds": 60},
    )
    assert dry.status_code == 200, dry.text
    dry_issue_paths = [
        issue["path"]
        for issue in dry.json()["issues"]
        if issue["code"] == "stale_tmp_part"
    ]
    assert dry_issue_paths == [f"{ta}/stale-a.part"]
    assert stale_a.exists() and stale_b.exists()

    # Repair cleans only tenant A's stale staging file.
    repaired = client.post(
        "/api/v1/gc/reconcile",
        headers=headers,
        json={"repair": True, "stale_tmp_seconds": 60},
    )
    assert repaired.status_code == 200, repaired.text
    assert not stale_a.exists()
    assert stale_b.exists(), "tenant reconcile must not delete another tenant's tmp"
    assert leased_b.exists() and leased_b_lease.exists(), "fresh lease protected"
    assert shared_stale.exists()
    assert storage.exists(key), "formal objects must stay intact"

    # Idempotent repeat repair.
    again = client.post(
        "/api/v1/gc/reconcile",
        headers=headers,
        json={"repair": True, "stale_tmp_seconds": 60},
    )
    assert again.status_code == 200
    assert not stale_a.exists()
    assert stale_b.exists()

    # Global cleanup (admin maintenance path) can clean all stale scopes while
    # still protecting leased files.
    removed = storage.cleanup_tmp(older_than_seconds=60, tenant_id=None)
    assert removed >= 2
    assert not stale_b.exists()
    assert leased_b.exists()
    assert not shared_stale.exists()
