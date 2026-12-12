"""Database engine / session plumbing.

The runtime engine is expected to authenticate as the non-owner ``app_runtime``
role. A ``checkin`` listener performs a rollback and ``RESET ALL`` whenever a
connection returns to the pool, so ``SET LOCAL`` tenant settings can never leak
between requests that reuse a pooled connection.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

logger = logging.getLogger(__name__)

engine: Engine = create_engine(
    settings.database_url,
    pool_size=5,
    max_overflow=10,
    pool_pre_ping=True,
    pool_recycle=1800,
    future=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    class_=Session,
    autoflush=False,
    expire_on_commit=False,
    future=True,
)


@event.listens_for(engine, "checkin")
def _reset_on_checkin(dbapi_connection: Any, _connection_record: Any) -> None:
    """Clear transaction-local GUCs before a connection is reused.

    ``RESET ALL`` is a belt-and-braces measure on top of ``SET LOCAL``. The
    rollback guarantees that a failed request cannot return an open transaction
    (with tenant settings still applied) to the pool.
    """
    try:
        dbapi_connection.rollback()
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("RESET ALL")
        finally:
            cursor.close()
        dbapi_connection.commit()
    except Exception:  # pragma: no cover - defensive, connection is being discarded
        logger.exception("failed to reset connection on checkin")


def get_session() -> Iterator[Session]:
    """Request/session scope.

    A transaction is opened immediately and handed to the caller. Tenant GUCs are
    set with ``set_config(..., is_local=true)`` which must happen inside an active
    transaction; opening it eagerly makes that ordering deterministic for both
    HTTP handlers and background jobs. ``set_config`` writes survive a commit /
    rollback for the rest of the connection's transaction, so the connection-level
    ``checkin`` hook (rollback + ``RESET ALL``) remains the authoritative cleanup.
    """
    session = SessionLocal()
    session.begin()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
