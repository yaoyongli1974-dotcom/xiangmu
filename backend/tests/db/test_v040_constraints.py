"""v0.4.0 database constraints: composite FKs, unique codes, RLS on new tables.

These assert the *database* protects the cross-project / cross-tenant / unique
invariants behind the construction-execution & quality-loop model, independent of
the service layer.
"""

from __future__ import annotations

import uuid

import pytest
from helpers import set_tenant_context
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

pytestmark = pytest.mark.integration


def _project(conn, tenant_id, code):
    return conn.execute(
        text(
            "INSERT INTO projects (tenant_id, code, name, status) "
            "VALUES (:t, :c, :c, 'active') RETURNING id"
        ),
        {"t": tenant_id, "c": code},
    ).scalar_one()


def _task(conn, tenant_id, project_id, code):
    return conn.execute(
        text(
            "INSERT INTO project_tasks (tenant_id, project_id, code, name) "
            "VALUES (:t, :p, :c, :c) RETURNING id"
        ),
        {"t": tenant_id, "p": project_id, "c": code},
    ).scalar_one()


def test_construction_record_code_unique_per_project(runtime_engine, tenant_a):
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = _project(conn, tenant_a["tenant_id"], "CR-UQ-P")
        conn.execute(
            text(
                "INSERT INTO construction_records "
                "(tenant_id, project_id, record_code, content) "
                "VALUES (:t, :p, 'RC-1', 'first')"
            ),
            {"t": tenant_a["tenant_id"], "p": pid},
        )
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO construction_records "
                    "(tenant_id, project_id, record_code, content) "
                    "VALUES (:t, :p, 'RC-1', 'dup')"
                ),
                {"t": tenant_a["tenant_id"], "p": pid},
            )


def test_construction_record_status_check_rejects_unknown(runtime_engine, tenant_a):
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = _project(conn, tenant_a["tenant_id"], "CR-ST-P")
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO construction_records "
                    "(tenant_id, project_id, record_code, content, status) "
                    "VALUES (:t, :p, 'RC-X', 'x', 'nonsense')"
                ),
                {"t": tenant_a["tenant_id"], "p": pid},
            )


def test_construction_record_accepts_draft_status(runtime_engine, tenant_a):
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = _project(conn, tenant_a["tenant_id"], "CR-DR-P")
        conn.execute(
            text(
                "INSERT INTO construction_records "
                "(tenant_id, project_id, record_code, content, status) "
                "VALUES (:t, :p, 'RC-D', 'x', 'draft')"
            ),
            {"t": tenant_a["tenant_id"], "p": pid},
        )


def test_task_cross_project_system_fk_rejected(runtime_engine, tenant_a):
    """A task cannot reference an engineering system from another project."""
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid1 = _project(conn, tenant_a["tenant_id"], "X-P1")
        pid2 = _project(conn, tenant_a["tenant_id"], "X-P2")
        system_id = conn.execute(
            text(
                "INSERT INTO engineering_systems "
                "(tenant_id, project_id, code, name, path) "
                "VALUES (:t, :p, 'SYS', 'System', 'SYS') RETURNING id"
            ),
            {"t": tenant_a["tenant_id"], "p": pid2},
        ).scalar_one()
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO project_tasks "
                    "(tenant_id, project_id, code, name, system_id) "
                    "VALUES (:t, :p, 'T-X', 'Task', :s)"
                ),
                {"t": tenant_a["tenant_id"], "p": pid1, "s": system_id},
            )


def test_issue_cross_project_record_fk_rejected(runtime_engine, tenant_a):
    """A quality issue cannot reference a construction record of another project."""
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid1 = _project(conn, tenant_a["tenant_id"], "I-P1")
        pid2 = _project(conn, tenant_a["tenant_id"], "I-P2")
        rec_id = conn.execute(
            text(
                "INSERT INTO construction_records "
                "(tenant_id, project_id, record_code, content) "
                "VALUES (:t, :p, 'RC-I', 'x') RETURNING id"
            ),
            {"t": tenant_a["tenant_id"], "p": pid2},
        ).scalar_one()
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO project_issues "
                    "(tenant_id, project_id, code, title, construction_record_id) "
                    "VALUES (:t, :p, 'ISS-X', 'Issue', :r)"
                ),
                {"t": tenant_a["tenant_id"], "p": pid1, "r": rec_id},
            )


