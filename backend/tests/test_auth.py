"""Sign-in, tokens, sessions, rate limiting, user administration and audit records."""

import json
from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import sessionmaker

from app import permissions, security
from app.config import Settings, get_settings
from app.db import make_engine
from app.generator import DEFAULT_SEED
from app.main import create_app
from app.models import AuditEvent, AuthSession, RefreshToken, Role, User, UserTeam
from app.seed import load
from app.seed_users import load_config, seed_users
from tests.conftest import BROWSER_HEADER, PASSWORDS, login, sign_in

COOKIE = "novatech_refresh"
NEW_PASSWORD = "Correct-Horse-Battery-9"


@pytest.fixture
def app(fresh_url):
    return create_app(fresh_url)


@pytest.fixture
def anonymous(app):
    with TestClient(app) as client:
        yield client


def session_of(app):
    return app.state.sessions()


def events(app, event_type=None):
    with session_of(app) as db:
        statement = select(AuditEvent).order_by(AuditEvent.id)
        if event_type:
            statement = statement.where(AuditEvent.event_type == event_type)
        return db.scalars(statement).all()


def change(app, model, values, *where):
    with app.state.sessions.begin() as db:
        db.execute(update(model).where(*where).values(**values))


def user_id(app, username):
    with session_of(app) as db:
        return db.scalar(select(User.id).where(User.username == username))


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def refresh(client, cookie=None):
    if cookie is not None:
        client.cookies.clear()
        client.cookies.set(COOKIE, cookie, path="/api/v1/auth")
    return client.post("/api/v1/auth/refresh", headers=BROWSER_HEADER)


# --- sign-in -----------------------------------------------------------------


def test_valid_login(app, anonymous):
    response = login(anonymous, "engineer")
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["role"] == "it_engineer"
    assert [t["name"] for t in body["user"]["teams"]] == ["Database Operations"]
    assert "password" not in response.text and "hash" not in response.text
    cookie = response.headers["set-cookie"].lower()
    for flag in ("httponly", "samesite=strict", "path=/api/v1/auth"):
        assert flag in cookie
    assert "max-age" not in cookie and "expires=" not in cookie
    me = anonymous.get("/api/v1/auth/me", headers=bearer(body["access_token"]))
    assert me.json() == body["user"]
    claims = jwt.decode(body["access_token"], options={"verify_signature": False})
    assert claims["exp"] - claims["iat"] == 600
    assert "role" not in claims


def test_passwords_and_refresh_tokens_are_stored_only_as_hashes(app, anonymous):
    cookie = login(anonymous, "manager").cookies[COOKIE]
    with session_of(app) as db:
        stored = db.scalar(select(User.password_hash).where(User.username == "manager"))
        hashes = db.scalars(select(RefreshToken.token_hash)).all()
    assert stored.startswith("$argon2id$") and PASSWORDS["manager"] not in stored
    assert security.token_hash(cookie) in hashes and cookie not in hashes


def test_invalid_logins_are_indistinguishable(anonymous):
    wrong = login(anonymous, "manager", "not-the-password-1")
    unknown = login(anonymous, "ghost", "not-the-password-1")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert "set-cookie" not in wrong.headers


def test_login_requires_the_browser_header_and_rejects_extra_fields(anonymous):
    body = {"username": "manager", "password": PASSWORDS["manager"]}
    assert anonymous.post("/api/v1/auth/login", json=body).status_code == 403
    extra = anonymous.post("/api/v1/auth/login", json={**body, "role": "administrator"}, headers=BROWSER_HEADER)
    assert extra.status_code == 422
    assert PASSWORDS["manager"] not in extra.text


def test_disabled_account_cannot_sign_in_or_continue(app, anonymous):
    signed = login(anonymous, "engineer").json()["access_token"]
    change(app, User, {"is_active": False}, User.username == "engineer")
    assert anonymous.get("/api/v1/incidents", headers=bearer(signed)).status_code == 401
    assert refresh(anonymous).status_code == 401
    again = login(anonymous, "engineer")
    assert again.status_code == 401
    assert again.json()["error"]["message"].startswith("Sign-in failed")
    assert events(app, "auth.login")[-1].reason == "account_disabled"


# --- tokens ------------------------------------------------------------------


def _claims(app, username):
    with TestClient(app) as client:
        token = login(client, username).json()["access_token"]
    return jwt.decode(token, options={"verify_signature": False})


def _signed(claims, key=None, algorithm="HS256"):
    return jwt.encode(claims, key or get_settings().signing_key(), algorithm=algorithm)


