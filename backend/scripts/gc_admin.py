"""Controlled file-GC administration CLI.

Every command requires an explicit tenant and defaults to non-destructive
behaviour. ``execute`` refuses to delete unless ``--confirm`` is supplied.
Physical deletion is additionally gated by the service re-check (no active
attachment, soft-deleted file, grace period, storage identity) and a lease.

Examples::

    python scripts/gc_admin.py --tenant <uuid> scan --grace-days 7
    python scripts/gc_admin.py --tenant <uuid> dry-run
    python scripts/gc_admin.py --tenant <uuid> enqueue --limit 100
    python scripts/gc_admin.py --tenant <uuid> execute --limit 20 --confirm
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.gc import service
from app.modules.gc.models import FileGcJob


def _session(tenant_id: uuid.UUID) -> Session:
    engine = create_engine(settings.effective_database_url)
    session = Session(engine, autoflush=False, expire_on_commit=False)
    session.execute(
        text("SELECT set_config('app.tenant_id', :tenant, true)"),
        {"tenant": str(tenant_id)},
    )
    return session


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", required=True, help="tenant UUID (authorised scope)")
    parser.add_argument(
        "command",
        choices=["scan", "dry-run", "report", "enqueue", "execute", "cancel", "inspect"],
    )
    parser.add_argument("--grace-days", type=int, default=7)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--job", help="GC job UUID for cancel/inspect")
    parser.add_argument("--reason", default="operator requested cancellation")
    parser.add_argument("--worker", default="gc-cli")
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="required for execute; without it the command is a no-op dry-run",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    tenant_id = uuid.UUID(args.tenant)
    session = _session(tenant_id)
    try:
        if args.command == "scan":
            result = service.discover_candidates(
                session, tenant_id, grace_days=args.grace_days
            )
        elif args.command == "dry-run":
            result = {"candidates": service.dry_run(session, tenant_id, limit=args.limit)}
        elif args.command == "report":
            result = service.report(session, tenant_id)
        elif args.command == "enqueue":
            result = {"enqueued": service.enqueue(session, tenant_id, limit=args.limit)}
        elif args.command == "execute":
            if not args.confirm:
                result = {
                    "executed": False,
                    "message": "refusing to delete without --confirm",
                }
            else:
                result = service.execute(
                    session, tenant_id, worker=args.worker, limit=args.limit
                )
        elif args.command == "cancel":
            if not args.job:
                parser.error("cancel requires --job")
            result = service.cancel(
                session, tenant_id, uuid.UUID(args.job), reason=args.reason
            )
        else:  # inspect
            if not args.job:
                parser.error("inspect requires --job")
            job = session.execute(
                select(FileGcJob).where(
                    FileGcJob.tenant_id == tenant_id,
                    FileGcJob.id == uuid.UUID(args.job),
                )
            ).scalar_one_or_none()
            result = (
                None
                if job is None
                else {
                    "job_id": str(job.id),
                    "file_object_id": str(job.file_object_id),
                    "status": job.status,
                    "attempt_count": job.attempt_count,
                    "next_retry_at": job.next_retry_at.isoformat()
                    if job.next_retry_at
                    else None,
                    "lease_owner": job.lease_owner,
                    "last_error_code": job.last_error_code,
                }
            )
        if args.json:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            print(result)
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
