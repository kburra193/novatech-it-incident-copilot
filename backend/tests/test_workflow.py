"""Manual intake and the LangGraph workflow, with a mocked model."""

import json
import logging
import os

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.copilot import evidence
from app.db import make_engine
from app.models import Incident, IntakeIncident, UserTeam, WorkflowRun
from app.workflow import graph

from .test_copilot import indexed_url, make_client, model  # noqa: F401  (fixtures)

VPN = {"title": "VPN drops for remote workers",
       "description": "The VPN drops every few minutes and reconnects repeatedly for remote workers.",
       "impact": "medium", "urgency": "high"}


def report(client, status=201, **changes):
    response = client.post("/api/v1/intake", json={**VPN, **changes})
    assert response.status_code == status, response.text
    return response.json()


def investigate(client, number, **body):
    response = client.post(f"/api/v1/intake/{number}/run", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def path(run):
    return [t["node"] for t in run["trace"] if t["node"] != "orchestrator"]


def answer(step):
    return {"status": "answered", "summary": "Look at the gateway.", "missing_information": [], "findings": [],
            "steps": [{"text": step, "sources": ["S1"]}]}


def database(client, work):
    engine = make_engine(client.database_url)
    with sessionmaker(engine).begin() as db:
        result = work(db)
    engine.dispose()
    return result


@pytest.mark.parametrize("state, expected", [
    ({}, "intake"),
    ({"done": ["intake"], "outcome": "needs_clarification"}, "clarify"),
    ({"done": ["intake"]}, "triage"),
    ({"done": ["intake", "triage"]}, "knowledge"),
    ({"done": ["intake", "triage", "knowledge"]}, "history"),
    ({"done": ["intake", "triage", "knowledge", "history"], "knowledge": {"sources": []}}, "escalate"),
    ({"done": ["intake", "triage", "knowledge", "history"], "knowledge": {"sources": [1]}, "generate": True},
     "resolution"),
    ({"done": ["intake", "triage", "knowledge", "history"], "knowledge": {"sources": [1]}, "generate": False},
     "verifier"),
    ({"done": ["intake", "triage", "knowledge", "history", "verifier"], "knowledge": {"sources": [1]},
      "generate": False}, "review"),
    ({"done": ["intake", "triage", "knowledge", "history", "verifier"], "knowledge": {"sources": [1]},
      "generate": False, "outcome": "escalated"}, "escalate"),
])
def test_orchestrator_routing(state, expected):
    assert graph.route(state) == expected


def test_evidence_only_run_is_the_default_and_persisted(make_client):  # noqa: F811
    seen: list = []
    client = make_client("manager", model(seen=seen))
    incidents = database(client, lambda db: db.scalar(select(func.count()).select_from(Incident)))
    ticket = report(client)
    run = investigate(client, ticket["number"])
    assert run["status"] == "awaiting_review" and run["resolution"] is None and run["finished_at"]
    assert path(run) == ["intake", "triage", "knowledge", "history", "verifier", "review"]
    assert run["knowledge"]["sources"] and run["triage"]["priority"] == "P2"
    assert run["verification"]["factual_support"] == "not_verified"
    assert not any('"messages"' in body for body in seen)
    assert client.get(f"/api/v1/intake/{ticket['number']}").json()["runs"][0]["trace"] == run["trace"]
    # Nothing about the incident history or the ticket was changed.
    assert database(client, lambda db: db.scalar(select(func.count()).select_from(Incident))) == incidents
    assert database(client, lambda db: db.scalar(select(IntakeIncident.team_id))) is None


@pytest.mark.parametrize("step, status, reason", [
    ("Check the gateway session count and reconnect logs.", "awaiting_review", None),
    ("Restart the zebra concentrator.", "escalated", "unsafe_recommendation"),
])
def test_generated_recommendation_is_screened(make_client, step, status, reason):  # noqa: F811
    client = make_client("manager", model(answer(step)))
    number = report(client)["number"]
    run = investigate(client, number, generate=True)
    assert (run["status"], run["reason"]) == (status, reason) and "resolution" in path(run)
    stored = database(client, lambda db: db.scalar(select(WorkflowRun.state)))
    assert ("zebra" in stored) is False
    if reason:
        assert run["resolution"]["steps"] == [] and run["resolution"]["citations"]


@pytest.mark.parametrize("fail", ["down", "timeout", "garbage"])
def test_model_failure_leaves_a_partial_result(make_client, fail):  # noqa: F811
    client = make_client("manager", model(fail=fail))
    run = investigate(client, report(client)["number"], generate=True)
    assert run["status"] == "awaiting_review" and run["knowledge"]["sources"]
    assert any("generated recommendation" in m for m in run["missing"])


def test_a_failing_node_is_named_and_the_run_continues(make_client, monkeypatch):  # noqa: F811
    real = evidence.gather

    def gather(*args, corpora, **kwargs):
        if corpora == ("incidents",):
            raise RuntimeError("secret detail")
        return real(*args, corpora=corpora, **kwargs)

    monkeypatch.setattr(evidence, "gather", gather)
    client = make_client("manager")
    run = investigate(client, report(client)["number"])
    assert run["status"] == "awaiting_review" and run["errors"] == [{"node": "history", "code": "node_failed"}]
    assert "secret detail" not in json.dumps(run)


def test_vague_and_unknown_tickets_do_not_reach_the_model(make_client, monkeypatch):  # noqa: F811
    seen: list = []
    client = make_client("manager", model(seen=seen))
    vague = investigate(client, report(client, title="Help", description="It is broken.")["number"], generate=True)
    assert vague["status"] == "needs_clarification" and path(vague) == ["intake", "clarify"]
    monkeypatch.setattr(evidence, "MIN_EVIDENCE_SIMILARITY", 1.01)
    off = investigate(client, report(client, title="zzzz qqqq", description="vvvv wwww kkkk")["number"], generate=True)
    assert (off["status"], off["reason"]) == ("escalated", "no_runbook_evidence")
    assert not any('"messages"' in body for body in seen)


def test_secrets_are_redacted_at_intake_and_telemetry_has_no_content(make_client, caplog):  # noqa: F811
    seen: list = []
    client = make_client("manager", model(seen=seen))
    logger = logging.getLogger("novatech")
    logger.addHandler(caplog.handler)
    try:
        ticket = report(client, description=VPN["description"] + " password: Zz9!canary-intake zebra-marker")
        run = investigate(client, ticket["number"], generate=True)
    finally:
        logger.removeHandler(caplog.handler)
    assert ticket["redactions"] == 1
    stored = database(client, lambda db: f"{db.scalar(select(IntakeIncident.description))} "
                                         f"{db.scalar(select(WorkflowRun.state))}")
    for text in (json.dumps(ticket), json.dumps(run), stored, " ".join(seen)):
        assert "canary-intake" not in text
    event = next(r.fields for r in caplog.records if getattr(r, "fields", {}).get("event.name") == "workflow.run")
    assert event["novatech.workflow.path"].startswith("intake,triage")
    for text in ("zebra-marker", "VPN", "KB-0", "INC-SIM"):
        assert text not in json.dumps(event)
    assert os.environ["LANGSMITH_TRACING"] == "false"
    report(client, 422, description="-----BEGIN " + "PRIVATE KEY-----\nMIIFAKE")


def test_roles_and_team_scope(make_client, dataset):  # noqa: F811
    for user in ("admin", "viewer"):
        client = make_client(user)
        assert client.get("/api/v1/intake").status_code == 403
        report(client, 403)
    manager = make_client("manager")
    unrouted = report(manager)["number"]
    engineer = make_client("engineer")
    assert engineer.get("/api/v1/intake").json()["items"] == []
    assert engineer.get(f"/api/v1/intake/{unrouted}").status_code == 404
    assert engineer.post(f"/api/v1/intake/{unrouted}/run", json={}).status_code == 404
    assert engineer.get("/api/v1/intake/INT-999999").status_code == 404
    own = report(engineer)["number"]
    assert [t["number"] for t in engineer.get("/api/v1/intake").json()["items"]] == [own]
    assert len(manager.get("/api/v1/intake").json()["items"]) == 2
    for body in ({"title": " "}, {"service_id": 999999}, {"state": "closed"}):
        report(manager, 422, **body)
    assert manager.post(f"/api/v1/intake/{unrouted}/run", json={"execute": True}).status_code == 422


def test_a_run_is_withheld_from_a_reader_who_cannot_see_its_sources(make_client):  # noqa: F811
    engineer = make_client("engineer")
    number = report(engineer, title="Database deadlocks",
                    description="Transactions time out with deadlock errors on the finance database.")["number"]
    run = investigate(engineer, number)
    assert any(s["access"] == "team" for s in run["knowledge"]["sources"])
    database(engineer, lambda db: db.query(UserTeam).delete())
    later = make_client("engineer").get(f"/api/v1/intake/{number}").json()["runs"][0]
    assert later["withheld"] and "knowledge" not in later and "trace" not in later
