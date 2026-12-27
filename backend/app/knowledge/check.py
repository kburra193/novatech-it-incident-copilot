"""Real check against the local embedding model: python -m app.knowledge.check

Verifies dimension and chunk lengths, and shows how similarity separates
development queries. These queries are not part of the frozen suite, so they are
safe to use when choosing the similarity threshold.
"""

import httpx
import numpy as np

from app.config import get_settings
from app.knowledge import documents, embeddings

ON_TOPIC = ["reset my password", "wireless signal is weak", "disk is nearly full alert", "lost phone authenticator",
            "laptop will not start quickly", "who handles a big outage", "files from a partner did not arrive"]
OFF_TOPIC = ["book a meeting room for lunch", "holiday policy for new parents", "best pizza near the office",
             "football results", "how to fill in my tax form", "birthday party ideas"]


def main() -> None:
    settings = get_settings()
    version = embeddings.model_version(settings)
    if version is None:
        raise SystemExit(f"Ollama or the model {settings.embed_model} is not available.")
    texts = [f"{d['title']}. {h}. {t}" for d in documents.load() if d["status"] == "current"
             for h, t in documents.chunks(d["body"])]
    with httpx.Client(base_url=settings.ollama_url, timeout=60, trust_env=False) as client:
        lengths = [client.post("/api/embed", json={"model": settings.embed_model, "input": t, "truncate": False})
                   .raise_for_status().json()["prompt_eval_count"] for t in texts]
    chunk_vectors = np.concatenate([embeddings.embed(settings, texts[i : i + 32]) for i in range(0, len(texts), 32)])
    print(f"model {version}, dimension {chunk_vectors.shape[1]}")
    print(f"{len(texts)} chunks, tokens min {min(lengths)} median {int(np.median(lengths))} max {max(lengths)}")
    for name, queries_ in (("on topic", ON_TOPIC), ("off topic", OFF_TOPIC)):
        best = (embeddings.embed(settings, queries_) @ chunk_vectors.T).max(axis=1)
        print(f"{name:9} best similarity: min {best.min():.3f} max {best.max():.3f}  {np.round(best, 3).tolist()}")


if __name__ == "__main__":
    main()
