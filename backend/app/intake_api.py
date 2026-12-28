"""Manual incident intake and its investigation workflow. Suggests only: nothing is assigned or executed."""

import json
import logging
from datetime import timedelta
from types import SimpleNamespace
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select

from app import audit, permissions, redaction, security
from app import observability as obs
from app.authz import Db, Principal, require
from app.copilot import prompts
from app.copilot_api import _still_allowed
from app.knowledge.repository import SqlRepository
from app.models import IntakeIncident, Service, Team, WorkflowRun
from app.workflow import graph

router = APIRouter(prefix="/api/v1/intake", tags=["intake"])
logger = logging.getLogger("novatech")
User = Annotated[Principal, require(permissions.WORKFLOW)]
Level = Literal["high", "medium", "low"]


class NewIncident(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200, pattern=r"\S")
    description: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    service_id: int | None = Field(default=None, ge=1, le=1_000_000)
    impact: Level | None = None
    urgency: Level | None = None


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generate: bool = False  # evidence only unless a recommendation is asked for


def _visible(principal: Principal):
    """Your team's tickets and the ones you reported."""
    return or_(principal.within(IntakeIncident.team_id), IntakeIncident.created_by == principal.user.id)


def _ticket(db, ticket: IntakeIncident) -> dict:
    service = db.get(Service, ticket.service_id) if ticket.service_id else None
    team = db.get(Team, ticket.team_id) if ticket.team_id else None
    return {
        "number": ticket.number, "created_at": ticket.created_at, "title": ticket.title,
        "description": ticket.description, "service": service.name if service else None,
        "team": team.name if team else None, "impact": ticket.impact, "urgency": ticket.urgency,
        "redactions": ticket.redactions,
    }


def _find(request: Request, db, principal: Principal, number: str) -> IntakeIncident:
    identifier = int(number[4:]) if number.startswith("INT-") and number[4:].isdigit() else 0
    ticket = db.scalar(select(IntakeIncident).where(IntakeIncident.id == identifier, _visible(principal)))
    if ticket is None:
        if db.get(IntakeIncident, identifier):
            audit.record(request, "access.denied", "denied", actor=principal.user,
                         reason="outside_team_scope", target=f"intake:{identifier}")
        raise HTTPException(404, detail="Reported incident not found")
    return ticket


@router.post("", status_code=201)
def create(body: NewIncident, request: Request, principal: User, db: Db) -> dict:
    if redaction.must_reject(f"{body.title}\n{body.description}"):
        raise HTTPException(422, detail="The ticket contains a private key. Remove it and try again.")
    service = None
    if body.service_id:
        service = db.get(Service, body.service_id)
        if service is None:
            raise HTTPException(422, detail="Unknown service")
    title = redaction.redact(body.title.strip())
    description = redaction.redact(body.description.strip())
    ticket = IntakeIncident(
        created_at=security.now(), created_by=principal.user.id, title=title.text[:200], description=description.text,
        service_id=service.id if service else None, team_id=service.team_id if service else None,
        impact=body.impact, urgency=body.urgency, redactions=title.total + description.total,
    )
    db.add(ticket)
    db.commit()
    audit.record(request, "intake.created", "success", actor=principal.user, target=f"intake:{ticket.id}")
    return _ticket(db, ticket)