@pytest.mark.parametrize(
    "tamper",
    [
        lambda c: _signed({**c, "iat": c["iat"] - 3600, "exp": c["iat"] - 60}),
        lambda c: _signed(c, key="a-different-secret-that-is-long-enough-000"),
        lambda c: jwt.encode(c, None, algorithm="none"),
        lambda c: _signed({**c, "aud": "someone-else"}),
        lambda c: _signed({**c, "iss": "someone-else"}),
        lambda c: _signed({k: v for k, v in c.items() if k != "exp"}),
        lambda c: _signed({**c, "sid": "unknown-session"}),
        lambda c: _signed({**c, "sub": "1" if c["sub"] != "1" else "2"}),  # another user's id
        lambda c: _signed({**c, "sub": "abc"}),
        lambda c: "not-a-token",
    ],
    ids=[
        "expired", "wrong-key", "unsigned", "wrong-audience", "wrong-issuer", "no-expiry",
        "unknown-session", "swapped-subject", "non-numeric-subject", "garbage",
    ],
)
def test_bad_tokens_are_rejected(app, anonymous, tamper):
    token = tamper(_claims(app, "engineer"))
    response = anonymous.get("/api/v1/incidents", headers=bearer(token))
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert events(app, "access.denied")[-1].outcome == "denied"


def test_claims_in_a_token_cannot_grant_anything(app, anonymous):
    forged = _signed({**_claims(app, "viewer"), "role": "administrator", "permissions": ["users.manage"]})
    assert anonymous.get("/api/v1/admin/users", headers=bearer(forged)).status_code == 403


# --- sessions ----------------------------------------------------------------


def test_logout_ends_the_session_immediately(app, anonymous):
    response = login(anonymous, "manager")
    token, cookie = response.json()["access_token"], response.cookies[COOKIE]
    out = anonymous.post("/api/v1/auth/logout", headers=BROWSER_HEADER)
    assert out.status_code == 204 and 'novatech_refresh=""' in out.headers["set-cookie"]
    assert anonymous.get("/api/v1/dashboard", headers=bearer(token)).status_code == 401
    assert refresh(anonymous, cookie).status_code == 401
    assert [e.actor_label for e in events(app, "auth.logout")] == ["manager"]


def test_refresh_rotates_and_reuse_revokes_the_session(app, anonymous):
    first = login(anonymous, "manager").cookies[COOKIE]
    second_response = refresh(anonymous)
    assert second_response.status_code == 200
    second = second_response.cookies[COOKIE]
    token = second_response.json()["access_token"]
    assert second != first
    assert refresh(anonymous, first).status_code == 401  # replay of a used token
    assert refresh(anonymous, second).status_code == 401
    assert anonymous.get("/api/v1/dashboard", headers=bearer(token)).status_code == 401
    assert "token_reused" in [e.reason for e in events(app, "auth.refresh")]


def test_idle_session_expires(app, anonymous):
    login(anonymous, "manager")
    change(app, RefreshToken, {"expires_at": security.now() - timedelta(seconds=1)})
    assert refresh(anonymous).status_code == 401
    assert events(app, "auth.refresh")[-1].reason == "session_expired"


def test_absolute_session_limit(app, anonymous):
    token = login(anonymous, "manager").json()["access_token"]
    change(app, AuthSession, {"expires_at": security.now() - timedelta(seconds=1)})
    assert anonymous.get("/api/v1/dashboard", headers=bearer(token)).status_code == 401
    assert refresh(anonymous).status_code == 401


def test_cookie_alone_does_not_authorize_data_requests(anonymous):
    login(anonymous, "manager")
    assert anonymous.get("/api/v1/dashboard").status_code == 401
    assert anonymous.post("/api/v1/auth/refresh").status_code == 403  # no browser header
    assert anonymous.post("/api/v1/auth/logout").status_code == 403


# --- rate limiting -----------------------------------------------------------


def test_account_rate_limit_and_recovery(app, anonymous):
    for _ in range(5):
        assert login(anonymous, "engineer", "wrong-password-xyz").status_code == 401
    blocked = login(anonymous, "engineer")  # even the right password
    assert blocked.status_code == 429 and blocked.headers["Retry-After"] == "900"
    assert login(anonymous, "manager").status_code == 200  # others are unaffected
    change(app, AuditEvent, {"occurred_at": security.now() - timedelta(minutes=16)})
    assert login(anonymous, "engineer").status_code == 200


def test_client_rate_limit_across_usernames(anonymous):
    for number in range(20):
        assert login(anonymous, f"guess{number}", "wrong-password-xyz").status_code == 401
    assert login(anonymous, "manager").status_code == 429


# --- administration and privilege escalation ----------------------------------


