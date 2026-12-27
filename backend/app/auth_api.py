"""Sign-in, token refresh, sign-out and the current user's profile.

The access token is returned in the response body and kept in browser memory.
The refresh token is opaque, single-use and held in an HttpOnly cookie.
"""

import secrets
import threading
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import audit, security
from app.authz import Authenticated, Db
from app.models import AuditEvent, AuthSession, RefreshToken, Team, User, UserTeam
from app.security import PASSWORD_MAX

COOKIE = "novatech_refresh"
COOKIE_PATH = "/api/v1/auth"
CLIENT_HEADER_VALUE = "novatech-web"

# Makes check-then-record exact in this single process, and bounds Argon2 memory use.
_login_lock = threading.Lock()


def browser_request(x_requested_with: Annotated[str | None, Header()] = None) -> None:
    """A cross-site page cannot set this header without a CORS grant, which we never give."""
    if x_requested_with != CLIENT_HEADER_VALUE:
        raise HTTPException(403, detail="Request not allowed.")


router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=PASSWORD_MAX)


class TeamRef(BaseModel):
    id: int
    name: str


class Profile(BaseModel):
    id: int
    username: str
    full_name: str
    role: str
    role_name: str
    permissions: list[str]
    all_teams: bool
    teams: list[TeamRef]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: Profile


def profile(db: Session, user: User) -> dict:
    granted = sorted(p.key for p in user.role.permissions)
    teams = db.execute(
        select(Team.id, Team.name)
        .join(UserTeam, UserTeam.team_id == Team.id)
        .where(UserTeam.user_id == user.id)
        .order_by(Team.name)
    )
    return {
        "id": user.id, "username": user.username, "full_name": user.full_name,
        "role": user.role.key, "role_name": user.role.name, "permissions": granted,
        "all_teams": "scope.all_teams" in granted,
        "teams": [{"id": i, "name": n} for i, n in teams],
    }


def revoke_session(db: Session, session_id: str, reason: str) -> None:
    db.execute(
        update(AuthSession)
        .where(AuthSession.id == session_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=security.now(), revoked_reason=reason)
    )


def revoke_user_sessions(db: Session, user_id: int, reason: str) -> None:
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=security.now(), revoked_reason=reason)
    )


def _issue(request: Request, response: Response, db: Session, session: AuthSession, user: User) -> dict:
    settings = request.app.state.settings
    token = security.new_opaque_token()
    now = security.now()
    expires = min(now + timedelta(minutes=settings.session_idle_minutes), session.expires_at)
    db.add(RefreshToken(session_id=session.id, token_hash=security.token_hash(token), created_at=now, expires_at=expires))
    body = {
        "access_token": security.create_access_token(settings, user.id, session.id),
        "expires_in": settings.access_token_minutes * 60,
        "user": profile(db, user),
    }
    db.commit()
    # No max-age: the cookie ends with the browser session; the server enforces expiry.
    response.set_cookie(
        COOKIE, token, path=COOKIE_PATH, httponly=True, samesite="strict", secure=settings.cookie_secure
    )
    return body


def _recent_failures(db: Session, column, value: str, since) -> int:
    return db.scalar(
        select(func.count()).select_from(AuditEvent).where(
            AuditEvent.event_type == "auth.login",
            AuditEvent.outcome == "failure",
            column == value,
            AuditEvent.occurred_at >= since,
        )
    )


@router.post("/login", response_model=TokenResponse, dependencies=[Depends(browser_request)])
def login(body: LoginRequest, request: Request, response: Response, db: Db):
    settings = request.app.state.settings
    username = body.username.strip().lower()
    subject = security.keyed_hash(settings, f"login:{username}")
    client = request.client.host if request.client else "unknown"
    with _login_lock:
        since = security.now() - timedelta(minutes=settings.login_window_minutes)
        if (
            _recent_failures(db, AuditEvent.subject_hash, subject, since) >= settings.login_max_failures_per_account
            or _recent_failures(db, AuditEvent.target, client, since) >= settings.login_max_failures_per_client
        ):
            audit.record(request, "auth.login", "denied", reason="rate_limited", subject_hash=subject, target=client)
            raise HTTPException(
                429, detail="Too many attempts. Try again later.",
                headers={"Retry-After": str(settings.login_window_minutes * 60)},
            )
        user = db.scalar(select(User).where(User.username == username))
        correct = security.verify_password(user.password_hash if user else None, body.password)
        if not correct or not user.is_active:
            reason = "account_disabled" if correct else "bad_credentials"
            audit.record(
                request, "auth.login", "failure", actor=user, reason=reason,
                subject_hash=subject, target=client,
            )
            # One message for every cause, so accounts cannot be discovered.
            raise HTTPException(401, detail="Sign-in failed. Check your username and password.")
        now = security.now()
        user.last_login_at = now
        session = AuthSession(
            id=secrets.token_hex(16), user_id=user.id, created_at=now,
            expires_at=now + timedelta(hours=settings.session_max_hours),
        )
        db.add(session)
        db.flush()
        result = _issue(request, response, db, session, user)
    audit.record(request, "auth.login", "success", actor=user, subject_hash=subject, target=client)
    return result


def _find_token(db: Session, value: str | None) -> RefreshToken | None:
    if not value:
        return None
    return db.scalar(select(RefreshToken).where(RefreshToken.token_hash == security.token_hash(value)))


@router.post("/refresh", response_model=TokenResponse, dependencies=[Depends(browser_request)])
def refresh(request: Request, response: Response, db: Db):
    ended = HTTPException(401, detail="Your session has ended. Sign in again.")
    value = request.cookies.get(COOKIE)
    stored = _find_token(db, value)
    if stored is None:
        if value:
            audit.record(request, "auth.refresh", "failure", reason="unknown_token")
        raise ended
    session = db.get_one(AuthSession, stored.session_id)
    user = db.get_one(User, session.user_id)
    now = security.now()
    # Claim the token atomically; only one caller can ever rotate it.
    claimed = db.execute(
        update(RefreshToken).where(RefreshToken.id == stored.id, RefreshToken.used_at.is_(None)).values(used_at=now)
    ).rowcount
    problem = None
    if not claimed:
        problem = "token_reused"  # a copy of an old token is in circulation
    elif session.revoked_at:
        problem = "session_revoked"
    elif stored.expires_at <= now or session.expires_at <= now:
        problem = "session_expired"
    elif not user.is_active:
        problem = "account_disabled"
    if problem:
        revoke_session(db, session.id, problem)
        db.commit()
        audit.record(request, "auth.refresh", "denied", actor=user, reason=problem)
        raise ended
    return _issue(request, response, db, session, user)


@router.post("/logout", status_code=204, dependencies=[Depends(browser_request)])
def logout(request: Request, response: Response, db: Db):
    stored = _find_token(db, request.cookies.get(COOKIE))
    if stored is not None:
        session = db.get_one(AuthSession, stored.session_id)
        user = db.get_one(User, session.user_id)
        was_active = session.revoked_at is None
        revoke_session(db, session.id, "logout")
        db.commit()
        if was_active:
            audit.record(request, "auth.logout", "success", actor=user)
    response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True, samesite="strict")


@router.get("/me", response_model=Profile)
def me(principal: Authenticated, db: Db):
    return profile(db, principal.user)
