"""Create local development users: python -m app.seed_users

Users, roles and teams come from a JSON file without passwords. A password is
taken from the environment variable DEV_PASSWORD_<USERNAME>, otherwise a random
one is generated and written to an untracked file.
"""

import argparse
import json
import os
import re
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app import audit, security
from app.config import REPO_ROOT, get_settings
from app.db import make_engine
from app.models import Role, Team, User, UserTeam

DEFAULT_CONFIG = REPO_ROOT / "data" / "dev-users.json"
CREDENTIALS_PATH = REPO_ROOT / "data" / "generated" / "dev-credentials.json"


def load_config(path: Path) -> list[dict]:
    users = json.loads(path.read_text(encoding="utf-8"))["users"]
    for entry in users:
        if "password" in entry:
            raise SystemExit("Passwords are not allowed in the user configuration file.")
    return users


def seed_users(sessions, entries: list[dict], environment: dict, reset_passwords: bool = False) -> dict[str, str]:
    """Returns the passwords that were generated, so the caller can store them."""
    generated: dict[str, str] = {}
    changed: list[tuple[str, str]] = []
    with sessions.begin() as db:
        for entry in entries:
            username = entry["username"]
            user = db.scalar(select(User).where(User.username == username))
            if user and not reset_passwords:
                continue
            password = environment.get("DEV_PASSWORD_" + re.sub(r"\W", "_", username).upper())
            if password is None:
                password = generated[username] = security.new_opaque_token()
            elif problem := security.password_problem(password, username):
                raise SystemExit(f"{username}: {problem}")
            now = security.now()
            if user:
                user.password_hash = security.hash_password(password)
                user.updated_at = now
                changed.append((username, "user.password_reset"))
            else:
                _create(db, entry, password, now)
                changed.append((username, "user.created"))
    for username, event_type in changed:
        audit.record(None, event_type, "success", sessions=sessions, actor_label="system:seed_users",
                     target=f"user:{username}")
    return generated


def _create(db: Session, entry: dict, password: str, now) -> None:
    role_id = db.scalar(select(Role.id).where(Role.key == entry["role"]))
    if role_id is None:
        raise SystemExit(f"Unknown role: {entry['role']}")
    user = User(
        username=entry["username"], full_name=entry["full_name"], role_id=role_id, is_active=True,
        password_hash=security.hash_password(password), created_at=now, updated_at=now,
    )
    db.add(user)
    db.flush()
    for name in entry.get("teams", []):
        team_id = db.scalar(select(Team.id).where(Team.name == name))
        if team_id is None:
            raise SystemExit(f"Unknown team: {name}. Load the dataset first: python -m app.seed")
        db.add(UserTeam(user_id=user.id, team_id=team_id))


def main() -> None:
    parser = argparse.ArgumentParser(description="Create local development users")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--reset-passwords", action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    if settings.app_env != "local":
        raise SystemExit("Development users may only be created when APP_ENV=local.")
    settings.signing_key()
    sessions = sessionmaker(make_engine(settings.database_url))
    generated = seed_users(sessions, load_config(args.config), dict(os.environ), args.reset_passwords)
    if not generated:
        print("No new passwords were generated.")
        return
    stored = json.loads(CREDENTIALS_PATH.read_text(encoding="utf-8")) if CREDENTIALS_PATH.exists() else {}
    CREDENTIALS_PATH.parent.mkdir(parents=True, exist_ok=True)
    CREDENTIALS_PATH.write_text(json.dumps({**stored, **generated}, indent=2) + "\n", encoding="utf-8")
    print(f"Created {len(generated)} passwords. They are in {CREDENTIALS_PATH} (not tracked by Git).")


if __name__ == "__main__":
    main()
