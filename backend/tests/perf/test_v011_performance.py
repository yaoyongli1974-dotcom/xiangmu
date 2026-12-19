"""v0.11.0 performance acceptance on a real PostgreSQL dataset.

Scale (task book §13.1):
- tenant with 100 projects and tenant with 500 projects (separate tenants)
- one project with 10,000 cost entries and 1,000 cost sources (commitments) + 500 payables
- multi-level WBS (3 levels, 300 nodes)
- 90-day cash forecast

Targets:
- project business query P95 <= 500ms
- enterprise summary P95 <= 1000ms
- common detail query P95 <= 500ms
- 90-day cash forecast P95 <= 1000ms
- alert batch evaluation: no duplicate instances, bounded time
- WBS cost summary: no N+1 (bounded time)

Run explicitly (not part of default CI test selection):
    TEST_PG_PORT=55432 TEST_PG_ADMIN_PASSWORD=... pytest -q tests/perf
"""

from __future__ import annotations

import statistics
import time
import uuid
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.budget.models import ProjectBudget, ProjectBudgetItem, ProjectBudgetVersion
from app.modules.cost.models import CostCategory, CostCommitment, CostEntry
from app.modules.identity.models import TenantMembership, User
from app.modules.partners.models import BusinessPartner
from app.modules.payables.models import AccountPayable, PayableItem
from app.modules.project.models import Project
from app.modules.tenancy.models import MembershipRole, Role, Tenant
from app.modules.wbs.models import WBSNode
from app.modules.workbench import alerts, metrics

pytestmark = [pytest.mark.perf, pytest.mark.integration]


@pytest.fixture(autouse=True)
def clean_state():
    """Override tests/conftest.py::clean_state so the dataset seeded by
    ``perf_data`` survives between the measurements in this module."""
    yield


def _p95(samples: list[float]) -> float:
    ordered = sorted(samples)
    idx = max(0, int(round(0.95 * (len(ordered) - 1))))
    return ordered[idx]


def _measure(fn, rounds: int = 15) -> tuple[float, float]:
    for _ in range(3):
        fn()
    samples = []
    for _ in range(rounds):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000)
    return statistics.median(samples), _p95(samples)


def _bind(conn, tenant_id: uuid.UUID) -> None:
    conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})


def _seed_tenant(admin_engine, *, code: str, n_projects: int) -> dict:
    with Session(admin_engine) as session:
        tenant = Tenant(code=code, name=code, status="active")
        session.add(tenant)
        session.flush()
        user = User(
            email=f"{code}@example.com",
            password_hash="x",
            full_name="Perf",
            is_active=True,
        )
        session.add(user)
        session.flush()
        role = Role(
            tenant_id=tenant.id, code="tenant_admin", name="管理员", scope="tenant", is_builtin=True
        )
        session.add(role)
        session.flush()
        membership = TenantMembership(
            tenant_id=tenant.id, user_id=user.id, status="active"
        )
        session.add(membership)
        session.flush()
        session.add(MembershipRole(membership_id=membership.id, role_id=role.id))
        cats = {}
        for cat_code in ("MATERIAL", "SUBCONTRACT", "LABOR"):
            cat = CostCategory(
                tenant_id=tenant.id,
                code=cat_code,
                name=cat_code,
                status="active",
                sort_no=0,
            )
            session.add(cat)
            session.flush()
            cats[cat_code] = cat.id
        project_ids = []
        for i in range(n_projects):
            project = Project(
                tenant_id=tenant.id,
                code=f"P-{i}",
                project_no=f"PN-{i}",
                name=f"项目 {i}",
                status="active",
            )
            session.add(project)
            session.flush()
            project_ids.append(project.id)
            budget = ProjectBudget(
                tenant_id=tenant.id,
                project_id=project.id,
                currency="CNY",
                status="active",
            )
            session.add(budget)
            session.flush()
            version = ProjectBudgetVersion(
                tenant_id=tenant.id,
                project_id=project.id,
                budget_id=budget.id,
                version_no=1,
                change_type="initial",
                status="approved",
                total_amount=Decimal("1000000.00"),
            )
            session.add(version)
            session.flush()
            budget.effective_version_id = version.id
            session.add(
                ProjectBudgetItem(
                    tenant_id=tenant.id,
                    project_id=project.id,
                    version_id=version.id,
                    line_no=1,
                    cost_category_id=cats["MATERIAL"],
                    name="预算",
                    quantity=Decimal("1"),
                    unit_price=Decimal("1000000"),
                    amount=Decimal("1000000.00"),
                )
            )
        session.commit()
        return {
            "tenant_id": tenant.id,
            "user_id": user.id,
            "membership_id": membership.id,
            "project_ids": project_ids,
            "cats": cats,
        }


def _principal(t: dict) -> SimpleNamespace:
    return SimpleNamespace(
        tenant_id=t["tenant_id"],
        user_id=t["user_id"],
        membership_id=t["membership_id"],
        permissions=frozenset({"*"}),
        roles=("tenant_admin",),
    )


