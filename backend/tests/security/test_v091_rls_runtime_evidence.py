"""v0.9.1 Phase 4: real runtime-role RLS evidence for the v0.9.0 business tables.

Every check below runs through the *application runtime role* ``app_runtime``
(``RUNTIME_TEST_URL``), which is non-superuser, has no BYPASSRLS and does not own
any table.  Migration/admin roles are never used for these assertions.

Each executed check is appended to a machine-readable evidence file so that
``docs/releases/v0.9.1/RLS_RUNTIME_EVIDENCE.md`` is rendered from real database
output instead of prose:

    docs/releases/v0.9.1/evidence/rls-runtime-evidence.json
"""

from __future__ import annotations

import json
import uuid
from datetime import date
from pathlib import Path

import pytest
from helpers import RUNTIME_TEST_URL, create_project, set_tenant_context
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.security

REPO_ROOT = Path(__file__).resolve().parents[3]
EVIDENCE_PATH = (
    REPO_ROOT / "docs" / "releases" / "v0.9.1" / "evidence" / "rls-runtime-evidence.json"
)

BUSINESS_TABLES = (
    "contracts",
    "contract_versions",
    "contract_changes",
    "payment_plans",
    "payment_receipts",
    "cost_categories",
    "project_cost_records",
    "cost_record_history",
)
APPEND_ONLY_TABLES = ("contract_versions", "cost_record_history")

EVIDENCE: list[dict[str, object]] = []


