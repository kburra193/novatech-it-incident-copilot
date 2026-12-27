"""Role permission boundaries and team scoping across every data endpoint."""

from collections import Counter

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app.db import make_engine
from app.main import create_app
from app.models import AuditEvent, Incident, IncidentEvent
from tests.conftest import sign_in

DATABASE_OPS, APPLICATION_SUPPORT = 5, 4
PUBLIC = {"/api/v1/health", "/api/v1/health/ready"}
COOKIE_ONLY = {"/api/v1/auth/login", "/api/v1/auth/refresh", "/api/v1/auth/logout"}


@pytest.fixture(scope="module")
def app(seeded_url):
    return create_app(seeded_url)


def client_for(app, username):
    return sign_in(TestClient(app), username)


@pytest.fixture(scope="module")
def engineer(app):
    return client_for(app, "engineer")


@pytest.fixture(scope="module")
def viewer(app):
    return client_for(app, "viewer")


def get(client, url, **params):
    response = client.get(f"/api/v1{url}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def rows_for(dataset, team):
    return [r for r in dataset["incidents"] if r["team_id"] == team]


def test_every_route_requires_authentication(app):
    anonymous = TestClient(app)
    checked = 0
    for path, operations in app.openapi()["paths"].items():
        if path in PUBLIC | COOKIE_ONLY:
            continue
        url = path.replace("{number}", "INC-SIM-000001").replace("{service_id}", "1").replace("{user_id}", "1")
        for method in operations:
            response = anonymous.request(method.upper(), url, json={})
            assert response.status_code == 401, (method, path, response.status_code)
            checked += 1
    assert checked >= 14


MATRIX = {
    # url: (administrator, manager, engineer, viewer)
    "/incidents": (403, 200, 200, 200),
    "/dashboard": (403, 200, 200, 200),
    "/sla": (403, 200, 200, 200),
    "/teams": (403, 200, 200, 200),
    "/engineers": (403, 200, 200, 403),
    "/services": (200, 200, 200, 200),
    "/meta": (200, 200, 200, 200),
    "/admin/users": (200, 403, 403, 403),
    "/admin/audit": (200, 403, 403, 403),
}


@pytest.mark.parametrize("position, username", list(enumerate(["admin", "manager", "engineer", "viewer"])))
def test_role_permission_boundaries(app, position, username):
    client = client_for(app, username)
    for url, expected in MATRIX.items():
        assert client.get(f"/api/v1{url}").status_code == expected[position], (username, url)


# --- team scope --------------------------------------------------------------


@pytest.mark.parametrize("username, team", [("engineer", DATABASE_OPS), ("viewer", APPLICATION_SUPPORT)])
def test_aggregates_cover_only_the_users_team(app, dataset, username, team):
    client = client_for(app, username)
    mine = rows_for(dataset, team)
    body = get(client, "/dashboard")
    kpis = body["kpis"]
    assert kpis["total_incidents"] == len(mine) < len(dataset["incidents"])
    assert kpis["backlog"] == sum(r["resolved_at"] is None for r in mine)
    assert sum(p["count"] for p in body["by_priority"]) == len(mine)
    assert sum(p["count"] for p in body["by_category"]) == len(mine)
    assert sum(p["count"] for p in body["by_service"]) <= len(mine)
    assert sum(p["count"] for p in body["volume_by_week"]) == len(mine)
    assert {p["key"]: p["count"] for p in body["by_status"] if p["count"]} == Counter(r["status"] for r in mine)
    assert [t["team_id"] for t in body["team_sla"]] == [team]
    assert [t["id"] for t in get(client, "/teams")] == [team]
    sla = get(client, "/sla")
    assert [t["team_id"] for t in sla["by_team"]] == [team]
    assert sum(sla["resolution"][k] for k in ("met", "breached", "pending")) == len(mine)
    meta = get(client, "/meta")
    assert meta["dataset"]["incident_count"] == len(mine)
    assert [t["id"] for t in meta["teams"]] == [team]


def test_incident_lists_and_filters_stay_in_scope(engineer, dataset):
    mine = rows_for(dataset, DATABASE_OPS)
    other = rows_for(dataset, APPLICATION_SUPPORT)
    assert get(engineer, "/incidents")["total"] == len(mine)
    foreign = next(r for r in other if r["assignee_id"])
    for params in (
        {"team_id": APPLICATION_SUPPORT},
        {"service_id": foreign["service_id"]},
        {"assignee_id": foreign["assignee_id"]},
        {"q": foreign["number"]},
    ):
        body = get(engineer, "/incidents", **params)
        assert (body["total"], body["items"]) == (0, []), params


def test_direct_access_to_another_teams_incident(app, engineer, dataset):
    own = rows_for(dataset, DATABASE_OPS)[0]["number"]
    foreign = rows_for(dataset, APPLICATION_SUPPORT)[0]["number"]
    assert get(engineer, f"/incidents/{own}")["number"] == own
    hidden = engineer.get(f"/api/v1/incidents/{foreign}")
    missing = engineer.get("/api/v1/incidents/INC-SIM-999999")
    assert hidden.status_code == missing.status_code == 404

    def shape(response, number):
        error = response.json()["error"]
        return error["code"], error["message"].replace(number, "X")

    assert shape(hidden, foreign) == shape(missing, "INC-SIM-999999")
    with app.state.sessions() as db:
        denied = db.scalars(
            select(AuditEvent).where(AuditEvent.reason == "outside_team_scope")
        ).all()
    assert [e.target for e in denied if e.target.endswith(foreign)]
    assert not [e for e in denied if e.target.endswith("999999")]


def test_service_figures_are_hidden_outside_the_team(engineer, dataset):
    services = {s["id"]: s for s in dataset["services"]}
    items = get(engineer, "/services", sort="total_incidents", order="desc", page_size=100)["items"]
    assert len(items) == 30  # the catalog itself is visible
    for item in items:
        if services[item["id"]]["team_id"] == DATABASE_OPS:
            assert item["total_incidents"] is not None
        else:
            assert (item["total_incidents"], item["active_incidents"], item["resolution_sla"]) == (None, None, None)
    hidden = [i["name"] for i in items if i["total_incidents"] is None]
    assert items[-len(hidden):] == [i for i in items if i["total_incidents"] is None]
    assert hidden == sorted(hidden)  # order reveals nothing about hidden volumes
    detail = get(engineer, f"/services/{next(i['id'] for i in items if i['total_incidents'] is None)}")
    assert detail["total_incidents"] is None


def test_engineer_workload_is_limited_to_the_team(engineer):
    listed = get(engineer, "/engineers", page_size=100)
    assert listed["total"] == 7 and {e["team"] for e in listed["items"]} == {"Database Operations"}
    assert get(engineer, "/engineers", team_id=APPLICATION_SUPPORT)["total"] == 0
    assert {w["team"] for w in get(engineer, "/dashboard")["engineer_workload"]} == {"Database Operations"}


def test_viewer_sees_no_requester_or_workload_data(viewer, engineer, dataset):
    number = rows_for(dataset, APPLICATION_SUPPORT)[0]["number"]
    detail = get(viewer, f"/incidents/{number}")
    assert (detail["requester"], detail["requester_department"], detail["requester_office"]) == (None, None, None)
    assert get(viewer, "/dashboard")["engineer_workload"] is None
    own = rows_for(dataset, DATABASE_OPS)[0]["number"]
    assert get(engineer, f"/incidents/{own}")["requester"]


def test_user_without_a_team_sees_nothing(app):
    client = client_for(app, "nobody")
    assert get(client, "/dashboard")["kpis"]["total_incidents"] == 0
    assert get(client, "/incidents")["total"] == 0
    assert get(client, "/teams") == []
    assert get(client, "/engineers")["total"] == 0
    assert get(client, "/meta")["teams"] == []
    assert client.get("/api/v1/incidents/INC-SIM-000001").status_code == 404


def test_other_teams_data_cannot_influence_any_response(seeded_url, fresh_url, app, dataset):
    """Delete every other team's incidents: a team-scoped user must see no difference."""
    engine = make_engine(fresh_url)
    with engine.begin() as connection:
        others = select(Incident.id).where(Incident.team_id != DATABASE_OPS)
        connection.execute(update(Incident).where(Incident.team_id != DATABASE_OPS).values(duplicate_of_id=None))
        connection.execute(delete(IncidentEvent).where(IncidentEvent.incident_id.in_(others)))
        connection.execute(delete(Incident).where(Incident.team_id != DATABASE_OPS))
    engine.dispose()
    number = rows_for(dataset, DATABASE_OPS)[5]["number"]
    urls = [
        "/dashboard", "/sla", "/teams", "/meta", "/incidents?page_size=100",
        "/incidents?sla=breached&sort=elapsed", f"/incidents/{number}", "/engineers?page_size=100",
        "/services?page_size=100", "/services?sort=active_incidents&order=desc", "/services/1",
    ]
    full, reduced = client_for(app, "engineer"), client_for(create_app(fresh_url), "engineer")
    for url in urls:
        assert full.get(f"/api/v1{url}").json() == reduced.get(f"/api/v1{url}").json(), url
