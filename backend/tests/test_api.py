"""Endpoints, filtering, pagination, errors, request IDs and KPI calculations."""

import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from statistics import mean, median

import pytest
from fastapi.testclient import TestClient

from app.generator import AS_OF, DEFAULT_SEED
from app.main import create_app
from app.db import make_engine
from app.seed import load
from app.sla import sla_status
from app import security
from app.config import get_settings
from tests.conftest import add_users, make_incident, migrated, sign_in, small_dataset


def get(client, url, **params):
    response = client.get(f"/api/v1{url}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def expected_compliance(rows, done, due):
    counts = Counter(sla_status(r[done], r[due], AS_OF) for r in rows)
    decided = counts["met"] + counts["breached"]
    return {
        "met": counts["met"], "breached": counts["breached"], "pending": counts["pending"],
        "percent": round(100 * counts["met"] / decided, 1) if decided else None,
    }


def response_sla(rows):
    return expected_compliance(rows, "first_responded_at", "response_due_at")


def resolution_sla(rows):
    return expected_compliance(rows, "resolved_at", "resolution_due_at")


# --- KPI correctness ---------------------------------------------------------


def test_dashboard_kpis_match_an_independent_calculation(client, dataset):
    rows = dataset["incidents"]
    kpis = get(client, "/dashboard")["kpis"]
    status = Counter(r["status"] for r in rows)
    active = ("open", "assigned", "in_progress")
    elapsed = [r["elapsed_resolution_minutes"] for r in rows if r["resolved_at"]]
    handling = [r["active_handling_minutes"] for r in rows if r["active_handling_minutes"] is not None]
    assert kpis["total_incidents"] == len(rows)
    assert kpis["open_incidents"] == status["open"]
    assert kpis["backlog"] == sum(status[s] for s in active)
    assert kpis["resolved_incidents"] == status["resolved"] + status["closed"]
    assert kpis["p1_p2_total"] == sum(r["priority"] in ("P1", "P2") for r in rows)
    assert kpis["p1_p2_active"] == sum(r["priority"] in ("P1", "P2") and r["status"] in active for r in rows)
    assert kpis["avg_elapsed_resolution_minutes"] == round(mean(elapsed), 1)
    assert kpis["median_elapsed_resolution_minutes"] == median(elapsed)
    assert kpis["avg_active_handling_minutes"] == pytest.approx(mean(handling), abs=0.06)
    assert kpis["handling_recorded_count"] == len(handling)
    assert kpis["response_sla"] == response_sla(rows)
    assert kpis["resolution_sla"] == resolution_sla(rows)
    assert kpis["breached_incidents"] == sum(
        sla_status(r["first_responded_at"], r["response_due_at"], AS_OF) == "breached"
        or sla_status(r["resolved_at"], r["resolution_due_at"], AS_OF) == "breached"
        for r in rows
    )


def test_dashboard_charts_match_the_rows(client, dataset):
    rows = dataset["incidents"]
    body = get(client, "/dashboard")
    for series, field in (("by_priority", "priority"), ("by_status", "status")):
        assert {p["key"]: p["count"] for p in body[series]} == Counter(r[field] for r in rows)
    assert sum(p["count"] for p in body["by_category"]) == len(rows)
    assert sum(p["count"] for p in body["volume_by_week"]) == len(rows)
    per_service = Counter(r["service_id"] for r in rows)
    assert [p["count"] for p in body["by_service"]] == sorted(per_service.values(), reverse=True)[:10]
    for team in body["team_sla"]:
        mine = [r for r in rows if r["team_id"] == team["team_id"]]
        assert team["response"] == response_sla(mine)
        assert team["resolution"] == resolution_sla(mine)
    top = body["engineer_workload"][0]
    active = Counter(r["assignee_id"] for r in rows if r["assignee_id"] and not r["resolved_at"])
    assert top["active"] == max(active.values()) == active[top["engineer_id"]]


def test_kpis_on_a_hand_calculated_dataset(tmp_path, dataset):
    opened = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
    incidents = [
        make_incident(1),  # met both, 60 min
        make_incident(  # missed both, 300 min
            2, first_responded_at=opened + timedelta(minutes=20), resolved_at=opened + timedelta(minutes=300),
            closed_at=opened + timedelta(minutes=400), elapsed_resolution_minutes=300,
            active_handling_minutes=None,
        ),
        make_incident(  # open, past both targets at the as-of time
            3, status="open", assignee_id=None, assigned_at=None, first_responded_at=None, resolved_at=None,
            closed_at=None, elapsed_resolution_minutes=None, active_handling_minutes=None,
            root_cause=None, resolution_notes=None,
        ),
    ]
    url = migrated(tmp_path / "k.db")
    engine = make_engine(url)
    load(engine, small_dataset(dataset, incidents), DEFAULT_SEED)
    engine.dispose()
    add_users(url)
    with TestClient(create_app(url)) as small:
        sign_in(small, "manager")
        kpis = get(small, "/dashboard")["kpis"]
    assert kpis["total_incidents"] == 3
    assert (kpis["open_incidents"], kpis["backlog"], kpis["resolved_incidents"]) == (1, 1, 2)
    assert kpis["avg_elapsed_resolution_minutes"] == 180.0
    assert kpis["avg_active_handling_minutes"] == 20.0
    assert kpis["response_sla"] == {"met": 1, "breached": 2, "pending": 0, "percent": 33.3}
    assert kpis["resolution_sla"] == {"met": 1, "breached": 2, "pending": 0, "percent": 33.3}
    assert kpis["breached_incidents"] == 2


def test_empty_database_gives_empty_values_not_errors(tmp_path, dataset):
    url = migrated(tmp_path / "e.db")
    engine = make_engine(url)
    load(engine, small_dataset(dataset, []), DEFAULT_SEED)
    engine.dispose()
    add_users(url)
    with TestClient(create_app(url)) as empty:
        sign_in(empty, "manager")
        body = get(empty, "/dashboard")
        assert body["kpis"]["total_incidents"] == 0
        assert body["kpis"]["avg_elapsed_resolution_minutes"] is None
        assert body["kpis"]["response_sla"]["percent"] is None
        assert body["volume_by_week"] == []
        assert get(empty, "/incidents")["items"] == []
        assert get(empty, "/sla")["by_month"] == []
        assert empty.get("/api/v1/health/ready").status_code == 503  # no incidents loaded


def test_sla_report_and_teams_are_consistent(client, dataset):
    rows = dataset["incidents"]
    report = get(client, "/sla")
    for item in report["by_priority"]:
        assert item["resolution"] == resolution_sla([r for r in rows if r["priority"] == item["priority"]])
    for item in report["by_month"]:
        mine = [r for r in rows if r["opened_at"].strftime("%Y-%m") == item["month"]]
        assert item["response"] == response_sla(mine)
    teams = get(client, "/teams")
    assert sum(t["engineers"] for t in teams) == 80
    assert sum(t["total_incidents"] for t in teams) == len(rows)


# --- listing -----------------------------------------------------------------


def test_pagination_covers_every_row_once(client):
    seen = []
    for page in range(1, 4):
        body = get(client, "/incidents", status="open", page=page, page_size=15, sort="number", order="asc")
        assert body["total"] == 35
        seen += [i["number"] for i in body["items"]]
    assert len(seen) == len(set(seen)) == 35
    assert seen == sorted(seen)
    assert get(client, "/incidents", status="open", page=4, page_size=15)["items"] == []


def test_filters_combine(client, dataset):
    body = get(client, "/incidents", priority=["P1", "P2"], status=["assigned", "in_progress"], team_id=4, page_size=100)
    expected = [
        r for r in dataset["incidents"]
        if r["priority"] in ("P1", "P2") and r["status"] in ("assigned", "in_progress") and r["team_id"] == 4
    ]
    assert body["total"] == len(expected)
    assert {i["number"] for i in body["items"]} == {r["number"] for r in expected}


@pytest.mark.parametrize("state", ["met", "breached", "pending"])
def test_sla_filter(client, dataset, state):
    def overall(r):
        pair = {
            sla_status(r["first_responded_at"], r["response_due_at"], AS_OF),
            sla_status(r["resolved_at"], r["resolution_due_at"], AS_OF),
        }
        return "breached" if "breached" in pair else "pending" if "pending" in pair else "met"

    assert get(client, "/incidents", sla=state)["total"] == sum(overall(r) == state for r in dataset["incidents"])


def test_date_range_and_search(client, dataset):
    body = get(client, "/incidents", opened_from="2026-11-01", opened_to="2026-11-01")
    assert body["total"] == sum(r["opened_at"].date().isoformat() == "2026-11-01" for r in dataset["incidents"])
    assert get(client, "/incidents", q="inc-sim-000042")["total"] == 1
    assert get(client, "/incidents", q="%")["total"] == 0  # wildcard is matched literally
    assert get(client, "/incidents", q="'; DROP TABLE incidents; --")["total"] == 0
    assert get(client, "/incidents")["total"] == 3000


def test_sorting(client):
    elapsed = [i["elapsed_resolution_minutes"] for i in get(client, "/incidents", sort="elapsed")["items"]]
    assert elapsed == sorted(elapsed, reverse=True)
    ascending = get(client, "/incidents", sort="priority", order="asc")["items"]
    assert {i["priority"] for i in ascending} == {"P1"}


def test_incident_detail(client, dataset):
    duplicate = next(r for r in dataset["incidents"] if r["duplicate_of_id"])
    body = get(client, f"/incidents/{duplicate['number']}")
    assert any(r["relation"] == "duplicate_of" for r in body["related"])
    assert body["events"][0]["event_type"] == "created"
    times = [e["occurred_at"] for e in body["events"]]
    assert times == sorted(times)


def test_services_and_engineers(client, dataset):
    services = get(client, "/services", sort="total_incidents", order="desc", page_size=100)
    assert services["total"] == 30
    assert sum(s["total_incidents"] for s in services["items"]) == len(dataset["incidents"])
    assert get(client, "/services", tier=1)["total"] == sum(s["tier"] == 1 for s in dataset["services"])
    crm = next(s for s in services["items"] if s["name"] == "Customer CRM")
    assert "Orders Database" in [d["name"] for d in get(client, f"/services/{crm['id']}")["depends_on"]]
    engineers = get(client, "/engineers", team_id=2, sort="name", order="asc")
    assert engineers["total"] == 8
    names = [e["name"] for e in engineers["items"]]
    assert names == sorted(names)


# --- errors, safety and request context --------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "/incidents?page=0", "/incidents?page_size=101", "/incidents?status=deleted", "/incidents?sort=title",
        "/incidents?team_id=abc", "/incidents?opened_from=2026-11-02&opened_to=2026-11-01",
        "/incidents/INC-1", "/services?tier=9", f"/incidents?q={'x' * 101}",
    ],
)
def test_invalid_input_is_rejected_with_the_error_envelope(client, url):
    response = client.get(f"/api/v1{url}")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"
    assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]


