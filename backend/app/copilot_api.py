"""AI Copilot API. Answers questions; never executes commands or changes incidents."""

import json
import logging
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app import audit, permissions, redaction, security
from app import observability as obs
from app.authz import Db, Principal, require
from app.config import REPO_ROOT
from app.copilot import pipeline, prompts, safety
from app.knowledge.repository import SqlRepository, document_condition
from app.ml import llm
from app.ml.data import clean_text
from app.models import CopilotRun, Incident, KnowledgeDocument

router = APIRouter(prefix="/api/v1/copilot", tags=["copilot"])
logger = logging.getLogger("novatech")
RESULTS_PATH = REPO_ROOT / "data" / "evaluation" / "rag-results.json"
MANUAL_PATH = REPO_ROOT / "data" / "evaluation" / "rag-manual-assessment.json"
User = Annotated[Principal, require(permissions.COPILOT)]
WORKFLOW = ("troubleshooting_copilot", "1.0.0")
EXAMPLES = [
    "The VPN keeps dropping for remote staff. What should I check?",
    "A user is locked out of their account. How do I handle it?",
    "Applications report too many database connections. What should I do?",
    "A print job is stuck in the queue. How do I clear it?",
    "How do I escalate an outage that affects several sites?",
]


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    incident_number: str | None = Field(default=None, pattern=r"^INC-SIM-\d{6}$")
    mode: Literal["rag", "direct", "evidence"] = "evidence"
    method: Literal["keyword", "semantic", "hybrid"] = "hybrid"


@router.get("/info")
def info(request: Request, principal: User) -> dict:
    settings = request.app.state.settings
    version = llm.model_version(settings, request.app.state.llm_transport)
    return {"model": settings.llm_model, "model_version": version, "available": version is not None,
            "prompt_version": prompts.PROMPT_VERSION, "examples": EXAMPLES}


def _log(principal: Principal, settings, run_id: int, result: dict) -> None:
    fields = {
        "event.name": "copilot.run",
        "event.outcome": result["status"],
        "error.type": result["error"],
        "novatech.run.id": str(run_id),
        "novatech.workflow.name": WORKFLOW[0],
        "novatech.workflow.version": WORKFLOW[1],
        "novatech.copilot.mode": result["mode"],
        "novatech.retrieval.method": result["method"] if result["mode"] != "direct" else None,
        "novatech.retrieval.index_version": result["index_version"],
        "novatech.retrieval.duration_ms": result["retrieval_ms"],
        "novatech.generation.duration_ms": result["generation_ms"],
        "duration_ms": result["total_ms"],
        "novatech.citation.count": len(result["citations"]),
        "novatech.validation.outcome": result["validation"]["outcome"],
        "novatech.abstention.reason": result["abstention_reason"],
        "novatech.safety.outcome": result["safety"]["status"],
        "novatech.safety.categories": ",".join(result["safety"]["categories"]) or None,
        "novatech.redaction.count": result["redactions"],
        "novatech.user.id_hash": security.keyed_hash(settings, f"user:{principal.user.id}"),
        "novatech.user.role": principal.role,
    }
    if result["generation_ms"] is not None:
        fields |= {"gen_ai.operation.name": "chat", "gen_ai.provider.name": "ollama",
                   "gen_ai.request.model": result["model"], "novatech.prompt.id": prompts.PROMPT_ID,
                   "novatech.prompt.version": prompts.PROMPT_VERSION}
        for name, value in (result["usage"] or {}).items():  # only what the service reported
            fields[f"gen_ai.usage.{name}"] = value
    logger.info("copilot", extra={"fields": fields})


