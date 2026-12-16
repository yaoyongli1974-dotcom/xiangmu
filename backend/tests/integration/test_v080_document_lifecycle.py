"""v0.8.0 file lifecycle: reference protection, concurrency, list/download consistency."""

from __future__ import annotations

import threading

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _upload(client, headers, project_id, name="evidence.png", content=PNG):
    resp = client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": (name, content, "image/png")},
        data={"project_id": str(project_id)},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _task(client, headers, project_id, code="T-1"):
    resp = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        headers=headers,
        json={"code": code, "name": f"Task {code}"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _attach(client, headers, project_id, entity_type, entity_id, file_id, kind="site_photo"):
    return client.post(
        f"/api/v1/projects/{project_id}/attachments",
        headers=headers,
        json={
            "entity_type": entity_type,
            "entity_id": entity_id,
            "file_id": file_id,
            "evidence_kind": kind,
        },
    )


def test_referenced_file_cannot_be_deleted_until_all_links_removed(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="LC-1")
    pid = project["id"]
    task1 = _task(client, headers, pid, "T-1")
    task2 = _task(client, headers, pid, "T-2")
    file = _upload(client, headers, pid)
    fid = file["id"]

    link1 = _attach(client, headers, pid, "construction_task", task1["id"], fid)
    assert link1.status_code == 201, link1.text
    link2 = _attach(client, headers, pid, "construction_task", task2["id"], fid)
    assert link2.status_code == 201, link2.text

    # Two active references → 409 file_in_use with a safe count; file intact.
    blocked = client.delete(f"/api/v1/documents/{fid}", headers=headers)
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["code"] == "file_in_use"
    assert blocked.json()["details"]["reference_count"] == 2
    assert client.get(f"/api/v1/documents/{fid}/download", headers=headers).status_code == 200

    # Remove one reference: still protected by the sibling link.
    detach1 = client.delete(f"/api/v1/attachments/{link1.json()['id']}", headers=headers)
    assert detach1.status_code == 204
    still = client.delete(f"/api/v1/documents/{fid}", headers=headers)
    assert still.status_code == 409
    assert still.json()["details"]["reference_count"] == 1
    listed = client.get(f"/api/v1/projects/{pid}/attachments", headers=headers)
    assert [a["id"] for a in listed.json()] == [link2.json()["id"]]

    # Remove last link → delete succeeds; file no longer downloadable/listed.
    detach2 = client.delete(f"/api/v1/attachments/{link2.json()['id']}", headers=headers)
    assert detach2.status_code == 204
    assert client.delete(f"/api/v1/documents/{fid}", headers=headers).status_code == 204
    assert client.get(f"/api/v1/documents/{fid}/download", headers=headers).status_code == 404
    second_delete = client.delete(f"/api/v1/documents/{fid}", headers=headers)
    assert second_delete.status_code == 404

    audit = client.get(
        "/api/v1/audit", headers=headers, params={"action": "document.delete"}
    )
    assert audit.status_code == 200
    results = [item["result"] for item in audit.json()["items"]]
    assert "denied" in results and "success" in results


def test_unreferenced_public_file_delete_and_list_reference_count(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="LC-2")
    pid = project["id"]
    task = _task(client, headers, pid, "T-X")
    public_file = client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": ("pub.png", PNG, "image/png")},
    )
    assert public_file.status_code == 201, public_file.text
    pub_id = public_file.json()["id"]
    proj_file = _upload(client, headers, pid)
    link = _attach(client, headers, pid, "construction_task", task["id"], proj_file["id"])
    assert link.status_code == 201

    listing = client.get("/api/v1/documents", headers=headers)
    assert listing.status_code == 200
    by_id = {item["id"]: item for item in listing.json()["items"]}
    assert by_id[proj_file["id"]]["reference_count"] == 1
    assert by_id[proj_file["id"]]["status"] == "active"
    assert by_id[pub_id]["reference_count"] == 0
    assert listing.json()["total"] == 2

    # Public file has no references → deletable.
    assert client.delete(f"/api/v1/documents/{pub_id}", headers=headers).status_code == 204


def test_deleted_file_is_not_listed_as_downloadable_attachment(client, tenant_a, admin_engine):
    """Historical anomaly: active attachment on a soft-deleted file is flagged, not silent."""
    from sqlalchemy import text

    headers = tenant_a["headers"]
    project = create_project(client, headers, code="LC-3")
    pid = project["id"]
    task = _task(client, headers, pid, "T-H")
    file = _upload(client, headers, pid)
    fid = file["id"]
    attached = _attach(client, headers, pid, "construction_task", task["id"], fid)
    assert attached.status_code == 201

    # Simulate legacy inconsistency: file soft-deleted while link stays active.
    with admin_engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"),
            {"t": str(tenant_a["tenant_id"])},
        )
        conn.execute(
            text(
                "UPDATE file_objects SET deleted_at = now(), status = 'deleted' WHERE id = :i"
            ),
            {"i": fid},
        )

    listed = client.get(f"/api/v1/projects/{pid}/attachments", headers=headers)
    assert listed.status_code == 200
    items = listed.json()
    assert len(items) == 1
    assert items[0]["file_id"] == fid
    # Explicit anomaly flag instead of pretending the attachment is healthy.
    assert items[0]["file_accessible"] is False
    assert items[0]["file_status"] == "deleted"
    # Download refuses, consistent with list.
    assert client.get(f"/api/v1/documents/{fid}/download", headers=headers).status_code == 404

    # History is not lost: the attachment row and deletion audit remain.
    audit = client.get(
        "/api/v1/audit", headers=headers, params={"action": "evidence.attach"}
    )
    assert audit.json()["total"] >= 1


def test_concurrent_delete_and_attach_never_leaves_dangling_link(client, tenant_a):
    """Deleting a file while another request attaches it must not leave an active
    attachment pointing at a deleted file."""
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="LC-RACE")
    pid = project["id"]
    task = _task(client, headers, pid, "T-RACE")

    dangling = 0
    for _ in range(8):
        file = _upload(client, headers, pid)
        fid = file["id"]
        results: dict[str, int] = {}
        barrier = threading.Barrier(2)

        current_fid = fid

        def do_delete(fid_in=current_fid, barrier_in=barrier, results_in=results):
            barrier_in.wait()
            results_in["delete"] = client.delete(
                f"/api/v1/documents/{fid_in}", headers=headers
            ).status_code

        def do_attach(fid_in=current_fid, barrier_in=barrier, results_in=results):
            barrier_in.wait()
            results_in["attach"] = _attach(
                client, headers, pid, "construction_task", task["id"], fid_in
            ).status_code

        threads = [
            threading.Thread(target=do_delete),
            threading.Thread(target=do_attach),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        listed = client.get(
            f"/api/v1/projects/{pid}/attachments",
            headers=headers,
            params={"entity_type": "construction_task", "entity_id": task["id"]},
        )
        for item in listed.json():
            if item["file_id"] == fid:
                assert item["file_accessible"] is True, item
        # Outcomes must be consistent: either delete won (attach failed) or
        # attach won (delete → 409, file still active).
        if results["attach"] == 201:
            assert results["delete"] == 409, results
        else:
            assert results["delete"] == 204, results

    assert dangling == 0
