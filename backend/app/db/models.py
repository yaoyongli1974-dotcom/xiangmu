"""Import every model module so ``Base.metadata`` is complete."""

from __future__ import annotations

from app.db.base import Base
from app.modules.audit.models import AuditEvent
from app.modules.documents.models import FileObject
from app.modules.identity.models import TenantMembership, User, UserSession
from app.modules.organization.models import Organization
from app.modules.project.models import Project, ProjectMembership
from app.modules.tenancy.models import (
    MembershipRole,
    Permission,
    Role,
    RolePermission,
    Tenant,
)

__all__ = [
    "AuditEvent",
    "Base",
    "FileObject",
    "MembershipRole",
    "Organization",
    "Permission",
    "Project",
    "ProjectMembership",
    "Role",
    "RolePermission",
    "Tenant",
    "TenantMembership",
    "User",
    "UserSession",
]