def test_issue_rectification_cross_project_rejected(runtime_engine, tenant_a):
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid1 = _project(conn, tenant_a["tenant_id"], "Q-P1")
        pid2 = _project(conn, tenant_a["tenant_id"], "Q-P2")
        issue_id = conn.execute(
            text(
                "INSERT INTO project_issues (tenant_id, project_id, code, title) "
                "VALUES (:t, :p, 'ISS-Q', 'Issue') RETURNING id"
            ),
            {"t": tenant_a["tenant_id"], "p": pid1},
        ).scalar_one()
    with pytest.raises((IntegrityError, DBAPIError)):
        # Issue belongs to pid1 but the rectification claims pid2.
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO issue_rectifications "
                    "(tenant_id, project_id, issue_id, seq, description) "
                    "VALUES (:t, :p, :i, 1, 'fix')"
                ),
                {"t": tenant_a["tenant_id"], "p": pid2, "i": issue_id},
            )


def test_entity_attachment_cross_tenant_file_rejected(runtime_engine, tenant_a, tenant_b):
    """Attachment cannot point at another tenant's file."""
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = _project(conn, tenant_a["tenant_id"], "A-P")
    # Insert a file owned by tenant B.
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_b["tenant_id"])
        file_id = conn.execute(
            text(
                "INSERT INTO file_objects "
                "(tenant_id, uploaded_by, original_name, stored_key, content_type, "
                "size_bytes, sha256) "
                "VALUES (:t, :u, 'f.jpg', :k, 'image/jpeg', 10, :h) RETURNING id"
            ),
            {
                "t": tenant_b["tenant_id"],
                "u": tenant_b["user_id"],
                "k": f"k-{uuid.uuid4()}",
                "h": "0" * 64,
            },
        ).scalar_one()
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO entity_attachments "
                    "(tenant_id, project_id, entity_type, entity_id, file_id, evidence_kind) "
                    "VALUES (:t, :p, 'quality_issue', :e, :f, 'site_photo')"
                ),
                {
                    "t": tenant_a["tenant_id"],
                    "p": pid,
                    "e": uuid.uuid4(),
                    "f": file_id,
                },
            )


def test_entity_attachment_bad_entity_type_rejected(runtime_engine, tenant_a):
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = _project(conn, tenant_a["tenant_id"], "AT-P")
        file_id = conn.execute(
            text(
                "INSERT INTO file_objects "
                "(tenant_id, uploaded_by, original_name, stored_key, content_type, "
                "size_bytes, sha256) "
                "VALUES (:t, :u, 'f.jpg', :k, 'image/jpeg', 10, :h) RETURNING id"
            ),
            {
                "t": tenant_a["tenant_id"],
                "u": tenant_a["user_id"],
                "k": f"k-{uuid.uuid4()}",
                "h": "0" * 64,
            },
        ).scalar_one()
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO entity_attachments "
                    "(tenant_id, project_id, entity_type, entity_id, file_id) "
                    "VALUES (:t, :p, 'bogus_type', :e, :f)"
                ),
                {"t": tenant_a["tenant_id"], "p": pid, "e": uuid.uuid4(), "f": file_id},
            )


def test_issue_rectifications_append_only(runtime_engine, tenant_a):
    """app_runtime cannot UPDATE/DELETE append-only rectification history."""
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = _project(conn, tenant_a["tenant_id"], "RO-P")
        issue_id = conn.execute(
            text(
                "INSERT INTO project_issues (tenant_id, project_id, code, title) "
                "VALUES (:t, :p, 'ISS-RO', 'Issue') RETURNING id"
            ),
            {"t": tenant_a["tenant_id"], "p": pid},
        ).scalar_one()
        rid = conn.execute(
            text(
                "INSERT INTO issue_rectifications "
                "(tenant_id, project_id, issue_id, seq, description) "
                "VALUES (:t, :p, :i, 1, 'fix') RETURNING id"
            ),
            {"t": tenant_a["tenant_id"], "p": pid, "i": issue_id},
        ).scalar_one()
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text("UPDATE issue_rectifications SET description = 'x' WHERE id = :r"),
                {"r": rid},
            )
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(text("DELETE FROM issue_rectifications WHERE id = :r"), {"r": rid})
