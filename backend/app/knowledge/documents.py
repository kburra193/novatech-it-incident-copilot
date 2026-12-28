"""Fictional runbooks on disk, and how they are split for the embedding model."""

import re
from datetime import date
from pathlib import Path

from app.config import REPO_ROOT

DOCUMENTS_DIR = REPO_ROOT / "data" / "knowledge"
CHUNKER_VERSION = "2"  # 2: chunks are redacted
# all-minilm is configured for 256 tokens. 90 words plus title and heading stays well inside.
MAX_WORDS = 90
FIELDS = ("id", "version", "title", "category", "service", "team", "access", "status", "effective",
          "last_reviewed", "source")
ACCESS = ("internal", "team", "restricted")
STATUS = ("current", "superseded")


def parse(path: Path) -> dict:
    _, header, body = path.read_text(encoding="utf-8").split("---\n", 2)
    meta = dict(line.split(": ", 1) for line in header.strip().splitlines())
    if set(meta) != set(FIELDS) or meta["access"] not in ACCESS or meta["status"] not in STATUS:
        raise ValueError(f"Invalid metadata in {path.name}")
    for field in ("effective", "last_reviewed"):
        meta[field] = date.fromisoformat(meta[field])
    meta["key"] = f"{meta['id']}@{meta['version']}"
    meta["body"] = body.strip()
    return meta


def load(directory: Path = DOCUMENTS_DIR) -> list[dict]:
    documents = [parse(path) for path in sorted(directory.glob("*.md"))]
    current = [d["id"] for d in documents if d["status"] == "current"]
    if len(current) != len(set(current)) or len({d["key"] for d in documents}) != len(documents):
        raise ValueError("A document may have only one current version.")
    return documents


def chunks(body: str) -> list[tuple[str, str]]:
    """(heading, text) pieces of at most MAX_WORDS words, never crossing a heading."""
    result = []
    for section in re.split(r"(?m)^## ", body):
        if not section.strip():
            continue
        heading, _, content = section.partition("\n")
        words: list[str] = []
        for sentence in re.split(r"(?<=[.!?])\s+", " ".join(content.split())):
            parts = sentence.split()
            if words and len(words) + len(parts) > MAX_WORDS:
                result.append((heading.strip(), " ".join(words)))
                words = []
            while len(parts) > MAX_WORDS:  # a single very long sentence
                result.append((heading.strip(), " ".join(parts[:MAX_WORDS])))
                parts = parts[MAX_WORDS:]
            words += parts
        if words:
            result.append((heading.strip(), " ".join(words)))
    return result
