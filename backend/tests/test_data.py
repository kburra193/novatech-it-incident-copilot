"""Reproducibility, timestamp consistency, SLA rules, constraints and migrations."""

import io
import json
from datetime import UTC, datetime, timedelta
from statistics import mean

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError

from app.db import make_engine
from app.generator import AS_OF, DEFAULT_SEED, checksum, generate, manifest
from app.models import ACTIVE_STATUSES, Base, Incident
from app.seed import MANIFEST_PATH, load
from app.sla import PRIORITY_MATRIX, add_business_minutes, due_times, sla_status
from tests.conftest import alembic_config, make_incident, migrated, small_dataset


def utc(*parts):
    return datetime(*parts, tzinfo=UTC)


# --- reproducibility ---------------------------------------------------------


def test_same_seed_gives_identical_data(dataset):
    assert checksum(generate()) == checksum(dataset)


def test_different_seed_gives_different_data(dataset):
    assert checksum(generate(seed=1)) != checksum(dataset)


def test_data_matches_committed_manifest(dataset):
    assert manifest(dataset, DEFAULT_SEED) == json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


# --- shape and consistency ---------------------------------------------------


def test_volumes_and_statuses(dataset):
    incidents = dataset["incidents"]
    assert len(incidents) == 3000
    assert len(dataset["employees"]) == 10_000
    assert len(dataset["engineers"]) == 80
    assert len(dataset["offices"]) == 15
    assert {i["status"] for i in incidents} == {"open", "assigned", "in_progress", "resolved", "closed"}
    assert [i["opened_at"] for i in incidents] == sorted(i["opened_at"] for i in incidents)


def test_timestamps_and_durations_are_consistent(dataset):
    for i in dataset["incidents"]:
        chain = [i[k] for k in ("opened_at", "assigned_at", "first_responded_at", "resolved_at", "closed_at") if i[k]]
        assert chain == sorted(chain), i["number"]
        assert max(chain) <= AS_OF, i["number"]
        assert (i["resolved_at"] is None) == (i["status"] in ACTIVE_STATUSES)
        if i["resolved_at"]:
            assert i["elapsed_resolution_minutes"] == int((i["resolved_at"] - i["opened_at"]).total_seconds() // 60)
        if i["active_handling_minutes"] is not None:
            assert 0 < i["active_handling_minutes"] <= i["elapsed_resolution_minutes"]
        assert i["priority"] == PRIORITY_MATRIX[(i["impact"], i["urgency"])]
        assert (i["response_due_at"], i["resolution_due_at"]) == due_times(i["priority"], i["opened_at"])


def test_relationships_are_consistent(dataset):
    engineers = {e["id"]: e for e in dataset["engineers"]}
    services = {s["id"]: s for s in dataset["services"]}
    scenarios = {s["id"]: s for s in dataset["scenario_families"]}
    by_id = {i["id"]: i for i in dataset["incidents"]}
    for i in by_id.values():
        service = services[i["service_id"]]
        assert i["team_id"] == service["team_id"]
        assert i["category_id"] == service["category_id"] == scenarios[i["scenario_id"]]["category_id"]
        if i["assignee_id"]:
            engineer = engineers[i["assignee_id"]]
            assert engineer["team_id"] == i["team_id"]
            assert not (i["priority"] == "P1" and engineer["level"] == "L1")
        if i["duplicate_of_id"]:
            assert by_id[i["duplicate_of_id"]]["opened_at"] <= i["opened_at"]


def test_elapsed_time_is_calibrated_to_the_client_profile(dataset):
    elapsed = [i["elapsed_resolution_minutes"] for i in dataset["incidents"] if i["resolved_at"]]
    assert 40 <= mean(elapsed) <= 55  # profile assumption: 45 minutes


# --- SLA rules ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "minutes", "expected"),
    [
        (utc(2026, 11, 30, 10, 0), 240, utc(2026, 11, 30, 14, 0)),  # Monday, same day
        (utc(2026, 11, 30, 8, 0), 60, utc(2026, 11, 30, 10, 0)),  # before opening
        (utc(2026, 11, 27, 16, 0), 120, utc(2026, 11, 30, 10, 0)),  # Friday spills to Monday
        (utc(2026, 11, 28, 12, 0), 30, utc(2026, 11, 30, 9, 30)),  # Saturday
        (utc(2026, 11, 30, 18, 0), 480, utc(2026, 12, 1, 17, 0)),  # after closing
        (utc(2026, 11, 30, 9, 0), 2400, utc(2026, 12, 4, 17, 0)),  # five business days
    ],
)
def test_business_minutes(start, minutes, expected):
    assert add_business_minutes(start, minutes) == expected


