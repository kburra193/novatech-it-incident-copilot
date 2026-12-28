"""What a user may retrieve. Permissions are applied in the database query, before any ranking.

`Repository` is the seam for a later PostgreSQL and pgvector implementation, which
would keep these conditions and push the ranking into SQL.
"""

from dataclasses import dataclass
from typing import Protocol

import numpy as np
from sqlalchemy import and_, false, or_, select, true
from sqlalchemy.orm import Session

from app import permissions, queries, redaction
from app.authz import Principal
from app.knowledge.embeddings import text_hash
from app.ml.data import clean_text
from app.models import (
    Category,
    Incident,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeIndex,
    Service,
    Team,
    TextEmbedding,
)

RESOLVED = ("resolved", "closed")


@dataclass
class Candidate:
    """One thing that can be ranked: a document chunk, or one wording of past incidents."""

    id: str
    text: str
    vector_key: str
    item: dict


class Repository(Protocol):
    def document_candidates(self, include_superseded: bool) -> list[Candidate]: ...
    def incident_candidates(self, exclude_number: str | None) -> list[Candidate]: ...
    def vectors(self, keys: list[str]) -> dict[str, np.ndarray]: ...


def document_condition(db: Session, principal: Principal):
    """Which documents this principal may see, at all."""
    if not principal.can(permissions.KNOWLEDGE_READ):
        return false()
    own_team = true() if principal.all_teams else KnowledgeDocument.team.in_(
        select(Team.name).where(Team.id.in_(sorted(principal.team_ids)))
    )
    allowed = ["team", "restricted"] if principal.can(permissions.KNOWLEDGE_RESTRICTED) else ["team"]
    return or_(KnowledgeDocument.access == "internal", and_(own_team, KnowledgeDocument.access.in_(allowed)))


def document_metadata(d: KnowledgeDocument) -> dict:
    return {
        "key": d.key, "document_id": d.document_id, "version": d.version, "title": d.title,
        "category": d.category, "service": d.service, "team": d.team, "access": d.access,
        "status": d.status, "effective_date": d.effective_date, "last_reviewed": d.last_reviewed,
        "source": d.source,
    }


class SqlRepository:
    def __init__(self, db: Session, principal: Principal):
        self.db, self.principal = db, principal

    def current_condition(self):
        as_of = queries.dataset_info(self.db).as_of.date()
        return and_(KnowledgeDocument.status == "current", KnowledgeDocument.effective_date <= as_of)

    def document_candidates(self, include_superseded: bool = False) -> list[Candidate]:
        conditions = [document_condition(self.db, self.principal)]
        if not include_superseded:
            conditions.append(self.current_condition())
        rows = self.db.execute(
            select(KnowledgeChunk, KnowledgeDocument)
            .join(KnowledgeDocument, KnowledgeDocument.key == KnowledgeChunk.document_key)
            .where(*conditions).order_by(KnowledgeChunk.document_key, KnowledgeChunk.ordinal)
        )
        return [
            Candidate(
                id=d.key, text=f"{redaction.clean(d.title)}. {c.heading}. {c.text}", vector_key=c.text_sha256,
                item={"kind": "document", "id": d.key, "title": d.title, "snippet": f"{c.heading}: {c.text}",
                      "metadata": document_metadata(d)},
            )
            for c, d in rows
        ]

    def incident_candidates(self, exclude_number: str | None = None) -> list[Candidate]:
        """Resolved incidents within team scope, one candidate per distinct description."""
        if not self.principal.can(permissions.INCIDENTS_READ):
            return []
        conditions = [self.principal.incidents(), Incident.status.in_(RESOLVED)]
        if exclude_number:
            conditions.append(Incident.number != exclude_number)
        rows = self.db.execute(
            select(Incident, Service.name, Team.name, Category.name)
            .join(Service, Service.id == Incident.service_id)
            .join(Team, Team.id == Incident.team_id)
            .join(Category, Category.id == Incident.category_id)
            .where(*conditions).order_by(Incident.resolved_at.desc(), Incident.id.desc())
        )
        groups: dict[str, Candidate] = {}
        for incident, service, team, category in rows:
            text = redaction.clean(clean_text(incident.description))
            if text in groups:
                groups[text].item["metadata"]["similar_resolved"] += 1
                continue
            groups[text] = Candidate(
                id=incident.number, text=text, vector_key=text_hash(text),
                item={
                    "kind": "incident", "id": incident.number, "title": redaction.clean(incident.title),
                    "snippet": redaction.clean(
                        f"Root cause: {str(incident.root_cause).rstrip('.')}. Resolution: {incident.resolution_notes}"),
                    "metadata": {"service": service, "team": team, "category": category,
                                 "priority": incident.priority, "resolved_at": incident.resolved_at,
                                 "similar_resolved": 1},
                },
            )
        return list(groups.values())

    def index(self) -> KnowledgeIndex | None:
        return self.db.get(KnowledgeIndex, 1)

    def vectors(self, keys: list[str]) -> dict[str, np.ndarray]:
        index = self.index()
        if index is None or index.model_version is None:
            return {}
        found = {}
        for start in range(0, len(keys), 500):
            rows = self.db.execute(
                select(TextEmbedding.text_sha256, TextEmbedding.vector).where(
                    TextEmbedding.model_version == index.model_version,
                    TextEmbedding.text_sha256.in_(keys[start : start + 500]),
                )
            )
            found.update({key: np.frombuffer(blob, dtype=np.float32) for key, blob in rows})
        return found

