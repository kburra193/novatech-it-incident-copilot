"""Ranking. Every function sees only candidates the user is already permitted to read."""

import math
import re
from collections import Counter

import numpy as np

from app.knowledge.repository import Candidate

METHODS = ("keyword", "semantic", "hybrid")
RRF_K = 60
FUSION_DEPTH = 20
# Below this cosine similarity nothing is returned. Chosen on development queries
# (python -m app.knowledge.check), never on the frozen suite.
MIN_SIMILARITY = 0.30
_WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
STOPWORDS = frozenset(
    "a an and are as at be been but by can cannot could do does for from get got has have how i if in into is it its "
    "me my no not of off on one or our out so than that the their them then there they this to too up very was we "
    "were what when where which who why will with would you your".split()
)


def tokens(text: str) -> list[str]:
    words = [w for w in _WORD.findall(text.lower()) if w not in STOPWORDS]
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words]


def _best_per_id(scored) -> list[tuple[float, Candidate]]:
    """A document scores as its best chunk. Ties are broken by ID so results are stable."""
    best: dict[str, tuple[float, Candidate]] = {}
    for score, candidate in scored:
        if candidate.id not in best or score > best[candidate.id][0]:
            best[candidate.id] = (score, candidate)
    return sorted(best.values(), key=lambda pair: (-pair[0], pair[1].id))


def keyword(query: str, candidates: list[Candidate], k1: float = 1.5, b: float = 0.75):
    """BM25 with statistics from the permitted candidates only, so scores reveal nothing else."""
    terms = set(tokens(query))
    documents = [Counter(tokens(c.text)) for c in candidates]
    if not terms or not documents:
        return []
    average = sum(sum(d.values()) for d in documents) / len(documents)
    frequency = {t: sum(t in d for d in documents) for t in terms}
    scored = []
    for candidate, counts in zip(candidates, documents):
        length = sum(counts.values())
        score = sum(
            math.log(1 + (len(documents) - frequency[t] + 0.5) / (frequency[t] + 0.5))
            * counts[t] * (k1 + 1) / (counts[t] + k1 * (1 - b + b * length / average))
            for t in terms if counts[t]
        )
        if score > 0:
            scored.append((score, candidate))
    return _best_per_id(scored)


def semantic(query_vector: np.ndarray, candidates: list[Candidate], vectors: dict, minimum: float = MIN_SIMILARITY):
    usable = [c for c in candidates if c.vector_key in vectors]
    if not usable:
        return []
    similarity = np.stack([vectors[c.vector_key] for c in usable]) @ query_vector
    return _best_per_id((float(s), c) for s, c in zip(similarity, usable) if s >= minimum)


def fuse(rankings: list[list[tuple[float, Candidate]]]):
    """Reciprocal rank fusion: ranks are combined, because the raw scores are not comparable."""
    scores: dict[str, float] = {}
    chosen: dict[str, Candidate] = {}
    for ranking in rankings:
        for rank, (_, candidate) in enumerate(ranking[:FUSION_DEPTH], 1):
            scores[candidate.id] = scores.get(candidate.id, 0) + 1 / (RRF_K + rank)
            chosen.setdefault(candidate.id, candidate)
    return sorted(((s, chosen[i]) for i, s in scores.items()), key=lambda pair: (-pair[0], pair[1].id))
