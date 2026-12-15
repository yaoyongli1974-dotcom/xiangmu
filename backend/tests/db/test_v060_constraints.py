"""v0.6.0 database constraints: commissioning + acceptance.

These assert that PostgreSQL itself protects the invariants of the new
professional loop — status/result consistency, failure-needs-issue, exactly one
acceptance target, project-scoped composite foreign keys, append-only history,
forced RLS and cross-tenant invisibility — independently of the service layer.
"""

from __future__ import annotations

import pytest
from helpers import set_tenant_context
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

pytestmark = pytest.mark.integration

NEW_TABLES = (
    "commissioning_tasks",
    "commissioning_items",
    "commissioning_history",
    "acceptances",
)


def _project(conn, tenant_id, code):
    return conn.execute(
        text(
            "INSERT INTO projects (tenant_id, code, name, status) "
            "VALUES (:t, :c, :c, 'active') RETURNING id"
        ),
        {"t": tenant_id, "c": code},
    ).scalar_one()


def _system(conn, tenant_id, project_id, code):
    return conn.execute(
        text(
            "INSERT INTO engineering_systems "
            "(tenant_id, project_id, code, name, path) "
            "VALUES (:t, :p, :c, :c, :c) RETURNING id"
        ),
        {"t": tenant_id, "p": project_id, "c": code},
    ).scalar_one()


def _point(conn, tenant_id, project_id, code):
    return conn.execute(
        text(
            "INSERT INTO location_points (tenant_id, project_id, code, name) "
            "VALUES (:t, :p, :c, :c) RETURNING id"
        ),
        {"t": tenant_id, "p": project_id, "c": code},
    ).scalar_one()


def _task(conn, tenant_id, project_id, code, **extra):
    cols = "tenant_id, project_id, task_code, name"
    vals = ":t, :p, :c, :c"
    params = {"t": tenant_id, "p": project_id, "c": code}
    for key, value in extra.items():
        cols += f", {key}"
        vals += f", :{key}"
        params[key] = value
    return conn.execute(
        text(f"INSERT INTO commissioning_tasks ({cols}) VALUES ({vals}) RETURNING id"),
        params,
    ).scalar_one()


def test_task_status_result_consistency_enforced(runtime_engine, tenant_a):
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = _project(conn, tenant_a["tenant_id"], "CT-CHK-P")

    # failed without a result is inconsistent.
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            _task(conn, tenant_a["tenant_id"], pid, "CT-BAD-1", status="failed")

    # a declared result that contradicts the status is rejected too.
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            _task(
                conn, tenant_a["tenant_id"], pid, "CT-BAD-2",
                status="passed", result="fail",
            )


def test_failure_result_requires_issue(runtime_engine, tenant_a):
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = _project(conn, tenant_a["tenant_id"], "CT-ISS-P")

    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            _task(
                conn, tenant_a["tenant_id"], pid, "CT-FAIL-NOISSUE",
                status="failed", result="fail",
            )


def test_check_item_result_vocabulary(runtime_engine, tenant_a):
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = _project(conn, tenant_a["tenant_id"], "CT-ITEM-P")
        tid = _task(conn, tenant_a["tenant_id"], pid, "CT-ITEM-T")

    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO commissioning_items "
                    "(tenant_id, project_id, task_id, seq, name, result) "
                    "VALUES (:t, :p, :tid, 1, 'item', 'maybe')"
                ),
                {"t": tenant_a["tenant_id"], "p": pid, "tid": tid},
            )

    # duplicate seq within one task is rejected
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        conn.execute(
            text(
                "INSERT INTO commissioning_items "
                "(tenant_id, project_id, task_id, seq, name, result) "
                "VALUES (:t, :p, :tid, 1, 'first', 'pass')"
            ),
            {"t": tenant_a["tenant_id"], "p": pid, "tid": tid},
        )
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO commissioning_items "
                    "(tenant_id, project_id, task_id, seq, name, result) "
                    "VALUES (:t, :p, :tid, 1, 'second', 'pass')"
                ),
                {"t": tenant_a["tenant_id"], "p": pid, "tid": tid},
            )


def test_acceptance_requires_exactly_one_target(runtime_engine, tenant_a):
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = _project(conn, tenant_a["tenant_id"], "ACC-CHK-P")
        sid = _system(conn, tenant_a["tenant_id"], pid, "SYS-ACC")
        ptid = _point(conn, tenant_a["tenant_id"], pid, "PT-ACC")

    # no target at all
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO acceptances "
                    "(tenant_id, project_id, acceptance_code, name) "
                    "VALUES (:t, :p, 'AC-0', 'none')"
                ),
                {"t": tenant_a["tenant_id"], "p": pid},
            )

    # two targets at once
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO acceptances "
                    "(tenant_id, project_id, acceptance_code, name, "
                    " system_id, point_id) "
                    "VALUES (:t, :p, 'AC-1', 'two', :s, :pt)"
                ),
                {"t": tenant_a["tenant_id"], "p": pid, "s": sid, "pt": ptid},
            )

    # exactly one target is accepted
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        conn.execute(
            text(
                "INSERT INTO acceptances "
                "(tenant_id, project_id, acceptance_code, name, system_id) "
                "VALUES (:t, :p, 'AC-2', 'one', :s)"
            ),
            {"t": tenant_a["tenant_id"], "p": pid, "s": sid},
        )


