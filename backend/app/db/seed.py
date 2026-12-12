"""Idempotent seed: permission catalog always; demo tenant/users when SEED_DEMO=1.

Run with ``python -m app.db.seed`` after ``alembic upgrade head``. This uses the
migration (DDL) connection because seeding is an administrative operation.
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.modules.tenancy.catalog import PERMISSIONS

logger = logging.getLogger(__name__)

DEMO_TENANT_CODE = "demo"

DEMO_USERS = (
    ("admin@example.com", "Demo Admin", "Demo12345", "tenant_owner"),
    ("member@example.com", "Demo Member", "Demo12345", "member"),
)


def seed_permissions(session: Session) -> None:
    for code, name, description in PERMISSIONS:
        session.execute(
            text(
                """
                INSERT INTO permissions (id, code, name, description)
                VALUES (gen_random_uuid(), :code, :name, :description)
                ON CONFLICT (code) DO UPDATE
                SET name = EXCLUDED.name, description = EXCLUDED.description
                """
            ),
            {"code": code, "name": name, "description": description},
        )


def seed_demo(session: Session) -> None:
    tenant_id = session.execute(
        text("SELECT id FROM tenants WHERE code = :code"), {"code": DEMO_TENANT_CODE}
    ).scalar_one_or_none()
    if tenant_id is None:
        tenant_id = uuid.uuid4()
        session.execute(
            text(
                "INSERT INTO tenants (id, code, name, status) "
                "VALUES (:id, :code, :name, 'active')"
            ),
            {"id": tenant_id, "code": DEMO_TENANT_CODE, "name": "Demo Tenant"},
        )
        logger.info("created demo tenant %s", tenant_id)
    else:
        logger.info("demo tenant already exists %s", tenant_id)

    from app.modules.tenancy.service import create_builtin_roles

    roles = create_builtin_roles(session, tenant_id)

    for email, full_name, password, role_code in DEMO_USERS:
        user_id = session.execute(
            text("SELECT id FROM users WHERE email = :email"), {"email": email}
        ).scalar_one_or_none()
        if user_id is None:
            user_id = uuid.uuid4()
            session.execute(
                text(
                    "INSERT INTO users (id, email, password_hash, full_name, is_active) "
                    "VALUES (:id, :email, :password_hash, :full_name, true)"
                ),
                {
                    "id": user_id,
                    "email": email,
                    "password_hash": hash_password(password),
                    "full_name": full_name,
                },
            )
        membership_id = session.execute(
            text(
                "SELECT id FROM tenant_memberships "
                "WHERE tenant_id = :tenant_id AND user_id = :user_id"
            ),
            {"tenant_id": tenant_id, "user_id": user_id},
        ).scalar_one_or_none()
        if membership_id is None:
            membership_id = uuid.uuid4()
            session.execute(
                text(
                    "INSERT INTO tenant_memberships (id, tenant_id, user_id, status) "
                    "VALUES (:id, :tenant_id, :user_id, 'active')"
                ),
                {"id": membership_id, "tenant_id": tenant_id, "user_id": user_id},
            )
        session.execute(
            text(
                "INSERT INTO membership_roles (id, membership_id, role_id) "
                "SELECT gen_random_uuid(), :membership_id, :role_id "
                "WHERE NOT EXISTS (SELECT 1 FROM membership_roles "
                "WHERE membership_id = :membership_id AND role_id = :role_id)"
            ),
            {"membership_id": membership_id, "role_id": roles[role_code].id},
        )

    # One demo project, seeded once.
    exists = session.execute(
        text("SELECT 1 FROM projects WHERE tenant_id = :tenant_id AND code = 'DEMO-001'"),
        {"tenant_id": tenant_id},
    ).scalar_one_or_none()
    if exists is None:
        session.execute(
            text(
                "INSERT INTO projects (id, tenant_id, code, name, status) "
                "VALUES (gen_random_uuid(), :tenant_id, 'DEMO-001', 'Demo Project', 'active')"
            ),
            {"tenant_id": tenant_id},
        )
    logger.info("demo tenant data ready")


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    engine = create_engine(settings.effective_migration_url)
    with Session(engine) as session:
        seed_permissions(session)
        if settings.seed_demo:
            seed_demo(session)
        session.commit()
    logger.info("seed complete (SEED_DEMO=%s)", settings.seed_demo)


if __name__ == "__main__":
    main()
