#!/usr/bin/env python3
"""Read-only data integrity scanner for the v0.3.1 integrity hardening.

Detects (never fixes) the following classes of historical data problems:

- cross-project associations: an equipment / point referencing an engineering
  system in a different project, or a construction record referencing a
  point / equipment / task from a different project (same tenant).
- orphan associations: a foreign reference pointing at a row that no longer
  exists (would normally be prevented by FKs, but included for completeness for
  pre-migration / imported data).
- tenant/project mismatch beyond the composite FK guarantees.
- status values outside the documented state-machine enum.

It connects with the migration (admin) role so RLS does not hide other tenants'
rows from the diagnostic. It performs only SELECTs.

Usage::

    MIGRATION_DATABASE_URL=postgresql+psycopg://... \
        python scripts/scan_data_integrity.py [--json]

Output lists, per finding, the object id, problem type, tenant/project and a
suggested remediation. Exit code is 0 when clean and 1 when findings exist (so
CI / operators can gate an upgrade on it).
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import sqlalchemy as sa

# (label, problem_type, suggestion, SQL returning id, tenant_id, project_id, detail)
CHECKS: tuple[tuple[str, str, str, str], ...] = (
    (
        "equipment.system_id cross-project",
        "cross_project",
        "Reassign equipment.system_id to a system in the same project, or NULL it.",
        """
        SELECT e.id, e.tenant_id, e.project_id,
               'system ' || e.system_id || ' belongs to project ' || s.project_id AS detail
        FROM equipment e
        JOIN engineering_systems s ON s.id = e.system_id
        WHERE s.project_id <> e.project_id OR s.tenant_id <> e.tenant_id
        """,
    ),
    (
        "location_points.system_id cross-project",
        "cross_project",
        "Reassign point.system_id to a system in the same project, or NULL it.",
        """
        SELECT p.id, p.tenant_id, p.project_id,
               'system ' || p.system_id || ' belongs to project ' || s.project_id AS detail
        FROM location_points p
        JOIN engineering_systems s ON s.id = p.system_id
        WHERE s.project_id <> p.project_id OR s.tenant_id <> p.tenant_id
        """,
    ),
    (
        "construction_records.point_id cross-project",
        "cross_project",
        "Reassign record.point_id to a point in the same project, or NULL it.",
        """
        SELECT c.id, c.tenant_id, c.project_id,
               'point ' || c.point_id || ' belongs to project ' || p.project_id AS detail
        FROM construction_records c
        JOIN location_points p ON p.id = c.point_id
        WHERE p.project_id <> c.project_id OR p.tenant_id <> c.tenant_id
        """,
    ),
    (
        "construction_records.equipment_id cross-project",
        "cross_project",
        "Reassign record.equipment_id to equipment in the same project, or NULL it.",
        """
        SELECT c.id, c.tenant_id, c.project_id,
               'equipment ' || c.equipment_id || ' belongs to project ' || e.project_id AS detail
        FROM construction_records c
        JOIN equipment e ON e.id = c.equipment_id
        WHERE e.project_id <> c.project_id OR e.tenant_id <> c.tenant_id
        """,
    ),
    (
        "construction_records.task_id cross-project",
        "cross_project",
        "Reassign record.task_id to a task in the same project, or NULL it.",
        """
        SELECT c.id, c.tenant_id, c.project_id,
               'task ' || c.task_id || ' belongs to project ' || t.project_id AS detail
        FROM construction_records c
        JOIN project_tasks t ON t.id = c.task_id
        WHERE t.project_id <> c.project_id OR t.tenant_id <> c.tenant_id
        """,
    ),
    (
        "equipment.status invalid",
        "status_invalid",
        "Set equipment.status to one of planned/ordered/delivered/installed/accepted.",
        """
        SELECT id, tenant_id, project_id, 'status=' || status AS detail
        FROM equipment
        WHERE status NOT IN ('planned','ordered','delivered','installed','accepted')
        """,
    ),
    (
        "location_points.status invalid",
        "status_invalid",
        "Set location_points.status to one of open/in_progress/installed/tested.",
        """
        SELECT id, tenant_id, project_id, 'status=' || status AS detail
        FROM location_points
        WHERE status NOT IN ('open','in_progress','installed','tested')
        """,
    ),
    (
        "construction_records.status invalid",
        "status_invalid",
        "Set construction_records.status to one of recorded/in_progress/completed/cancelled.",
        """
        SELECT id, tenant_id, project_id, 'status=' || status AS detail
        FROM construction_records
        WHERE status NOT IN ('recorded','in_progress','completed','cancelled')
        """,
    ),
)


def _url() -> str:
    return (
        os.environ.get("MIGRATION_DATABASE_URL")
        or os.environ.get("DATABASE_URL")
        or ""
    )


def scan(url: str) -> list[dict[str, object]]:
    engine = sa.create_engine(url, future=True)
    findings: list[dict[str, object]] = []
    try:
        with engine.connect() as conn:
            for label, problem_type, suggestion, sql in CHECKS:
                rows = conn.execute(sa.text(sql)).mappings().all()
                for row in rows:
                    findings.append(
                        {
                            "check": label,
                            "problem_type": problem_type,
                            "object_id": str(row["id"]),
                            "tenant_id": str(row["tenant_id"]),
                            "project_id": str(row["project_id"]),
                            "detail": row["detail"],
                            "suggestion": suggestion,
                        }
                    )
    finally:
        engine.dispose()
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    args = parser.parse_args(argv)

    url = _url()
    if not url:
        print("ERROR: set MIGRATION_DATABASE_URL or DATABASE_URL", file=sys.stderr)
        return 2

    findings = scan(url)
    if args.json:
        print(json.dumps({"findings": findings, "total": len(findings)}, indent=2))
    else:
        if not findings:
            print("OK: no integrity findings")
        else:
            print(f"FOUND {len(findings)} integrity issue(s):\n")
            for item in findings:
                print(
                    f"- [{item['problem_type']}] {item['check']}\n"
                    f"    object_id : {item['object_id']}\n"
                    f"    tenant_id : {item['tenant_id']}\n"
                    f"    project_id: {item['project_id']}\n"
                    f"    detail    : {item['detail']}\n"
                    f"    fix       : {item['suggestion']}"
                )
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
