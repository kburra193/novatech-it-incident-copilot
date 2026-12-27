"""Server-side authentication and authorization dependencies."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, true
from sqlalchemy.orm import Session

from app import audit, permissions, security
from app.models import AuthSession, Incident, User, UserTeam

_bearer = HTTPBearer(auto_error=False)


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.sessions() as session:
        yield session


Db = Annotated[Session, Depends(get_db)]


@dataclass(frozen=True)
class Principal:
    user: User
    session_id: str
    role: str
    permissions: frozenset[str]
    team_ids: frozenset[int]

    def can(self, permission: str) -> bool:
        return permission in self.permissions

    @property
    def all_teams(self) -> bool:
        return self.can(permissions.ALL_TEAMS)

    def within(self, column):
        """SQL condition limiting a team-id column to what this user may see.

        No assigned team means nothing is visible.
        """
        return true() if self.all_teams else column.in_(sorted(self.team_ids))

    def incidents(self):
        return self.within(Incident.team_id)

    def sees_team(self, team_id: int) -> bool:
        return self.all_teams or team_id in self.team_ids


def _unauthenticated(request: Request, reason: str, actor: User | None = None) -> HTTPException:
    """`actor` is passed only when a validly signed token identifies the account."""
    audit.record(request, "access.denied", "denied", actor=actor, reason=reason, target=request.url.path)
    return HTTPException(
        401, detail="Sign in to continue.", headers={"WWW-Authenticate": "Bearer"}
    )


def current_principal(
    request: Request,
    db: Db,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
) -> Principal:
    if credentials is None:
        raise _unauthenticated(request, "no_token")
    settings = request.app.state.settings
    try:
        claims = security.decode_access_token(settings, credentials.credentials)
        user_id = int(claims["sub"])
    except jwt.ExpiredSignatureError:
        raise _unauthenticated(request, "token_expired") from None
    except (jwt.InvalidTokenError, ValueError):
        raise _unauthenticated(request, "token_invalid") from None

    # Role, permissions, teams and session state come from the database on every
    # request, so changes and logouts take effect immediately.
    session = db.get(AuthSession, claims["sid"])
    now = security.now()
    if session is None or session.user_id != user_id or session.revoked_at or session.expires_at <= now:
        raise _unauthenticated(request, "session_ended", db.get(User, user_id))
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise _unauthenticated(request, "account_disabled", user)

    principal = Principal(
        user=user,
        session_id=session.id,
        role=user.role.key,
        permissions=frozenset(p.key for p in user.role.permissions),
        team_ids=frozenset(db.scalars(select(UserTeam.team_id).where(UserTeam.user_id == user.id))),
    )
    request.state.log_fields = {
        "novatech.user.id_hash": security.keyed_hash(settings, f"user:{user.id}"),
        "novatech.user.role": principal.role,
    }
    return principal


Authenticated = Annotated[Principal, Depends(current_principal)]


def require(permission: str):
    def dependency(request: Request, principal: Authenticated) -> Principal:
        if not principal.can(permission):
            audit.record(
                request, "access.denied", "denied", actor=principal.user,
                reason="missing_permission", target=request.url.path, detail={"permission": permission},
            )
            raise HTTPException(403, detail="Your role does not allow this.")
        return principal

    return Depends(dependency)
