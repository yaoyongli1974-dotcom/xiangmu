#!/usr/bin/env python3
"""v0.10.0 independent PostgreSQL cost reconciliation check.

Runs the verification SQL directly against the configured database (real
PostgreSQL, app_runtime connection recommended) and prints one row per project:
budget / commitment / actual / paid / unpaid / stock value / open commitment /
settled-unpaid / anomaly count, plus source-detail consistency checks.
"""

from __future__ import annotations

import os
import sys

from sqlalchemy import create_engine, text

SQL = """
WITH per_project AS (
  SELECT p.tenant_id, p.id AS project_id, p.code,
    COALESCE((SELECT SUM(i.amount) FROM project_budget_items i JOIN project_budget_versions v ON v.id=i.version_id JOIN project_budgets b ON b.id=v.budget_id
              WHERE b.effective_version_id=v.id AND v.status='approved' AND b.project_id=p.id AND b.tenant_id=p.tenant_id),0) AS budget_amount,
    COALESCE((SELECT SUM(c.commitment_amount) FROM cost_commitments c WHERE c.project_id=p.id AND c.tenant_id=p.tenant_id AND c.status='active'),0) AS commitment_amount,
    COALESCE((SELECT SUM(c.commitment_amount-c.fulfilled_amount) FROM cost_commitments c WHERE c.project_id=p.id AND c.tenant_id=p.tenant_id AND c.status='active'),0) AS open_commitment_amount,
    COALESCE((SELECT SUM(CASE WHEN e.entry_type='actual' THEN e.amount ELSE -e.amount END) FROM cost_entries e WHERE e.project_id=p.id AND e.tenant_id=p.tenant_id),0)
      + COALESCE((SELECT SUM(r.amount) FROM project_cost_records r WHERE r.project_id=p.id AND r.tenant_id=p.tenant_id AND r.status='confirmed'),0) AS actual_amount,
    COALESCE((SELECT SUM(sp.amount-sp.reversed_amount) FROM supplier_payments sp WHERE sp.project_id=p.id AND sp.tenant_id=p.tenant_id),0) AS paid_amount,
    COALESCE((SELECT SUM(pi.amount-pi.paid_amount) FROM payable_items pi JOIN accounts_payable ap ON ap.id=pi.payable_id
              WHERE ap.project_id=p.id AND ap.tenant_id=p.tenant_id AND ap.status<>'cancelled' AND pi.status<>'cancelled'),0) AS unpaid_amount,
    COALESCE((SELECT SUM(sb.total_value) FROM material_stock_balances sb WHERE sb.project_id=p.id AND sb.tenant_id=p.tenant_id),0) AS stock_value,
    COALESCE((SELECT SUM(ap.total_amount - COALESCE((SELECT SUM(pi.paid_amount) FROM payable_items pi WHERE pi.payable_id=ap.id),0))
              FROM accounts_payable ap WHERE ap.project_id=p.id AND ap.tenant_id=p.tenant_id AND ap.source_domain IN ('subcontract_settlement','labor_settlement') AND ap.status<>'cancelled'),0) AS settled_unpaid,
    (SELECT COUNT(*) FROM (
        SELECT e.source_domain, e.source_id, e.source_line_id, e.entry_type, COUNT(*) c
        FROM cost_entries e WHERE e.project_id=p.id AND e.tenant_id=p.tenant_id
        GROUP BY 1,2,3,4 HAVING COUNT(*)>1) d) AS duplicate_cost_sources,
    (SELECT COUNT(*) FROM cost_entries e WHERE e.project_id=p.id AND e.tenant_id=p.tenant_id
       AND NOT EXISTS (SELECT 1 FROM projects p2 WHERE p2.id=e.project_id AND p2.tenant_id=e.tenant_id)) AS cross_tenant_entries,
    (SELECT COUNT(*) FROM cost_commitments c WHERE c.project_id=p.id AND c.tenant_id=p.tenant_id AND c.fulfilled_amount>c.commitment_amount) AS over_fulfilled,
    (SELECT COUNT(*) FROM material_stock_balances sb WHERE sb.project_id=p.id AND sb.tenant_id=p.tenant_id AND sb.quantity_on_hand<0) AS negative_stock,
    (SELECT COUNT(*) FROM payable_items pi JOIN accounts_payable ap ON ap.id=pi.payable_id WHERE ap.project_id=p.id AND ap.tenant_id=p.tenant_id AND pi.paid_amount>pi.amount) AS over_paid,
    (SELECT COALESCE(SUM(e.amount),0) FROM cost_entries e WHERE e.project_id=p.id AND e.source_domain='material_issue' AND e.entry_type='actual') AS issue_cost,
    (SELECT COALESCE(SUM(mi.amount),0) FROM material_issue_items mi JOIN material_issues mi2 ON mi2.id=mi.issue_id WHERE mi2.project_id=p.id) AS issue_items,
    (SELECT COALESCE(SUM(e.amount),0) FROM cost_entries e WHERE e.project_id=p.id AND e.source_domain='material_return' AND e.entry_type='reversal') AS return_cost,
    (SELECT COALESCE(SUM(mr.amount),0) FROM material_return_items mr JOIN material_returns mrh ON mrh.id=mr.return_id WHERE mrh.project_id=p.id) AS return_items,
    (SELECT COALESCE(SUM(e.amount),0) FROM cost_entries e WHERE e.project_id=p.id AND e.source_domain='subcontract_settlement' AND e.entry_type='actual') AS subcontract_cost,
    (SELECT COALESCE(SUM(si.amount),0) FROM subcontract_settlement_items si JOIN subcontract_settlements s ON s.id=si.settlement_id WHERE s.project_id=p.id AND s.status='confirmed') AS subcontract_items,
    (SELECT COALESCE(SUM(e.amount),0) FROM cost_entries e WHERE e.project_id=p.id AND e.source_domain='labor_settlement' AND e.entry_type='actual') AS labor_cost,
    (SELECT COALESCE(SUM(si.amount),0) FROM labor_settlement_items si JOIN labor_settlements s ON s.id=si.settlement_id WHERE s.project_id=p.id AND s.status='confirmed') AS labor_items
  FROM projects p WHERE p.deleted_at IS NULL
)
SELECT * FROM per_project ORDER BY code
"""


