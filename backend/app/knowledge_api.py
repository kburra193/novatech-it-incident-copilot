"""Knowledge base and retrieval API. Retrieval only: nothing is generated and nothing is executed."""

import json
import logging
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select

from app import audit, permissions, redaction, security
from app.authz import Db, Principal, require
from app.config import REPO_ROOT
from app.knowledge import embeddings, search, service
from app.knowledge.repository import SqlRepository, document_condition, document_metadata
from app.ml.data import clean_text
from app.models import Incident, KnowledgeDocument

router = APIRouter(prefix="/api/v1/knowledge", tags=["knowledge"])
logger = logging.getLogger("novatech")
RESULTS_PATH = REPO_ROOT / "data" / "evaluation" / "retrieval-results.json"
Reader = Annotated[Principal, require(permissions.KNOWLEDGE_READ)]
Method = Literal["keyword", "semantic", "hybrid"]


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str | None = Field(default=None, max_length=500)
    incident_number: str | None = Field(default=None, pattern=r"^INC-SIM-\d{6}$")
    corpus: Literal["documents", "incidents"] = "documents"
    methods: list[Method] = Field(default=["hybrid"], min_length=1, max_length=3)
    k: int = Field(default=5, ge=1, le=10)
    include_superseded: bool = False

    @model_validator(mode="after")
    def one_source(self):
        if bool(self.query and self.query.strip()) == bool(self.incident_number):
            raise ValueError("Give either a query or an incident number.")
        return self


@router.get("/info")
def info(request: Request, principal: Reader, db: Db) -> dict:
    settings = request.app.state.settings
    repository = SqlRepository(db, principal)
    index = repository.index()
    visible = db.scalar(select(func.count()).select_from(KnowledgeDocument).where(document_condition(db, principal)))
    # Ask the embedding service only if the index has vectors it could serve.
    live = embeddings.model_version(settings, request.app.state.llm_transport) if index and index.model_version else None
    return {
        "index_version": index.index_version if index else None,
        "embed_model": settings.embed_model,
        "model_version": index.model_version if index else None,
        "dimension": index.dimension if index else None,
        "semantic_available": bool(index and index.model_version and live == index.model_version),
        "min_similarity": search.MIN_SIMILARITY,
        "visible_documents": visible,  # never the total: that would reveal what is withheld
    }


@router.get("/documents")
def list_documents(principal: Reader, db: Db) -> dict:
    """The corpus is small, so the list is returned whole and filtered in the browser."""
    rows = db.scalars(
        select(KnowledgeDocument).where(document_condition(db, principal))
        .order_by(KnowledgeDocument.document_id, KnowledgeDocument.effective_date.desc())
    )
    return {"items": [document_metadata(d) for d in rows]}


@router.get("/documents/{key}")
def get_document(
    request: Request,
    principal: Reader,
    db: Db,
    key: Annotated[str, Path(pattern=r"^KB-\d{3}@\d{1,3}\.\d{1,3}$")],
) -> dict:
    visible = document_condition(db, principal)
    document = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.key == key, visible))
    if document is None:
        # Same answer whether the document is missing or not yours.
        if db.scalar(select(KnowledgeDocument.key).where(KnowledgeDocument.key == key)):
            audit.record(request, "access.denied", "denied", actor=principal.user,
                         reason="restricted_document", target=f"document:{key}")
        raise HTTPException(404, detail=f"Document {key} not found")
    current = db.scalar(select(KnowledgeDocument.key).where(
        KnowledgeDocument.document_id == document.document_id, KnowledgeDocument.status == "current", visible
    ))
    return {**document_metadata(document), "body": document.body, "current_key": current}


def _log(principal: Principal, settings, index_version: str | None, k: int, result: dict) -> None:
    # Only IDs of internal documents leave in telemetry; everything else is just counted.
    shared = [r["id"] for r in result["results"]
              if r["kind"] == "document" and r["metadata"]["access"] == "internal"]
    logger.info("retrieval", extra={"fields": {
        "event.name": "retrieval.search",
        "event.outcome": result["outcome"],
        "error.type": result["error"],
        "duration_ms": result["latency_ms"],
        "novatech.retrieval.method": result["method"],
        "novatech.retrieval.index_version": index_version,
        "novatech.retrieval.top_k": k,
        "novatech.retrieval.result_count": len(result["results"]),
        "novatech.retrieval.result_ids": shared,
        "novatech.retrieval.withheld_id_count": len(result["results"]) - len(shared),
        "novatech.embedding.model": settings.embed_model if result["method"] != "keyword" else None,
        "novatech.user.id_hash": security.keyed_hash(settings, f"user:{principal.user.id}"),
        "novatech.user.role": principal.role,
    }})


@router.post("/search")
def run_search(body: SearchRequest, request: Request, principal: Reader, db: Db) -> dict:
    settings = request.app.state.settings
    current = None
    query = (body.query or "").strip()
    if body.incident_number:
        incident = db.scalar(select(Incident).where(
            Incident.number == body.incident_number, principal.incidents()
        )) if principal.can(permissions.INCIDENTS_READ) else None
        if incident is None:
            if db.scalar(select(Incident.id).where(Incident.number == body.incident_number)):
                audit.record(request, "access.denied", "denied", actor=principal.user,
                             reason="outside_team_scope", target=f"incident:{body.incident_number}")
            raise HTTPException(404, detail=f"Incident {body.incident_number} not found")
        # The arrival-time description only; the current incident is never offered as its own evidence.
        query = clean_text(incident.description)
        current = {"number": incident.number, "title": incident.title, "status": incident.status}

    if redaction.must_reject(query):
        raise HTTPException(422, detail="The query contains a private key. Remove it and try again.")
    redacted = redaction.redact(query)
    query = redacted.text

    repository = SqlRepository(db, principal)
    methods = service.retrieve(
        repository, settings, query, corpus=body.corpus, methods=body.methods, k=body.k,
        include_superseded=body.include_superseded, exclude_number=body.incident_number,
        transport=request.app.state.llm_transport,
    )
    index = repository.index()
    version = index.index_version if index else None
    for result in methods:
        _log(principal, settings, version, body.k, result)
    return {"query": query, "corpus": body.corpus, "current_incident": current, "index_version": version,
            "redactions": redacted.total, "methods": methods}


@router.get("/evaluation")
def evaluation(principal: Reader) -> dict:
    """Per-case details name restricted documents and other teams' incidents, so most users get totals only."""
    if not RESULTS_PATH.exists():
        raise HTTPException(404, detail="No evaluation results. Run: python -m app.knowledge.evaluate")
    results = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    if not (principal.all_teams and principal.can(permissions.KNOWLEDGE_RESTRICTED)):
        for summary in results["results"].values():
            summary.pop("cases", None)
    return results
