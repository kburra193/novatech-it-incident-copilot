"""User administration and the security audit trail. Administrator only."""

import json
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, or_, select

from app import audit, permissions, security
from app.auth_api import TeamRef, revoke_user_sessions
from app.authz import Db, Principal, require
from app.models import AuditEvent, Role, Team, User, UserTeam
from app.schemas import Page
from app.security import PASSWORD_MAX

router = APIRouter(prefix="/api/v1/admin", tags=["administration"])

Manager = Annotated[Principal, require(permissions.USERS_MANAGE)]
Auditor = Annotated[Principal, require(permissions.AUDIT_READ)]
RoleKey = Literal["administrator", "incident_manager", "it_engineer", "viewer"]
UserId = Annotated[int, Path(ge=1)]


class Input(BaseModel):
    # Unknown fields are rejected so nothing extra can be assigned by a client.
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class UserCreate(Input):
    username: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{2,49}$")
    full_name: str = Field(min_length=1, max_length=80)
    role: RoleKey
    team_ids: list[int] = Field(default_factory=list, max_length=50)
    password: str = Field(max_length=PASSWORD_MAX)


class UserUpdate(Input):
    full_name: str | None = Field(default=None, min_length=1, max_length=80)
    role: RoleKey | None = None
    team_ids: list[int] | None = Field(default=None, max_length=50)
    is_active: bool | None = None


class PasswordReset(Input):
    password: str = Field(max_length=PASSWORD_MAX)


class UserOut(BaseModel):
    id: int
    username: str
    full_name: str
    role: str
    role_name: str
    is_active: bool
    teams: list[TeamRef]
    last_login_at: datetime | None


class RoleOut(BaseModel):
    key: str
    name: str
    description: str
    permissions: list[str]


class Options(BaseModel):
    roles: list[RoleOut]
    teams: list[TeamRef]


class AuditOut(BaseModel):
    id: int
    occurred_at: datetime
    event_type: str
    outcome: str
    reason: str | None
    actor: str
    target: str | None
    detail: dict | None
    request_id: str | None
    correlation_id: str | None


def _teams_of(db, user_ids: list[int]) -> dict[int, list[dict]]:
    result: dict[int, list[dict]] = {}
    rows = db.execute(
        select(UserTeam.user_id, Team.id, Team.name)
        .join(Team, Team.id == UserTeam.team_id)
        .where(UserTeam.user_id.in_(user_ids))
        .order_by(Team.name)
    )
    for user_id, team_id, name in rows:
        result.setdefault(user_id, []).append({"id": team_id, "name": name})
    return result


def _out(user: User, teams: list[dict]) -> dict:
    return {
        "id": user.id, "username": user.username, "full_name": user.full_name,
        "role": user.role.key, "role_name": user.role.name, "is_active": user.is_active,
        "teams": teams, "last_login_at": user.last_login_at,
    }


def _set_teams(db, user_id: int, team_ids: list[int]) -> list[int]:
    wanted = sorted(set(team_ids))
    known = set(db.scalars(select(Team.id).where(Team.id.in_(wanted))))
    if len(known) != len(wanted):
        raise HTTPException(422, detail="Unknown team.")
    db.execute(delete(UserTeam).where(UserTeam.user_id == user_id))
    db.add_all(UserTeam(user_id=user_id, team_id=team_id) for team_id in wanted)
    return wanted


def _check_password(password: str, username: str) -> None:
    if problem := security.password_problem(password, username):
        raise HTTPException(422, detail=problem)


def _get_user(db, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, detail="User not found")
    return user


@router.get("/options", response_model=Options)
def options(_: Manager, db: Db):
    return {
        "roles": [
            {"key": r.key, "name": r.name, "description": r.description, "permissions": [p.key for p in r.permissions]}
            for r in db.scalars(select(Role).order_by(Role.id))
        ],
        "teams": [{"id": t.id, "name": t.name} for t in db.scalars(select(Team).order_by(Team.name))],
    }


