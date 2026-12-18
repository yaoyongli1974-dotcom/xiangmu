"""v0.10.0 RLS runtime evidence on real PostgreSQL as app_runtime.

Verifies with the non-owner, non-superuser, NOBYPASSRLS runtime role:
- no tenant context: new tables return zero rows / writes denied;
- cross-tenant reads and writes blocked;
- tenant_id immutability trigger;
- append-only tables deny UPDATE / DELETE for app_runtime;
- TRUNCATE denied for app_runtime;
- connection pool reuse resets tenant context.
"""

from __future__ import annotations

import uuid

import pytest
from conftest import ADMIN_TEST_URL, RUNTIME_TEST_URL
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

pytestmark = pytest.mark.security

V010_TABLES = (
    "business_partners", "project_budgets", "project_budget_versions",
    "project_budget_items", "project_budget_adjustments",
    "project_budget_adjustment_items", "project_budget_approvals",
    "cost_commitments", "cost_commitment_history", "cost_entries",
    "cost_reconciliation_runs", "cost_reconciliation_issues",
    "purchase_requests", "purchase_request_items", "purchase_orders",
    "purchase_order_items", "purchase_order_changes", "purchase_receipts",
    "purchase_receipt_items", "purchase_returns",
    "subcontracts", "subcontract_items", "subcontract_changes",
    "subcontract_measurements", "subcontract_measurement_items",
    "subcontract_settlements", "subcontract_settlement_items",
    "material_categories", "material_units", "materials", "warehouses",
    "material_stock_balances", "material_stock_transactions",
    "material_receipts", "material_issues", "material_issue_items",
    "material_returns", "material_return_items", "material_adjustments",
    "labor_teams", "labor_contracts", "labor_contract_items",
    "labor_contract_changes", "labor_work_records", "labor_measurements",
    "labor_measurement_items", "labor_settlements", "labor_settlement_items",
    "accounts_payable", "payable_items", "payment_applications",
    "payment_application_items", "supplier_payments", "supplier_payment_items",
    "payment_reversals", "payment_reversal_items",
)

APPEND_ONLY = ("project_budget_approvals", "cost_commitment_history", "cost_entries", "material_stock_transactions")


def _admin_engine():
    return create_engine(ADMIN_TEST_URL, future=True)


def _runtime_engine():
    return create_engine(RUNTIME_TEST_URL, future=True)


def _seed_two_tenants(admin) -> tuple[uuid.UUID, uuid.UUID]:
    with admin.begin() as conn:
        ids = []
        for name in ("RLS-A", "RLS-B"):
            tid = uuid.uuid4()
            conn.execute(text("INSERT INTO tenants (id, name, code, status) VALUES (:id, :name, :code, 'active')"), {"id": tid, "name": name, "code": f"rls-{uuid.uuid4().hex[:6]}"})
            ids.append(tid)
        # minimal tenant-scope membership not required; just insert partner rows per tenant
        for tid in ids:
            conn.execute(text("INSERT INTO business_partners (id, tenant_id, partner_no, name, partner_category, status) VALUES (:id, :tid, :no, 'partner', 'supplier', 'active')"), {"id": uuid.uuid4(), "tid": tid, "no": f"P-{uuid.uuid4().hex[:6]}"})
        return ids[0], ids[1]


def test_v010_rls_metadata(admin_engine):
    with admin_engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname='public' AND c.relname = ANY(:tables)"
        ), {"tables": list(V010_TABLES)}).all()
        found = {r[0]: (r[1], r[2]) for r in rows}
        missing = [t for t in V010_TABLES if t not in found]
        assert not missing, missing
        assert all(found[t][0] and found[t][1] for t in V010_TABLES)
        policies = conn.execute(text(
            "SELECT tablename FROM pg_policies WHERE schemaname='public' AND policyname LIKE 'p_%_tenant_isolation'"
        )).scalars().all()
        for t in V010_TABLES:
            assert f"p_{t}_tenant_isolation" in policies or t in policies, t