@pytest.mark.parametrize("username", ["manager", "engineer", "viewer"])
def test_only_administrators_manage_users(app, anonymous, username):
    client = sign_in(anonymous, username)
    me = user_id(app, username)
    new = {"username": "intruder", "full_name": "X", "role": "administrator", "password": NEW_PASSWORD}
    for response in (
        client.get("/api/v1/admin/users"),
        client.get("/api/v1/admin/options"),
        client.get("/api/v1/admin/audit"),
        client.post("/api/v1/admin/users", json=new),
        client.patch(f"/api/v1/admin/users/{me}", json={"role": "administrator"}),
        client.post(f"/api/v1/admin/users/{user_id(app, 'admin')}/password", json={"password": NEW_PASSWORD}),
    ):
        assert response.status_code == 403, response.text
    assert user_id(app, "intruder") is None
    assert client.get("/api/v1/auth/me").json()["role"] != "administrator"
    assert {e.reason for e in events(app, "access.denied")} == {"missing_permission"}


def test_administrator_has_no_incident_data(anonymous):
    admin = sign_in(anonymous, "admin")
    for url in ("/incidents", "/incidents/INC-SIM-000001", "/dashboard", "/sla", "/teams", "/engineers"):
        assert admin.get(f"/api/v1{url}").status_code == 403, url
    services = admin.get("/api/v1/services").json()["items"]
    assert {(s["total_incidents"], s["active_incidents"], s["resolution_sla"]) for s in services} == {(None, None, None)}
    assert admin.get("/api/v1/meta").json()["dataset"]["incident_count"] == 0


def test_administrator_cannot_change_own_role_or_status(app, anonymous):
    admin = sign_in(anonymous, "admin")
    me = user_id(app, "admin")
    assert admin.patch(f"/api/v1/admin/users/{me}", json={"is_active": False}).status_code == 403
    assert admin.patch(f"/api/v1/admin/users/{me}", json={"role": "viewer"}).status_code == 403
    assert admin.get("/api/v1/admin/users").status_code == 200


def test_user_lifecycle_and_audit(app, anonymous):
    admin = sign_in(anonymous, "admin")
    teams = {t["name"]: t["id"] for t in admin.get("/api/v1/admin/options").json()["teams"]}
    new = {
        "username": "nina", "full_name": "Nina New", "role": "viewer",
        "team_ids": [teams["Network Operations"]], "password": NEW_PASSWORD,
    }
    created = admin.post("/api/v1/admin/users", json=new, headers={"X-Correlation-ID": "admin-flow-0001"})
    assert created.status_code == 201
    assert admin.post("/api/v1/admin/users", json=new).status_code == 409
    nina = created.json()["id"]

    with TestClient(app) as theirs:
        token = login(theirs, "nina", NEW_PASSWORD).json()["access_token"]
        assert theirs.get("/api/v1/engineers", headers=bearer(token)).status_code == 403
        promoted = admin.patch(f"/api/v1/admin/users/{nina}", json={"role": "it_engineer"})
        assert promoted.status_code == 200
        # A role change ends existing sessions; signing in again shows the new role.
        assert theirs.get("/api/v1/incidents", headers=bearer(token)).status_code == 401
        token = login(theirs, "nina", NEW_PASSWORD).json()["access_token"]
        assert theirs.get("/api/v1/engineers", headers=bearer(token)).status_code == 200

        reset = admin.post(f"/api/v1/admin/users/{nina}/password", json={"password": NEW_PASSWORD + "-next"})
        assert reset.status_code == 204
        assert theirs.get("/api/v1/incidents", headers=bearer(token)).status_code == 401
        assert login(theirs, "nina", NEW_PASSWORD).status_code == 401
        assert login(theirs, "nina", NEW_PASSWORD + "-next").status_code == 200

    created_event = events(app, "user.created")[-1]
    assert (created_event.actor_label, created_event.target) == ("admin", "user:nina")
    assert created_event.correlation_id == "admin-flow-0001" and created_event.request_id
    assert json.loads(events(app, "user.updated")[-1].detail) == {"role": ["viewer", "it_engineer"]}
    assert events(app, "user.password_reset")[-1].target == "user:nina"
    listed = admin.get("/api/v1/admin/audit", params={"event_type": "user.updated"}).json()
    assert listed["total"] == 1 and listed["items"][0]["actor"] == "admin"


@pytest.mark.parametrize(
    "change_set",
    [{"role": "root"}, {"password_hash": "x"}, {"permissions": ["users.manage"]}, {"team_ids": [999]}, {"id": 1}],
)
def test_invalid_user_changes_are_rejected(app, anonymous, change_set):
    admin = sign_in(anonymous, "admin")
    response = admin.patch(f"/api/v1/admin/users/{user_id(app, 'viewer')}", json=change_set)
    assert response.status_code == 422


