"""Tests run on temporary SQLite files. PostgreSQL is not exercised here."""

import os
import secrets
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

# A fresh random secret for every test run; set before the application is imported.
os.environ["JWT_SECRET"] = secrets.token_urlsafe(48)
os.environ["APP_ENV"] = "local"

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.db import make_engine
from app.generator import DEFAULT_SEED, generate
from app.main import create_app
from app.seed import load
from app.seed_users import seed_users

BACKEND = Path(__file__).resolve().parents[1]
BROWSER_HEADER = {"X-Requested-With": "novatech-web"}

# username -> (role, teams). "Database Operations" and "Application Support" are dataset teams.
TEST_USERS = {
    "admin": ("administrator", []),
    "manager": ("incident_manager", []),
    "engineer": ("it_engineer", ["Database Operations"]),
    "viewer": ("viewer", ["Application Support"]),
    "nobody": ("it_engineer", []),
}
PASSWORDS = {name: secrets.token_urlsafe(18) for name in TEST_USERS}


def alembic_config(url: str) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    return config


def migrated(path: Path) -> str:
    url = f"sqlite:///{path.as_posix()}"
    command.upgrade(alembic_config(url), "head")
    return url


def add_users(url: str) -> None:
    engine = make_engine(url)
    entries = [
        {"username": name, "full_name": name.title(), "role": role, "teams": teams}
        for name, (role, teams) in TEST_USERS.items()
    ]
    environment = {f"DEV_PASSWORD_{name.upper()}": password for name, password in PASSWORDS.items()}
    seed_users(sessionmaker(engine), entries, environment)
    engine.dispose()


def login(client: TestClient, username: str, password: str | None = None):
    return client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password or PASSWORDS[username]},
        headers=BROWSER_HEADER,
    )


def sign_in(client: TestClient, username: str) -> TestClient:
    response = login(client, username)
    assert response.status_code == 200, response.text
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
    return client


@pytest.fixture(scope="session")
def dataset():
    return generate()


@pytest.fixture(scope="session")
def seeded_url(tmp_path_factory, dataset):
    url = migrated(tmp_path_factory.mktemp("db") / "full.db")
    engine = make_engine(url)
    assert load(engine, dataset, DEFAULT_SEED)
    engine.dispose()
    add_users(url)
    return url


@pytest.fixture(scope="session")
def client(seeded_url):
    """Signed in as the incident manager, who sees every team."""
    with TestClient(create_app(seeded_url)) as test_client:
        yield sign_in(test_client, "manager")


@pytest.fixture
def fresh_url(seeded_url, tmp_path):
    """A private copy of the seeded database for tests that change things."""
    target = tmp_path / "copy.db"
    shutil.copy(seeded_url.removeprefix("sqlite:///"), target)
    return f"sqlite:///{target.as_posix()}"


def small_dataset(dataset, incidents):
    """Reference data from the generator plus hand-written incidents."""
    keep = {k: v for k, v in dataset.items() if k not in ("incidents", "incident_events")}
    return {**keep, "incidents": incidents, "incident_events": []}


def make_incident(seq: int, **overrides) -> dict:
    opened = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
    row = {
        "id": seq, "number": f"INC-SIM-{seq:06d}", "title": f"Test incident {seq}",
        "description": "test", "status": "closed", "priority": "P1", "impact": "high",
        "urgency": "high", "category_id": 1, "initial_category_id": 1, "service_id": 1,
        "team_id": 2, "assignee_id": 19, "requester_id": 500, "scenario_id": 1,
        "duplicate_of_id": None, "opened_at": opened,
        "assigned_at": opened + timedelta(minutes=2),
        "first_responded_at": opened + timedelta(minutes=10),
        "resolved_at": opened + timedelta(minutes=60),
        "closed_at": opened + timedelta(minutes=120),
        "response_due_at": opened + timedelta(minutes=15),
        "resolution_due_at": opened + timedelta(minutes=240),
        "elapsed_resolution_minutes": 60, "active_handling_minutes": 20,
        "root_cause": "cause", "resolution_notes": "notes",
    }
    return {**row, **overrides}
