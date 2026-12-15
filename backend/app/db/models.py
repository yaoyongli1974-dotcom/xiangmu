"""Import every model module so ``Base.metadata`` is complete."""

from __future__ import annotations

from app.db.base import Base
from app.modules.audit.models import AuditEvent
from app.modules.commissioning.models import (
    Acceptance,
    CommissioningHistory,
    CommissioningItem,
    CommissioningTask,
)
from app.modules.documents.models import FileObject
from app.modules.engineering.models import EngineeringSystem
from app.modules.equipment.models import (
    ConstructionRecord,
    Equipment,
    EquipmentModel,
    EquipmentPointBinding,
    Location,
    LocationPoint,
)
from app.modules.identity.models import TenantMembership, User, UserSession
from app.modules.issues.models import IssueComment, IssueStatusHistory, ProjectIssue
from app.modules.organization.models import (
    Organization,
    OrganizationMembership,
    OrganizationPosition,
)
from app.modules.project.models import (
    Project,
    ProjectMembership,
    ProjectMilestone,
    ProjectParticipant,
    ProjectStatusHistory,
)
from app.modules.tasks.models import (
    ProjectTask,
    TaskAssignment,
    TaskDependency,
    TaskStatusHistory,
)
from app.modules.tenancy.models import (
    MembershipRole,
    Permission,
    Role,
    RolePermission,
    Tenant,
)

__all__ = [
    "Acceptance",
    "AuditEvent",
    "CommissioningHistory",
    "CommissioningItem",
    "CommissioningTask",
    "Base",
    "ConstructionRecord",
    "EngineeringSystem",
    "Equipment",
    "EquipmentModel",
    "EquipmentPointBinding",
    "FileObject",
    "IssueComment",
    "IssueStatusHistory",
    "Location",
    "LocationPoint",
    "MembershipRole",
    "Organization",
    "OrganizationMembership",
    "OrganizationPosition",
    "Permission",
    "Project",
    "ProjectIssue",
    "ProjectMembership",
    "ProjectMilestone",
    "ProjectParticipant",
    "ProjectStatusHistory",
    "ProjectTask",
    "Role",
    "RolePermission",
    "TaskAssignment",
    "TaskDependency",
    "TaskStatusHistory",
    "Tenant",
    "TenantMembership",
    "User",
    "UserSession",
]
