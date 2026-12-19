"""v0.11.1 R-01: business alert scheduler CLI, RLS tenant traversal, lock and isolation."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import uuid
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.cli import business_alerts
from app.core import tenant_context
from app.core.db import engine as app_engine
from app.modules.workbench import alerts as alert_service

pytestmark = pytest.mark.integration


def _seed_overspend_project(
    admin_engine,
    code: str,
    *,
    tenant_status: str = "active",
    deleted_tenant: bool = False,
    budget: str = "100.00",
    actual: str = "150.00",
) -> tuple[uuid.UUID, uuid.UUID]:
    """Create tenant/project with effective budget and actual cost -> alert signals."""
    with admin_engine.begin() as conn:
        tenant_id = conn.execute(
            text(
                "INSERT INTO tenants (code, name, status, deleted_at) VALUES "
                "(:c, :n, :s, CASE WHEN :del THEN now() ELSE NULL END) RETURNING id"
            ),
            {"c": code, "n": f"租户 {code}", "s": tenant_status, "del": deleted_tenant},
        ).scalar_one()
        project_id = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, :c, :n, 'active') RETURNING id"
            ),
            {"t": tenant_id, "c": f"P-{code}", "n": f"项目 {code}"},
        ).scalar_one()
        category_id = conn.execute(
            text(
                "INSERT INTO cost_categories (id, tenant_id, code, name, status) "
                "VALUES (gen_random_uuid(), :t, 'MATERIAL', '材料成本', 'active') RETURNING id"
            ),
            {"t": tenant_id},
        ).scalar_one()
        budget_id = conn.execute(
            text(
                "INSERT INTO project_budgets (id, tenant_id, project_id, currency, status) "
                "VALUES (gen_random_uuid(), :t, :p, 'CNY', 'active') RETURNING id"
            ),
            {"t": tenant_id, "p": project_id},
        ).scalar_one()
        version_id = conn.execute(
            text(
                "INSERT INTO project_budget_versions (id, tenant_id, project_id, budget_id, "
                "version_no, status, change_type, tax_included, total_amount) VALUES "
                "(gen_random_uuid(), :t, :p, :b, 1, 'approved', 'initial', true, :amt) RETURNING id"
            ),
            {"t": tenant_id, "p": project_id, "b": budget_id, "amt": budget},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO project_budget_items (id, tenant_id, project_id, version_id, "
                "line_no, cost_category_id, name, quantity, unit_price, amount, tax_included) "
                "VALUES (gen_random_uuid(), :t, :p, :v, 1, :c, '预算项', 1, :amt, :amt, true)"
            ),
            {"t": tenant_id, "p": project_id, "v": version_id, "c": category_id, "amt": budget},
        )
        conn.execute(
            text("UPDATE project_budgets SET effective_version_id = :v WHERE id = :b"),
            {"v": version_id, "b": budget_id},
        )
        conn.execute(
            text(
                "INSERT INTO cost_entries (id, tenant_id, project_id, entry_no, entry_type, "
                "source_domain, source_id, source_line_id, cost_category_id, amount, "
                "occurred_at, status) VALUES (gen_random_uuid(), :t, :p, :no, 'actual', "
                "'material_issue', gen_random_uuid(), gen_random_uuid(), :c, :amt, :d, 'posted')"
            ),
            {
                "t": tenant_id,
                "p": project_id,
                "no": f"CE-{code}-1",
                "c": category_id,
                "amt": actual,
                "d": date.today(),
            },
        )
        return tenant_id, project_id


def _alert_count(admin_engine, tenant_id: uuid.UUID) -> int:
    with admin_engine.connect() as conn:
        return int(
            conn.execute(
                text("SELECT count(*) FROM business_alert_instances WHERE tenant_id = :t"),
                {"t": tenant_id},
            ).scalar_one()
        )


def test_cli_evaluates_all_tenants_and_creates_alerts(admin_engine, capsys) -> None:
    t1, _ = _seed_overspend_project(admin_engine, "cli-a")
    t2, _ = _seed_overspend_project(admin_engine, "cli-b")
    _deleted_tenant = _seed_overspend_project(admin_engine, "cli-deleted", deleted_tenant=True)[0]

    code = business_alerts.main(["evaluate"])
    assert code == 0
    assert _alert_count(admin_engine, t1) >= 2
    assert _alert_count(admin_engine, t2) >= 2
    assert _alert_count(admin_engine, _deleted_tenant) == 0

    lines = [
        json.loads(line)
        for line in capsys.readouterr().out.splitlines()
        if line.strip().startswith("{")
    ]
    summary = next(line for line in lines if line.get("message") == "business_alert_scan_summary")
    assert summary["status"] == "success"
    assert summary["scanned_projects"] == 2
    assert summary["evaluated_projects"] == 2
    assert summary["generated_alerts"] >= 4
    assert summary["failed_projects"] == 0
    assert summary["failed_tenants"] == 0
    for key in (
        "run_id",
        "started_at",
        "finished_at",
        "duration_ms",
        "trigger_type",
        "tenant_id",
        "scanned_projects",
        "evaluated_projects",
        "generated_alerts",
        "updated_alerts",
        "skipped_alerts",
        "failed_projects",
        "error_code",
        "status",
    ):
        assert key in summary
    tenant_lines = [line for line in lines if line.get("message") == "business_alert_scan_tenant"]
    assert len(tenant_lines) == 2


def test_cli_single_tenant_and_invalid_args(admin_engine, capsys) -> None:
    t1, _ = _seed_overspend_project(admin_engine, "one-a")
    t2, _ = _seed_overspend_project(admin_engine, "one-b")

    assert business_alerts.main(["evaluate", "--tenant-id", str(t1)]) == 0
    assert _alert_count(admin_engine, t1) >= 2
    assert _alert_count(admin_engine, t2) == 0

    # invalid UUID -> usage/config exit code 2
    assert business_alerts.main(["evaluate", "--tenant-id", "not-a-uuid"]) == 2
    # unknown tenant -> 2
    assert business_alerts.main(["evaluate", "--tenant-id", str(uuid.uuid4())]) == 2
    # missing subcommand -> 2
    assert business_alerts.main([]) == 2
    assert business_alerts.main(["evaluate", "--unknown-flag"]) == 2


def test_cli_no_tenants_returns_success(admin_engine, capsys) -> None:
    # only deleted/inactive tenants -> nothing to scan
    _seed_overspend_project(admin_engine, "no-active", tenant_status="disabled")
    assert business_alerts.main(["evaluate"]) == 0
    lines = [
        json.loads(line)
        for line in capsys.readouterr().out.splitlines()
        if line.strip().startswith("{")
    ]
    summary = next(line for line in lines if line.get("message") == "business_alert_scan_summary")
    assert summary["status"] == "success"
    assert summary["scanned_projects"] == 0


def test_cli_dry_run_does_not_persist(admin_engine, capsys) -> None:
    t1, _ = _seed_overspend_project(admin_engine, "dry-a")
    assert business_alerts.main(["evaluate", "--dry-run"]) == 0
    assert _alert_count(admin_engine, t1) == 0
    lines = [
        json.loads(line)
        for line in capsys.readouterr().out.splitlines()
        if line.strip().startswith("{")
    ]
    summary = next(line for line in lines if line.get("message") == "business_alert_scan_summary")
    assert summary["status"] == "dry_run"
    assert summary["generated_alerts"] >= 2

    # dry-run enabled via environment variable
    os.environ["ALERT_SCAN_DRY_RUN"] = "true"
    try:
        assert business_alerts.main(["evaluate"]) == 0
    finally:
        os.environ.pop("ALERT_SCAN_DRY_RUN", None)
    assert _alert_count(admin_engine, t1) == 0


def test_cli_idempotent_rerun_updates_active_alert(admin_engine) -> None:
    t1, _ = _seed_overspend_project(admin_engine, "idem-a")
    assert business_alerts.main(["evaluate"]) == 0
    count1 = _alert_count(admin_engine, t1)
    assert count1 >= 2
    with admin_engine.connect() as conn:
        max_trigger = conn.execute(
            text("SELECT max(trigger_count) FROM business_alert_instances WHERE tenant_id = :t"),
            {"t": t1},
        ).scalar_one()
    assert max_trigger == 1

    assert business_alerts.main(["evaluate", "--tenant-id", str(t1)]) == 0
    assert _alert_count(admin_engine, t1) == count1  # no duplicates
    with admin_engine.connect() as conn:
        triggers = (
            conn.execute(
                text("SELECT trigger_count FROM business_alert_instances WHERE tenant_id = :t"),
                {"t": t1},
            )
            .scalars()
            .all()
        )
        events = conn.execute(
            text("SELECT count(*) FROM business_alert_events WHERE tenant_id = :t"),
            {"t": t1},
        ).scalar_one()
    assert all(value == 2 for value in triggers)
    assert events == count1  # only initial triggers, refresh does not add events


def test_cli_lock_conflict_and_recovery(admin_engine, runtime_engine, capsys) -> None:
    t1, _ = _seed_overspend_project(admin_engine, "lock-a")
    holder = app_engine.connect()
    try:
        acquired = holder.execute(
            text("SELECT pg_try_advisory_lock(:k)"), {"k": business_alerts.ALERT_SCAN_LOCK_KEY}
        ).scalar()
        assert acquired is True
        holder.commit()

        assert business_alerts.main(["evaluate"]) == 0
        assert _alert_count(admin_engine, t1) == 0
        lines = [
            json.loads(line)
            for line in capsys.readouterr().out.splitlines()
            if line.strip().startswith("{")
        ]
        summary = next(
            line for line in lines if line.get("message") == "business_alert_scan_summary"
        )
        assert summary["status"] == "skipped_lock"
        assert summary["error_code"] == "lock_busy"
    finally:
        holder.execute(
            text("SELECT pg_advisory_unlock(:k)"), {"k": business_alerts.ALERT_SCAN_LOCK_KEY}
        )
        holder.commit()
        holder.close()

    # second connection can now acquire it; normal run works again
    with runtime_engine.connect() as probe:
        assert probe.execute(
            text("SELECT pg_try_advisory_lock(:k)"), {"k": business_alerts.ALERT_SCAN_LOCK_KEY}
        ).scalar()
        probe.execute(
            text("SELECT pg_advisory_unlock(:k)"), {"k": business_alerts.ALERT_SCAN_LOCK_KEY}
        )
        probe.commit()
    assert business_alerts.main(["evaluate"]) == 0
    assert _alert_count(admin_engine, t1) >= 2

    # after a normal run the lock is released (session-level lock was unlocked)
    with app_engine.connect() as probe:
        assert probe.execute(
            text("SELECT pg_try_advisory_lock(:k)"), {"k": business_alerts.ALERT_SCAN_LOCK_KEY}
        ).scalar()
        probe.execute(
            text("SELECT pg_advisory_unlock(:k)"), {"k": business_alerts.ALERT_SCAN_LOCK_KEY}
        )
        probe.commit()


def test_cli_tenant_failure_isolation_and_context_cleanup(admin_engine, monkeypatch) -> None:
    bad, _ = _seed_overspend_project(admin_engine, "fail-a")
    good, _ = _seed_overspend_project(admin_engine, "fail-b")
    original = alert_service.evaluate_tenant_projects
    seen: list[uuid.UUID] = []

    def flaky(session, tenant_id, *, project_id=None):  # type: ignore[no-untyped-def]
        seen.append(tenant_id)
        # verify the RLS GUC is bound to the tenant we are evaluating
        bound = session.execute(text("SELECT current_setting('app.tenant_id', true)")).scalar_one()
        assert bound == str(tenant_id)
        if tenant_id == bad:
            raise RuntimeError("boom")
        return original(session, tenant_id, project_id=project_id)

    monkeypatch.setattr(alert_service, "evaluate_tenant_projects", flaky)
    code = business_alerts.main(["evaluate"])
    assert code == 1
    assert set(seen) == {bad, good}
    assert _alert_count(admin_engine, bad) == 0
    assert _alert_count(admin_engine, good) >= 2
    assert tenant_context.current() is None

    # failed tenant can be retried independently once healthy
    monkeypatch.setattr(alert_service, "evaluate_tenant_projects", original)
    assert business_alerts.main(["evaluate", "--tenant-id", str(bad)]) == 0
    assert _alert_count(admin_engine, bad) >= 2


def test_cli_sigterm_stops_after_current_tenant(admin_engine, monkeypatch, capsys) -> None:
    t1, _ = _seed_overspend_project(admin_engine, "sig-a")
    t2, _ = _seed_overspend_project(admin_engine, "sig-b")
    original = alert_service.evaluate_tenant_projects
    calls: list[uuid.UUID] = []

    def with_signal(session, tenant_id, *, project_id=None):  # type: ignore[no-untyped-def]
        calls.append(tenant_id)
        result = original(session, tenant_id, project_id=project_id)
        os.kill(os.getpid(), signal.SIGTERM)
        return result

    monkeypatch.setattr(alert_service, "evaluate_tenant_projects", with_signal)
    code = business_alerts.main(["evaluate"])
    assert code == 0
    assert len(calls) == 1  # current tenant committed, remaining tenant skipped
    first = calls[0]
    second = t2 if first == t1 else t1
    assert _alert_count(admin_engine, first) >= 2
    assert _alert_count(admin_engine, second) == 0
    lines = [
        json.loads(line)
        for line in capsys.readouterr().out.splitlines()
        if line.strip().startswith("{")
    ]
    summary = next(line for line in lines if line.get("message") == "business_alert_scan_summary")
    assert summary["status"] == "interrupted"
    assert summary["error_code"] == "signal"


def test_cli_runtime_tenant_list_function_and_rls(admin_engine, runtime_engine) -> None:
    active, _ = _seed_overspend_project(admin_engine, "rls-active")
    deleted, _ = _seed_overspend_project(admin_engine, "rls-del", deleted_tenant=True)
    inactive, _ = _seed_overspend_project(admin_engine, "rls-inactive", tenant_status="disabled")

    with runtime_engine.connect() as conn:
        trans = conn.begin()
        try:
            # no tenant context: direct tenants access sees nothing
            assert conn.execute(text("SELECT count(*) FROM tenants")).scalar_one() == 0
            # narrow scheduler function exposes only active non-deleted tenants
            rows = conn.execute(
                text("SELECT tenant_id, tenant_code FROM app_list_active_tenants()")
            ).all()
            ids = {row[0] for row in rows}
            assert active in ids
            assert deleted not in ids
            assert inactive not in ids
            # function is SECURITY DEFINER and returns only tenant_id/tenant_code
            fn_row = conn.execute(
                text(
                    "SELECT prosecdef, proargnames, proconfig, prosrc, "
                    "pg_get_userbyid(proowner) FROM pg_proc "
                    "WHERE proname = 'app_list_active_tenants'"
                )
            ).one()
            assert fn_row[0] is True
            assert set(fn_row[1]) == {"tenant_id", "tenant_code"}
            assert fn_row[2] == ["search_path=pg_catalog"]
            assert "public.tenants" in fn_row[3]
            assert fn_row[4] == "migration_owner"
            # PUBLIC has no EXECUTE; only the runtime role may call the helper.
            assert (
                conn.execute(
                    text(
                        "SELECT has_function_privilege("
                        "'public', 'public.app_list_active_tenants()', 'EXECUTE')"
                    )
                ).scalar_one()
                is False
            )
            assert (
                conn.execute(
                    text(
                        "SELECT has_function_privilege("
                        "'app_runtime', 'public.app_list_active_tenants()', 'EXECUTE')"
                    )
                ).scalar_one()
                is True
            )
            # Runtime role cannot create objects in public nor replace the
            # SECURITY DEFINER function, and is not privileged / bypassrls.
            assert (
                conn.execute(
                    text("SELECT has_schema_privilege('app_runtime', 'public', 'CREATE')")
                ).scalar_one()
                is False
            )
            role = conn.execute(
                text(
                    "SELECT rolsuper, rolbypassrls, rolcreaterole, rolcreatedb "
                    "FROM pg_roles WHERE rolname = 'app_runtime'"
                )
            ).one()
            assert tuple(role) == (False, False, False, False)
            migration_role = conn.execute(
                text(
                    "SELECT rolsuper, rolbypassrls, rolcreaterole, rolcreatedb "
                    "FROM pg_roles WHERE rolname = 'migration_owner'"
                )
            ).one()
            assert tuple(migration_role) == (False, False, False, False)
        finally:
            trans.rollback()

    # app_runtime must not be able to replace the SECURITY DEFINER function or
    # create objects in the public schema.
    with runtime_engine.connect() as conn:
        trans = conn.begin()
        try:
            with pytest.raises(DBAPIError) as excinfo:
                conn.execute(
                    text(
                        "CREATE OR REPLACE FUNCTION public.app_list_active_tenants() "
                        "RETURNS TABLE(tenant_id uuid, tenant_code text) "
                        "LANGUAGE sql SECURITY DEFINER AS $$ SELECT NULL::uuid, NULL::text $$"
                    )
                )
            assert (
                "permission denied" in str(excinfo.value).lower()
                or "must be owner" in str(excinfo.value).lower()
            )
        finally:
            trans.rollback()
        trans = conn.begin()
        try:
            with pytest.raises(DBAPIError):
                conn.execute(text("CREATE TABLE public.scheduler_acl_probe (id int)"))
        finally:
            trans.rollback()

    # scheduler function is read-only; app_runtime cannot mutate other tenants
    with runtime_engine.connect() as conn:
        trans = conn.begin()
        try:
            no_context = conn.execute(text("UPDATE tenants SET name = 'hacked'"))
            assert no_context.rowcount == 0
            conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(active)})
            other = conn.execute(
                text("UPDATE tenants SET name = 'hacked' WHERE id = :t"), {"t": deleted}
            )
            assert other.rowcount == 0
        finally:
            trans.rollback()


def test_module_invocation_subprocess_dry_run(admin_engine) -> None:
    _seed_overspend_project(admin_engine, "subproc-a")
    env = dict(os.environ)
    env.update(
        {
            "ENV": "test",
            "PYTHONPATH": os.getcwd(),
        }
    )
    proc = subprocess.run(
        [sys.executable, "-m", "app.cli.business_alerts", "evaluate", "--dry-run"],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=os.getcwd(),
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    payloads = [
        json.loads(line) for line in proc.stdout.splitlines() if line.strip().startswith("{")
    ]
    summary = next(
        line for line in payloads if line.get("message") == "business_alert_scan_summary"
    )
    assert summary["status"] == "dry_run"
    assert summary["tenant_id"] is None
