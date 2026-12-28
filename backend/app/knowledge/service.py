"""Runs the requested retrieval methods for one query over one user's permitted content."""

import logging
import time

from app import redaction
from app.knowledge import embeddings, search
from app.knowledge.repository import SqlRepository

logger = logging.getLogger("novatech")
SNIPPET = 320


def _present(ranking, k: int, method: str, ranks: dict) -> list[dict]:
    results = []
    for position, (score, candidate) in enumerate(ranking[:k], 1):
        item = candidate.item
        snippet = item["snippet"]
        scores = {"keyword": None, "similarity": None, "fused": None,
                  "keyword_rank": None, "semantic_rank": None}
        if method == "hybrid":
            scores["fused"] = round(score, 5)
            scores["keyword_rank"] = ranks["keyword"].get(candidate.id)
            scores["semantic_rank"] = ranks["semantic"].get(candidate.id)
        else:
            scores["keyword" if method == "keyword" else "similarity"] = round(score, 4)
        results.append({**item, "rank": position, "scores": scores,
                        "snippet": snippet if len(snippet) <= SNIPPET else snippet[:SNIPPET] + "…"})
    return results


def retrieve(repository: SqlRepository, settings, query: str, *, corpus: str, methods, k: int,
             include_superseded: bool = False, exclude_number: str | None = None, transport=None) -> list[dict]:
    """Never raises for a failed method: the failure is part of its result."""
    query = redaction.clean(query)  # before ranking and before the embedding model
    started = time.perf_counter()
    candidates = (repository.document_candidates(include_superseded) if corpus == "documents"
                  else repository.incident_candidates(exclude_number))
    loading = time.perf_counter() - started

    rankings: dict[str, list] = {}
    timings: dict[str, float] = {}
    failure = None
    if "keyword" in methods or "hybrid" in methods:
        started = time.perf_counter()
        rankings["keyword"] = search.keyword(query, candidates)
        timings["keyword"] = time.perf_counter() - started
    if "semantic" in methods or "hybrid" in methods:
        started = time.perf_counter()
        try:
            index = repository.index()
            if index is None or index.model_version is None:
                raise embeddings.EmbeddingError("no_index", "No semantic index. Run: python -m app.knowledge.index")
            current = embeddings.model_version(settings, transport)
            if current != index.model_version:
                code = "unavailable" if current is None else "stale_index"
                raise embeddings.EmbeddingError(code, "The embedding service is not reachable." if current is None
                                                else "The embedding model changed. Rebuild the index.")
            vectors = repository.vectors([c.vector_key for c in candidates])
            if len(vectors) < len({c.vector_key for c in candidates}):
                raise embeddings.EmbeddingError("stale_index", "The index is out of date. Rebuild it.")
            query_vector = embeddings.embed(settings, [query], transport)[0]
            rankings["semantic"] = search.semantic(query_vector, candidates, vectors)
        except embeddings.EmbeddingError as error:
            failure = error
        timings["semantic"] = time.perf_counter() - started

    ranks = {m: {c.id: i for i, (_, c) in enumerate(rankings.get(m, []), 1)} for m in ("keyword", "semantic")}
    output = []
    for method in (m for m in search.METHODS if m in methods):
        error, note = None, None
        if method == "hybrid":
            started = time.perf_counter()
            ranking = search.fuse([rankings.get("keyword", []), rankings.get("semantic", [])])
            elapsed = time.perf_counter() - started + timings["keyword"] + timings["semantic"]
            if failure:
                error, note = failure.code, f"Keyword results only. {failure.message}"
        else:
            ranking = rankings.get(method, [])
            elapsed = timings[method]
            if method == "semantic" and failure:
                error, note = failure.code, failure.message
        results = _present(ranking, k, method, ranks)
        if error:
            outcome = "degraded" if method == "hybrid" else "failed"
        else:
            outcome = "ok" if results else "empty"
        output.append({"method": method, "outcome": outcome, "error": error, "note": note,
                       "latency_ms": round((loading + elapsed) * 1000, 2), "results": results})
    return output
