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
    # v0.2.0 core business permissions
    (
        "organization.member.read",
        "Read organization members",
        "List enterprise members and positions",
    ),
    (
        "organization.member.manage",
        "Manage organization members",
        "Add/update/disable enterprise members",
    ),
    (
        "organization.position.manage",
        "Manage positions",
        "Create and update organization positions",
    ),
    ("project.milestone.manage", "Manage milestones", "Create and update project milestones"),
    ("project.lifecycle.manage", "Manage project lifecycle", "Transition project lifecycle states"),
    (
        "project.participant.read",
        "Read project participants",
        "List project responsibility assignments",
    ),
    (
        "project.participant.manage",
        "Manage project participants",
        "Assign and remove project participants",
    ),
    ("project.task.read", "Read tasks", "View project tasks and progress"),
    ("project.task.manage", "Manage tasks", "Create, update, assign and transition tasks"),
    ("project.issue.read", "Read issues", "View project issues and risks"),
    ("project.issue.manage", "Manage issues", "Register, update and close project issues"),
    ("workbench.read", "Read workbench", "View the project dashboard statistics"),
    # v0.3.0 engineering system / equipment / point / construction record permissions
    (
        "engineering.system.read",
        "Read engineering systems",
        "View the engineering system tree of a project",
    ),
    (
        "engineering.system.manage",
        "Manage engineering systems",
        "Create, update and delete engineering system nodes",
    ),
    ("equipment.read", "Read equipment", "View the equipment ledger"),
    ("equipment.manage", "Manage equipment", "Create and update equipment records"),
    ("equipment.import", "Import equipment", "Bulk import equipment records"),
    ("equipment.point.read", "Read points", "View location points and bindings"),
    ("equipment.point.manage", "Manage points", "Create and update location points and bindings"),
    ("equipment.point.import", "Import points", "Bulk import location points"),
    (
        "construction.record.read",
        "Read construction records",
        "View construction records",
    ),
    (
        "construction.record.manage",
        "Manage construction records",
        "Create and update construction records",
    ),
    # v0.4.0 construction execution & quality loop permissions
    (
        "construction.task.review",
        "Review construction tasks",
        "Submit-for-review approval, return and reopen of construction tasks",
    ),
    (
        "construction.record.confirm",
        "Confirm construction records",
        "Confirm or reject submitted construction records",
    ),
    ("quality.issue.assign", "Assign quality issues", "Assign a rectification owner"),
    ("quality.issue.rectify", "Submit rectifications", "Start and submit a rectification"),
    (
        "quality.issue.reinspect",
        "Reinspect quality issues",
        "Perform reinspection (pass/reject) of a submitted rectification",
    ),
    (
        "quality.issue.accept",
        "Accept/close quality issues",
        "Accept and close a quality issue after a passed reinspection",
    ),
    ("quality.issue.reopen", "Reopen quality issues", "Reopen a closed quality issue with audit"),
    ("evidence.read", "Read evidence", "View construction evidence attachments"),
    ("evidence.manage", "Manage evidence", "Attach and remove construction evidence"),
    # v0.5.0 project execution permissions
    ("wbs.read", "Read WBS", "View the project work breakdown structure"),
    ("wbs.manage", "Manage WBS", "Create, update, move and archive WBS nodes"),
    ("quantity.read", "Read quantities", "View quantity items and progress entries"),
    (
        "quantity.manage",
        "Manage quantities",
        "Create/update quantity items and submit completed quantities",
    ),
    (
        "quantity.approve",
        "Approve quantities",
        "Approve quantity baselines and confirm completed quantities",
    ),
    (
        "gc.admin",
        "Administer file GC",
        "Scan, dry-run, enqueue and execute attachment garbage collection",
    ),
    # v0.6.0 commissioning / testing / acceptance loop
    (
        "commissioning.read",
        "Read commissioning tasks",
        "View commissioning tasks, results, history and project fulfilment summary",
    ),
    (
        "commissioning.manage",
        "Manage commissioning tasks",
        "Create and update commissioning tasks and their check items",
    ),
    (
        "commissioning.execute",
        "Execute commissioning tests",
        "Submit test results, cancel a task and register a retest",
    ),
    ("acceptance.read", "Read acceptances", "View acceptance records and their decisions"),
    (
        "acceptance.manage",
        "Manage acceptances",
        "Create, submit and decide sub-item / batch acceptances",
    ),
    # v0.7.0 master data: product definitions and the project location tree
    (
        "equipment.model.read",
        "Read equipment models",
        "View the equipment model catalogue of a project",
    ),
    (
        "equipment.model.manage",
        "Manage equipment models",
        "Create, update and archive equipment model definitions",
    ),
    ("location.read", "Read locations", "View the project location tree"),
    (
        "location.manage",
        "Manage locations",
        "Create, update and archive location nodes",
    ),
    # v0.9.0 contract, payment, cost and enterprise business permissions
    (
        "contract.read",
        "Read contracts",
        "View contracts, versions, changes and payment data",
    ),
    (
        "contract.manage",
        "Manage contracts",
        "Create/edit draft contracts, changes, payment plans and receipts",
    ),
    (
        "contract.review",
        "Review contracts",
        "Review and approve or reject contracts and contract changes",
    ),
    ("payment.read", "Read payments", "View payment plans and receipts"),
    (
        "payment.manage",
        "Manage payments",
        "Create/update payment plans, register and reverse receipts",
    ),
    ("cost.read", "Read costs", "View cost categories, records and summaries"),
    (
        "cost.manage",
        "Manage costs",
        "Maintain cost categories and register/edit/submit cost records",
    ),
    ("cost.confirm", "Confirm costs", "Confirm or reverse submitted cost records"),
    (
        "business.read",
        "Read enterprise business",
        "View the enterprise business workbench",
    ),
    # v0.10.0 enterprise cost domains
    ("partners.read", "Read partners", "View business partners"),
    ("partners.manage", "Manage partners", "Create/update business partners"),
    ("budget.read", "Read budgets", "View project budgets and versions"),
    ("budget.manage", "Manage budgets", "Create/edit budget drafts and adjustments"),
    ("budget.submit", "Submit budgets", "Submit budgets and adjustments"),
    ("budget.review", "Review budgets", "Approve/reject budgets and adjustments"),
    ("procurement.read", "Read procurement", "View procurement requests, orders, receipts"),
    ("procurement.manage", "Manage procurement", "Create/edit procurement drafts and changes"),
    ("procurement.submit", "Submit procurement", "Submit procurement documents"),
    ("procurement.review", "Review procurement", "Review procurement and reverse receipts"),
    ("procurement.receive", "Receive procurement", "Post purchase receipts"),
    ("subcontract.read", "Read subcontracts", "View subcontracts, measurements, settlements"),
    ("subcontract.manage", "Manage subcontracts", "Create/edit subcontract drafts"),
    ("subcontract.submit", "Submit subcontracts", "Submit subcontract documents"),
    ("subcontract.review", "Review subcontracts", "Review subcontracts and confirm measurements"),
    ("subcontract.measure", "Measure subcontracts", "Declare subcontract measurements"),
    ("subcontract.settle", "Settle subcontracts", "Create/confirm subcontract settlements"),
    ("materials.read", "Read materials", "View material master and stock"),
    ("materials.manage", "Manage materials", "Maintain material master and warehouses"),
    ("materials.stock_in", "Stock in materials", "Stock-in operations"),
    ("materials.stock_out", "Stock out materials", "Issue and return project materials"),
    ("materials.adjust", "Adjust materials", "Stock adjustments"),
    ("labor.read", "Read labor", "View labor contracts, work, settlements"),
    ("labor.manage", "Manage labor", "Create/edit labor drafts and work records"),
    ("labor.submit", "Submit labor", "Submit labor documents"),
    ("labor.review", "Review labor", "Review labor contracts and confirm work"),
    ("labor.settle", "Settle labor", "Create/confirm labor settlements"),
    ("payables.read", "Read payables", "View payables, applications and payments"),
    ("payables.manage", "Manage payables", "Create/edit payable and application drafts"),
    ("payables.submit", "Submit payables", "Submit payment applications"),
    ("payables.review", "Review payables", "Approve/reject payment applications"),
    ("payables.pay", "Pay suppliers", "Register supplier payments"),
    ("payables.reverse", "Reverse payments", "Reverse supplier payments"),
    ("cost.reconcile", "Reconcile costs", "Run and resolve cost reconciliation"),
    # v0.11.0 business intelligence (alert read/manage split, cashflow read split)
    (
        "business.alert.read",
        "Read business alerts",
        "View project business alerts and event timeline",
    ),
    (
        "business.alert.manage",
        "Manage business alerts",
        "Assign, resolve and close project business alerts",
    ),
    (
        "business.cashflow.read",
        "Read cashflow planning",
        "View payable aging and cash requirement forecast",
    ),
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
            # v0.2.0 collaboration permissions
            "organization.member.read",
            "project.milestone.manage",
            "project.lifecycle.manage",
            "project.participant.read",
            "project.participant.manage",
            "project.task.read",
            "project.task.manage",
            "project.issue.read",
            "project.issue.manage",
            "workbench.read",
            # v0.3.0 engineering/equipment/construction permissions
            "engineering.system.read",
            "engineering.system.manage",
            "equipment.read",
            "equipment.manage",
            "equipment.import",
            "equipment.point.read",
            "equipment.point.manage",
            "equipment.point.import",
            "construction.record.read",
            "construction.record.manage",
            # v0.4.0 construction execution & quality loop permissions
            "construction.task.review",
            "construction.record.confirm",
            "quality.issue.assign",
            "quality.issue.rectify",
            "quality.issue.reinspect",
            "quality.issue.accept",
            "quality.issue.reopen",
            "evidence.read",
            "evidence.manage",
            # v0.5.0 project execution permissions (gc.admin stays tenant-admin only)
            "wbs.read",
            "wbs.manage",
            "quantity.read",
            "quantity.manage",
            "quantity.approve",
            # v0.6.0 commissioning / acceptance loop
            "commissioning.read",
            "commissioning.manage",
            "commissioning.execute",
            "acceptance.read",
            "acceptance.manage",
            # v0.7.0 master data (product definitions + location tree)
            "equipment.model.read",
            "equipment.model.manage",
            "location.read",
            "location.manage",
            # v0.9.0 contract, payment, cost and enterprise business
            "contract.read",
            "contract.manage",
            "contract.review",
            "payment.read",
            "payment.manage",
            "cost.read",
            "cost.manage",
            "cost.confirm",
            "business.read",
            # v0.10.0 cost domains (no payables.pay / payables.reverse / partners.manage)
            "partners.read",
            "budget.read",
            "budget.manage",
            "budget.submit",
            "budget.review",
            "procurement.read",
            "procurement.manage",
            "procurement.submit",
            "procurement.review",
            "procurement.receive",
            "subcontract.read",
            "subcontract.manage",
            "subcontract.submit",
            "subcontract.review",
            "subcontract.measure",
            "subcontract.settle",
            "materials.read",
            "materials.manage",
            "materials.stock_in",
            "materials.stock_out",
            "materials.adjust",
            "labor.read",
            "labor.manage",
            "labor.submit",
            "labor.review",
            "labor.settle",
            "payables.read",
            "payables.manage",
            "payables.submit",
            "payables.review",
            "cost.reconcile",
            # v0.11.0 business intelligence
            "business.alert.read",
            "business.alert.manage",
            "business.cashflow.read",
        ),
    ),
    RoleTemplate(
        "quality_inspector",
        "Quality Inspector",
        "project",
        (
            "tenant.read",
            "org.read",
            "project.read",
            "project.member.read",
            "project.task.read",
            "project.issue.read",
            "construction.record.read",
            "document.read",
            "document.download",
            "evidence.read",
            # quality loop inspection/acceptance
            "quality.issue.reinspect",
            "quality.issue.accept",
            # v0.5.0 read-only execution context
            "wbs.read",
            "quantity.read",
            # v0.6.0: inspectors run tests and sign off acceptances
            "commissioning.read",
            "commissioning.execute",
            "acceptance.read",
            "acceptance.manage",
            "contract.read",
            "payment.read",
            "cost.read",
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
            # v0.5.0 read-only execution context
            "wbs.read",
            "quantity.read",
            # v0.6.0 read-only commissioning context
            "commissioning.read",
            "acceptance.read",
            "contract.read",
            "payment.read",
            "cost.read",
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
            # v0.5.0 read-only execution context
            "wbs.read",
            "quantity.read",
            # v0.6.0 read-only commissioning context
            "commissioning.read",
            "acceptance.read",
            "contract.read",
            "payment.read",
            "cost.read",
        ),
    ),
)

BUILTIN_ROLE_MAP = {template.code: template for template in BUILTIN_ROLES}
