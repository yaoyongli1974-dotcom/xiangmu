#!/usr/bin/env python3
"""Read-only document/evidence/storage integrity scanner (v0.8.0).

Detects (never modifies) historical data problems:

* attachment rows whose file object is missing;
* attachment rows whose file is soft-deleted (evidence no longer downloadable);
* cross-tenant / cross-project attachment links (DB FKs normally prevent these);
* attachment entity rows that no longer exist;
* physical object missing for an active DB file;
* physical object present for a deleted DB file (awaiting GC);
* SHA-256 mismatch between DB metadata and storage;
* physical objects with no DB row (suspected orphans);
* file rows with an illegal status or inconsistent deleted_at/status pair;
* GC jobs that target a file with an active reference (should be ``protected``).

Connects with the migration (admin) role so RLS does not hide rows across
tenants. Performs only SELECTs. Supports JSON output.

Usage::

    MIGRATION_DATABASE_URL=postgresql+psycopg://... \
        python scripts/scan_document_integrity.py [--json] [--output report.json]

Exit code 0 when clean, 1 when findings exist.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from sqlalchemy.engine import Engine

from app.core.config import settings

VALID_STATUSES = ("active", "pending", "deleting", "deleted", "failed", "orphaned")

ENTITY_TABLE = {
    "project": "projects",
    "construction_task": "project_tasks",
    "construction_record": "construction_records",
    "quality_issue": "project_issues",
    "issue_rectification": "issue_rectifications",
    "issue_reinspection": "issue_reinspections",
    "commissioning_task": "commissioning_tasks",
    "commissioning_item": "commissioning_items",
    "acceptance": "acceptances",
}


def _rows(conn: sa.Connection, sql: str) -> list[dict[str, Any]]:
    result = conn.execute(sa.text(sql))
    return [dict(row._mapping) for row in result]


def scan_database(engine: Engine) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    with engine.connect() as conn:
        checks: list[tuple[str, str, str]] = [
            (
                "attachment_file_missing",
                "high",
                """
                SELECT a.id AS attachment_id, a.tenant_id, a.project_id, a.file_id
                FROM entity_attachments a
                LEFT JOIN file_objects f ON f.id = a.file_id AND f.tenant_id = a.tenant_id
                WHERE f.id IS NULL
                """,
            ),
            (
                "attachment_file_deleted",
                "high",
                """
                SELECT a.id AS attachment_id, a.tenant_id, a.project_id, a.file_id
                FROM entity_attachments a
                JOIN file_objects f ON f.id = a.file_id AND f.tenant_id = a.tenant_id
                WHERE a.deleted_at IS NULL AND f.deleted_at IS NOT NULL
                """,
            ),
            (
                "attachment_cross_tenant",
                "critical",
                """
                SELECT a.id AS attachment_id, a.tenant_id, a.project_id, f.tenant_id AS file_tenant_id
                FROM entity_attachments a
                JOIN file_objects f ON f.id = a.file_id
                WHERE f.tenant_id <> a.tenant_id
                """,
            ),
            (
                "attachment_cross_project",
                "high",
                """
                SELECT a.id AS attachment_id, a.tenant_id, a.project_id, f.project_id AS file_project_id
                FROM entity_attachments a
                JOIN file_objects f ON f.id = a.file_id AND f.tenant_id = a.tenant_id
                WHERE a.deleted_at IS NULL AND f.project_id IS NOT NULL
                  AND f.project_id <> a.project_id
                """,
            ),
            (
                "file_status_invalid",
                "high",
                f"""
                SELECT id AS file_id, tenant_id, project_id, status, deleted_at
                FROM file_objects
                WHERE status NOT IN ({",".join("'" + s + "'" for s in VALID_STATUSES)})
                   OR (deleted_at IS NOT NULL AND status = 'active')
                   OR (deleted_at IS NULL AND status IN ('deleted','deleting'))
                """,
            ),
            (
                "gc_job_referenced_not_protected",
                "high",
                """
                SELECT j.id AS job_id, j.tenant_id, j.file_object_id, j.status
                FROM file_gc_jobs j
                WHERE j.status IN ('candidate','pending','leased','deleting')
                  AND EXISTS (
                      SELECT 1 FROM entity_attachments a
                      WHERE a.tenant_id = j.tenant_id AND a.file_id = j.file_object_id
                        AND a.deleted_at IS NULL
                  )
                """,
            ),
        ]
        for code, severity, sql in checks:
            for row in _rows(conn, sql):
                findings.append(
                    {
                        "code": code,
                        "severity": severity,
                        **{k: (str(v) if v is not None else None) for k, v in row.items()},
                    }
                )

        # Entity existence checks per entity_type.
        for entity_type, table in ENTITY_TABLE.items():
            rows = _rows(
                conn,
                f"""
                SELECT a.id AS attachment_id, a.tenant_id, a.project_id, a.entity_id
                FROM entity_attachments a
                LEFT JOIN {table} e ON e.id = a.entity_id AND e.tenant_id = a.tenant_id
                WHERE a.deleted_at IS NULL AND a.entity_type = '{entity_type}' AND e.id IS NULL
                """,
            )
            for row in rows:
                findings.append(
                    {
                        "code": "attachment_entity_missing",
                        "severity": "high",
                        "entity_type": entity_type,
                        **{k: (str(v) if v is not None else None) for k, v in row.items()},
                    }
                )

        # Storage checks for every file row.
        root = Path(settings.storage_dir).resolve()
        files = _rows(
            conn,
            """
            SELECT id AS file_id, tenant_id, project_id, stored_key, size_bytes,
                   sha256, status, deleted_at
            FROM file_objects
            """,
        )
        known_keys: set[str] = set()
        for row in files:
            key = row["stored_key"]
            known_keys.add(key)
            path = (root / key).resolve()
            inside = path == root or root in path.parents
            exists = inside and path.is_file()
            base = {
                "file_id": str(row["file_id"]),
                "tenant_id": str(row["tenant_id"]),
                "project_id": str(row["project_id"]) if row["project_id"] else None,
                "stored_key": key,
            }
            if row["deleted_at"] is None and row["status"] == "active" and not exists:
                findings.append({"code": "physical_file_missing", "severity": "critical", **base})
            elif row["deleted_at"] is not None and exists:
                findings.append({"code": "deleted_file_bytes_present", "severity": "info", **base})
            elif exists:
                hasher = hashlib.sha256()
                size = 0
                with open(path, "rb") as handle:
                    while chunk := handle.read(1024 * 1024):
                        hasher.update(chunk)
                        size += len(chunk)
                if size != row["size_bytes"] or hasher.hexdigest() != row["sha256"]:
                    findings.append({"code": "sha256_mismatch", "severity": "critical", **base})

        # Physical objects with no DB row (could belong to any tenant).
        if root.exists():
            for path in root.rglob("*"):
                if not path.is_file():
                    continue
                rel = path.resolve().relative_to(root).as_posix()
                if rel.startswith(".tmp/") or rel.endswith(".part") or rel.endswith(".tmp"):
                    continue
                if rel not in known_keys:
                    findings.append(
                        {
                            "code": "physical_orphan_object",
                            "severity": "high",
                            "stored_key": rel,
                        }
                    )
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit JSON only")
    parser.add_argument("--output", help="write JSON report to this file")
    args = parser.parse_args()

    url = settings.migration_database_url or settings.database_url
    engine = sa.create_engine(url, future=True)
    try:
        findings = scan_database(engine)
    finally:
        engine.dispose()

    summary: dict[str, int] = {}
    for item in findings:
        summary[item["code"]] = summary.get(item["code"], 0) + 1
    report = {"findings": findings, "summary": summary, "total": len(findings)}
    if args.output:
        Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"document integrity scan: {len(findings)} finding(s)")
        for code, count in sorted(summary.items()):
            print(f"  {code}: {count}")
        for item in findings:
            print(f"  [{item['severity']}] {item['code']}: {item}")
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())
