"""DB: v0.9.0 -> v0.9.1 receipt fingerprint upgrade drill preserves history."""

from __future__ import annotations

import hashlib
import uuid

import pytest
from conftest import ADMIN_MAINT_URL, make_alembic_config
from sqlalchemy import create_engine, text

from alembic import command

pytestmark = pytest.mark.db

HEAD = "0018_v091_receipt_fingerprint"
PREV = "0017_v090_business"


@pytest.fixture
def drill_database():
    name = f"xiangmu_mig_v091_{uuid.uuid4().hex[:10]}"
    admin = create_engine(ADMIN_MAINT_URL, isolation_level="AUTOCOMMIT", future=True)
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    url = ADMIN_MAINT_URL.rsplit("/", 1)[0] + f"/{name}"
    try:
        yield url
    finally:
        with admin.connect() as connection:
            connection.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :name AND pid <> pg_backend_pid()"
                ),
                {"name": name},
            )
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        admin.dispose()


def _expected_fingerprint(values: list[str]) -> str:
    return hashlib.sha256("\u241f".join(values).encode("utf-8")).hexdigest()


def test_v091_upgrade_backfills_fingerprints_and_downgrade_keeps_rows(drill_database) -> None:
    config = make_alembic_config(drill_database)
    command.upgrade(config, PREV)
    engine = create_engine(drill_database, future=True)

    with engine.begin() as conn:
        tenant_id = conn.execute(
            text("INSERT INTO tenants (code, name) VALUES ('drill91', '演练 0.9.1') RETURNING id")
        ).scalar_one()
        project_id = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'P-91', 'v0.9.1 演练项目', 'active') RETURNING id"
            ),
            {"t": tenant_id},
        ).scalar_one()
        contract_id = conn.execute(
            text(
                "INSERT INTO contracts (id, tenant_id, project_id, contract_no, contract_name, "
                "contract_type, counterparty_name, original_amount, current_amount, status) "
                "VALUES (gen_random_uuid(), :t, :p, 'HT-91', '既有合同', 'construction', '业主', "
                "'100000.00', '110000.00', 'active') RETURNING id"
            ),
            {"t": tenant_id, "p": project_id},
        ).scalar_one()
        plan_id = conn.execute(
            text(
                "INSERT INTO payment_plans (id, tenant_id, contract_id, plan_no, "
                "installment_name, planned_amount, planned_date, status) "
                "VALUES (gen_random_uuid(), :t, :c, 'PLAN-91', '首款', '60000.00', "
                "DATE '2026-01-01', 'pending') RETURNING id"
            ),
            {"t": tenant_id, "c": contract_id},
        ).scalar_one()
        receipt_id = conn.execute(
            text(
                "INSERT INTO payment_receipts (id, tenant_id, contract_id, payment_plan_id, "
                "receipt_no, received_amount, received_at, payment_method, reference_no, "
                "description, status, idempotency_key) "
                "VALUES (gen_random_uuid(), :t, :c, :pl, 'SK-91', '20000.00', "
                "DATE '2026-02-01', 'transfer', 'BANK-91', '历史收款', 'active', 'key-91') "
                "RETURNING id"
            ),
            {"t": tenant_id, "c": contract_id, "pl": plan_id},
        ).scalar_one()
        plain_id = conn.execute(
            text(
                "INSERT INTO payment_receipts (id, tenant_id, contract_id, receipt_no, "
                "received_amount, received_at, payment_method, status) "
                "VALUES (gen_random_uuid(), :t, :c, 'SK-91-PLAIN', '5000.00', "
                "DATE '2026-02-02', 'cash', 'active') RETURNING id"
            ),
            {"t": tenant_id, "c": contract_id},
        ).scalar_one()

    command.upgrade(config, HEAD)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
        cols = {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'payment_receipts'"
                )
            ).all()
        }
        assert "request_fingerprint" in cols

        row = conn.execute(
            text(
                "SELECT receipt_no, payment_plan_id, received_amount::text, received_at::text, "
                "payment_method, reference_no, description, request_fingerprint "
                "FROM payment_receipts WHERE id = :i"
            ),
            {"i": receipt_id},
        ).one()
        assert row[0] == "SK-91"
        assert row[7] == _expected_fingerprint(
            [
                str(contract_id),
                str(plan_id),
                "SK-91",
                "20000.00",
                "2026-02-01",
                "transfer",
                "BANK-91",
                "历史收款",
            ]
        )
        plain = conn.execute(
            text("SELECT request_fingerprint FROM payment_receipts WHERE id = :i"),
            {"i": plain_id},
        ).scalar_one()
        assert plain == _expected_fingerprint(
            [
                str(contract_id),
                "\u2400",
                "SK-91-PLAIN",
                "5000.00",
                "2026-02-02",
                "cash",
                "\u2400",
                "\u2400",
            ]
        )
        assert conn.execute(text("SELECT count(*) FROM payment_receipts")).scalar_one() == 2

    command.downgrade(config, PREV)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == PREV
        cols = {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'payment_receipts'"
                )
            ).all()
        }
        assert "request_fingerprint" not in cols
        # Downgrade never deletes business history: receipts and their keys survive.
        assert conn.execute(text("SELECT count(*) FROM payment_receipts")).scalar_one() == 2
        assert conn.execute(
            text("SELECT idempotency_key FROM payment_receipts WHERE id = :i"),
            {"i": receipt_id},
        ).scalar_one() == "key-91"

    command.upgrade(config, HEAD)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
        assert conn.execute(
            text(
                "SELECT count(*) FROM payment_receipts WHERE request_fingerprint IS NOT NULL"
            )
        ).scalar_one() == 2
    engine.dispose()
