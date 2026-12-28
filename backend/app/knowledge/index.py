"""Load documents and build the local index: python -m app.knowledge.index

Without the embedding model the documents are still loaded, for keyword search only.
"""

import hashlib
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app import redaction, security
from app.config import get_settings
from app.db import make_engine
from app.knowledge import documents, embeddings
from app.ml.data import clean_text
from app.models import Incident, KnowledgeChunk, KnowledgeDocument, KnowledgeIndex, TextEmbedding

BATCH = 32


def build(db: Session, settings, *, directory=documents.DOCUMENTS_DIR, transport=None) -> dict:
    """Replaces the knowledge tables. Embeddings are reused when text and model are unchanged."""
    texts: dict[str, str] = {}
    chunk_count = 0
    db.execute(delete(KnowledgeChunk))
    db.execute(delete(KnowledgeDocument))
    loaded = documents.load(directory)
    for d in loaded:
        db.add(KnowledgeDocument(
            key=d["key"], document_id=d["id"], version=d["version"], title=d["title"], category=d["category"],
            service=d["service"], team=d["team"], access=d["access"], status=d["status"],
            effective_date=d["effective"], last_reviewed=d["last_reviewed"], source=d["source"], body=d["body"],
        ))
        db.flush()
        # The source record above keeps the original; everything derived from it is redacted.
        # Redacted before splitting, so a secret cannot be cut in two and missed.
        for ordinal, (heading, text) in enumerate(documents.chunks(redaction.clean(d["body"]))):
            heading = redaction.clean(heading)
            full = f"{redaction.clean(d['title'])}. {heading}. {text}"
            digest = embeddings.text_hash(full)
            texts[digest] = full
            db.add(KnowledgeChunk(document_key=d["key"], ordinal=ordinal, heading=heading, text=text,
                                  text_sha256=digest))
            chunk_count += 1
    for description in db.scalars(select(Incident.description).where(Incident.status.in_(("resolved", "closed")))):
        text = redaction.clean(clean_text(description))
        texts[embeddings.text_hash(text)] = text

    # Vectors of text that is no longer indexed (including anything since redacted) are removed.
    stale = sorted(set(db.scalars(select(TextEmbedding.text_sha256))) - set(texts))
    for start in range(0, len(stale), 500):
        db.execute(delete(TextEmbedding).where(TextEmbedding.text_sha256.in_(stale[start : start + 500])))

    version = embeddings.model_version(settings, transport)
    dimension, error = None, None
    if version:
        try:
            have = set(db.scalars(select(TextEmbedding.text_sha256).where(TextEmbedding.model_version == version)))
            missing = sorted(set(texts) - have)
            for start in range(0, len(missing), BATCH):
                batch = missing[start : start + BATCH]
                for digest, vector in zip(batch, embeddings.embed(settings, [texts[h] for h in batch], transport)):
                    db.add(TextEmbedding(model_version=version, text_sha256=digest, vector=vector.tobytes()))
            db.flush()
            stored = db.scalar(select(TextEmbedding.vector).where(TextEmbedding.model_version == version).limit(1))
            dimension = len(stored) // 4
        except embeddings.EmbeddingError as failure:
            version, error = None, failure.code
    else:
        error = "unavailable"

    fingerprint = "|".join([documents.CHUNKER_VERSION, version or "keyword-only", *sorted(texts)])
    info = {
        "index_version": hashlib.sha256(fingerprint.encode()).hexdigest()[:12],
        "embed_model": settings.embed_model, "model_version": version, "dimension": dimension,
        "documents": len(loaded), "chunks": chunk_count, "texts": len(texts),
    }
    db.merge(KnowledgeIndex(id=1, built_at=security.now(), **{k: v for k, v in info.items() if k != "texts"}))
    return {**info, "error": error}


def main() -> None:
    settings = get_settings()
    with sessionmaker(make_engine(settings.database_url)).begin() as db:
        info = build(db, settings)
    print(f"Indexed {info['documents']} documents ({info['chunks']} chunks), index {info['index_version']}.")
    if info["error"]:
        print(f"Semantic search is unavailable ({info['error']}). Keyword search works.")
    else:
        print(f"Embeddings: {info['embed_model']} {info['model_version']}, dimension {info['dimension']}.")


if __name__ == "__main__":
    main()
