"""Permission catalog and builtin role templates.

The same catalog is inserted idempotently by Alembic revision 0006 so a freshly
migrated database is already usable.
"""

from __future__ import annotations

from dataclasses import dataclass

PERMISSIONS: tuple[tuple[str, str, str], ...] = (
    ("tenant.read", "Read tenant", "View tenant profile and settings"),
    ("tenant.update", "Update tenant", "Update tenant profile/status"),
    ("tenant.member.read", "Read members", "List tenant members"),
    ("tenant.member.invite", "Invite members", "Invite users into the tenant"),
    ("tenant.member.update", "Update members", "Change membership status and roles"),
    ("org.read", "Read organizations", "View the organization tree"),
    ("org.manage", "Manage organizations", "Create, update and delete organizations"),
    ("project.read", "Read projects", "View projects and project members"),
    ("project.create", "Create projects", "Create projects"),
    ("project.update", "Update projects", "Update project data"),
    ("project.archive", "Archive projects", "Archive projects"),
    ("project.delete", "Delete projects", "Soft delete projects"),
    ("project.member.read", "Read project members", "List project members"),
    ("project.member.manage", "Manage project members", "Add and remove project members"),
    ("role.read", "Read roles", "View roles and permissions"),
    ("role.manage", "Manage roles", "Create, update and delete roles"),
    ("permission.read", "Read permissions", "View the permission catalog"),
    ("audit.read", "Read audit", "Read audit events"),
    ("document.read", "Read documents", "List document metadata"),
    ("document.upload", "Upload documents", "Upload files"),
    ("document.download", "Download documents", "Download files"),
    ("document.delete", "Delete documents", "Delete file objects"),
)

ALL_PERMISSION_CODES = frozenset(code for code, _, _ in PERMISSIONS)


@dataclass(frozen=True, slots=True)
class RoleTemplate:
    code: str
    name: str
    scope: str
    permissions: tuple[str, ...]


def _all() -> tuple[str, ...]:
    return tuple(code for code, _, _ in PERMISSIONS)


BUILTIN_ROLES: tuple[RoleTemplate, ...] = (
    RoleTemplate("tenant_owner", "Tenant Owner", "tenant", _all()),
    RoleTemplate("tenant_admin", "Tenant Administrator", "tenant", _all()),
    RoleTemplate(
        "project_manager",
        "Project Manager",
        "project",
        (
            "tenant.read",
            "org.read",
            "project.read",
            "project.update",
            "project.archive",
            "project.member.read",
            "project.member.manage",
            "role.read",
            "document.read",
            "document.upload",
            "document.download",
            "document.delete",
        ),
    ),
    RoleTemplate(
        "member",
        "Member",
        "tenant",
        (
            "tenant.read",
            "org.read",
            "project.read",
            "project.member.read",
            "role.read",
            "document.read",
            "document.upload",
            "document.download",
        ),
    ),
    RoleTemplate(
        "viewer",
        "Read-only Viewer",
        "project",
        (
            "tenant.read",
            "org.read",
            "project.read",
            "document.read",
            "document.download",
        ),
    ),
)

BUILTIN_ROLE_MAP = {template.code: template for template in BUILTIN_ROLES}