def test_v010_no_context_and_cross_tenant(admin_engine):
    runtime = _runtime_engine()
    tenant_a, tenant_b = _seed_two_tenants(admin_engine)
    try:
        with runtime.connect() as conn:
            conn.execute(text("SELECT set_config('app.tenant_id', '', false)"))
            # no context: zero rows visible
            for table in V010_TABLES:
                count = conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
                assert count == 0, f"{table} leaked rows without context: {count}"
            # write without context denied
            with pytest.raises(DBAPIError):
                with conn.begin_nested():
                    conn.execute(text("INSERT INTO business_partners (id, tenant_id, partner_no, name, partner_category, status) VALUES (:id, :tid, :no, 'x', 'supplier', 'active')"), {"id": uuid.uuid4(), "tid": tenant_a, "no": "NOCTX"})
            conn.rollback()
        # with context A: sees only A and cannot insert B row
        with runtime.connect() as conn:
            with conn.begin():
                conn.execute(text("SELECT set_config('app.tenant_id', :v, true)"), {"v": str(tenant_a)})
                cnt = conn.execute(text("SELECT count(*) FROM business_partners")).scalar_one()
                assert cnt == 1
                other_tid = conn.execute(text("SELECT tenant_id FROM business_partners")).scalar_one()
                assert other_tid == tenant_a
                with pytest.raises(DBAPIError):
                    with conn.begin_nested():
                        conn.execute(text("INSERT INTO business_partners (id, tenant_id, partner_no, name, partner_category, status) VALUES (:id, :tid, :no, 'x', 'supplier', 'active')"), {"id": uuid.uuid4(), "tid": tenant_b, "no": "CROSS"})
            conn.rollback()
        # tenant_id immutable trigger
        with runtime.connect() as conn:
            with conn.begin():
                conn.execute(text("SELECT set_config('app.tenant_id', :v, true)"), {"v": str(tenant_a)})
                with pytest.raises(DBAPIError):
                    with conn.begin_nested():
                        conn.execute(text("UPDATE business_partners SET tenant_id = :b"), {"b": tenant_b})
            conn.rollback()
    finally:
        runtime.dispose()


def test_v010_append_only_and_truncate_denied(admin_engine):
    runtime = _runtime_engine()
    tenant_a, _ = _seed_two_tenants(admin_engine)
    try:
        with runtime.connect() as conn:
            with conn.begin():
                conn.execute(text("SELECT set_config('app.tenant_id', :v, true)"), {"v": str(tenant_a)})
                for table in APPEND_ONLY:
                    with pytest.raises(DBAPIError):
                        with conn.begin_nested():
                            conn.execute(text(f"DELETE FROM {table}"))
                for table in V010_TABLES:
                    with pytest.raises(ProgrammingError):
                        with conn.begin_nested():
                            conn.execute(text(f"TRUNCATE TABLE {table}"))
                # business tables must not grant DELETE to runtime
                for table in ("business_partners", "purchase_orders", "supplier_payments", "material_stock_balances"):
                    with pytest.raises(DBAPIError):
                        with conn.begin_nested():
                            conn.execute(text(f"DELETE FROM {table}"))
            conn.rollback()
    finally:
        runtime.dispose()


def test_v010_connection_pool_reuse_resets_context(admin_engine):
    runtime = create_engine(RUNTIME_TEST_URL, pool_size=1, max_overflow=0, future=True)
    tenant_a, _ = _seed_two_tenants(admin_engine)
    try:
        with runtime.connect() as conn:
            with conn.begin():
                conn.execute(text("SELECT set_config('app.tenant_id', :v, true)"), {"v": str(tenant_a)})
                assert conn.execute(text("SELECT count(*) FROM business_partners")).scalar_one() == 1
        # return connection to pool; acquire again with no context -> must not see rows
        with runtime.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM business_partners")).scalar_one() == 0
    finally:
        runtime.dispose()
