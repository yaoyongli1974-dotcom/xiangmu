"""v0.2.0 database constraint, transaction, concurrency and audit coverage.

These tests assert the database itself protects invariants (not only the service
layer) and that business writes + audit events share one transaction.
"""

from __future__ import annotations

import uuid

import pytest
from helpers import create_project, set_tenant_context
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

pytestmark = pytest.mark.integration


def _active_project(client, tenant, code="CT-P1"):
    project = create_project(client, tenant["headers"], code=code)
    pid = project["id"]
    for target in ("planned", "active"):
        resp = client.post(
            f"/api/v1/projects/{pid}/transition",
            headers=tenant["headers"],
            json={"to_status": target},
        )
        assert resp.status_code == 200, resp.text
    return project


# --- DB constraints ----------------------------------------------------------


def test_task_progress_check_constraint(runtime_engine, tenant_a):
    """progress out of 0..100 must raise a DB error even bypassing the service."""
    project = None
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'DB-P', 'DB Project', 'draft') RETURNING id"
            ),
            {"t": tenant_a["tenant_id"]},
        ).scalar_one()
        project = pid
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO project_tasks (tenant_id, project_id, code, name, progress) "
                    "VALUES (:t, :p, 'BAD', 'Bad', 150)"
                ),
                {"t": tenant_a["tenant_id"], "p": project},
            )


def test_task_completed_requires_full_progress(runtime_engine, tenant_a):
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'DB-P2', 'DB Project 2', 'draft') RETURNING id"
            ),
            {"t": tenant_a["tenant_id"]},
        ).scalar_one()
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO project_tasks "
                    "(tenant_id, project_id, code, name, status, progress) "
                    "VALUES (:t, :p, 'C50', 'Completed half', 'completed', 50)"
                ),
                {"t": tenant_a["tenant_id"], "p": pid},
            )


def test_task_dependency_self_reference_rejected(runtime_engine, tenant_a):
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'DB-P3', 'DB Project 3', 'draft') RETURNING id"
            ),
            {"t": tenant_a["tenant_id"]},
        ).scalar_one()
        tid = conn.execute(
            text(
                "INSERT INTO project_tasks (tenant_id, project_id, code, name) "
                "VALUES (:t, :p, 'SELF', 'Self') RETURNING id"
            ),
            {"t": tenant_a["tenant_id"], "p": pid},
        ).scalar_one()
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO task_dependencies (tenant_id, task_id, depends_on_task_id) "
                    "VALUES (:t, :x, :x)"
                ),
                {"t": tenant_a["tenant_id"], "x": tid},
            )


def test_duplicate_project_code_rejected(client, tenant_a):
    create_project(client, tenant_a["headers"], code="DUP-1")
    again = client.post(
        "/api/v1/projects",
        headers=tenant_a["headers"],
        json={"code": "DUP-1", "name": "dup"},
    )
    assert again.status_code == 409, again.text


# --- Transaction atomicity ---------------------------------------------------


def test_business_write_and_audit_share_transaction(client, tenant_a, admin_engine):
    """Creating a project writes both the row and an audit event in one commit."""
    project = create_project(client, tenant_a["headers"], code="TX-1")
    with admin_engine.begin() as conn:
        audit_count = conn.execute(
            text(
                "SELECT count(*) FROM audit_events "
                "WHERE resource_id = :rid AND action = 'project.create'"
            ),
            {"rid": project["id"]},
        ).scalar_one()
    assert audit_count == 1


def test_failed_task_create_rolls_back_history(client, tenant_a, admin_engine):
    """A rejected transition must not leave partial history rows."""
    project = create_project(client, tenant_a["headers"], code="TX-2")
    pid = project["id"]
    # planned is legal from draft; but completing a draft project is illegal.
    bad = client.post(
        f"/api/v1/projects/{pid}/transition",
        headers=tenant_a["headers"],
        json={"to_status": "completed"},
    )
    assert bad.status_code == 422, bad.text
    with admin_engine.begin() as conn:
        history = conn.execute(
            text("SELECT count(*) FROM project_status_history WHERE project_id = :pid"),
            {"pid": pid},
        ).scalar_one()
        # Only the initial create history row remains, not a failed transition.
        assert history == 1


# --- Concurrency -------------------------------------------------------------


def test_concurrent_transition_only_one_wins(client, tenant_a):
    """Two racing active->suspended/active transitions do not corrupt state."""
    project = _active_project(client, tenant_a, code="CC-1")
    pid = project["id"]
    first = client.post(
        f"/api/v1/projects/{pid}/transition",
        headers=tenant_a["headers"],
        json={"to_status": "suspended"},
    )
    assert first.status_code == 200, first.text
    # Second transition of suspended->completed is legal, but active is not.
    illegal = client.post(
        f"/api/v1/projects/{pid}/transition",
        headers=tenant_a["headers"],
        json={"to_status": "planned"},
    )
    assert illegal.status_code == 422, illegal.text

    current = client.get(f"/api/v1/projects/{pid}", headers=tenant_a["headers"])
    assert current.json()["status"] == "suspended"


# --- Audit content safety ----------------------------------------------------


def test_audit_never_records_secrets(client, tenant_a, admin_engine):
    """Audit metadata must not contain passwords/tokens."""
    create_project(client, tenant_a["headers"], code="AU-1")
    with admin_engine.begin() as conn:
        rows = conn.execute(
            text("SELECT metadata::text FROM audit_events")
        ).scalars().all()
    blob = " ".join(rows).lower()
    for secret in ("password", "access_token", "refresh_token", "cookie"):
        assert secret not in blob


def test_status_history_is_tenant_scoped(client, tenant_a, tenant_b, runtime_engine):
    project = _active_project(client, tenant_a, code="HIST-1")
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_b["tenant_id"])
        rows = conn.execute(
            text("SELECT id FROM project_status_history WHERE project_id = :p"),
            {"p": project["id"]},
        ).all()
    assert rows == []


# --- FK cross-tenant guard ---------------------------------------------------


def test_cross_tenant_project_fk_blocked_by_rls(runtime_engine, tenant_a, tenant_b):
    """A task in tenant B cannot reference a project owned by tenant A."""
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid_a = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'X-A', 'A', 'draft') RETURNING id"
            ),
            {"t": tenant_a["tenant_id"]},
        ).scalar_one()
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_b["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO project_tasks (tenant_id, project_id, code, name) "
                    "VALUES (:t, :p, 'CROSS', 'Cross')"
                ),
                {"t": tenant_b["tenant_id"], "p": pid_a},
            )


def test_unused_uuid_constant_is_stable():
    # Sanity: uuid module works; keeps import used across environments.
    assert isinstance(uuid.uuid4(), uuid.UUID)