@router.post("/ask")
def ask(body: Question, request: Request, principal: User, db: Db) -> dict:
    settings = request.app.state.settings
    if redaction.must_reject(body.question):
        raise HTTPException(422, detail="The question contains a private key. Remove it and try again.")
    question = redaction.redact(body.question.strip())

    incident, context_redactions = None, 0
    if body.incident_number:
        row = db.scalar(select(Incident).where(Incident.number == body.incident_number, principal.incidents())) \
            if principal.can(permissions.INCIDENTS_READ) else None
        if row is None:
            if db.scalar(select(Incident.id).where(Incident.number == body.incident_number)):
                audit.record(request, "access.denied", "denied", actor=principal.user,
                             reason="outside_team_scope", target=f"incident:{body.incident_number}")
            raise HTTPException(404, detail=f"Incident {body.incident_number} not found")
        description = redaction.redact(clean_text(row.description))
        context_redactions = description.total
        incident = {"number": row.number, "title": redaction.clean(row.title), "status": row.status,
                    "description": description.text}

    repository = SqlRepository(db, principal)
    result = pipeline.run(repository, settings, question.text, mode=body.mode, method=body.method,
                          incident=incident, transport=request.app.state.llm_transport)
    index = repository.index()
    result["index_version"] = index.index_version if index else None
    result["incident"] = incident
    result["input_redactions"] = question.counts
    result["redactions"] = question.total + context_redactions + result["output_redactions"]

    record = CopilotRun(
        created_at=security.now(), user_id=principal.user.id, incident_number=body.incident_number,
        mode=body.mode, status=result["status"], question=question.text,
        response=json.dumps(result), request_id=obs.request_id_var.get(), correlation_id=obs.correlation_id_var.get(),
    )
    db.add(record)
    db.commit()
    _log(principal, settings, record.id, result)
    return {"id": record.id, "created_at": record.created_at, **result}


def _still_allowed(db, principal: Principal, record: CopilotRun, result: dict) -> bool:
    """Access can change after an answer was written, and an answer can repeat its sources."""
    documents = {s["id"] for s in result["citations"] if s["kind"] == "document"}
    incidents = {s["id"] for s in result["citations"] if s["kind"] == "incident"}
    if record.incident_number:
        incidents.add(record.incident_number)
    if documents:
        visible = db.scalar(select(func.count()).select_from(KnowledgeDocument).where(
            KnowledgeDocument.key.in_(documents), document_condition(db, principal)))
        if visible != len(documents):
            return False
    if incidents:
        visible = db.scalar(select(func.count()).select_from(Incident).where(
            Incident.number.in_(incidents), principal.incidents()))
        if visible != len(incidents):
            return False
    return True


@router.get("/history")
def history(principal: User, db: Db, limit: Annotated[int, Query(ge=1, le=50)] = 20) -> dict:
    """Your own questions only."""
    rows = db.scalars(select(CopilotRun).where(CopilotRun.user_id == principal.user.id)
                      .order_by(CopilotRun.id.desc()).limit(limit))
    items = []
    for r in rows:
        allowed = _still_allowed(db, principal, r, json.loads(r.response))
        items.append({"id": r.id, "created_at": r.created_at, "mode": r.mode, "status": r.status,
                      "question": r.question if allowed else None, "withheld": not allowed})
    return {"items": items}


@router.get("/history/{run_id}")
def history_item(run_id: int, request: Request, principal: User, db: Db) -> dict:
    record = db.get(CopilotRun, run_id)
    if record is None or record.user_id != principal.user.id:
        if record is not None:
            audit.record(request, "access.denied", "denied", actor=principal.user,
                         reason="not_owner", target=f"copilot_run:{run_id}")
        raise HTTPException(404, detail="History entry not found")
    result = json.loads(record.response)
    if not _still_allowed(db, principal, record, result):
        raise HTTPException(403, detail="Your access has changed, so this answer is withheld.")
    if "safety" not in result:  # stored before the safety screen existed
        safety.apply(result)
    return {"id": record.id, "created_at": record.created_at, **result}


@router.get("/evaluation")
def evaluation(principal: User) -> dict:
    """Answers quote restricted fixtures and documents, so most users get totals only."""
    if not RESULTS_PATH.exists():
        raise HTTPException(404, detail="No evaluation results. Run: python -m app.copilot.evaluate")
    results = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    if not (principal.all_teams and principal.can(permissions.KNOWLEDGE_RESTRICTED)):
        for summary in results["results"].values():
            summary.pop("cases", None)
    if MANUAL_PATH.exists():
        manual = json.loads(MANUAL_PATH.read_text(encoding="utf-8"))
        # Judgements of another run would be misleading, and case notes quote content.
        if manual["results_generated_at"] == results.get("generated_at"):
            results["manual"] = {"assessor": manual["assessor"], "results": manual["summary"]}
    return results
