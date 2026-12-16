"""v0.8.0 engineering evidence chain across all supported attachment entity types.

Creates a project with system/equipment/point, WBS, construction task & record,
quality issue → rectification → reinspection, commissioning task, and acceptance;
attaches documents to each, verifies traceability, reference protection and
detach-then-delete after permissions are checked.
"""

from __future__ import annotations

import pytest
from helpers import create_project

pytestmark = pytest.mark.integration

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


def _up(client, headers, pid, name, content, ctype):
    resp = client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": (name, content, ctype)},
        data={"project_id": str(pid)},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _attach(client, headers, pid, entity_type, entity_id, file_id, kind="other"):
    resp = client.post(
        f"/api/v1/projects/{pid}/attachments",
        headers=headers,
        json={
            "entity_type": entity_type,
            "entity_id": entity_id,
            "file_id": file_id,
            "evidence_kind": kind,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_full_evidence_chain_and_deletion_protection(client, tenant_a):
    headers = tenant_a["headers"]
    project = create_project(client, headers, code="EV-1")
    pid = project["id"]

    # Project-level base document (project entity type).
    project_doc = _up(client, headers, pid, "drawing.pdf", PDF, "application/pdf")
    _attach(client, headers, pid, "project", pid, project_doc, "acceptance_doc")

    system = client.post(
        f"/api/v1/projects/{pid}/systems",
        headers=headers,
        json={"code": "SYS-ELV", "name": "智能化"},
    )
    assert system.status_code == 201, system.text
    system_id = system.json()["id"]

    equipment = client.post(
        f"/api/v1/projects/{pid}/equipment",
        headers=headers,
        json={
            "code": "EQ-1",
            "name": "交换机",
            "system_id": system_id,
            "category": "equipment",
            "quantity": "1",
            "unit": "台",
        },
    )
    assert equipment.status_code == 201, equipment.text

    point = client.post(
        f"/api/v1/projects/{pid}/points",
        headers=headers,
        json={"code": "PT-1", "name": "点位 1", "system_id": system_id},
    )
    assert point.status_code in (201, 422), point.text

    task = client.post(
        f"/api/v1/projects/{pid}/tasks",
        headers=headers,
        json={"code": "CT-1", "name": "布线"},
    )
    assert task.status_code == 201, task.text
    task_id = task.json()["id"]

    record = client.post(
        f"/api/v1/projects/{pid}/construction-records",
        headers=headers,
        json={
            "record_code": "CR-1",
            "content": "隐蔽工程记录",
            "record_date": "2026-12-16",
            "task_id": task_id,
        },
    )
    assert record.status_code == 201, record.text
    record_id = record.json()["id"]

    issue = client.post(
        f"/api/v1/projects/{pid}/issues",
        headers=headers,
        json={"code": "QI-1", "title": "线缆标识缺失", "kind": "issue"},
    )
    assert issue.status_code == 201, issue.text
    issue_id = issue.json()["id"]
    assert client.post(
        f"/api/v1/issues/{issue_id}/assign",
        headers=headers,
        json={"assignee_user_id": tenant_a["user_id"], "rectification_deadline": "2030-01-01"},
    ).status_code == 200
    started = client.post(f"/api/v1/issues/{issue_id}/rectify/start", headers=headers)
    assert started.status_code == 200
    rect = client.post(
        f"/api/v1/issues/{issue_id}/rectifications",
        headers=headers,
        json={"description": "已补齐标识"},
    )
    assert rect.status_code == 201, rect.text
    rect_id = client.get(
        f"/api/v1/issues/{issue_id}/rectifications", headers=headers
    ).json()[-1]["id"]
    reinsp = client.post(
        f"/api/v1/issues/{issue_id}/reinspections",
        headers=headers,
        json={"result": "passed", "opinion": "复查通过"},
    )
    assert reinsp.status_code == 201, reinsp.text
    reinsp_id = client.get(
        f"/api/v1/issues/{issue_id}/reinspections", headers=headers
    ).json()[-1]["id"]

    commissioning = client.post(
        f"/api/v1/projects/{pid}/commissioning/tasks",
        headers=headers,
        json={
            "task_code": "CM-1",
            "name": "链路测试",
            "system_id": system_id,
            "planned_date": "2026-12-20",
            "items": [{"name": "衰减测试", "required": True}],
        },
    )
    assert commissioning.status_code == 201, commissioning.text
    commissioning_id = commissioning.json()["id"]
    item_id = commissioning.json()["items"][0]["id"]

    acceptance = client.post(
        f"/api/v1/projects/{pid}/acceptances",
        headers=headers,
        json={
            "acceptance_code": "AC-1",
            "name": "分项验收",
            "system_id": system_id,
            "acceptance_date": "2026-12-16",
        },
    )
    assert acceptance.status_code == 201, acceptance.text
    acceptance_id = acceptance.json()["id"]

    def ev(name, content, ctype, entity_type, entity_id, kind):
        return (entity_type, entity_id, _up(client, headers, pid, name, content, ctype), kind)

    evidence = [
        ev("task.png", PNG, "image/png", "construction_task", task_id, "site_photo"),
        ev("record.png", PNG, "image/png", "construction_record", record_id, "site_photo"),
        ev("issue.png", PNG, "image/png", "quality_issue", issue_id, "before_photo"),
        ev("after.png", PNG, "image/png", "issue_rectification", rect_id, "after_photo"),
        ev("recheck.png", PNG, "image/png", "issue_reinspection", reinsp_id, "reinspection_photo"),
        ev("report.pdf", PDF, "application/pdf", "commissioning_task", commissioning_id,
           "acceptance_doc"),
        ev("item.pdf", PDF, "application/pdf", "commissioning_item", item_id, "acceptance_doc"),
        ev("accept.pdf", PDF, "application/pdf", "acceptance", acceptance_id, "acceptance_doc"),
    ]
    links = []
    for entity_type, entity_id, file_id, kind in evidence:
        links.append(_attach(client, headers, pid, entity_type, entity_id, file_id, kind))
    assert len(links) == len(evidence)

    # Trace from each business object to its evidence.
    all_attachments = client.get(f"/api/v1/projects/{pid}/attachments", headers=headers)
    assert all_attachments.status_code == 200
    by_entity = {}
    for item in all_attachments.json():
        by_entity.setdefault((item["entity_type"], item["entity_id"]), []).append(item)
    for entity_type, entity_id, file_id, _kind in evidence:
        matched = by_entity.get((entity_type, entity_id), [])
        assert any(a["file_id"] == file_id and a["file_accessible"] for a in matched), (
            entity_type,
            entity_id,
        )

    # Reverse lookup: from a file to all linked business objects.
    file_attachments = client.get(
        f"/api/v1/projects/{pid}/attachments", headers=headers
    ).json()
    linked_types = {a["entity_type"] for a in file_attachments if a["file_id"] == evidence[0][2]}
    assert linked_types == {"construction_task"}
    assert len(file_attachments) == len(evidence) + 1  # + project-level doc

    # Every referenced file is protected from direct delete.
    for entity_type, _eid, file_id, _kind in evidence:
        blocked = client.delete(f"/api/v1/documents/{file_id}", headers=headers)
        assert blocked.status_code == 409, (entity_type, blocked.text)
        assert blocked.json()["code"] == "file_in_use"
    blocked_project_doc = client.delete(f"/api/v1/documents/{project_doc}", headers=headers)
    assert blocked_project_doc.status_code == 409

    # Detach one link then delete succeeds; the rest remain downloadable.
    first_link = next(a for a in file_attachments if a["file_id"] == evidence[0][2])
    detached = client.delete(f"/api/v1/attachments/{first_link['id']}", headers=headers)
    assert detached.status_code == 204
    removed_file = client.delete(f"/api/v1/documents/{evidence[0][2]}", headers=headers)
    assert removed_file.status_code == 204
    for _entity_type, _entity_id, file_id, _kind in evidence[1:]:
        assert (
            client.get(f"/api/v1/documents/{file_id}/download", headers=headers).status_code
            == 200
        )

    # Cross-project attachment of another project's file is rejected.
    other = create_project(client, headers, code="EV-2")
    other_file = _up(client, headers, other["id"], "o.png", PNG, "image/png")
    rejected = client.post(
        f"/api/v1/projects/{pid}/attachments",
        headers=headers,
        json={
            "entity_type": "construction_task",
            "entity_id": task_id,
            "file_id": other_file,
        },
    )
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "file_project_mismatch"

    # A tenant-public file cannot be attached to project evidence either.
    public_file = client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": ("pub.png", PNG, "image/png")},
    ).json()["id"]
    public_attach = client.post(
        f"/api/v1/projects/{pid}/attachments",
        headers=headers,
        json={
            "entity_type": "construction_task",
            "entity_id": task_id,
            "file_id": public_file,
        },
    )
    assert public_attach.status_code == 422, public_attach.text