def test_due_times_use_the_right_clock():
    friday_evening = utc(2026, 11, 27, 20, 0)
    assert due_times("P1", friday_evening) == (utc(2026, 11, 27, 20, 15), utc(2026, 11, 28, 0, 0))
    assert due_times("P3", friday_evening) == (utc(2026, 11, 30, 13, 0), utc(2026, 12, 2, 17, 0))


def test_sla_status_boundaries():
    due = utc(2026, 11, 30, 12, 0)
    later = due + timedelta(seconds=1)
    assert sla_status(due, due, later) == "met"  # exactly on time counts as met
    assert sla_status(later, due, later) == "breached"
    assert sla_status(None, due, due) == "pending"
    assert sla_status(None, due, later) == "breached"


# --- database constraints ----------------------------------------------------


@pytest.fixture(scope="module")
def constraint_engine(tmp_path_factory, dataset):
    engine = make_engine(migrated(tmp_path_factory.mktemp("constraints") / "c.db"))
    load(engine, small_dataset(dataset, [make_incident(1)]), DEFAULT_SEED)
    yield engine
    engine.dispose()


@pytest.mark.parametrize(
    "bad",
    [
        {"status": "cancelled"},
        {"priority": "P4"},  # contradicts impact and urgency
        {"resolved_at": None, "elapsed_resolution_minutes": None},  # closed but unresolved
        {"resolved_at": datetime(2026, 11, 30, 9, 0, tzinfo=UTC)},  # before opened
        {"elapsed_resolution_minutes": None},
        {"active_handling_minutes": 61},  # more than elapsed
        {"assignee_id": 1},  # engineer 1 is not in team 2
        {"assignee_id": None, "assigned_at": None},  # only open may be unassigned
        {"service_id": 999},
        {"duplicate_of_id": 2},  # itself
        {"number": "INC-SIM-000001"},  # not unique
    ],
)
def test_database_rejects_inconsistent_incidents(constraint_engine, bad):
    with pytest.raises(IntegrityError), constraint_engine.begin() as connection:
        connection.execute(insert(Incident), make_incident(2, **bad))


def test_database_accepts_a_valid_incident(constraint_engine):
    with constraint_engine.connect() as connection:
        transaction = connection.begin()
        connection.execute(insert(Incident), make_incident(2))
        transaction.rollback()


def test_seed_is_idempotent_and_resettable(tmp_path, dataset):
    engine = make_engine(migrated(tmp_path / "s.db"))
    small = small_dataset(dataset, [make_incident(1)])
    assert load(engine, small, DEFAULT_SEED) is True
    assert load(engine, small, DEFAULT_SEED) is False
    assert load(engine, small, DEFAULT_SEED, reset=True) is True
    engine.dispose()


# --- migrations --------------------------------------------------------------


def test_migration_matches_models_and_downgrades(tmp_path):
    url = migrated(tmp_path / "m.db")
    engine = make_engine(url)
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    engine.dispose()
    command.downgrade(alembic_config(url), "base")
    command.upgrade(alembic_config(url), "head")


def test_postgresql_ddl_renders_offline():
    """Renders SQL only. This does not test against a PostgreSQL server."""
    buffer = io.StringIO()
    config = alembic_config("postgresql+psycopg://user@localhost/novatech")
    config.output_buffer = buffer
    command.upgrade(config, "head", sql=True)
    ddl = buffer.getvalue()
    assert "CREATE TABLE incidents" in ddl
    assert "TIMESTAMP WITH TIME ZONE" in ddl
