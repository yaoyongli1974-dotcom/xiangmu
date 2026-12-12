"""Audit service. Events are written in the caller's transaction.

Critical operations treat the audit write as part of the business change: if
the insert fails the exception propagates and the request transaction rolls
back.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.audit_context import current_audit_context
from app.core.logging import log_event
from app.modules.audit.models import AuditEvent
from app.modules.audit.repository import add_event, list_events

logger = logging.getLogger(__name__)


def record_audit(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    action: str,
    resource_type: str,
    actor_user_id: uuid.UUID | None = None,
    actor_membership_id: uuid.UUID | None = None,
    resource_id: uuid.UUID | None = None,
    result: str = "success",
    reason: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditEvent:
    context = current_audit_context()
    event = AuditEvent(
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        result=result,
        request_id=context.request_id,
        source_ip=context.source_ip,
        user_agent=context.user_agent,
        reason=reason,
        event_metadata=metadata or {},
    )
    add_event(session, event)
    log_event(
        logger,
        logging.INFO,
        "audit.event",
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id else None,
        result=result,
    )
    return event


def query_events(session: Session, **kwargs: Any) -> tuple[list[AuditEvent], int]:
    return list_events(session, **kwargs)