def test_acceptance_status_timestamps_enforced(runtime_engine, tenant_a):
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = _project(conn, tenant_a["tenant_id"], "ACC-TS-P")
        sid = _system(conn, tenant_a["tenant_id"], pid, "SYS-TS")

    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO acceptances "
                    "(tenant_id, project_id, acceptance_code, name, system_id, "
                    " status) VALUES (:t, :p, 'AC-TS', 'x', :s, 'submitted')"
                ),
                {"t": tenant_a["tenant_id"], "p": pid, "s": sid},
            )


def test_cross_project_commissioning_link_rejected(runtime_engine, tenant_a):
    """A task may only reference objects that share its project + tenant."""
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid_a = _project(conn, tenant_a["tenant_id"], "CT-XA")
        pid_b = _project(conn, tenant_a["tenant_id"], "CT-XB")
        foreign_point = _point(conn, tenant_a["tenant_id"], pid_b, "PT-XB")

    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO commissioning_tasks "
                    "(tenant_id, project_id, task_code, name, point_id) "
                    "VALUES (:t, :p, 'CT-X', 'cross', :pt)"
                ),
                {"t": tenant_a["tenant_id"], "p": pid_a, "pt": foreign_point},
            )

    # same for acceptances
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO acceptances "
                    "(tenant_id, project_id, acceptance_code, name, point_id) "
                    "VALUES (:t, :p, 'AC-X', 'cross', :pt)"
                ),
                {"t": tenant_a["tenant_id"], "p": pid_a, "pt": foreign_point},
            )


def test_commissioning_history_is_append_only(runtime_engine, tenant_a):
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = _project(conn, tenant_a["tenant_id"], "CT-HIST-P")
        tid = _task(conn, tenant_a["tenant_id"], pid, "CT-HIST-T")
        conn.execute(
            text(
                "INSERT INTO commissioning_history "
                "(tenant_id, project_id, task_id, from_status, to_status) "
                "VALUES (:t, :p, :tid, 'planned', 'passed')"
            ),
            {"t": tenant_a["tenant_id"], "p": pid, "tid": tid},
        )
        history_id = conn.execute(
            text(
                "SELECT id FROM commissioning_history WHERE task_id = :tid"
            ),
            {"tid": tid},
        ).scalar_one()

    # app_runtime may read and insert, but never update or delete history.
    with pytest.raises((DBAPIError, IntegrityError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "UPDATE commissioning_history SET to_status = 'failed' "
                    "WHERE id = :id"
                ),
                {"id": history_id},
            )
    with pytest.raises((DBAPIError, IntegrityError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text("DELETE FROM commissioning_history WHERE id = :id"),
                {"id": history_id},
            )


def test_new_tables_have_forced_rls(admin_engine, tenant_a):
    with admin_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relname = ANY(:tables)"
            ),
            {"tables": list(NEW_TABLES)},
        ).all()
        assert len(rows) == len(NEW_TABLES)
        for name, rls, force in rows:
            assert rls, f"{name} must ENABLE row level security"
            assert force, f"{name} must FORCE row level security"

        policies = conn.execute(
            text(
                "SELECT DISTINCT tablename FROM pg_policies "
                "WHERE schemaname = 'public' AND tablename = ANY(:tables)"
            ),
            {"tables": list(NEW_TABLES)},
        ).all()
        assert {row[0] for row in policies} == set(NEW_TABLES)


def test_cross_tenant_rows_are_invisible(runtime_engine, tenant_a, tenant_b):
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid = _project(conn, tenant_a["tenant_id"], "CT-RLS-A")
        _task(conn, tenant_a["tenant_id"], pid, "CT-RLS-T")
        sid = _system(conn, tenant_a["tenant_id"], pid, "SYS-RLS")
        conn.execute(
            text(
                "INSERT INTO acceptances "
                "(tenant_id, project_id, acceptance_code, name, system_id) "
                "VALUES (:t, :p, 'AC-RLS', 'hidden', :s)"
            ),
            {"t": tenant_a["tenant_id"], "p": pid, "s": sid},
        )

    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_b["tenant_id"])
        assert (
            conn.execute(
                text("SELECT count(*) FROM commissioning_tasks")
            ).scalar_one()
            == 0
        )
        assert (
            conn.execute(text("SELECT count(*) FROM acceptances")).scalar_one() == 0
        )
    # a cross-tenant reference is impossible at the FK level too: the id is
    # read under tenant A (where RLS exposes it) and then used under tenant B.
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        foreign_system = conn.execute(
            text("SELECT id FROM engineering_systems LIMIT 1")
        ).scalar_one()
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_b["tenant_id"])
        pid_b = _project(conn, tenant_b["tenant_id"], "CT-RLS-B")
        with pytest.raises((IntegrityError, DBAPIError)):
            conn.execute(
                text(
                    "INSERT INTO acceptances "
                    "(tenant_id, project_id, acceptance_code, name, system_id) "
                    "VALUES (:t, :p, 'AC-XT', 'cross', :s)"
                ),
                {"t": tenant_b["tenant_id"], "p": pid_b, "s": foreign_system},
            )


def test_issue_object_links_reject_cross_project(runtime_engine, tenant_a):
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tenant_a["tenant_id"])
        pid_a = _project(conn, tenant_a["tenant_id"], "ISS-XA")
        pid_b = _project(conn, tenant_a["tenant_id"], "ISS-XB")
        foreign_point = _point(conn, tenant_a["tenant_id"], pid_b, "PT-IXB")

    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tenant_a["tenant_id"])
            conn.execute(
                text(
                    "INSERT INTO project_issues "
                    "(tenant_id, project_id, code, title, point_id) "
                    "VALUES (:t, :p, 'QI-X', 'cross', :pt)"
                ),
                {"t": tenant_a["tenant_id"], "p": pid_a, "pt": foreign_point},
            )