def _seed_heavy_project(
    admin_engine, tenant_id: uuid.UUID, project_id: uuid.UUID, cat_id: uuid.UUID
) -> None:
    with Session(admin_engine) as session:
        partner = BusinessPartner(
            tenant_id=tenant_id,
            partner_no="SUP-1",
            name="供应商",
            partner_category="supplier",
            status="active",
        )
        session.add(partner)
        session.flush()
        roots = []
        for i in range(10):
            node = WBSNode(
                tenant_id=tenant_id,
                project_id=project_id,
                code=f"R{i}",
                name=f"根 {i}",
                node_type="phase",
                sort_order=0,
                status="active",
            )
            session.add(node)
            session.flush()
            roots.append(node.id)
        children = []
        for i, root in enumerate(roots):
            for j in range(10):
                node = WBSNode(
                    tenant_id=tenant_id,
                    project_id=project_id,
                    parent_id=root,
                    code=f"R{i}-C{j}",
                    name=f"子 {i}-{j}",
                    node_type="work_package",
                    sort_order=0,
                    status="active",
                )
                session.add(node)
                session.flush()
                children.append(node.id)
        leaves = list(children)
        for i, child in enumerate(children):
            for k in range(2):
                node = WBSNode(
                    tenant_id=tenant_id,
                    project_id=project_id,
                    parent_id=child,
                    code=f"R{i}-C{i % 10}-L{k}",
                    name=f"叶 {i}-{k}",
                    node_type="other",
                    sort_order=0,
                    status="active",
                )
                session.add(node)
                session.flush()
                leaves.append(node.id)
        assert len(leaves) == 300

        base_day = date.today() - timedelta(days=89)
        entries = []
        for i in range(10000):
            entries.append(
                CostEntry(
                    tenant_id=tenant_id,
                    project_id=project_id,
                    entry_no=f"CE-{i}",
                    entry_type="actual",
                    source_domain="material_issue",
                    source_id=uuid.uuid4(),
                    source_line_id=uuid.uuid4(),
                    cost_category_id=cat_id,
                    wbs_node_id=leaves[i % len(leaves)],
                    amount=Decimal("100.00"),
                    occurred_at=base_day + timedelta(days=i % 90),
                    status="posted",
                )
            )
        session.add_all(entries)
        commitments = []
        for i in range(1000):
            commitments.append(
                CostCommitment(
                    tenant_id=tenant_id,
                    project_id=project_id,
                    source_domain="purchase_order",
                    source_id=uuid.uuid4(),
                    source_line_id=uuid.uuid4(),
                    source_version=1,
                    cost_category_id=cat_id,
                    wbs_node_id=leaves[i % len(leaves)],
                    commitment_amount=Decimal("100.00"),
                    fulfilled_amount=Decimal("50.00"),
                    currency="CNY",
                    status="active",
                )
            )
        session.add_all(commitments)
        for i in range(500):
            due = date.today() + timedelta(days=(i % 120) - 30)
            payable = AccountPayable(
                tenant_id=tenant_id,
                project_id=project_id,
                payable_no=f"AP-{i}",
                counterparty_id=partner.id,
                currency="CNY",
                source_domain="purchase_receipt",
                source_id=uuid.uuid4(),
                cost_category_id=cat_id,
                total_amount=Decimal("1000.00"),
                paid_amount=Decimal("0.00"),
                status="open",
                due_date=due,
            )
            session.add(payable)
            session.flush()
            session.add(
                PayableItem(
                    tenant_id=tenant_id,
                    project_id=project_id,
                    payable_id=payable.id,
                    line_no=1,
                    source_line_id=uuid.uuid4(),
                    description="应付",
                    amount=Decimal("1000.00"),
                    paid_amount=Decimal("0.00"),
                    due_date=due,
                    status="open",
                )
            )
        session.commit()


class _RealSession(Session):
    """ORM Session over a transaction bound to app.tenant_id (RLS runtime role)."""


def _run_with_tenant(engine, tenant_id, fn):
    bind_sql = text("SELECT set_config('app.tenant_id', :t, true)")
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            conn.execute(bind_sql, {"t": str(tenant_id)})
            with _RealSession(
                bind=conn,
                expire_on_commit=False,
                join_transaction_mode="create_savepoint",
            ) as session:
                conn.execute(bind_sql, {"t": str(tenant_id)})
                return fn(session)
        finally:
            if trans.is_active:
                trans.commit()


@pytest.fixture(scope="module")
def perf_data(database, admin_engine):
    suffix = uuid.uuid4().hex[:6]
    t100 = _seed_tenant(admin_engine, code=f"perf100-{suffix}", n_projects=100)
    t500 = _seed_tenant(admin_engine, code=f"perf500-{suffix}", n_projects=500)
    heavy_pid = t100["project_ids"][0]
    _seed_heavy_project(admin_engine, t100["tenant_id"], heavy_pid, t100["cats"]["MATERIAL"])
    return {"t100": t100, "t500": t500, "heavy_pid": heavy_pid}


