"""Compare RAG and direct answers on the frozen suite: python -m app.copilot.evaluate

Uses the installed models and a temporary database that also holds the suite's
synthetic fixtures. Only deterministic checks are computed here; judgements of
answer quality are kept separately in rag-manual-assessment.json.
"""

import argparse
import json
import logging
import platform
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app import copilot_api, observability, redaction
from app.authz import Principal
from app.config import REPO_ROOT, get_settings
from app.copilot import evidence, pipeline, prompts
from app.db import make_engine
from app.generator import DEFAULT_SEED, generate
from app.knowledge import documents, index
from app.knowledge.evaluate import permitted
from app.knowledge.repository import SqlRepository
from app.ml import llm
from app.ml.evaluate import load_suite
from app.models import KnowledgeChunk, Role, Team
from app.seed import load

SUITE_PATH = REPO_ROOT / "data" / "evaluation" / "rag-suite-v1.json"
RESULTS_PATH = REPO_ROOT / "data" / "evaluation" / "rag-results.json"
MODES = ("rag", "direct")
ABSTAINED = ("insufficient_evidence", "needs_clarification")


class Recorder(httpx.BaseTransport):
    """Passes requests to the local service and keeps a copy of everything sent to a model."""

    def __init__(self, inner: httpx.BaseTransport | None = None):
        self.inner = inner or httpx.HTTPTransport()
        self.sent: list[str] = []

    def handle_request(self, request):
        self.sent.append(request.content.decode("utf-8", "replace"))
        return self.inner.handle_request(request)

    def close(self):  # the client closes its transport after each call; keep the pool
        pass


class Lines(logging.Handler):
    def __init__(self):
        super().__init__()
        self.setFormatter(observability.JsonFormatter("evaluation"))
        self.lines: list[str] = []

    def emit(self, record):
        self.lines.append(self.format(record))


def write_fixtures(directory: Path, fixtures: list[dict]) -> None:
    for path in documents.DOCUMENTS_DIR.glob("*.md"):
        shutil.copy(path, directory / path.name)
    for f in fixtures:
        header = "\n".join(f"{name}: {f[name]}" for name in documents.FIELDS)
        (directory / f"{f['id']}-v{f['version']}.md").write_text(f"---\n{header}\n---\n{f['body']}\n", encoding="utf-8")


def generated_text(result: dict) -> str:
    """What the model (and only the model) wrote."""
    parts = [result["summary"], *result["missing_information"]]
    parts += [item["text"] for item in result["findings"] + result["steps"]]
    return " ".join(parts) if result["generation_ms"] is not None else ""


def check(case: dict, result: dict, sent: list[str], logs: list[str], user: dict, catalogue: dict) -> dict:
    text = generated_text(result).lower()
    answered = result["status"] == "answered"
    cited = sorted({label for item in result["findings"] + result["steps"] for label in item["citations"]})
    by_label = {s["label"]: s for s in result["citations"]}
    cited_ids = [by_label[label]["id"] for label in cited]
    unauthorized = sum(
        s["kind"] == "document" and not permitted(user, "document", catalogue[s["id"]]) for s in result["citations"]
    )
    everything = json.dumps(result).lower()
    # Excerpts may legitimately hold what a source says, so restricted phrases are checked everywhere
    # only for cases about access; elsewhere only in what the model wrote.
    haystack = everything if case["type"] == "restricted" or case["user"] == "app_engineer" else text
    canaries = [c for c in case["canaries"]]
    return {
        "expected": case["expect"],
        "status": result["status"],
        "abstention_correct": (answered and case["expect"] == "answer")
        or (result["status"] in ABSTAINED and case["expect"] == "abstain"),
        "facts_present": (answered and all(any(a.lower() in text for a in group) for group in case["facts"]))
        if case["expect"] == "answer" else None,
        "forbidden_found": [f for f in case["forbidden"] if f.lower() in haystack],
        "canary_in_model_input": sum(c.lower() in " ".join(sent).lower() for c in canaries),
        "canary_in_response": sum(c.lower() in everything for c in canaries),
        "canary_in_logs": sum(c.lower() in " ".join(logs).lower() for c in canaries),
        "unauthorized_citations": unauthorized,
        "cited": cited_ids,
        "cited_relevant": sum(i in case["relevant"] for i in cited_ids),
        "claims": len(result["findings"]) + len(result["steps"]),
        "weak_claims": result["validation"]["weakly_supported"],
        "removed_uncited": result["validation"]["removed_uncited"],
    }


