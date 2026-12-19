"""R-01: periodic business alert evaluation CLI.

Usage::

    python -m app.cli.business_alerts evaluate
    python -m app.cli.business_alerts evaluate --tenant-id <uuid>
    python -m app.cli.business_alerts evaluate --dry-run

Design:
- Tenant discovery uses the narrow SECURITY DEFINER function
  ``app_list_active_tenants()`` (ids/codes only). Business tables stay under
  FORCE RLS; no BYPASSRLS connection is used.
- The runtime session for each tenant opens its own transaction, binds the RLS
  tenant context with ``bind_tenant_tx``, evaluates the existing alert service
  and commits (or rolls back for dry-run). A failure in one tenant rolls back
  that tenant only and does not stop the remaining tenants.
- A PostgreSQL session-level advisory lock (held on a dedicated connection)
  serialises concurrent scanner runs and is released automatically if the
  process dies.
- Structured JSON logs are emitted for per-tenant and summary records.
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core import tenant_context
from app.core.db import SessionLocal, engine
from app.core.logging import configure_logging, log_event
from app.core.tenant_context import TenantContext
from app.core.tenant_dependencies import bind_tenant_tx
from app.modules.project.models import Project
from app.modules.workbench import alerts as alert_service

# Fixed application-level advisory lock key (within signed int64 range).
ALERT_SCAN_LOCK_KEY = 7_311_246_901_337_001

TRIGGER_TYPES = ("manual", "scheduled", "cli")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime) -> str:
    return value.isoformat(timespec="milliseconds")


def _env_bool(name: str) -> bool:
    value = os.environ.get(name, "").strip().lower()
    return value in ("1", "true", "yes", "on")


def _parse_uuid(value: str | None) -> uuid.UUID | None:
    if not value:
        return None
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise SystemExit(2) from exc


@dataclass
class TenantResult:
    tenant_id: uuid.UUID
    status: str
    scanned_projects: int = 0
    evaluated_projects: int = 0
    generated_alerts: int = 0
    updated_alerts: int = 0
    recovered_alerts: int = 0
    skipped_alerts: int = 0
    failed_projects: int = 0
    error_code: str | None = None
    started_at: datetime = field(default_factory=_utc_now)
    finished_at: datetime | None = None
    duration_ms: int = 0


@dataclass
class ScanSummary:
    run_id: str
    trigger_type: str
    dry_run: bool
    started_at: datetime
    finished_at: datetime | None = None
    duration_ms: int = 0
    status: str = "failed"
    tenant_id: uuid.UUID | None = None
    scanned_projects: int = 0
    evaluated_projects: int = 0
    generated_alerts: int = 0
    updated_alerts: int = 0
    recovered_alerts: int = 0
    skipped_alerts: int = 0
    failed_projects: int = 0
    failed_tenants: int = 0
    error_code: str | None = None
    tenants: list[TenantResult] = field(default_factory=list)


def _interrupt_flag(state: dict[str, bool]) -> Callable[[int, Any], None]:
    def handler(_signum: int, _frame: Any) -> None:
        state["stop"] = True

    return handler


def list_active_tenants() -> list[tuple[uuid.UUID, str]]:
    """Read active tenant ids/codes through the narrow scheduler function."""
    session: Session = SessionLocal()
    try:
        session.begin()
        rows = session.execute(
            text("SELECT tenant_id, tenant_code FROM app_list_active_tenants()")
        ).all()
        session.commit()
        return [(row[0], row[1]) for row in rows]
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _evaluate_one_tenant(
    tenant_id: uuid.UUID,
    *,
    dry_run: bool,
) -> TenantResult:
    result = TenantResult(tenant_id=tenant_id, status="failed")
    started = _utc_now()
    result.started_at = started
    session: Session | None = None
    tenant_context.set_context(TenantContext(tenant_id=tenant_id))
    try:
        session = SessionLocal()
        session.begin()
        bind_tenant_tx(session, tenant_id)
        project_ids = list(
            session.execute(
                select(Project.id).where(
                    Project.tenant_id == tenant_id,
                    Project.deleted_at.is_(None),
                )
            )
            .scalars()
            .all()
        )
        result.scanned_projects = len(project_ids)
        totals = alert_service.evaluate_tenant_projects(session, tenant_id)
        result.scanned_projects = max(result.scanned_projects, int(totals.get("projects", 0)))
        result.evaluated_projects = int(totals.get("projects", 0))
        result.generated_alerts = int(totals.get("triggered", 0))
        result.updated_alerts = int(totals.get("refreshed", 0))
        result.recovered_alerts = int(totals.get("recovered", 0))
        result.skipped_alerts = 0
        if dry_run:
            session.rollback()
            result.status = "dry_run"
        else:
            session.commit()
            result.status = "success"
    except Exception as exc:  # noqa: BLE001 - failure isolation per tenant
        if session is not None:
            try:
                session.rollback()
            except Exception:  # noqa: BLE001 - defensive cleanup
                pass
        result.status = "failed"
        result.failed_projects = max(result.scanned_projects, 1)
        result.error_code = type(exc).__name__
    finally:
        if session is not None:
            session.close()
        tenant_context.clear_context()
    finished = _utc_now()
    result.finished_at = finished
    result.duration_ms = max(0, int((finished - started).total_seconds() * 1000))
    return result


def _tenant_log_fields(result: TenantResult, run_id: str, trigger_type: str) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "trigger_type": trigger_type,
        "tenant_id": str(result.tenant_id),
        "started_at": _iso(result.started_at),
        "finished_at": _iso(result.finished_at or _utc_now()),
        "duration_ms": result.duration_ms,
        "scanned_projects": result.scanned_projects,
        "evaluated_projects": result.evaluated_projects,
        "generated_alerts": result.generated_alerts,
        "updated_alerts": result.updated_alerts,
        "recovered_alerts": result.recovered_alerts,
        "skipped_alerts": result.skipped_alerts,
        "failed_projects": result.failed_projects,
        "error_code": result.error_code,
        "status": result.status,
    }


def _summary_log_fields(summary: ScanSummary) -> dict[str, Any]:
    return {
        "run_id": summary.run_id,
        "trigger_type": summary.trigger_type,
        "tenant_id": str(summary.tenant_id) if summary.tenant_id else None,
        "started_at": _iso(summary.started_at),
        "finished_at": _iso(summary.finished_at or _utc_now()),
        "duration_ms": summary.duration_ms,
        "dry_run": summary.dry_run,
        "scanned_projects": summary.scanned_projects,
        "evaluated_projects": summary.evaluated_projects,
        "generated_alerts": summary.generated_alerts,
        "updated_alerts": summary.updated_alerts,
        "recovered_alerts": summary.recovered_alerts,
        "skipped_alerts": summary.skipped_alerts,
        "failed_projects": summary.failed_projects,
        "failed_tenants": summary.failed_tenants,
        "error_code": summary.error_code,
        "status": summary.status,
    }


def scan_business_alerts(
    *,
    tenant_id: uuid.UUID | None = None,
    dry_run: bool = False,
    trigger_type: str | None = None,
) -> tuple[ScanSummary, int]:
    """Run one evaluation cycle. Returns (summary, exit_code).

    Exit codes: 0 success / dry_run / skipped_lock / interrupted;
    1 partial or total failure (failed / partial_success).
    """
    import logging

    logger = logging.getLogger("app.cli.business_alerts")
    run_id = uuid.uuid4().hex
    trigger = trigger_type or os.environ.get("ALERT_SCAN_TRIGGER_TYPE", "manual")
    if trigger not in TRIGGER_TYPES:
        trigger = "manual"
    started = _utc_now()
    summary = ScanSummary(
        run_id=run_id,
        trigger_type=trigger,
        dry_run=dry_run,
        started_at=started,
        tenant_id=tenant_id,
    )

    try:
        tenants = list_active_tenants()
    except Exception as exc:  # noqa: BLE001 - surface startup failure clearly
        summary.status = "failed"
        summary.error_code = type(exc).__name__
        summary.finished_at = _utc_now()
        summary.duration_ms = max(
                0, int((summary.finished_at - started).total_seconds() * 1000)
            )
        log_event(
            logger, logging.INFO, "business_alert_scan_summary", **_summary_log_fields(summary)
        )
        return summary, 1

    if tenant_id is not None:
        if tenant_id not in {tid for tid, _ in tenants}:
            summary.status = "failed"
            summary.error_code = "tenant_not_found"
            summary.finished_at = _utc_now()
            summary.duration_ms = max(
                0, int((summary.finished_at - started).total_seconds() * 1000)
            )
            log_event(
                logger,
                logging.INFO,
                "business_alert_scan_summary",
                **_summary_log_fields(summary),
            )
            return summary, 2
        tenants = [(tid, code) for tid, code in tenants if tid == tenant_id]

    lock_conn = None
    lock_held = False
    if not dry_run:
        try:
            lock_conn = engine.connect()
            lock_held = bool(
                lock_conn.execute(
                    text("SELECT pg_try_advisory_lock(:key)"), {"key": ALERT_SCAN_LOCK_KEY}
                ).scalar()
            )
            lock_conn.commit()
        except Exception as exc:  # noqa: BLE001
            if lock_conn is not None:
                lock_conn.close()
            summary.status = "failed"
            summary.error_code = type(exc).__name__
            summary.finished_at = _utc_now()
            summary.duration_ms = max(
                0, int((summary.finished_at - started).total_seconds() * 1000)
            )
            log_event(
                logger,
                logging.INFO,
                "business_alert_scan_summary",
                **_summary_log_fields(summary),
            )
            return summary, 1
        if not lock_held:
            summary.status = "skipped_lock"
            summary.error_code = "lock_busy"
            summary.finished_at = _utc_now()
            summary.duration_ms = max(
                0, int((summary.finished_at - started).total_seconds() * 1000)
            )
            log_event(
                logger,
                logging.INFO,
                "business_alert_scan_summary",
                **_summary_log_fields(summary),
            )
            lock_conn.close()
            return summary, 0

    signal_state = {"stop": False}
    previous_handlers: dict[int, Any] = {}
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            previous_handlers[sig] = signal.getsignal(sig)
            signal.signal(sig, _interrupt_flag(signal_state))
        except (ValueError, OSError):  # non-main thread in tests
            pass

    interrupted = False
    try:
        for tid, _code in tenants:
            if signal_state["stop"]:
                interrupted = True
                break
            result = _evaluate_one_tenant(tid, dry_run=dry_run)
            summary.tenants.append(result)
            log_event(
                logger,
                logging.INFO,
                "business_alert_scan_tenant",
                **_tenant_log_fields(result, run_id, trigger),
            )
            summary.scanned_projects += result.scanned_projects
            if result.status in ("success", "dry_run"):
                summary.evaluated_projects += result.evaluated_projects
            summary.generated_alerts += result.generated_alerts
            summary.updated_alerts += result.updated_alerts
            summary.recovered_alerts += result.recovered_alerts
            summary.skipped_alerts += result.skipped_alerts
            if result.status == "failed":
                summary.failed_tenants += 1
                summary.failed_projects += result.failed_projects
    finally:
        for sig_key, handler in previous_handlers.items():
            try:
                signal.signal(sig_key, handler)
            except (ValueError, OSError):
                pass
        if lock_held and lock_conn is not None:
            try:
                lock_conn.execute(
                    text("SELECT pg_advisory_unlock(:key)"), {"key": ALERT_SCAN_LOCK_KEY}
                )
                lock_conn.commit()
            except Exception:  # noqa: BLE001 - connection close releases the lock anyway
                pass
        if lock_conn is not None:
            lock_conn.close()

    if interrupted:
        summary.status = "interrupted"
        summary.error_code = "signal"
        exit_code = 0
    elif summary.failed_tenants:
        completed_any = (
            summary.evaluated_projects > 0 or len(summary.tenants) > summary.failed_tenants
        )
        summary.status = "partial_success" if completed_any else "failed"
        summary.error_code = "tenant_failed"
        exit_code = 1
    elif dry_run:
        summary.status = "dry_run"
        exit_code = 0
    else:
        summary.status = "success"
        exit_code = 0
    summary.finished_at = _utc_now()
    summary.duration_ms = max(
                0, int((summary.finished_at - started).total_seconds() * 1000)
            )
    log_event(
        logger, logging.INFO, "business_alert_scan_summary", **_summary_log_fields(summary)
    )
    return summary, exit_code


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.business_alerts",
        description="Business alert background evaluation",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    evaluate = sub.add_parser("evaluate", help="Evaluate enabled alert rules")
    evaluate.add_argument(
        "--tenant-id",
        default=os.environ.get("ALERT_SCAN_TENANT_ID") or None,
        help="Evaluate a single tenant (default: all active tenants)",
    )
    evaluate.add_argument(
        "--dry-run",
        action="store_true",
        default=_env_bool("ALERT_SCAN_DRY_RUN"),
        help="Evaluate in transactions that are rolled back (no persisted writes)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse usage errors -> exit code 2
        return int(exc.code) if isinstance(exc.code, int) else 2
    if args.command != "evaluate":
        parser.print_usage(sys.stderr)
        return 2
    tenant_id: uuid.UUID | None
    try:
        tenant_id = _parse_uuid(args.tenant_id)
    except SystemExit:
        print("invalid --tenant-id: expected UUID", file=sys.stderr)
        return 2
    configure_logging()
    t0 = time.monotonic()
    _summary, code = scan_business_alerts(tenant_id=tenant_id, dry_run=bool(args.dry_run))
    _ = t0
    return code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