def test_project_metrics_p95_under_500ms(runtime_engine, perf_data):
    t = perf_data["t100"]
    pid = perf_data["heavy_pid"]
    principal = _principal(t)
    from app.modules.contracts.access import accessible_project_ids

    def run():
        _run_with_tenant(
            runtime_engine,
            t["tenant_id"],
            lambda s: (
                accessible_project_ids(s, principal, "business.read"),
                metrics.get_project_business_metrics(s, t["tenant_id"], pid),
            ),
        )

    median, p95 = _measure(run)
    print(f"project_business_metrics median={median:.1f}ms p95={p95:.1f}ms")
    assert p95 <= 500, f"project business P95 {p95:.1f}ms > 500ms"


def test_project_detail_queries_p95_under_500ms(runtime_engine, perf_data):
    t = perf_data["t100"]
    pid = perf_data["heavy_pid"]
    median, p95 = _measure(
        lambda: _run_with_tenant(
            runtime_engine,
            t["tenant_id"],
            lambda s: metrics.get_project_cost_variance(
                s, t["tenant_id"], pid, dimension="category"
            ),
        )
    )
    print(f"project_cost_variance median={median:.1f}ms p95={p95:.1f}ms")
    assert p95 <= 500
    median2, p95_2 = _measure(
        lambda: _run_with_tenant(
            runtime_engine,
            t["tenant_id"],
            lambda s: metrics.get_project_cost_trend(s, t["tenant_id"], pid),
        )
    )
    print(f"project_cost_trend median={median2:.1f}ms p95={p95_2:.1f}ms")
    assert p95_2 <= 500


def test_enterprise_summary_100_and_500_projects_p95_under_1000ms(runtime_engine, perf_data):
    for key in ("t100", "t500"):
        t = perf_data[key]
        principal = _principal(t)
        median, p95 = _measure(
            lambda t=t, principal=principal: _run_with_tenant(
                runtime_engine,
                t["tenant_id"],
                lambda s: metrics.get_enterprise_business_metrics(s, principal),
            ),
            rounds=8,
        )
        print(f"enterprise_{key} median={median:.1f}ms p95={p95:.1f}ms")
        assert p95 <= 1000, f"enterprise {key} P95 {p95:.1f}ms > 1000ms"


def test_cash_forecast_90d_p95_under_1000ms(runtime_engine, perf_data):
    t = perf_data["t100"]
    pid = perf_data["heavy_pid"]
    median, p95 = _measure(
        lambda: _run_with_tenant(
            runtime_engine,
            t["tenant_id"],
            lambda s: metrics.get_project_cash_forecast(s, t["tenant_id"], pid),
        )
    )
    print(f"cash_forecast_90d median={median:.1f}ms p95={p95:.1f}ms")
    assert p95 <= 1000


def test_alert_batch_evaluation_no_duplicates(runtime_engine, perf_data):
    t = perf_data["t100"]
    pid = perf_data["heavy_pid"]
    t0 = time.perf_counter()
    res1 = _run_with_tenant(
        runtime_engine, t["tenant_id"], lambda s: _eval(s, t["tenant_id"], pid)
    )
    res2 = _run_with_tenant(
        runtime_engine, t["tenant_id"], lambda s: _eval(s, t["tenant_id"], pid)
    )
    elapsed = (time.perf_counter() - t0) * 1000
    print(f"alert_eval twice={elapsed:.1f}ms first={res1} second={res2}")
    with runtime_engine.connect() as conn:
        tr = conn.begin()
        _bind(conn, t["tenant_id"])
        for row in conn.execute(text(
            "SELECT rule_code, scope_type, scope_id, status, trigger_count "
            "FROM business_alert_instances WHERE project_id=:p ORDER BY rule_code"
        ), {"p": pid}).all():
            print("INST", row)
        tr.rollback()
    assert res2[0] == 0  # no new triggers on second evaluation
    with runtime_engine.connect() as conn:
        trans = conn.begin()
        try:
            _bind(conn, t["tenant_id"])
            dups = conn.execute(
                text(
                    "SELECT count(*) FROM (SELECT fingerprint FROM business_alert_instances "
                    "WHERE status IN ('OPEN','ASSIGNED','ESCALATED') GROUP BY fingerprint "
                    "HAVING count(*) > 1) x"
                )
            ).scalar_one()
            assert dups == 0
            total = conn.execute(
                text("SELECT count(*) FROM business_alert_instances WHERE project_id = :p"),
                {"p": pid},
            ).scalar_one()
            print(f"alert instances for heavy project: {total}")
        finally:
            if trans.is_active:
                trans.commit()


def _eval(session, tenant_id, project_id):
    res = alerts.evaluate_project(session, tenant_id, project_id)
    session.commit()
    return res["triggered"], res["refreshed"], res["recovered"]


def test_wbs_costs_no_n_plus_one(runtime_engine, perf_data):
    t = perf_data["t100"]
    pid = perf_data["heavy_pid"]
    median, p95 = _measure(
        lambda: _run_with_tenant(
            runtime_engine,
            t["tenant_id"],
            lambda s: metrics.get_project_wbs_costs(s, t["tenant_id"], pid),
        ),
        rounds=8,
    )
    print(f"wbs_costs(300 nodes, 10k entries) median={median:.1f}ms p95={p95:.1f}ms")
    assert p95 <= 2000
