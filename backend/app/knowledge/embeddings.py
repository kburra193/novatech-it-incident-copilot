"""Embeddings from the local Ollama service. Text never leaves this machine."""

import hashlib
import ssl
from functools import cache

import httpx
import numpy as np


class EmbeddingError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@cache
def _tls() -> ssl.SSLContext:
    """Built once: loading the certificates for every call took about half a second on Windows."""
    return httpx.create_ssl_context(trust_env=False)


def _client(settings, transport, timeout: float) -> httpx.Client:
    return httpx.Client(base_url=settings.ollama_url, timeout=timeout, transport=transport, trust_env=False,
                        verify=_tls())


def model_version(settings, transport=None) -> str | None:
    try:
        with _client(settings, transport, 3) as client:
            models = client.get("/api/tags").raise_for_status().json()["models"]
        wanted = {settings.embed_model, f"{settings.embed_model}:latest"}
        return next((m["digest"][:12] for m in models if m["name"] in wanted), None)
    except (httpx.HTTPError, KeyError, ValueError):
        return None


def embed(settings, texts: list[str], transport=None) -> np.ndarray:
    """Unit vectors, one row per text. truncate=False: over-long input is an error, never cut."""
    try:
        with _client(settings, transport, settings.embed_timeout_seconds) as client:
            response = client.post("/api/embed", json={"model": settings.embed_model, "input": texts,
                                                       "truncate": False})
        if response.status_code == 404:
            raise EmbeddingError("model_missing", f"Model {settings.embed_model} is not installed.")
        response.raise_for_status()
        vectors = np.asarray(response.json()["embeddings"], dtype=np.float32)
        if vectors.ndim != 2 or len(vectors) != len(texts) or not np.isfinite(vectors).all():
            raise ValueError("unexpected shape")
    except httpx.TimeoutException:
        raise EmbeddingError("timeout", "The embedding model did not answer in time.") from None
    except httpx.HTTPError:
        raise EmbeddingError("unavailable", "The embedding service could not complete the request.") from None
    except (ValueError, KeyError, TypeError):
        raise EmbeddingError("invalid_output", "The embedding service did not return usable vectors.") from None
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.where(norms == 0, 1, norms)