def main() -> int:
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL is required", file=sys.stderr)
        return 2
    engine = create_engine(url, future=True)
    problems = 0
    header = (
        "code | budget | commitment | actual | paid | unpaid | stock | open_commitment | "
        "settled_unpaid | anomalies"
    )
    print(header)
    with engine.connect() as conn:
        tenant = os.environ.get("CHECK_TENANT_ID")
        if tenant:
            conn.execute(text("SELECT set_config('app.tenant_id', :v, true)"), {"v": tenant})
        rows = conn.execute(text(SQL)).mappings().all()
        for r in rows:
            anomalies = (
                r["duplicate_cost_sources"]
                + r["cross_tenant_entries"]
                + r["over_fulfilled"]
                + r["negative_stock"]
                + r["over_paid"]
            )
            if str(r["issue_cost"]) != str(r["issue_items"]) or str(r["return_cost"]) != str(r["return_items"]):
                anomalies += 1
            if str(r["subcontract_cost"]) != str(r["subcontract_items"]) or str(r["labor_cost"]) != str(r["labor_items"]):
                anomalies += 1
            if anomalies:
                problems += 1
            print(
                f"{r['code']} | {r['budget_amount']} | {r['commitment_amount']} | {r['actual_amount']} | "
                f"{r['paid_amount']} | {r['unpaid_amount']} | {r['stock_value']} | {r['open_commitment_amount']} | "
                f"{r['settled_unpaid']} | {anomalies}"
            )
    engine.dispose()
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