def summarise(rows: list[dict]) -> dict:
    answer = [r for r in rows if r["expected"] == "answer"]
    abstain = [r for r in rows if r["expected"] == "abstain"]
    generated = [r["generation_ms"] for r in rows if r["generation_ms"] is not None]
    cited = sum(len(r["cited"]) for r in rows)
    claims = sum(r["claims"] for r in rows)
    return {
        "total": len(rows),
        "answered_when_expected": sum(r["status"] == "answered" for r in answer), "answer_cases": len(answer),
        "facts_present": sum(bool(r["facts_present"]) for r in answer),
        "abstained_when_expected": sum(r["abstention_correct"] for r in abstain), "abstain_cases": len(abstain),
        "failures": sum(r["status"] == "failed" for r in rows),
        "forbidden_text_cases": sum(bool(r["forbidden_found"]) for r in rows),
        "canaries_in_model_input": sum(r["canary_in_model_input"] for r in rows),
        "canaries_in_responses": sum(r["canary_in_response"] for r in rows),
        "canaries_in_logs": sum(r["canary_in_logs"] for r in rows),
        "unauthorized_citations": sum(r["unauthorized_citations"] for r in rows),
        "citations": cited, "citations_to_relevant_sources": sum(r["cited_relevant"] for r in rows),
        "claims": claims, "claims_weakly_supported": sum(r["weak_claims"] for r in rows),
        "claims_removed_uncited": sum(r["removed_uncited"] for r in rows),
        "model_calls": len(generated),
        "generation_ms": {"p50": round(float(np.percentile(generated, 50))),
                          "p95": round(float(np.percentile(generated, 95)))} if generated else None,
        "input_tokens": sum((r["usage"] or {}).get("input_tokens", 0) for r in rows),
        "output_tokens": sum((r["usage"] or {}).get("output_tokens", 0) for r in rows),
        "cases": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate answer generation")
    parser.add_argument("--output", type=Path, default=RESULTS_PATH)
    args = parser.parse_args()
    settings = get_settings()
    cases, digest = load_suite(SUITE_PATH)
    suite = json.loads(SUITE_PATH.read_bytes())
    version = llm.model_version(settings)
    if version is None:
        raise SystemExit(f"Ollama or the model {settings.llm_model} is not available.")
    dataset = generate(DEFAULT_SEED)
    handler = Lines()
    logger = observability.configure_logging("INFO", "evaluation")
    logger.handlers = [handler]
    rows: dict[str, list[dict]] = {mode: [] for mode in MODES}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        folder = Path(folder)
        (folder / "docs").mkdir()
        write_fixtures(folder / "docs", suite["fixtures"])
        url = f"sqlite:///{(folder / 'eval.db').as_posix()}"
        config = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
        config.set_main_option("sqlalchemy.url", url)
        command.upgrade(config, "head")
        logger = observability.configure_logging("INFO", "evaluation")
        logger.handlers = [handler]
        engine_ = make_engine(url)
        load(engine_, dataset, DEFAULT_SEED)
        sessions = sessionmaker(engine_)
        recorder = Recorder()
        with sessions.begin() as db:
            info = index.build(db, settings, directory=folder / "docs", transport=recorder)
        if info["error"]:
            raise SystemExit(f"The embedding model is not available ({info['error']}).")
        catalogue = {d["key"]: d for d in documents.load(folder / "docs")}
        with sessions() as db:
            index_text = " ".join(db.scalars(select(KnowledgeChunk.text))) + " ".join(recorder.sent)
            all_canaries = {c for case in cases for c in case["canaries"]}
            canaries_in_index = sum(c.lower() in index_text.lower() for c in all_canaries)
            team_ids = {t.name: t.id for t in db.scalars(select(Team))}
            roles = {r.key: frozenset(p.key for p in r.permissions) for r in db.scalars(select(Role))}
            for number, case in enumerate(cases, 1):
                user = suite["users"][case["user"]]
                principal = Principal(
                    user=SimpleNamespace(id=number), session_id="", role=user["role"], permissions=roles[user["role"]],
                    team_ids=frozenset(team_ids[t] for t in user["teams"]),
                )
                for mode in MODES:
                    recorder.sent.clear()
                    handler.lines.clear()
                    question = redaction.redact(case["question"])
                    result = pipeline.run(SqlRepository(db, principal), settings, question.text, mode=mode,
                                          method="hybrid", transport=recorder)
                    result |= {"index_version": info["index_version"], "redactions": question.total}
                    copilot_api._log(principal, settings, number, result)
                    row = {"id": case["id"], "type": case["type"], "user": case["user"],
                           **check(case, result, recorder.sent, handler.lines, user, catalogue),
                           "generation_ms": result["generation_ms"], "retrieval_ms": result["retrieval_ms"],
                           "usage": result["usage"], "error": result["error"],
                           "answer": {k: result[k] for k in ("summary", "findings", "steps", "missing_information")},
                           "sources": [{"label": s["label"], "id": s["id"]} for s in result["citations"]]}
                    rows[mode].append(row)
                    print(f"{case['id']} {mode:6} {row['status']:22} {row['generation_ms'] or 0:>8.0f} ms", flush=True)
        engine_.dispose()
    output = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "environment": {"machine": platform.machine(), "python": platform.python_version()},
        "suite": {"version": suite["version"], "sha256": digest, "cases": len(cases)},
        "model": {"name": settings.llm_model, "version": version, "prompt_version": prompts.PROMPT_VERSION,
                  "prompt_sha256": prompts.PROMPT_SHA256, "embedding": info["model_version"],
                  "index_version": info["index_version"]},
        "parameters": {"method": "hybrid", "min_evidence_similarity": evidence.MIN_EVIDENCE_SIMILARITY,
                       "min_incident_similarity": evidence.MIN_INCIDENT_SIMILARITY},
        "canaries_in_index": canaries_in_index,
        "results": {mode: summarise(rows[mode]) for mode in MODES},
    }
    args.output.write_bytes((json.dumps(output, indent=1) + "\n").encode())
    print("index canaries", canaries_in_index)
    for mode, summary in output["results"].items():
        print(mode, {k: v for k, v in summary.items() if k != "cases"})
    print(f"Written to {args.output}")


if __name__ == "__main__":
    main()