@router.get("")
def list_tickets(principal: User, db: Db, page: Annotated[int, Query(ge=1, le=10_000)] = 1,
                 page_size: Annotated[int, Query(ge=1, le=50)] = 10) -> dict:
    total = db.scalar(select(func.count()).select_from(IntakeIncident).where(_visible(principal)))
    rows = db.scalars(select(IntakeIncident).where(_visible(principal)).order_by(IntakeIncident.id.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [_ticket(db, r) for r in rows], "total": total, "page": page, "page_size": page_size}


def _present(db, settings, principal: Principal, record: WorkflowRun) -> dict:
    """A run repeats what its author could read, so every source is checked for this reader."""
    state = json.loads(record.state)
    seen = [entry for name in ("knowledge", "history") for key in ("sources", "inspector")
            for entry in (state.get(name) or {}).get(key, [])]
    seen += (state.get("resolution") or {}).get("citations", [])
    status = record.status
    if record.finished_at is None and security.now() - record.created_at > timedelta(
            seconds=settings.copilot_timeout_seconds + 60):
        status = "interrupted"
    head = {"id": record.id, "created_at": record.created_at, "finished_at": record.finished_at, "status": status}
    if not _still_allowed(db, principal, SimpleNamespace(incident_number=None), {"citations": seen}):
        return {**head, "withheld": True}
    keys = ("generate", "triage", "knowledge", "history", "resolution", "verification", "missing", "errors", "reason")
    return {**head, "withheld": False, "trace": json.loads(record.trace), **{k: state.get(k) for k in keys}}


@router.get("/{number}")
def detail(number: str, request: Request, principal: User, db: Db) -> dict:
    ticket = _find(request, db, principal, number)
    rows = db.scalars(select(WorkflowRun).where(WorkflowRun.intake_id == ticket.id)
                      .order_by(WorkflowRun.id.desc()).limit(5)).all()
    settings = request.app.state.settings
    return {**_ticket(db, ticket), "runs": [_present(db, settings, principal, r) for r in rows]}


def _log(principal: Principal, settings, run_id: int, state: dict, trace: list[dict], index_version) -> None:
    answer = state.get("resolution") or {}
    fields = {
        "event.name": "workflow.run", "event.outcome": state.get("outcome"),
        "novatech.run.id": str(run_id), "novatech.workflow.name": "incident_investigation",
        "novatech.workflow.version": graph.VERSION,
        "novatech.workflow.path": ",".join(t["node"] for t in trace if t["node"] != "orchestrator"),
        "novatech.workflow.failed_nodes": ",".join(e["node"] for e in state.get("errors", [])) or None,
        "duration_ms": round(sum(t["duration_ms"] for t in trace), 1),
        "novatech.abstention.reason": state.get("reason"),
        "novatech.retrieval.index_version": index_version,
        "novatech.citation.count": len(answer.get("citations", [])),
        "novatech.safety.outcome": (answer.get("safety") or {}).get("status"),
        "error.type": answer.get("error"),
        "novatech.user.id_hash": security.keyed_hash(settings, f"user:{principal.user.id}"),
        "novatech.user.role": principal.role,
    }
    if answer.get("generation_ms") is not None:
        fields |= {"gen_ai.operation.name": "chat", "gen_ai.provider.name": "ollama",
                   "gen_ai.request.model": answer["model"], "novatech.prompt.id": prompts.PROMPT_ID,
                   "novatech.prompt.version": prompts.PROMPT_VERSION}
        for name, value in (answer["usage"] or {}).items():
            fields[f"gen_ai.usage.{name}"] = value
    logger.info("workflow", extra={"fields": fields})


@router.post("/{number}/run")
def run_workflow(number: str, body: RunRequest, request: Request, principal: User, db: Db) -> dict:
    settings = request.app.state.settings
    ticket = _find(request, db, principal, number)
    record = WorkflowRun(
        intake_id=ticket.id, user_id=principal.user.id, created_at=security.now(), status="running",
        state="{}", trace="[]", request_id=obs.request_id_var.get(), correlation_id=obs.correlation_id_var.get(),
    )
    db.add(record)
    db.commit()

    def save(state, trace):
        answer = state.get("resolution")
        if answer:  # fields the shared answer view expects
            answer.update(id=record.id, incident=None, input_redactions={},
                          redactions=state["ticket"]["redactions"] + answer["output_redactions"])
        record.state, record.trace = json.dumps(state), json.dumps(trace)
        if state.get("next") in graph.ENDINGS and trace[-1]["node"] in graph.ENDINGS:
            record.status, record.finished_at = state["outcome"], security.now()
        db.commit()

    repository = SqlRepository(db, principal)
    compiled = graph.build(repository, settings, bundle=request.app.state.ml_bundle,
                           transport=request.app.state.llm_transport)
    try:
        state, trace = graph.run(compiled, {**_ticket(db, ticket), "created_at": None}, body.generate, save)
    except Exception:
        logger.error("workflow failed", exc_info=True)
        db.rollback()
        record.status, record.finished_at = "failed", security.now()
        db.commit()
        raise HTTPException(500, detail="The investigation could not be completed.") from None
    index = repository.index()
    _log(principal, settings, record.id, state, trace, index.index_version if index else None)
    return _present(db, settings, principal, record)