@router.get("/users", response_model=Page[UserOut])
def list_users(
    _: Manager,
    db: Db,
    q: Annotated[str | None, Query(max_length=50)] = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    statement = select(User)
    if q and q.strip():
        term = q.strip().lower()
        statement = statement.where(
            or_(
                func.lower(User.username).contains(term, autoescape=True),
                func.lower(User.full_name).contains(term, autoescape=True),
            )
        )
    total = db.scalar(select(func.count()).select_from(statement.subquery()))
    users = db.scalars(statement.order_by(User.username).offset((page - 1) * page_size).limit(page_size)).all()
    teams = _teams_of(db, [u.id for u in users])
    return {"items": [_out(u, teams.get(u.id, [])) for u in users], "total": total, "page": page, "page_size": page_size}


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, request: Request, principal: Manager, db: Db):
    _check_password(body.password, body.username)
    if db.scalar(select(User).where(User.username == body.username)):
        raise HTTPException(409, detail="That username is already taken.")
    now = security.now()
    user = User(
        username=body.username, full_name=body.full_name, password_hash=security.hash_password(body.password),
        role_id=db.scalar(select(Role.id).where(Role.key == body.role)), is_active=True,
        created_at=now, updated_at=now,
    )
    db.add(user)
    db.flush()
    team_ids = _set_teams(db, user.id, body.team_ids)
    db.commit()
    audit.record(
        request, "user.created", "success", actor=principal.user, target=f"user:{body.username}",
        detail={"role": body.role, "team_ids": team_ids},
    )
    return _out(user, _teams_of(db, [user.id]).get(user.id, []))


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: UserId, body: UserUpdate, request: Request, principal: Manager, db: Db):
    user = _get_user(db, user_id)
    # Also guarantees that at least one active administrator always remains.
    if user.id == principal.user.id and (body.role is not None or body.is_active is not None):
        audit.record(
            request, "access.denied", "denied", actor=principal.user,
            reason="self_role_change", target=f"user:{user.username}",
        )
        raise HTTPException(403, detail="You cannot change your own role or status.")
    before_teams = sorted(t["id"] for t in _teams_of(db, [user.id]).get(user.id, []))
    changes: dict = {}
    if body.full_name is not None and body.full_name != user.full_name:
        changes["full_name"] = [user.full_name, body.full_name]
        user.full_name = body.full_name
    if body.role is not None and body.role != user.role.key:
        changes["role"] = [user.role.key, body.role]
        user.role = db.scalar(select(Role).where(Role.key == body.role))
    if body.is_active is not None and body.is_active != user.is_active:
        changes["is_active"] = [user.is_active, body.is_active]
        user.is_active = body.is_active
    if body.team_ids is not None and sorted(set(body.team_ids)) != before_teams:
        changes["team_ids"] = [before_teams, _set_teams(db, user.id, body.team_ids)]
    if changes:
        user.updated_at = security.now()
        if changes.keys() & {"role", "is_active", "team_ids"}:
            revoke_user_sessions(db, user.id, "access_changed")
        db.commit()
        audit.record(
            request, "user.updated", "success", actor=principal.user,
            target=f"user:{user.username}", detail=changes,
        )
    return _out(user, _teams_of(db, [user.id]).get(user.id, []))


@router.post("/users/{user_id}/password", status_code=204)
def reset_password(user_id: UserId, body: PasswordReset, request: Request, principal: Manager, db: Db):
    user = _get_user(db, user_id)
    _check_password(body.password, user.username)
    user.password_hash = security.hash_password(body.password)
    user.updated_at = security.now()
    revoke_user_sessions(db, user.id, "password_reset")
    db.commit()
    audit.record(request, "user.password_reset", "success", actor=principal.user, target=f"user:{user.username}")


@router.get("/audit", response_model=Page[AuditOut])
def list_audit(
    _: Auditor,
    db: Db,
    event_type: Annotated[str | None, Query(max_length=40, pattern=r"^[a-z._]+$")] = None,
    outcome: Literal["success", "failure", "denied"] | None = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    statement = select(AuditEvent)
    if event_type:
        statement = statement.where(AuditEvent.event_type == event_type)
    if outcome:
        statement = statement.where(AuditEvent.outcome == outcome)
    total = db.scalar(select(func.count()).select_from(statement.subquery()))
    rows = db.scalars(statement.order_by(AuditEvent.id.desc()).offset((page - 1) * page_size).limit(page_size))
    items = [
        {
            "id": e.id, "occurred_at": e.occurred_at, "event_type": e.event_type, "outcome": e.outcome,
            "reason": e.reason, "actor": e.actor_label,
            # Client addresses are kept for rate limiting but not shown.
            "target": None if e.event_type == "auth.login" else e.target,
            "detail": json.loads(e.detail) if e.detail else None,
            "request_id": e.request_id, "correlation_id": e.correlation_id,
        }
        for e in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}
