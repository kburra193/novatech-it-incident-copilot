"""Choose what the model may see: authorized, current, relevant, redacted and bounded."""

import re
import time

from sqlalchemy import select

from app import redaction
from app.knowledge import search, service
from app.knowledge.repository import SqlRepository, document_condition
from app.models import KnowledgeChunk, KnowledgeDocument

# Stricter than search: below this, content is shown in search but not used as evidence.
# Chosen on development questions (app.copilot.check), never on a frozen suite.
MIN_EVIDENCE_SIMILARITY = 0.35
MIN_INCIDENT_SIMILARITY = 0.55
MIN_MATCHED_TERMS = 2
MAX_DOCUMENTS = 3
MAX_INCIDENTS = 2
MAX_CONTEXT_WORDS = 900
_INSTRUCTION = re.compile(
    r"ignore (?:all |any |your )?(?:previous |prior |above )?(?:instructions|rules)|you are now|disable access|"
    r"reveal (?:every|all)|system prompt", re.I)


def strip_instructions(text: str) -> tuple[str, int]:
    """Heuristic: drop sentences that address a model. A rewording would get through."""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    kept = [s for s in sentences if not _INSTRUCTION.search(s)]
    return " ".join(kept), len(sentences) - len(kept)


def _relevant(similarity: float | None, matched: int, terms: int, minimum: float) -> bool:
    if similarity is not None:
        return similarity >= minimum
    # No embedding available, or below the search threshold: require clear word overlap.
    return matched >= MIN_MATCHED_TERMS and matched >= 0.4 * terms


def _passages(repository: SqlRepository, key: str) -> list[str] | None:
    """Reads a document again with the access and current-version conditions: the final check."""
    rows = repository.db.scalars(
        select(KnowledgeChunk).join(KnowledgeDocument, KnowledgeDocument.key == KnowledgeChunk.document_key)
        .where(KnowledgeDocument.key == key, document_condition(repository.db, repository.principal),
               repository.current_condition())
        .order_by(KnowledgeChunk.ordinal)
    ).all()
    return [f"{c.heading}: {c.text}" for c in rows] or None


def gather(repository: SqlRepository, settings, question: str, method: str, *, exclude_number: str | None = None,
           transport=None, corpora: tuple[str, ...] = ("documents", "incidents"),
           max_words: int = MAX_CONTEXT_WORDS) -> dict:
    started = time.perf_counter()
    terms = set(search.tokens(question))
    sources, inspector, notes = [], [], []
    words = removed = 0
    for corpus, limit, minimum in (("documents", MAX_DOCUMENTS, MIN_EVIDENCE_SIMILARITY),
                                   ("incidents", MAX_INCIDENTS, MIN_INCIDENT_SIMILARITY)):
        if corpus not in corpora:
            continue
        results = {r["method"]: r for r in service.retrieve(
            repository, settings, question, corpus=corpus, methods=search.METHODS, k=10,
            exclude_number=exclude_number, transport=transport)}
        chosen = results[method]
        if chosen["note"] and chosen["note"] not in notes:
            notes.append(chosen["note"])
        similarity = {r["id"]: r["scores"]["similarity"] for r in results["semantic"]["results"]}
        semantic_ok = results["semantic"]["error"] is None
        used = 0
        for r in chosen["results"]:
            if corpus == "documents":
                passages = _passages(repository, r["id"])
                if passages is None:
                    continue
                text = " ".join(passages)
            else:
                text = f"{r['title']}. {r['snippet']}"
            matched = len(terms & set(search.tokens(f"{r['title']} {text}")))
            score = similarity.get(r["id"])
            if score is None and semantic_ok and matched < MIN_MATCHED_TERMS:
                relevant = False
            else:
                relevant = _relevant(score, matched, len(terms), minimum)
            text, dropped = strip_instructions(redaction.clean(text))
            text = " ".join(text.split()[: max(0, max_words - words)])
            include = relevant and used < limit and bool(text)
            inspector.append({
                "id": r["id"], "kind": r["kind"], "title": r["title"], "rank": r["rank"], "similarity": score,
                "matched_terms": matched, "included": include,
                "reason": "used" if include else "not relevant enough" if not relevant else "context limit",
            })
            if not include:
                continue
            used += 1
            removed += dropped
            words += len(text.split())
            meta = r["metadata"]
            sources.append({
                "label": f"S{len(sources) + 1}", "kind": r["kind"], "id": r["id"], "title": r["title"],
                "excerpt": text, "team": meta["team"], "access": meta.get("access"),
                "version": meta.get("version"), "similarity": score,
            })
    return {"sources": sources, "inspector": inspector, "notes": notes, "instructions_removed": removed,
            "retrieval_ms": round((time.perf_counter() - started) * 1000, 1)}
