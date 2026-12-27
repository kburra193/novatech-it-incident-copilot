"""Runs one approach on one text and adds the deterministic team and priority steps."""

import logging
import threading
import time

from app import catalog
from app.ml import llm, model, rules
from app.ml.data import services_in
from app.sla import PRIORITY_MATRIX

APPROACHES = ("rules", "ml", "llm")
MIN_WORDS = 3
logger = logging.getLogger("novatech")

# One local model call at a time: the workstation cannot hold more.
_llm_slot = threading.BoundedSemaphore(1)


def recommend_team(text: str, category: str | None) -> tuple[str | None, str]:
    """Only approved mappings: service ownership, or a category owned by a single team."""
    named = {s[5] for s in services_in(text)}
    if len(named) == 1:
        return named.pop(), "Owner of the named service"
    if len(named) > 1:
        return None, "Services owned by different teams are named"
    if category is None:
        return None, "No category"
    owners = {s[5] for s in catalog.SERVICES if s[4] == category}
    if len(owners) == 1:
        return owners.pop(), "Only team that owns services in this category"
    return None, "Several teams own services in this category; name the service"


def suggest_priority(impact: str | None, urgency: str | None) -> tuple[str | None, str]:
    """Priority comes from verified impact and urgency, never from the wording of the ticket."""
    if not (impact and urgency):
        return None, "Needs verified impact and urgency"
    return PRIORITY_MATRIX[(impact, urgency)], f"Matrix: impact {impact}, urgency {urgency}"


def run(approach: str, text: str, *, settings, bundle=None, transport=None, llm_version=None) -> dict:
    """Never raises for a failed approach: the failure is part of the result."""
    identity = {
        "rules": ("keyword-rules", rules.RULES_VERSION),
        "ml": ("tfidf-logistic-regression", bundle["meta"]["version"] if bundle else None),
        "llm": (settings.llm_model, llm_version),
    }[approach]
    result = {
        "approach": approach, "model": identity[0], "model_version": identity[1], "outcome": "abstained",
        "category": None, "probability": None, "probabilities": None, "rationale": "", "error": None,
        "usage": None, "attempts": None,
        "prompt_version": llm.PROMPT_VERSION if approach == "llm" else None,
    }
    started = time.perf_counter()
    try:
        if len(text.split()) < MIN_WORDS:
            result["rationale"] = "Too little information. Ask what is affected and what happens."
        elif approach == "rules":
            found = rules.classify(text)
            result.update(category=found["category"], rationale=found["rationale"])
        elif approach == "ml":
            if bundle is None:
                raise llm.LlmError("not_trained", "The model has not been trained. Run: python -m app.ml.train")
            found = model.classify(bundle, text)
            result.update({k: found[k] for k in ("category", "probability", "probabilities", "rationale")})
        else:
            if not _llm_slot.acquire(blocking=False):
                raise llm.LlmError("busy", "The local model is handling another request. Try again shortly.")
            try:
                found = llm.classify(settings, text, transport)
            finally:
                _llm_slot.release()
            result.update(category=found["category"], rationale=found["rationale"],
                          usage=found["usage"] or None, attempts=found["attempts"])
        result["outcome"] = "classified" if result["category"] else "abstained"
    except llm.LlmError as error:
        result.update(outcome="failed", error=error.code, rationale=error.message,
                      usage=error.usage or None, attempts=error.attempts)
    except Exception:  # an unexpected fault in one approach must not hide the others
        logger.error("classification failed", exc_info=True)
        result.update(outcome="failed", error="internal_error", rationale="This approach failed unexpectedly.")
    result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
    return result
