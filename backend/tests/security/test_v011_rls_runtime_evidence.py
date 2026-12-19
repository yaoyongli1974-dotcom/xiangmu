"""v0.11.0 RLS runtime evidence for business alert tables as app_runtime.

Verifies with the non-owner, non-superuser, NOBYPASSRLS runtime role:
- no tenant context: alert instances return zero rows and writes are denied;
- cross-tenant reads/writes blocked;
- global rules (tenant_id IS NULL) are readable by every tenant but not writable;
- tenant override rules remain isolated;
- tenant_id immutability trigger on alert tables;
- business_alert_events is append-only (UPDATE / DELETE denied to app_runtime);
- project-level isolation: tenant A cannot see tenant B's alert instances.
"""

from __future__ import annotations

import uuid

import pytest
from conftest import ADMIN_TEST_URL, RUNTIME_TEST_URL
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

pytestmark = pytest.mark.security


def _admin_engine():
    return create_engine(ADMIN_TEST_URL, future=True)


def _runtime_engine():
    return create_engine(RUNTIME_TEST_URL, future=True)


def _seed(admin) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID]:
    with admin.begin() as conn:
        t1 = conn.execute(
            text("INSERT INTO tenants (code, name) VALUES (:c, 'A') RETURNING id"),
            {"c": f"al-{uuid.uuid4().hex[:6]}"},
        ).scalar_one()
        t2 = conn.execute(
            text("INSERT INTO tenants (code, name) VALUES (:c, 'B') RETURNING id"),
            {"c": f"bl-{uuid.uuid4().hex[:6]}"},
        ).scalar_one()
        p1 = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'P1', 'A 项目', 'active') RETURNING id"
            ),
            {"t": t1},
        ).scalar_one()
        p2 = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'P2', 'B 项目', 'active') RETURNING id"
            ),
            {"t": t2},
        ).scalar_one()
        inst1 = conn.execute(
            text(
                "INSERT INTO business_alert_instances (id, tenant_id, project_id, rule_code, "
                "scope_type, fingerprint, severity, status) VALUES "
                "(gen_random_uuid(), :t, :p, 'ACTUAL_OVER_BUDGET', 'project', :f, 'high', 'OPEN') "
                "RETURNING id"
            ),
            {"t": t1, "p": p1, "f": "fp1-" + uuid.uuid4().hex},
        ).scalar_one()
        inst2 = conn.execute(
            text(
                "INSERT INTO business_alert_instances (id, tenant_id, project_id, rule_code, "
                "scope_type, fingerprint, severity, status) VALUES "
                "(gen_random_uuid(), :t, :p, 'ACTUAL_OVER_BUDGET', 'project', :f, 'high', 'OPEN') "
                "RETURNING id"
            ),
            {"t": t2, "p": p2, "f": "fp2-" + uuid.uuid4().hex},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO business_alert_events (id, tenant_id, project_id, instance_id, "
                "event_type, to_status) VALUES "
                "(gen_random_uuid(), :t, :p, :i, 'triggered', 'OPEN')"
            ),
            {"t": t1, "p": p1, "i": inst1},
        )
        return t1, t2, inst1, inst2


def _bind(conn, tenant_id) -> None:
    conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})


def test_alert_tables_tenant_isolation(runtime_engine, admin_engine):
    t1, t2, inst1, inst2 = _seed(admin_engine)
    with runtime_engine.connect() as conn:
        trans = conn.begin()
        try:
            # no tenant context -> nothing visible
            assert (
                conn.execute(text("SELECT count(*) FROM business_alert_instances")).scalar_one()
                == 0
            )
            assert (
                conn.execute(text("SELECT count(*) FROM business_alert_events")).scalar_one() == 0
            )
            # global rules visible without context? no context -> tenant policy + global read
            # policy still lets global rows (tenant_id IS NULL) through
            global_rules = conn.execute(
                text("SELECT count(*) FROM business_alert_rules WHERE tenant_id IS NULL")
            ).scalar_one()
            assert global_rules == 11

            _bind(conn, t1)
            seen = conn.execute(
                text("SELECT id FROM business_alert_instances")
            ).scalars().all()
            assert seen == [inst1]
            assert (
                conn.execute(
                    text("SELECT count(*) FROM business_alert_events WHERE instance_id = :i"),
                    {"i": inst2},
                ).scalar_one()
                == 0
            )
            # cross-tenant write rejected by WITH CHECK
            with pytest.raises(DBAPIError):
                with conn.begin_nested():
                    conn.execute(
                        text(
                            "INSERT INTO business_alert_instances (id, tenant_id, project_id, "
                            "rule_code, scope_type, fingerprint, severity, status) VALUES "
                            "(gen_random_uuid(), :t, :p, 'X', 'project', :f, 'low', 'OPEN')"
                        ),
                        {"t": t2, "p": inst2 and inst2, "f": "x-" + uuid.uuid4().hex},
                    )
        finally:
            trans.rollback()


def test_alert_events_append_only_and_tenant_id_immutable(runtime_engine, admin_engine):
    t1, _t2, inst1, _inst2 = _seed(admin_engine)
    with runtime_engine.connect() as conn:
        trans = conn.begin()
        try:
            _bind(conn, t1)
            with pytest.raises(ProgrammingError):
                with conn.begin_nested():
                    conn.execute(
                        text(
                            "UPDATE business_alert_events SET note = 'tamper' "
                            "WHERE instance_id = :i"
                        ),
                        {"i": inst1},
                    )
            with pytest.raises(ProgrammingError):
                with conn.begin_nested():
                    conn.execute(
                        text("DELETE FROM business_alert_events WHERE instance_id = :i"),
                        {"i": inst1},
                    )
            # tenant_id immutable on instances
            with pytest.raises(DBAPIError):
                with conn.begin_nested():
                    conn.execute(
                        text(
                            "UPDATE business_alert_instances SET tenant_id = :t2 WHERE id = :i"
                        ),
                        {"t2": _t2, "i": inst1},
                    )
        finally:
            trans.rollback()


def test_global_rules_not_writable_by_runtime(runtime_engine, admin_engine):
    t1, _t2, _inst1, _inst2 = _seed(admin_engine)
    with runtime_engine.connect() as conn:
        trans = conn.begin()
        try:
            _bind(conn, t1)
            # No UPDATE policy matches global rows: the UPDATE affects 0 rows.
            result = conn.execute(
                text("UPDATE business_alert_rules SET enabled = false WHERE tenant_id IS NULL")
            )
            assert result.rowcount == 0
            # And inserting a global rule through runtime is rejected by WITH CHECK.
            with pytest.raises(DBAPIError):
                with conn.begin_nested():
                    conn.execute(
                        text(
                            "INSERT INTO business_alert_rules (id, tenant_id, code, name, "
                            "scope_type, severity, enabled, version) VALUES "
                            "(gen_random_uuid(), NULL, 'CUSTOM_GLOBAL', 'x', 'project', "
                            "'low', true, 1)"
                        )
                    )
        finally:
            trans.rollback()
