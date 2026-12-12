"""Project service: CRUD, archive and project membership."""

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
from app.modules.project.models import Project, ProjectMembership
from app.modules.project.schemas import (
    ProjectCreate,
    ProjectMemberAdd,
    ProjectMemberOut,
    ProjectOut,
    ProjectUpdate,
)
from app.modules.tenancy.models import MembershipRole
from app.modules.tenancy.service import get_roles_by_codes


def _project_out(project: Project) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        tenant_id=project.tenant_id,
        code=project.code,
        name=project.name,
        status=project.status,
        start_date=project.start_date,
        end_date=project.end_date,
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
    _validate_dates(payload.start_date, payload.end_date)
    project = Project(
        tenant_id=tenant_id,
        code=payload.code,
        name=payload.name,
        status=payload.status,
        start_date=payload.start_date,
        end_date=payload.end_date,
    )
    session.add(project)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError("Project code already exists", code="project_code_exists") from exc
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
    new_start = payload.start_date if payload.start_date is not None else project.start_date
    new_end = payload.end_date if payload.end_date is not None else project.end_date
    _validate_dates(new_start, new_end)
    before = {
        "name": project.name,
        "status": project.status,
        "start_date": str(project.start_date) if project.start_date else None,
        "end_date": str(project.end_date) if project.end_date else None,
    }
    if payload.name is not None:
        project.name = payload.name
    if payload.status is not None:
        project.status = payload.status
    if payload.start_date is not None:
        project.start_date = payload.start_date
    if payload.end_date is not None:
        project.end_date = payload.end_date
    project.updated_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="project.update",
        resource_type="project",
        resource_id=project.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        metadata={
            "before": before,
            "after": {
                "name": project.name,
                "status": project.status,
                "start_date": str(project.start_date) if project.start_date else None,
                "end_date": str(project.end_date) if project.end_date else None,
            },
        },
    )
    out = _project_out(project)
    session.commit()
    return out


def archive_project(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
) -> ProjectOut:
    project = repo.get_project(session, tenant_id, project_id)
    if project is None:
        raise NotFoundError("Project not found")
    project.status = "archived"
    project.updated_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=tenant_id,
        action="project.archive",
        resource_type="project",
        resource_id=project.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
    )
    out = _project_out(project)
    session.commit()
    return out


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
