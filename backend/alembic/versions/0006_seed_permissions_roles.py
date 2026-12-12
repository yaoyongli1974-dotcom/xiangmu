"""seed permission catalog and builtin roles for existing tenants

Revision ID: 0006_seed_permissions_roles
Revises: 0005_indexes
Create Date: 2026-12-12

Idempotent: safe to re-run. Role templates are materialized per existing tenant;
new tenants get them from the application provisioning path.
"""

from __future__ import annotations

from alembic import op

revision = "0006_seed_permissions_roles"
down_revision = "0005_indexes"
branch_labels = None
depends_on = None

PERMISSIONS = (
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

ALL_CODES = [code for code, _, _ in PERMISSIONS]


def _array(codes: list[str]) -> str:
    return "ARRAY[" + ",".join("'" + code + "'" for code in codes) + "]"


def upgrade() -> None:
    op.execute(
        f"""
        INSERT INTO permissions (id, code, name, description)
        VALUES {",".join(
            f"(gen_random_uuid(),'{code}','{name}','{description}')"
            for code, name, description in PERMISSIONS
        )}
        ON CONFLICT (code) DO UPDATE
          SET name = EXCLUDED.name, description = EXCLUDED.description
        """
    )

    role_templates = {
        "tenant_owner": ("Tenant Owner", "tenant", _array(ALL_CODES)),
        "tenant_admin": ("Tenant Administrator", "tenant", _array(ALL_CODES)),
        "project_manager": (
            "Project Manager",
            "project",
            _array(
                [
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
                ]
            ),
        ),
        "member": (
            "Member",
            "tenant",
            _array(
                [
                    "tenant.read",
                    "org.read",
                    "project.read",
                    "project.member.read",
                    "role.read",
                    "document.read",
                    "document.upload",
                    "document.download",
                ]
            ),
        ),
        "viewer": (
            "Read-only Viewer",
            "project",
            _array(
                ["tenant.read", "org.read", "project.read", "document.read", "document.download"]
            ),
        ),
    }

    for code, (name, scope, _perms) in role_templates.items():
        op.execute(
            f"""
            INSERT INTO roles (id, tenant_id, code, name, scope, is_builtin)
            SELECT gen_random_uuid(), t.id, '{code}', '{name}', '{scope}', true
            FROM tenants t
            ON CONFLICT (tenant_id, code) DO NOTHING
            """
        )

    for code, (_name, _scope, perms) in role_templates.items():
        op.execute(
            f"""
            INSERT INTO role_permissions (role_id, permission_id)
            SELECT r.id, p.id
            FROM roles r
            JOIN permissions p ON p.code = ANY({perms})
            WHERE r.code = '{code}' AND r.is_builtin = true
            ON CONFLICT DO NOTHING
            """
        )


def downgrade() -> None:
    # Data-destructive: removes the seeded catalog, builtin role grants and the
    # builtin roles themselves. Intended for disposable dev/test databases only.
    op.execute(
        "DELETE FROM role_permissions WHERE permission_id IN "
        "(SELECT id FROM permissions WHERE code = ANY(" + _array(ALL_CODES) + "))"
    )
    op.execute(
        "DELETE FROM membership_roles WHERE role_id IN "
        "(SELECT id FROM roles WHERE is_builtin = true AND code IN "
        "('tenant_owner','tenant_admin','project_manager','member','viewer'))"
    )
    op.execute(
        "DELETE FROM roles WHERE is_builtin = true AND code IN "
        "('tenant_owner','tenant_admin','project_manager','member','viewer')"
    )
    op.execute(
        "DELETE FROM permissions WHERE code = ANY(" + _array(ALL_CODES) + ")"
    )
