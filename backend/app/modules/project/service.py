"""Project service: CRUD, lifecycle transitions, participants and milestones."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.identity.models import TenantMembership, User
from app.modules.project import repository as repo
from app.modules.project.models import (
    Project,
    ProjectMembership,
    ProjectMilestone,
    ProjectParticipant,
    ProjectStatusHistory,
)
from app.modules.project.schemas import (
    MilestoneCreate,
    MilestoneOut,
    MilestoneUpdate,
    ProjectCreate,
    ProjectMemberAdd,
    ProjectMemberOut,
    ProjectOut,
    ProjectParticipantAdd,
    ProjectParticipantOut,
    ProjectStatusHistoryOut,
    ProjectTransitionRequest,
    ProjectUpdate,
    can_transition,
)
from app.modules.tenancy.models import MembershipRole
from app.modules.tenancy.service import get_roles_by_codes

# Mapping from the v0.1.0 5-state set into the v0.2.0 7-state set. Any legacy
# status that arrives through the API is normalized before business logic runs.
LEGACY_STATUS_MAP = {"paused": "suspended", "active": "active"}

PROJECT_PARTICIPANT_ROLES = {
    "manager": "项目负责人",
    "tech": "技术负责人",
    "construction": "施工负责人",
    "safety": "安全负责人",
    "quality": "质量负责人",
    "document": "资料负责人",
    "member": "普通项目成员",
    "viewer": "只读参与人员",
}


def _project_out(project: Project) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        tenant_id=project.tenant_id,
        code=project.code,
        project_no=project.project_no,
        name=project.name,
        status=project.status,
        project_type=project.project_type,
        engineering_category=project.engineering_category,
        construction_unit=project.construction_unit,
        design_unit=project.design_unit,
        supervision_unit=project.supervision_unit,
        general_contractor=project.general_contractor,
        project_manager_id=project.project_manager_id,
        address=project.address,
        contract_amount=project.contract_amount,
        start_date=project.start_date,
        end_date=project.end_date,
        planned_start_date=project.planned_start_date,
        planned_end_date=project.planned_end_date,
        actual_start_date=project.actual_start_date,
        actual_end_date=project.actual_end_date,
        description=project.description,
        creator_user_id=project.creator_user_id,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


def _validate_dates(start: date | None, end: date | None) -> None:
    if start and end and start > end:
        raise ValidationError("start_date must not be after end_date")


def list_projects(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    status: str | None,
    query: str | None,
    offset: int,
    limit: int,
) -> tuple[list[ProjectOut], int]:
    rows, total = repo.list_projects(
        session, tenant_id, status=status, query=query, offset=offset, limit=limit
    )
    return [_project_out(row) for row in rows], total


def get_project(session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID) -> ProjectOut:
    project = repo.get_project(session, tenant_id, project_id)
    if project is None:
        raise NotFoundError("Project not found")
    return _project_out(project)


def create_project(
    session: Session,
    tenant_id: uuid.UUID,
    payload: ProjectCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ProjectOut:
    _validate_dates(payload.planned_start_date, payload.planned_end_date)
    project = Project(
        tenant_id=tenant_id,
        code=payload.code,
        project_no=payload.project_no,
        name=payload.name,
        status="draft",
        project_type=payload.project_type,
        engineering_category=payload.engineering_category,
        construction_unit=payload.construction_unit,
        design_unit=payload.design_unit,
        supervision_unit=payload.supervision_unit,
        general_contractor=payload.general_contractor,
        project_manager_id=payload.project_manager_id,
        address=payload.address,
        contract_amount=payload.contract_amount,
        planned_start_date=payload.planned_start_date,
        planned_end_date=payload.planned_end_date,
        actual_start_date=payload.actual_start_date,
        actual_end_date=payload.actual_end_date,
        description=payload.description,
        creator_user_id=actor_user_id,
    )
    session.add(project)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError("Project code already exists", code="project_code_exists") from exc
    session.add(
        ProjectStatusHistory(
            tenant_id=tenant_id,
            project_id=project.id,
            from_status=None,
            to_status="draft",
            actor_user_id=actor_user_id,
            actor_membership_id=actor_membership_id,
        )
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="project.create",
        resource_type="project",
        resource_id=project.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"code": payload.code, "name": payload.name},
    )
    session.commit()
    return _project_out(project)


def update_project(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ProjectOut:
    project = repo.get_project(session, tenant_id, project_id)
    if project is None:
        raise NotFoundError("Project not found")
    if (
        payload.planned_start_date
        and payload.planned_end_date
        and payload.planned_start_date > payload.planned_end_date
    ):
        raise ValidationError("planned_start_date must not be after planned_end_date")
    before = {
        "name": project.name,
        "project_no": project.project_no,
        "contract_amount": (
            str(project.contract_amount) if project.contract_amount is not None else None
        ),
    }
    for field in (
        "project_no",
        "name",
        "project_type",
        "engineering_category",
        "construction_unit",
        "design_unit",
        "supervision_unit",
        "general_contractor",
        "address",
        "description",
    ):
        value = getattr(payload, field)
        if value is not None:
            setattr(project, field, value)
    if payload.project_manager_id is not None:
        if project.project_manager_id != payload.project_manager_id:
            record_audit(
                session,
                tenant_id=tenant_id,
                action="project.manager.change",
                resource_type="project",
                resource_id=project.id,
                actor_user_id=actor_user_id,
                actor_membership_id=actor_membership_id,
                metadata={
                    "before": (
                        str(project.project_manager_id) if project.project_manager_id else None
                    ),
                    "after": str(payload.project_manager_id),
                },
            )
        project.project_manager_id = payload.project_manager_id
    for field in (
        "contract_amount", "planned_start_date", "planned_end_date",
        "actual_start_date", "actual_end_date",
    ):
        value = getattr(payload, field)
        if value is not None:
            setattr(project, field, value)
    project.updated_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="project.update",
        resource_type="project",
        resource_id=project.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"before": before, "after": {"name": project.name}},
    )
    out = _project_out(project)
    session.commit()
    return out


def transition_project(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: ProjectTransitionRequest,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ProjectOut:
    """Unified domain-service lifecycle transition. No API mutates status directly."""
    project = repo.get_project(session, tenant_id, project_id)
    if project is None:
        raise NotFoundError("Project not found")
    to_status = LEGACY_STATUS_MAP.get(payload.to_status, payload.to_status)
    if project.status == to_status:
        raise ConflictError("Project is already in that status", code="project_status_noop")
    if not can_transition(project.status, to_status):
        raise ValidationError(
            f"Illegal project transition from {project.status} to {to_status}",
            details={"from": project.status, "to": to_status},
        )
    # Archive gate: refuse unless all key tasks are done and all issues are closed,
    # unless the caller explicitly requests an admin exception with a reason.
    if to_status == "archived":
        _ensure_archivable(session, tenant_id, project_id, payload.reason)
    if to_status == "active" and project.actual_start_date is None:
        project.actual_start_date = date.today()
    if to_status == "completed":
        if project.actual_end_date is None:
            project.actual_end_date = date.today()
    from_status = project.status
    project.status = to_status
    project.updated_at = datetime.now(UTC)
    session.add(
        ProjectStatusHistory(
            tenant_id=tenant_id,
            project_id=project.id,
            from_status=from_status,
            to_status=to_status,
            reason=payload.reason,
            actor_user_id=actor_user_id,
            actor_membership_id=actor_membership_id,
        )
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="project.archive" if to_status == "archived" else "project.status.change",
        resource_type="project",
        resource_id=project.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"from": from_status, "to": to_status, "reason": payload.reason},
    )
    out = _project_out(project)
    session.commit()
    return out


def _ensure_archivable(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID, reason: str | None
) -> None:
    """Block archival while key tasks are open or issues unresolved, unless an
    explicit admin exception (a reason) is provided."""
    from app.modules.issues.models import ProjectIssue
    from app.modules.tasks.models import ProjectTask

    open_tasks = session.execute(
        select(ProjectTask).where(
            ProjectTask.tenant_id == tenant_id,
            ProjectTask.project_id == project_id,
            ProjectTask.status.in_(["todo", "in_progress", "blocked"]),
        )
    ).scalars().all()
    open_issues = session.execute(
        select(ProjectIssue).where(
            ProjectIssue.tenant_id == tenant_id,
            ProjectIssue.project_id == project_id,
            ProjectIssue.status.in_(["open", "in_progress"]),
        )
    ).scalars().all()
    if open_tasks and not reason:
        raise ValidationError(
            "Project has uncompleted key tasks",
            details={"open_task_count": len(open_tasks)},
        )
    if open_issues and not reason:
        raise ValidationError(
            "Project has unresolved issues",
            details={"open_issue_count": len(open_issues)},
        )


def list_status_history(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> list[ProjectStatusHistoryOut]:
    if repo.get_project(session, tenant_id, project_id) is None:
        raise NotFoundError("Project not found")
    rows = repo.list_status_history(session, tenant_id, project_id)
    return [
        ProjectStatusHistoryOut(
            id=row.id,
            project_id=row.project_id,
            from_status=row.from_status,
            to_status=row.to_status,
            reason=row.reason,
            actor_user_id=row.actor_user_id,
            created_at=row.created_at,
        )
        for row in rows
    ]


def archive_project(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ProjectOut:
    """Backwards-compatible archive endpoint delegating to the lifecycle service."""
    project = repo.get_project(session, tenant_id, project_id)
    if project is None:
        raise NotFoundError("Project not found")
    return transition_project(
        session,
        tenant_id,
        project_id,
        ProjectTransitionRequest(to_status="archived"),
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
    )


def delete_project(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> None:
    project = repo.get_project(session, tenant_id, project_id)
    if project is None:
        raise NotFoundError("Project not found")
    project.deleted_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="project.delete",
        resource_type="project",
        resource_id=project.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"code": project.code},
    )
    session.commit()


def list_members(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> list[ProjectMemberOut]:
    if repo.get_project(session, tenant_id, project_id) is None:
        raise NotFoundError("Project not found")
    rows = repo.list_members(session, tenant_id, project_id)
    roles = repo.roles_for_project_memberships(session, [m.id for m, _ in rows])
    return [
        ProjectMemberOut(
            id=membership.id,
            project_id=membership.project_id,
            user_id=membership.user_id,
            email=user.email,
            full_name=user.full_name,
            status=membership.status,
            roles=roles.get(membership.id, []),
            created_at=membership.created_at,
        )
        for membership, user in rows
    ]


def add_member(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: ProjectMemberAdd,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ProjectMemberOut:
    project = repo.get_project(session, tenant_id, project_id)
    if project is None:
        raise NotFoundError("Project not found")
    user = session.get(User, payload.user_id)
    tenant_membership = session.execute(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == payload.user_id,
            TenantMembership.status == "active",
        )
    ).scalar_one_or_none()
    if user is None or tenant_membership is None:
        raise ValidationError("User is not an active member of this tenant")
    roles = get_roles_by_codes(session, tenant_id, payload.role_codes, scope="project")

    membership = repo.get_membership(session, tenant_id, project_id, payload.user_id)
    if membership is None:
        membership = ProjectMembership(
            tenant_id=tenant_id,
            project_id=project_id,
            user_id=payload.user_id,
            status="active",
        )
        session.add(membership)
        session.flush()
    elif membership.status == "removed":
        membership.status = "active"
        membership.deleted_at = None
    else:
        raise ConflictError("User is already a project member", code="project_member_exists")

    existing_role_ids = {
        row[0]
        for row in session.execute(
            select(MembershipRole.role_id).where(
                MembershipRole.project_membership_id == membership.id
            )
        ).all()
    }
    for role in roles:
        if role.id not in existing_role_ids:
            session.add(MembershipRole(project_membership_id=membership.id, role_id=role.id))
    session.flush()
    role_codes = repo.roles_for_project_memberships(session, [membership.id]).get(
        membership.id, []
    )
    out = ProjectMemberOut(
        id=membership.id,
        project_id=membership.project_id,
        user_id=membership.user_id,
        email=user.email,
        full_name=user.full_name,
        status=membership.status,
        roles=role_codes,
        created_at=membership.created_at,
    )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="project.member.add",
        resource_type="project_membership",
        resource_id=membership.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "user_id": str(payload.user_id)},
    )
    session.commit()
    return out


def remove_member(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> None:
    membership = repo.get_membership(session, tenant_id, project_id, user_id)
    if membership is None or membership.status == "removed":
        raise NotFoundError("Project member not found")
    membership.status = "removed"
    membership.deleted_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="project.member.remove",
        resource_type="project_membership",
        resource_id=membership.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "user_id": str(user_id)},
    )
    session.commit()


# --- project participants -----------------------------------------------------

def list_participants(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> list[ProjectParticipantOut]:
    if repo.get_project(session, tenant_id, project_id) is None:
        raise NotFoundError("Project not found")
    rows = session.execute(
        select(ProjectParticipant).where(
            ProjectParticipant.tenant_id == tenant_id,
            ProjectParticipant.project_id == project_id,
            ProjectParticipant.status == "active",
        ).order_by(ProjectParticipant.created_at)
    ).scalars().all()
    return [
        ProjectParticipantOut(
            id=row.id,
            project_id=row.project_id,
            user_id=row.user_id,
            role=row.role,
            external_company=row.external_company,
            external_contact=row.external_contact,
            status=row.status,
            joined_at=row.joined_at,
            left_at=row.left_at,
        )
        for row in rows
    ]


def add_participant(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: ProjectParticipantAdd,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ProjectParticipantOut:
    project = repo.get_project(session, tenant_id, project_id)
    if project is None:
        raise NotFoundError("Project not found")
    if project.status in ("archived", "cancelled"):
        raise ValidationError("Cannot add participants to an archived or cancelled project")
    if payload.user_id is not None:
        if session.get(User, payload.user_id) is None:
            raise ValidationError("User not found")
        existing = session.execute(
            select(ProjectParticipant).where(
                ProjectParticipant.tenant_id == tenant_id,
                ProjectParticipant.project_id == project_id,
                ProjectParticipant.user_id == payload.user_id,
            )
        ).scalar_one_or_none()
        if existing and existing.status == "active":
            raise ConflictError(
                "User is already a project participant",
                code="project_participant_exists",
            )
    participant = ProjectParticipant(
        tenant_id=tenant_id,
        project_id=project_id,
        user_id=payload.user_id,
        role=payload.role,
        external_company=payload.external_company,
        external_contact=payload.external_contact,
        status="active",
        joined_at=datetime.now(UTC),
    )
    session.add(participant)
    session.flush()
    # Promote the assignee's project-level RBAC membership if they are a tenant
    # user, so they can collaborate under the project_manager role semantics.
    if (
        payload.user_id is not None
        and repo.get_membership(session, tenant_id, project_id, payload.user_id) is None
    ):
        tenant_membership = session.execute(
            select(TenantMembership).where(
                TenantMembership.tenant_id == tenant_id,
                TenantMembership.user_id == payload.user_id,
                TenantMembership.status == "active",
            )
        ).scalar_one_or_none()
        if tenant_membership is not None:
            session.add(
                ProjectMembership(
                    tenant_id=tenant_id,
                    project_id=project_id,
                    user_id=payload.user_id,
                    status="active",
                )
            )
    record_audit(
        session,
        tenant_id=tenant_id,
        action="project.participant.add",
        resource_type="project_participant",
        resource_id=participant.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "project_id": str(project_id),
            "user_id": str(payload.user_id) if payload.user_id else None,
            "role": payload.role,
        },
    )
    session.commit()
    return ProjectParticipantOut(
        id=participant.id,
        project_id=participant.project_id,
        user_id=participant.user_id,
        role=participant.role,
        external_company=participant.external_company,
        external_contact=participant.external_contact,
        status=participant.status,
        joined_at=participant.joined_at,
        left_at=participant.left_at,
    )


def remove_participant(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    participant_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> None:
    participant = session.execute(
        select(ProjectParticipant).where(
            ProjectParticipant.tenant_id == tenant_id,
            ProjectParticipant.project_id == project_id,
            ProjectParticipant.id == participant_id,
        )
    ).scalar_one_or_none()
    if participant is None or participant.status == "removed":
        raise NotFoundError("Project participant not found")
    participant.status = "removed"
    participant.left_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="project.participant.remove",
        resource_type="project_participant",
        resource_id=participant.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "user_id": str(participant.user_id)},
    )
    session.commit()


# --- milestones ---------------------------------------------------------------

def list_milestones(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> list[MilestoneOut]:
    if repo.get_project(session, tenant_id, project_id) is None:
        raise NotFoundError("Project not found")
    rows = session.execute(
        select(ProjectMilestone).where(
            ProjectMilestone.tenant_id == tenant_id,
            ProjectMilestone.project_id == project_id,
        ).order_by(ProjectMilestone.sort_no, ProjectMilestone.created_at)
    ).scalars().all()
    return [_milestone_out(row) for row in rows]


def create_milestone(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: MilestoneCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> MilestoneOut:
    if repo.get_project(session, tenant_id, project_id) is None:
        raise NotFoundError("Project not found")
    milestone = ProjectMilestone(
        tenant_id=tenant_id,
        project_id=project_id,
        code=payload.code,
        name=payload.name,
        description=payload.description,
        target_date=payload.target_date,
        sort_no=payload.sort_no,
        creator_user_id=actor_user_id,
    )
    session.add(milestone)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError("Milestone code already exists", code="milestone_code_exists") from exc
    record_audit(
        session,
        tenant_id=tenant_id,
        action="project.milestone.create",
        resource_type="project_milestone",
        resource_id=milestone.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "code": payload.code},
    )
    session.commit()
    return _milestone_out(milestone)


def update_milestone(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    milestone_id: uuid.UUID,
    payload: MilestoneUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> MilestoneOut:
    milestone = session.execute(
        select(ProjectMilestone).where(
            ProjectMilestone.tenant_id == tenant_id,
            ProjectMilestone.project_id == project_id,
            ProjectMilestone.id == milestone_id,
        )
    ).scalar_one_or_none()
    if milestone is None:
        raise NotFoundError("Milestone not found")
    if payload.name is not None:
        milestone.name = payload.name
    if payload.description is not None:
        milestone.description = payload.description
    if payload.target_date is not None:
        milestone.target_date = payload.target_date
    if payload.actual_date is not None:
        milestone.actual_date = payload.actual_date
    if payload.progress is not None:
        if not 0 <= payload.progress <= 100:
            raise ValidationError("progress must be between 0 and 100")
        milestone.progress = payload.progress
        milestone.status = (
            "completed"
            if payload.progress == 100
            else "in_progress" if payload.progress > 0 else "todo"
        )
    if payload.sort_no is not None:
        milestone.sort_no = payload.sort_no
    record_audit(
        session,
        tenant_id=tenant_id,
        action="project.milestone.update",
        resource_type="project_milestone",
        resource_id=milestone.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={"project_id": str(project_id), "name": milestone.name},
    )
    out = _milestone_out(milestone)
    session.commit()
    return out


def _milestone_out(milestone: ProjectMilestone) -> MilestoneOut:
    return MilestoneOut(
        id=milestone.id,
        project_id=milestone.project_id,
        code=milestone.code,
        name=milestone.name,
        description=milestone.description,
        target_date=milestone.target_date,
        actual_date=milestone.actual_date,
        progress=milestone.progress,
        status=milestone.status,
        sort_no=milestone.sort_no,
        creator_user_id=milestone.creator_user_id,
    )