@pytest.mark.parametrize("url", ["/incidents/INC-SIM-999999", "/services/999", "/nothing"])
def test_not_found(client, url):
    response = client.get(f"/api/v1{url}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_operational_data_is_read_only(client):
    paths = client.app.openapi()["paths"]
    data = {p: ops for p, ops in paths.items() if not p.startswith(("/api/v1/auth/", "/api/v1/admin/", "/api/v1/classification/", "/api/v1/knowledge/", "/api/v1/copilot/", "/api/v1/intake"))}
    assert {method for ops in data.values() for method in ops} == {"get"}
    assert client.post("/api/v1/incidents", json={}).status_code == 405


def test_foreign_host_header_is_rejected(client):
    assert client.get("/api/v1/health", headers={"Host": "attacker.example"}).status_code == 400


def test_health_and_readiness(client, tmp_path):
    assert get(client, "/health") == {"status": "ok"}
    assert get(client, "/health/ready")["status"] == "ready"
    meta = get(client, "/meta")
    assert meta["database_is_fallback"] is True and meta["integration_mode"] == "simulated"
    with TestClient(create_app(f"sqlite:///{(tmp_path / 'blank.db').as_posix()}")) as blank:
        response = blank.get("/api/v1/health/ready")
        assert response.status_code == 503
        assert response.json()["error"]["details"]["checks"] == {"database": True, "schema": False, "data": False}


def test_unhandled_errors_hide_internals(tmp_path):
    url = f"sqlite:///{(tmp_path / 'broken.db').as_posix()}"
    token = security.create_access_token(get_settings(), 1, "no-such-session")
    with TestClient(create_app(url)) as broken:  # no tables: queries fail
        response = broken.get("/api/v1/dashboard", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "sqlite" not in response.text.lower() and "Traceback" not in response.text


def test_request_and_correlation_ids(client, capsys):
    app = create_app(str(client.app.state.engine.url))  # logger bound to the captured stdout
    with TestClient(app) as fresh:
        given = fresh.get("/api/v1/health?q=secret-text", headers={"X-Correlation-ID": "flow-12345678"})
        generated = fresh.get("/api/v1/health", headers={"X-Request-ID": 'bad id"}'})
    assert given.headers["X-Correlation-ID"] == "flow-12345678"
    assert given.headers["X-Request-ID"] != "flow-12345678"
    assert len(generated.headers["X-Request-ID"]) == 32  # unsafe value replaced
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    entry = next(e for e in lines if e["novatech.correlation.id"] == "flow-12345678")
    assert entry["novatech.request.id"] == given.headers["X-Request-ID"]
    assert entry["http.response.status_code"] == 200
    assert "secret-text" not in json.dumps(entry)
