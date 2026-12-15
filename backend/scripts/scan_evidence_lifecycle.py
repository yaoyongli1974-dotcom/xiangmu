#!/usr/bin/env python
"""Orphan / lifecycle scan for construction evidence (v0.4.1, P2-03).

Reads the database read-only and reports:

1. ``orphan_files`` — file_objects with no active entity_attachment reference
   and no soft-delete marker. These are candidates for retention review; the
   scan never deletes anything.
2. ``dangling_attachments`` — active entity_attachments whose file_object was
   soft-deleted (a data-integrity anomaly to investigate).
3. ``duplicate_active_links`` — the (tenant, entity_type, entity_id, file_id)
   pairs that migration 0012's partial unique index forbids; should always be
   empty after v0.4.1.

Lifecycle contract (see docs/architecture/DOMAIN_INVARIANTS.md):
- detaching an attachment soft-deletes the link only;
- a file_object is shared and is never removed by business detach;
- physical storage reclamation is a separate, auditable operations job.

Usage:
    python -m scripts.scan_evidence_lifecycle            # human report
    python -m scripts.scan_evidence_lifecycle --json     # machine report
    python -m scripts.scan_evidence_lifecycle --fail-on-issues  # exit 1 if anomalies

The script connects with the migration/read connection (DATABASE_URL by default)
and requires no write privileges.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from sqlalchemy import create_engine, text


def _url() -> str:
    return (
        os.environ.get("MIGRATION_DATABASE_URL")
        or os.environ.get("DATABASE_URL")
        or "postgresql+psycopg://postgres@localhost:5432/xiangmu"
    )


ORPHAN_FILES = """
SELECT f.id, f.tenant_id, f.project_id, f.original_name, f.size_bytes, f.created_at
FROM file_objects f
WHERE f.deleted_at IS NULL
  AND NOT EXISTS (
    SELECT 1 FROM entity_attachments a
    WHERE a.file_id = f.id AND a.tenant_id = f.tenant_id AND a.deleted_at IS NULL
  )
ORDER BY f.created_at
"""

DANGLING = """
SELECT a.id, a.tenant_id, a.entity_type, a.entity_id, a.file_id
FROM entity_attachments a
JOIN file_objects f ON f.id = a.file_id AND f.tenant_id = a.tenant_id
WHERE a.deleted_at IS NULL AND f.deleted_at IS NOT NULL
ORDER BY a.created_at
"""

DUPLICATES = """
SELECT tenant_id, entity_type, entity_id, file_id, COUNT(*) AS n
FROM entity_attachments
WHERE deleted_at IS NULL
GROUP BY tenant_id, entity_type, entity_id, file_id
HAVING COUNT(*) > 1
"""


def scan(url: str | None = None) -> dict[str, list[dict[str, object]]]:
    engine = create_engine(url or _url(), future=True)
    result: dict[str, list[dict[str, object]]] = {}
    with engine.connect() as conn:
        for key, sql in (
            ("orphan_files", ORPHAN_FILES),
            ("dangling_attachments", DANGLING),
            ("duplicate_active_links", DUPLICATES),
        ):
            result[key] = [dict(row._mapping) for row in conn.execute(text(sql))]
    engine.dispose()
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit JSON")
    parser.add_argument(
        "--fail-on-issues",
        action="store_true",
        help="exit 1 when dangling/duplicate anomalies exist (orphans are informational)",
    )
    args = parser.parse_args(argv)

    report = scan()
    anomalies = len(report["dangling_attachments"]) + len(report["duplicate_active_links"])
    if args.json:
        json.dump({**report, "anomalies": anomalies}, sys.stdout, default=str, indent=2)
        sys.stdout.write("\n")
    else:
        print("Evidence lifecycle scan")
        print(f"  orphan files (no active link): {len(report['orphan_files'])}")
        print(f"  dangling attachments (file soft-deleted): "
              f"{len(report['dangling_attachments'])}")
        print(f"  duplicate active links: {len(report['duplicate_active_links'])}")
        for section in ("dangling_attachments", "duplicate_active_links"):
            for row in report[section]:
                print(f"  ! {section}: {row}")
    if args.fail_on_issues and anomalies:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
