"""Incident classification API. Suggests only: it never changes an incident."""

import json
import logging
from functools import lru_cache
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, or_, select

from app import audit, permissions, queries, redaction, security
from app import observability as obs
from app.authz import Db, Principal, require
from app.generator import DEFAULT_SEED
from app.ml import data, engine, llm, rules
from app.ml.evaluate import RESULTS_PATH
from app.models import Category, ClassificationRecord, Incident

router = APIRouter(prefix="/api/v1/classification", tags=["classification"])
logger = logging.getLogger("novatech")

Classifier = Annotated[Principal, require(permissions.CLASSIFY)]
Level = Literal["high", "medium", "low"]
Approach = Literal["rules", "ml", "llm"]
WORKFLOW = ("incident_classification", "1.0.0")


class Request_(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(default=None, max_length=2000)
    incident_number: str | None = Field(default=None, pattern=r"^INC-SIM-\d{6}$")
    impact: Level | None = None
    urgency: Level | None = None
    approaches: list[Approach] = Field(default=["rules", "ml", "llm"], min_length=1, max_length=3)

    @model_validator(mode="after")
    def one_source(self):
        has_text = bool(self.text and self.text.strip())
        if has_text == bool(self.incident_number):
            raise ValueError("Give either ticket text or an incident number.")
        if self.incident_number and (self.impact or self.urgency):
            raise ValueError("Impact and urgency of an existing incident come from its record.")
        return self


@lru_cache(maxsize=1)
def _template_splits() -> dict[int, str]:
    return data.family_splits(data.incidents_frame())


def _bundle(request: Request):
    return request.app.state.ml_bundle


@router.get("/info")
def info(request: Request, principal: Classifier) -> dict:
    settings = request.app.state.settings
    bundle = _bundle(request)
    version = llm.model_version(settings, request.app.state.llm_transport)
    return {
        "approaches": [
            {"key": "rules", "name": "Keyword rules", "available": True, "model": "keyword-rules",
             "version": rules.RULES_VERSION},
            {"key": "ml", "name": "TF-IDF and logistic regression", "available": bundle is not None,
             "model": "tfidf-logistic-regression", "version": bundle["meta"]["version"] if bundle else None,
             "abstention_threshold": bundle["meta"]["abstention_threshold"] if bundle else None},
            {"key": "llm", "name": "Local language model", "available": version is not None,
             "model": settings.llm_model, "version": version, "prompt_version": llm.PROMPT_VERSION,
             "timeout_seconds": settings.llm_timeout_seconds},
        ],
        "categories": [{"key": k, "name": n} for k, n in data.CATEGORY_NAMES.items()],
    }


def _log(principal: Principal, settings, record_id: int, result: dict) -> None:
    fields = {
        "event.name": "classification.prediction",
        "event.outcome": result["outcome"],
        "novatech.run.id": str(record_id),
        "novatech.workflow.name": WORKFLOW[0],
        "novatech.workflow.version": WORKFLOW[1],
        "novatech.model.name": result["model"],
        "novatech.model.version": result["model_version"],
        "duration_ms": result["latency_ms"],
        "error.type": result["error"],
        "novatech.user.id_hash": security.keyed_hash(settings, f"user:{principal.user.id}"),
        "novatech.user.role": principal.role,
    }
    if result["approach"] == "llm":
        fields |= {
            "gen_ai.operation.name": "chat",
            "gen_ai.provider.name": "ollama",
            "gen_ai.request.model": result["model"],
            "novatech.prompt.id": llm.PROMPT_ID,
            "novatech.prompt.version": llm.PROMPT_VERSION,
        }
        # Token counts only when the model service reported them.
        for name, value in (result["usage"] or {}).items():
            fields[f"gen_ai.usage.{name}"] = value
    logger.info("classification", extra={"fields": fields})


def _review_reasons(results: list[dict], priority: str | None) -> list[str]:
    reasons = []
    categories = {r["category"] for r in results if r["category"]}
    if any(r["outcome"] == "abstained" for r in results):
        reasons.append("At least one approach abstained.")
    if any(r["outcome"] == "failed" for r in results):
        reasons.append("At least one approach failed.")
    if len(categories) > 1:
        reasons.append("The approaches disagree on the category.")
    if not categories:
        reasons.append("No approach could classify this. Ask what is affected and what happens.")
    if priority is None:
        reasons.append("Priority needs verified impact and urgency.")
    return reasons


@router.post("/predict")
def predict(body: Request_, request: Request, principal: Classifier, db: Db) -> dict:
    settings = request.app.state.settings
    impact, urgency, incident = body.impact, body.urgency, None
    if body.incident_number:
        incident = db.scalar(
            select(Incident).where(Incident.number == body.incident_number, principal.incidents())
        )
        if incident is None:
            if db.scalar(select(Incident.id).where(Incident.number == body.incident_number)):
                audit.record(request, "access.denied", "denied", actor=principal.user,
                             reason="outside_team_scope", target=f"incident:{body.incident_number}")
            raise HTTPException(404, detail=f"Incident {body.incident_number} not found")
        # Only what was known on arrival: the description, plus impact and urgency for priority.
        text = data.clean_text(incident.description)
        impact, urgency = incident.impact, incident.urgency
    else:
        text = body.text.strip()
    # No model, local or otherwise, receives a detected credential or personal detail.
    if redaction.must_reject(text):
        raise HTTPException(422, detail="The ticket contains a private key. Remove it and try again.")
    text = redaction.clean(text)

    approaches = [a for a in engine.APPROACHES if a in body.approaches]
    bundle = _bundle(request)
    transport = request.app.state.llm_transport
    llm_version = llm.model_version(settings, transport) if "llm" in approaches else None
    results = []
    for approach in approaches:
        result = engine.run(approach, text, settings=settings, bundle=bundle, transport=transport,
                            llm_version=llm_version)
        result["team"], result["team_reason"] = engine.recommend_team(text, result["category"])
        results.append(result)

    priority, priority_reason = engine.suggest_priority(impact, urgency)
    reasons = _review_reasons(results, priority)
    record = ClassificationRecord(
        created_at=security.now(), user_id=principal.user.id, incident_number=body.incident_number,
        input_chars=len(text), impact=impact, urgency=urgency, priority=priority, needs_review=bool(reasons),
        # Rationales are left out: a model may quote the ticket.
        results=json.dumps([{k: v for k, v in r.items() if k not in ("rationale", "probabilities", "team_reason")}
                            for r in results]),
        request_id=obs.request_id_var.get(), correlation_id=obs.correlation_id_var.get(),
    )
    db.add(record)
    db.commit()
    for result in results:
        _log(principal, settings, record.id, result)

    reference = None
    if incident is not None:
        info_ = queries.dataset_info(db)
        reference = {
            "category": db.get_one(Category, incident.category_id).key,
            # Says whether the trained model has already seen this wording.
            "template_split": _template_splits().get(incident.scenario_id) if info_.seed == DEFAULT_SEED else None,
        }
    return {
        "id": record.id, "created_at": record.created_at, "incident_number": body.incident_number,
        "input_text": text, "results": results,
        "priority": priority, "priority_reason": priority_reason,
        "priority_source": "incident record" if incident is not None else "entered by you, not verified",
        "needs_review": bool(reasons), "review_reasons": reasons, "reference": reference,
    }


@router.get("/history")
def history(
    principal: Classifier,
    db: Db,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 10,
) -> dict:
    """Your own runs only. Entries for incidents you can no longer see are left out."""
    visible = select(Incident.number).where(principal.incidents())
    condition = (
        ClassificationRecord.user_id == principal.user.id,
        or_(ClassificationRecord.incident_number.is_(None), ClassificationRecord.incident_number.in_(visible)),
    )
    total = db.scalar(select(func.count()).select_from(ClassificationRecord).where(*condition))
    rows = db.scalars(
        select(ClassificationRecord).where(*condition).order_by(ClassificationRecord.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    )
    return {
        "items": [
            {
                "id": r.id, "created_at": r.created_at, "incident_number": r.incident_number,
                "input_chars": r.input_chars, "priority": r.priority, "needs_review": r.needs_review,
                "results": [
                    {k: x[k] for k in ("approach", "category", "outcome", "error", "latency_ms", "team")}
                    for x in json.loads(r.results)
                ],
            }
            for r in rows
        ],
        "total": total, "page": page, "page_size": page_size,
    }


@router.get("/evaluation")
def evaluation(principal: Classifier) -> dict:
    """Frozen-suite results for everyone allowed; dataset-wide figures only for all-team users."""
    if not RESULTS_PATH.exists():
        raise HTTPException(404, detail="No evaluation results. Run: python -m app.ml.evaluate --llm")
    results = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    if not principal.all_teams:
        # The test split and data profile count incidents across every team.
        for key in ("test_split", "service_name_lookup", "data_profile"):
            results.pop(key, None)
    return results