@pytest.fixture(scope="module", autouse=True)
def _collect_evidence():
    """Flush collected evidence to disk, even when a check fails mid-run."""

    EVIDENCE.clear()
    yield
    EVIDENCE_PATH.parent.mkdir(parents=True, exist_ok=True)
    rows = sorted(EVIDENCE, key=lambda row: (str(row["table"]), str(row["check"])))
    EVIDENCE_PATH.write_text(
        json.dumps({"rows": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _record(
    table: str,
    check: str,
    sql: str,
    expected: str,
    actual: str,
    *,
    passed: bool = True,
) -> None:
    EVIDENCE.append(
        {
            "table": table,
            "check": check,
            "sql": " ".join(sql.split()),
            "expected": expected,
            "actual": actual,
            "result": "PASS" if passed else "FAIL",
            "role": "app_runtime",
        }
    )


def _sqlstate(exc: DBAPIError) -> str | None:
    return getattr(exc.orig, "sqlstate", None)


def _ctx(connection, tenant_id) -> None:
    set_tenant_context(connection, tenant_id)


def _seed(client, headers, prefix: str) -> dict[str, str]:
    """Create one full business chain (contract/change/plan/receipt/cost) via the API."""

    project = create_project(client, headers, code=f"{prefix}-PRJ", name=f"RLS {prefix}")
    for target in ("planned", "active"):
        resp = client.post(
            f"/api/v1/projects/{project['id']}/transition",
            headers=headers,
            json={"to_status": target},
        )
        assert resp.status_code == 200, resp.text

    contract = client.post(
        f"/api/v1/projects/{project['id']}/contracts",
        headers=headers,
        json={
            "contract_no": f"{prefix}-HT",
            "contract_name": f"合同 {prefix}",
            "contract_type": "construction",
            "counterparty_name": "相对方",
            "signed_at": date.today().isoformat(),
            "original_amount": "100000.00",
        },
    )
    assert contract.status_code == 201, contract.text
    contract_id = contract.json()["id"]
    submitted = client.post(f"/api/v1/contracts/{contract_id}/submit", headers=headers)
    assert submitted.status_code == 200
    assert (
        client.post(
            f"/api/v1/contracts/{contract_id}/review", headers=headers, json={"approve": True}
        ).status_code
        == 200
    )

    change = client.post(
        f"/api/v1/contracts/{contract_id}/changes",
        headers=headers,
        json={"change_reason": "增项", "amount_delta": "10000.00"},
    )
    assert change.status_code == 201, change.text
    change_id = change.json()["id"]
    change_submit = client.post(f"/api/v1/contract-changes/{change_id}/submit", headers=headers)
    assert change_submit.status_code == 200
    assert (
        client.post(
            f"/api/v1/contract-changes/{change_id}/review", headers=headers, json={"approve": True}
        ).status_code
        == 200
    )

    plan = client.post(
        f"/api/v1/contracts/{contract_id}/payment-plans",
        headers=headers,
        json={
            "installment_name": "进度款",
            "planned_amount": "40000.00",
            "planned_date": date.today().isoformat(),
        },
    )
    assert plan.status_code == 201, plan.text
    receipt = client.post(
        f"/api/v1/contracts/{contract_id}/receipts",
        headers=headers,
        json={
            "receipt_no": f"{prefix}-SK",
            "received_amount": "10000.00",
            "received_at": date.today().isoformat(),
        },
    )
    assert receipt.status_code == 201, receipt.text

    categories = client.get("/api/v1/cost-categories", headers=headers).json()
    labor = next(item for item in categories if item["code"] == "LABOR")
    record = client.post(
        f"/api/v1/projects/{project['id']}/cost-records",
        headers=headers,
        json={
            "cost_category_id": labor["id"],
            "cost_name": "人工成本",
            "amount": "3000.00",
            "occurred_at": date.today().isoformat(),
        },
    )
    assert record.status_code == 201, record.text
    record_id = record.json()["id"]
    cost_submit = client.post(f"/api/v1/cost-records/{record_id}/submit", headers=headers)
    assert cost_submit.status_code == 200
    cost_confirm = client.post(f"/api/v1/cost-records/{record_id}/confirm", headers=headers)
    assert cost_confirm.status_code == 200

    return {
        "project_id": project["id"],
        "contract_id": contract_id,
        "change_id": change_id,
        "plan_id": plan.json()["id"],
        "receipt_id": receipt.json()["id"],
        "category_id": labor["id"],
        "record_id": record_id,
    }


@pytest.fixture
def seeded(client, tenant_a, tenant_b):
    """Both tenants own a full business chain, so cross-tenant checks are meaningful."""

    return {
        "a": _seed(client, tenant_a["headers"], "RA"),
        "b": _seed(client, tenant_b["headers"], "RB"),
        "tenant_a": tenant_a,
        "tenant_b": tenant_b,
    }


def test_runtime_role_identity_and_database_rls_mode(runtime_engine):
    with runtime_engine.connect() as connection:
        identity = connection.execute(
            text(
                "SELECT current_user, session_user, current_setting('is_superuser'), "
                "rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            )
        ).one()
        row_security = connection.execute(text("SHOW row_security")).scalar_one()
        server = connection.execute(text("SELECT version()")).scalar_one()

    assert identity[0] == "app_runtime", identity
    assert identity[1] == "app_runtime", identity
    assert identity[2] == "off", identity
    assert identity[3] is False, identity
    assert identity[4] is False, identity
    assert row_security == "on", row_security

    EVIDENCE.append(
        {
            "table": "(session)",
            "check": "runtime role identity",
            "sql": "SELECT current_user, session_user, current_setting('is_superuser'), "
            "rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user",
            "expected": "current_user=session_user=app_runtime, superuser=false, bypassrls=false",
            "actual": (
                f"current_user={identity[0]}, session_user={identity[1]}, "
                f"is_superuser={identity[2]}, rolsuper={identity[3]}, rolbypassrls={identity[4]}"
            ),
            "result": "PASS",
            "role": "app_runtime",
        }
    )
    EVIDENCE.append(
        {
            "table": "(session)",
            "check": "row_security session GUC",
            "sql": "SHOW row_security",
            "expected": "on",
            "actual": row_security,
            "result": "PASS" if row_security == "on" else "FAIL",
            "role": "app_runtime",
        }
    )
    EVIDENCE.append(
        {
            "table": "(session)",
            "check": "PostgreSQL server version",
            "sql": "SELECT version()",
            "expected": "PostgreSQL 17.x",
            "actual": server,
            "result": "PASS" if str(server).startswith("PostgreSQL 17") else "FAIL",
            "role": "app_runtime",
        }
    )


def test_new_business_tables_have_rls_enabled_forced_with_tenant_policy(runtime_engine):
    with runtime_engine.connect() as connection:
        for table in BUSINESS_TABLES:
            flags = connection.execute(
                text(
                    "SELECT relrowsecurity, relforcerowsecurity, pg_get_userbyid(relowner) "
                    "FROM pg_class WHERE relname = :table"
                ),
                {"table": table},
            ).one()
            policy = connection.execute(
                text(
                    "SELECT policyname, cmd, qual, with_check FROM pg_policies "
                    "WHERE tablename = :table ORDER BY policyname"
                ),
                {"table": table},
            ).all()
            trigger = connection.execute(
                text(
                    "SELECT tgname, pg_get_triggerdef(oid) FROM pg_trigger "
                    "WHERE tgrelid = CAST(:table AS regclass) AND NOT tgisinternal"
                ),
                {"table": table},
            ).all()

            assert flags[0] is True, table
            assert flags[1] is True, table
            assert flags[2] != "app_runtime", table
            names = [row[0] for row in policy]
            assert names == [f"p_{table}_tenant_isolation"], (table, names)
            assert "app_current_tenant()" in (policy[0][2] or ""), table
            assert "app_current_tenant()" in (policy[0][3] or ""), table
            assert any("forbid_tenant_id_change" in (row[1] or "") for row in trigger), table

            _record(
                table,
                "RLS enabled + forced, non-owner table owner",
                "SELECT relrowsecurity, relforcerowsecurity, pg_get_userbyid(relowner) "
                "FROM pg_class WHERE relname = :table",
                "relrowsecurity=true, relforcerowsecurity=true, owner != app_runtime",
                f"enabled={flags[0]}, forced={flags[1]}, owner={flags[2]}",
            )
            _record(
                table,
                "tenant isolation policy present (USING + WITH CHECK)",
                "SELECT policyname, cmd, qual, with_check FROM pg_policies "
                "WHERE tablename = :table",
                f"p_{table}_tenant_isolation using tenant_id = app_current_tenant()",
                f"policy={policy[0][0]}, cmd={policy[0][1]}, using={policy[0][2]}, "
                f"with_check={policy[0][3]}",
            )
            _record(
                table,
                "tenant_id immutability trigger",
                "SELECT tgname, pg_get_triggerdef(oid) FROM pg_trigger "
                "WHERE tgrelid = CAST(:table AS regclass)",
                "BEFORE UPDATE trigger executing forbid_tenant_id_change()",
                "; ".join(row[0] for row in trigger),
            )


def test_runtime_role_privilege_matrix_on_new_tables(runtime_engine):
    with runtime_engine.connect() as connection:
        for table in BUSINESS_TABLES:
            grants = connection.execute(
                text(
                    "SELECT privilege_type FROM information_schema.role_table_grants "
                    "WHERE table_name = :table AND grantee = 'app_runtime' ORDER BY privilege_type"
                ),
                {"table": table},
            ).all()
            privileges = [row[0] for row in grants]
            append_only = table in APPEND_ONLY_TABLES
            if append_only:
                assert privileges == ["INSERT", "SELECT"], (table, privileges)
            else:
                assert "TRUNCATE" not in privileges, (table, privileges)
                assert set(privileges) == {"DELETE", "INSERT", "SELECT", "UPDATE"}, (
                    table,
                    privileges,
                )
            # UPDATE/DELETE are expected on business tables (RLS limits which rows they can
            # reach); history tables are append-only and TRUNCATE is never granted.
            denied = ("UPDATE", "DELETE", "TRUNCATE") if append_only else ("TRUNCATE",)
            for stmt in denied:
                probe = text(
                    "SELECT has_table_privilege("
                    f"'app_runtime', CAST(:table AS regclass), '{stmt}')"
                )
                assert not connection.execute(probe, {"table": table}).scalar_one(), (table, stmt)

            _record(
                table,
                "app_runtime table privileges",
                "SELECT privilege_type FROM information_schema.role_table_grants "
                "WHERE table_name = :table AND grantee = 'app_runtime'",
                "append-only tables: SELECT,INSERT only; business tables: no TRUNCATE",
                ", ".join(privileges) or "(none)",
            )


def test_tenant_a_reads_only_its_own_rows_in_each_new_table(seeded, runtime_engine):
    tenant_a = seeded["tenant_a"]["tenant_id"]
    tenant_b = seeded["tenant_b"]["tenant_id"]

    with runtime_engine.connect() as connection:
        _ctx(connection, tenant_a)
        for table in BUSINESS_TABLES:
            own_sql = f"SELECT count(*) FROM {table}"
            own = connection.execute(text(own_sql)).scalar_one()
            other_sql = f"SELECT count(*) FROM {table} WHERE tenant_id = :other"
            other = connection.execute(text(other_sql), {"other": tenant_b}).scalar_one()
            assert own >= 1, table
            assert other == 0, (table, other)
            _record(
                table,
                "tenant A reads only its own rows",
                own_sql,
                ">= 1 own rows and 0 rows of tenant B",
                f"own_rows={own}, other_tenant_rows_visible={other}",
            )

        # Cross-check through the admin-owned connection that the other tenant really has rows.
    with runtime_engine.connect() as connection:
        _ctx(connection, tenant_b)
        for table in BUSINESS_TABLES:
            count = connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            assert count >= 1, table
            _record(
                table,
                "tenant B context reads its own rows",
                f"SELECT count(*) FROM {table}",
                ">= 1 rows under tenant B context",
                f"own_rows={count}",
            )


def test_cross_tenant_update_and_delete_affect_zero_rows(seeded, runtime_engine):
    tenant_a = seeded["tenant_a"]
    tenant_b = seeded["tenant_b"]
    b = seeded["b"]

    # (table, where-column, victim row id, column used for the tampering attempt)
    targets = [
        ("contracts", "id", b["contract_id"], "contract_name"),
        ("contract_changes", "id", b["change_id"], "change_reason"),
        ("payment_plans", "id", b["plan_id"], "installment_name"),
        ("payment_receipts", "id", b["receipt_id"], "description"),
        ("cost_categories", "id", b["category_id"], "description"),
        ("project_cost_records", "id", b["record_id"], "cost_name"),
    ]

    for table, key, row_id, column in targets:
        # SET LOCAL is dropped by the rollback below, so the context is bound per attempt.
        with runtime_engine.connect() as connection:
            _ctx(connection, tenant_a["tenant_id"])
            update_sql = f"UPDATE {table} SET {column} = 'HIJACKED' WHERE {key} = :id"
            delete_sql = f"DELETE FROM {table} WHERE {key} = :id"
            updated = connection.execute(text(update_sql), {"id": row_id})
            deleted = connection.execute(text(delete_sql), {"id": row_id})
            assert updated.rowcount == 0, table
            assert deleted.rowcount == 0, table
            _record(
                table,
                "tenant A cannot update or delete tenant B rows",
                f"{update_sql} / {delete_sql}",
                "UPDATE rowcount=0 and DELETE rowcount=0",
                f"update_rowcount={updated.rowcount}, delete_rowcount={deleted.rowcount}",
            )

    # The victim data is still intact for its owner.
    with runtime_engine.connect() as connection:
        _ctx(connection, tenant_b["tenant_id"])
        name = connection.execute(
            text("SELECT contract_name FROM contracts WHERE id = :id"),
            {"id": b["contract_id"]},
        ).scalar_one()
        assert name != "HIJACKED", name
        tampered = connection.execute(
            text("SELECT count(*) FROM payment_receipts WHERE description = 'HIJACKED'")
        ).scalar_one()
        assert tampered == 0
        _record(
            "contracts",
            "tenant B contract is unchanged after tenant A attempts",
            "SELECT contract_name FROM contracts WHERE id = :id",
            "contract_name != 'HIJACKED'",
            f"contract_name={name}",
        )


def test_cross_tenant_insert_is_rejected_by_rls_policy(seeded, runtime_engine):
    tenant_a = seeded["tenant_a"]
    tenant_b = seeded["tenant_b"]
    b = seeded["b"]
    today = date.today().isoformat()

    inserts = {
        "contracts": (
            "INSERT INTO contracts (id, tenant_id, project_id, contract_no, contract_name, "
            "counterparty_name, original_amount, current_amount) "
            "VALUES (:id, :tenant_id, :project_id, 'SMUGGLE', '走私合同', 'X', 1, 1)",
            {"id": uuid.uuid4(), "tenant_id": tenant_b["tenant_id"], "project_id": b["project_id"]},
        ),
        "contract_versions": (
            "INSERT INTO contract_versions (id, tenant_id, contract_id, version_no, snapshot) "
            "VALUES (:id, :tenant_id, :contract_id, 99, '{}'::jsonb)",
            {
                "id": uuid.uuid4(),
                "tenant_id": tenant_b["tenant_id"],
                "contract_id": b["contract_id"],
            },
        ),
        "contract_changes": (
            "INSERT INTO contract_changes (id, tenant_id, contract_id, change_no, change_reason, "
            "amount_delta, proposed_amount) "
            "VALUES (:id, :tenant_id, :contract_id, 'SMUGGLE', 'x', 1, 1)",
            {
                "id": uuid.uuid4(),
                "tenant_id": tenant_b["tenant_id"],
                "contract_id": b["contract_id"],
            },
        ),
        "payment_plans": (
            "INSERT INTO payment_plans (id, tenant_id, contract_id, plan_no, installment_name, "
            "planned_amount, planned_date) "
            "VALUES (:id, :tenant_id, :contract_id, 'SMUGGLE', 'x', 1, :today)",
            {
                "id": uuid.uuid4(),
                "tenant_id": tenant_b["tenant_id"],
                "contract_id": b["contract_id"],
                "today": today,
            },
        ),
        "payment_receipts": (
            "INSERT INTO payment_receipts (id, tenant_id, contract_id, receipt_no, "
            "received_amount, received_at) "
            "VALUES (:id, :tenant_id, :contract_id, 'SMUGGLE', 1, :today)",
            {
                "id": uuid.uuid4(),
                "tenant_id": tenant_b["tenant_id"],
                "contract_id": b["contract_id"],
                "today": today,
            },
        ),
        "cost_categories": (
            "INSERT INTO cost_categories (id, tenant_id, code, name) "
            "VALUES (:id, :tenant_id, 'SMUGGLE', 'x')",
            {"id": uuid.uuid4(), "tenant_id": tenant_b["tenant_id"]},
        ),
        "project_cost_records": (
            "INSERT INTO project_cost_records (id, tenant_id, project_id, cost_category_id, "
            "cost_no, cost_name, amount, occurred_at) "
            "VALUES (:id, :tenant_id, :project_id, :category_id, 'SMUGGLE', 'x', 1, :today)",
            {
                "id": uuid.uuid4(),
                "tenant_id": tenant_b["tenant_id"],
                "project_id": b["project_id"],
                "category_id": b["category_id"],
                "today": today,
            },
        ),
        "cost_record_history": (
            "INSERT INTO cost_record_history (id, tenant_id, record_id, action, snapshot) "
            "VALUES (:id, :tenant_id, :record_id, 'smuggle', '{}'::jsonb)",
            {"id": uuid.uuid4(), "tenant_id": tenant_b["tenant_id"], "record_id": b["record_id"]},
        ),
    }

    for table, (sql, params) in inserts.items():
        with runtime_engine.connect() as connection:
            _ctx(connection, tenant_a["tenant_id"])
            with pytest.raises(DBAPIError) as excinfo:
                connection.execute(text(sql), params)
            state = _sqlstate(excinfo.value)
            connection.rollback()
            assert state == "42501", (table, state, str(excinfo.value))
            _record(
                table,
                "tenant A cannot insert rows owned by tenant B",
                sql,
                "rejected with SQLSTATE 42501 (RLS WITH CHECK violation)",
                f"SQLSTATE {state}: {excinfo.value.orig}",
            )


def test_reads_without_tenant_context_return_no_rows(runtime_engine):
    with runtime_engine.connect() as connection:
        tenant_setting = connection.execute(
            text("SELECT nullif(current_setting('app.tenant_id', true), '')")
        ).scalar_one()
        assert tenant_setting is None
        for table in BUSINESS_TABLES:
            count = connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            assert count == 0, (table, count)
            _record(
                table,
                "read with no tenant context returns no rows",
                f"SELECT count(*) FROM {table}",
                "0 rows when app.tenant_id is unset",
                f"app.tenant_id={tenant_setting}, rows={count}",
            )


def test_tenant_id_cannot_be_reassigned_by_runtime_role(seeded, runtime_engine):
    tenant_a = seeded["tenant_a"]
    tenant_b = seeded["tenant_b"]

    for table in BUSINESS_TABLES:
        sql = f"UPDATE {table} SET tenant_id = :other WHERE tenant_id = :own"
        with runtime_engine.connect() as connection:
            _ctx(connection, tenant_a["tenant_id"])
            with pytest.raises(DBAPIError) as excinfo:
                connection.execute(
                    text(sql), {"other": tenant_b["tenant_id"], "own": tenant_a["tenant_id"]}
                )
            state = _sqlstate(excinfo.value)
            connection.rollback()
            assert state == "42501", (table, state, str(excinfo.value))
            _record(
                table,
                "tenant_id is immutable for the runtime role",
                sql,
                "rejected with SQLSTATE 42501 (forbid_tenant_id_change trigger)",
                f"SQLSTATE {state}: {excinfo.value.orig}",
            )


def test_append_only_history_tables_cannot_be_mutated_by_runtime_role(seeded, runtime_engine):
    tenant_a = seeded["tenant_a"]

    statements = {
        "contract_versions": [
            "UPDATE contract_versions SET change_summary = 'tampered'",
            "DELETE FROM contract_versions",
            "TRUNCATE contract_versions",
        ],
        "cost_record_history": [
            "UPDATE cost_record_history SET action = 'tampered'",
            "DELETE FROM cost_record_history",
            "TRUNCATE cost_record_history",
        ],
    }

    for table, statements_for_table in statements.items():
        for statement in statements_for_table:
            with runtime_engine.connect() as connection:
                _ctx(connection, tenant_a["tenant_id"])
                with pytest.raises(DBAPIError) as excinfo:
                    connection.execute(text(statement))
                state = _sqlstate(excinfo.value)
                connection.rollback()
                assert state == "42501", (table, statement, state)
                _record(
                    table,
                    "append-only history protection",
                    statement,
                    "rejected with SQLSTATE 42501 (privilege revoked from app_runtime)",
                    f"SQLSTATE {state}: {excinfo.value.orig}",
                )

    # Inserts remain possible for the application (history is append-only, not read-only).
    with runtime_engine.connect() as connection:
        _ctx(connection, tenant_a["tenant_id"])
        version_no = connection.execute(
            text("SELECT max(version_no) + 1 FROM contract_versions WHERE tenant_id = :t"),
            {"t": tenant_a["tenant_id"]},
        ).scalar_one()
        inserted = connection.execute(
            text(
                "INSERT INTO contract_versions (id, tenant_id, contract_id, version_no, "
                "change_summary, snapshot) VALUES (:id, :tenant_id, :contract_id, :no, "
                "'evidence-probe', '{}'::jsonb) RETURNING version_no"
            ),
            {
                "id": uuid.uuid4(),
                "tenant_id": tenant_a["tenant_id"],
                "contract_id": seeded["a"]["contract_id"],
                "no": version_no,
            }
        ).scalar_one()
        connection.rollback()
        assert inserted == version_no
        _record(
            "contract_versions",
            "append-only INSERT still allowed for the runtime role",
            "INSERT INTO contract_versions (...) RETURNING version_no",
            "insert succeeds (then rolled back by the probe)",
            f"inserted version_no={inserted}",
        )


def test_truncate_is_denied_on_every_new_business_table(seeded, runtime_engine):
    tenant_a = seeded["tenant_a"]

    for table in BUSINESS_TABLES:
        statement = f"TRUNCATE {table}"
        with runtime_engine.connect() as connection:
            _ctx(connection, tenant_a["tenant_id"])
            with pytest.raises(DBAPIError) as excinfo:
                connection.execute(text(statement))
            state = _sqlstate(excinfo.value)
            connection.rollback()
            assert state == "42501", (table, state)
            _record(
                table,
                "TRUNCATE denied to the runtime role",
                statement,
                "rejected with SQLSTATE 42501",
                f"SQLSTATE {state}: {excinfo.value.orig}",
            )


def test_pooled_runtime_connections_do_not_leak_tenant_context(seeded):
    engine = create_engine(RUNTIME_TEST_URL, pool_size=1, max_overflow=0, future=True)
    from app.core.db import _reset_on_checkin

    event.listen(engine, "checkin", _reset_on_checkin)
    try:
        first = engine.connect()
        first_pid = first.execute(text("SELECT pg_backend_pid()")).scalar_one()
        _ctx(first, seeded["tenant_a"]["tenant_id"])
        codes = [
            row[0]
            for row in first.execute(
                text("SELECT contract_no FROM contracts ORDER BY contract_no")
            ).all()
        ]
        first.close()

        second = engine.connect()
        reuse_pid = second.execute(text("SELECT pg_backend_pid()")).scalar_one()
        leaked = {
            table: second.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            for table in BUSINESS_TABLES
        }
        _ctx(second, seeded["tenant_b"]["tenant_id"])
        codes_b = [
            row[0]
            for row in second.execute(
                text("SELECT contract_no FROM contracts ORDER BY contract_no")
            ).all()
        ]
        second.close()
    finally:
        engine.dispose()

    assert codes == ["RA-HT"], codes
    assert reuse_pid == first_pid, (first_pid, reuse_pid)
    assert set(leaked.values()) == {0}, leaked
    assert codes_b == ["RB-HT"], codes_b

    EVIDENCE.append(
        {
            "table": "(connection pool)",
            "check": "pooled runtime connection reuse leaks no tenant data",
            "sql": "SELECT contract_no FROM contracts / SELECT count(*) FROM <each new table> "
            "on a pool_size=1 engine with the checkin reset listener",
            "expected": (
                "tenant A -> RA-HT only; after checkin reset -> 0 rows; tenant B -> RB-HT only"
            ),
            "actual": (
                f"pid_reused={reuse_pid == first_pid}, tenant_a_contracts={codes}, "
                f"rows_after_reset={leaked}, tenant_b_contracts={codes_b}"
            ),
            "result": "PASS",
            "role": "app_runtime",
        }
    )