@pytest.mark.parametrize("weak", ["short", "nina-has-a-password", "aaaaaaaaaaaaaaaa"])
def test_weak_passwords_are_rejected_without_being_echoed(anonymous, weak):
    admin = sign_in(anonymous, "admin")
    response = admin.post(
        "/api/v1/admin/users", json={"username": "nina", "full_name": "N", "role": "viewer", "password": weak}
    )
    assert response.status_code == 422 and weak not in response.text


# --- audit and logging -------------------------------------------------------


def test_audit_records_and_logs_hold_no_secrets(fresh_url, capsys):
    app = create_app(fresh_url)  # created inside the test so logs are captured
    with TestClient(app) as client:
        login(client, "manager", "a-wrong-password-42")
        response = login(client, "manager")
        token, cookie = response.json()["access_token"], response.cookies[COOKIE]
        client.get("/api/v1/dashboard", headers=bearer(token))
        client.get("/api/v1/admin/users", headers=bearer(token))
        client.post("/api/v1/auth/logout", headers=BROWSER_HEADER)
    recorded = [(e.event_type, e.outcome) for e in events(app)][-4:]
    assert recorded == [
        ("auth.login", "failure"), ("auth.login", "success"),
        ("access.denied", "denied"), ("auth.logout", "success"),
    ]
    for event in events(app)[-4:]:
        assert event.occurred_at and event.request_id and event.correlation_id and event.actor_label

    output = capsys.readouterr().out
    stored = json.dumps([{c.name: str(getattr(e, c.name)) for c in AuditEvent.__table__.columns} for e in events(app)])
    for secret in (PASSWORDS["manager"], "a-wrong-password-42", token, cookie, get_settings().signing_key()):
        assert secret not in output and secret not in stored
    lines = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    dashboard = next(line for line in lines if line.get("url.path") == "/api/v1/dashboard")
    assert dashboard["novatech.user.role"] == "incident_manager"
    assert len(dashboard["novatech.user.id_hash"]) == 64
    assert "manager" not in [line.get("actor") for line in lines]  # pseudonyms only in logs


# --- configuration and seeding ------------------------------------------------


def test_application_refuses_to_start_without_a_strong_secret(fresh_url):
    for value in (None, "too-short"):
        with pytest.raises(RuntimeError, match="JWT_SECRET"):
            create_app(fresh_url, Settings(jwt_secret=value))


def test_roles_in_the_database_match_the_code(app):
    with session_of(app) as db:
        granted = {r.key: {p.key for p in r.permissions} for r in db.scalars(select(Role))}
    known = {v for k, v in vars(permissions).items() if k.isupper()}
    assert set(granted) == {"administrator", "incident_manager", "it_engineer", "viewer"}
    assert set().union(*granted.values()) == known
    assert granted["administrator"] == {"services.read", "users.manage", "audit.read"}
    assert "scope.all_teams" not in granted["it_engineer"] | granted["viewer"]


def test_user_seeding(app, tmp_path):
    sessions = sessionmaker(make_engine(app.state.engine.url.render_as_string()))
    entry = {"username": "sam", "full_name": "Sam", "role": "viewer", "teams": ["Service Desk"]}
    generated = seed_users(sessions, [entry], {})
    assert list(generated) == ["sam"] and len(generated["sam"]) >= 32
    assert seed_users(sessions, [entry], {}) == {}  # existing users are left alone
    assert seed_users(sessions, [entry], {}, reset_passwords=True)["sam"] != generated["sam"]
    config = tmp_path / "users.json"
    config.write_text(json.dumps({"users": [{**entry, "password": "x"}]}), encoding="utf-8")
    with pytest.raises(SystemExit):
        load_config(config)


def test_dataset_reload_keeps_users_scopes_and_audit(app, anonymous, dataset):
    sign_in(anonymous, "engineer")
    before = len(events(app))
    assert load(app.state.engine, dataset, DEFAULT_SEED, reset=True)
    with session_of(app) as db:
        assert len(db.scalars(select(User)).all()) == 5
        assert len(db.scalars(select(UserTeam)).all()) == 2
    assert len(events(app)) == before
    assert anonymous.get("/api/v1/incidents").status_code == 200


def test_denial_on_an_ended_session_names_the_account(client):
    """A validly signed token identifies the actor even after its session ends."""
    token = sign_in(client, "viewer").headers["Authorization"]
    client.post("/api/v1/auth/logout", headers=BROWSER_HEADER)
    assert client.get("/api/v1/incidents", headers={"Authorization": token}).status_code == 401

    events = sign_in(client, "admin").get("/api/v1/admin/audit?event_type=access.denied").json()["items"]
    assert any(e["reason"] == "session_ended" and e["actor"] == "viewer" for e in events)
