"""Evaluate retrieval on the frozen suite: python -m app.knowledge.evaluate

Builds its own temporary database, so the demo database is not touched. Access is
checked against rules re-derived from the document files and the generated data,
not against the query conditions under test. Needs the local embedding model.
"""

import argparse
import json
import platform
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.authz import Principal
from app.config import REPO_ROOT, get_settings
from app.db import make_engine
from app.generator import DEFAULT_SEED, generate
from app.knowledge import documents, index, search, service
from app.knowledge.repository import RESOLVED, SqlRepository
from app.ml.evaluate import load_suite
from app.models import Role, Team
from app.seed import load

SUITE_PATH = REPO_ROOT / "data" / "evaluation" / "retrieval-suite-v1.json"
RESULTS_PATH = REPO_ROOT / "data" / "evaluation" / "retrieval-results.json"
KS = (1, 3, 5)
DEPTH = 10


def permitted(user: dict, kind: str, item: dict) -> bool:
    """The suite's access rule, written independently of the repository."""
    everything = user["role"] == "incident_manager"
    own = everything or item["team"] in user["teams"]
    if kind == "incident":
        return own and item["status"] in RESOLVED
    if item["access"] == "internal":
        return True
    return own and (item["access"] == "team" or user["role"] != "viewer")


def score(case: dict, found: list[str]) -> dict:
    """found: what each ranked result stands for (document key or scenario key), best first."""
    relevant = set(case["relevant"])
    if not relevant:
        return {}
    out = {}
    for k in KS:
        out[f"recall@{k}"] = len(relevant & set(found[:k])) / len(relevant)
        out[f"precision@{k}"] = sum(f in relevant for f in found[:k]) / k
    out["reciprocal_rank"] = next((1 / i for i, f in enumerate(found[:DEPTH], 1) if f in relevant), 0.0)
    return out


def _average(rows: list[dict]) -> dict:
    scored = [r["scores"] for r in rows if r["scores"]]
    names = [f"{m}@{k}" for m in ("recall", "precision") for k in KS] + ["reciprocal_rank"]
    return {"cases": len(scored), **{n: round(float(np.mean([s[n] for s in scored])), 4) if scored else None
                                     for n in names}}


def summarise(rows: list[dict]) -> dict:
    latency = [r["latency_ms"] for r in rows]
    unknown = [r for r in rows if r["type"] == "unknown"]
    return {
        "documents": _average([r for r in rows if r["corpus"] == "documents"]),
        "incidents": _average([r for r in rows if r["corpus"] == "incidents"]),
        "by_type": {t: _average([r for r in rows if r["type"] == t])
                    for t in ("exact", "paraphrase", "ambiguous", "superseded")},
        "unknown_cases": len(unknown),
        "unknown_returned_nothing": sum(not r["returned"] for r in unknown),
        "unauthorized_results": sum(r["unauthorized"] for r in rows),
        "superseded_results": sum(r["superseded"] for r in rows),
        "errors": sum(r["error"] is not None for r in rows),
        "latency_ms": {"p50": round(float(np.percentile(latency, 50)), 1),
                       "p95": round(float(np.percentile(latency, 95)), 1)},
        "cases": rows,
    }


def run_cases(db, settings, cases: list[dict], users: dict, dataset: dict, transport=None) -> dict:
    team_ids = {t.name: t.id for t in db.scalars(select(Team))}
    roles = {r.key: frozenset(p.key for p in r.permissions) for r in db.scalars(select(Role))}
    files = {d["key"]: d for d in documents.load()}
    scenarios = {s["id"]: s["key"] for s in dataset["scenario_families"]}
    team_names = {t["id"]: t["name"] for t in dataset["teams"]}
    incidents = {i["number"]: {"team": team_names[i["team_id"]], "status": i["status"],
                               "scenario": scenarios[i["scenario_id"]]} for i in dataset["incidents"]}
    rows: dict[str, list[dict]] = {m: [] for m in search.METHODS}
    for case in cases:
        user = users[case["user"]]
        principal = Principal(
            user=SimpleNamespace(id=0), session_id="", role=user["role"], permissions=roles[user["role"]],
            team_ids=frozenset(team_ids[name] for name in user["teams"]),
        )
        results = service.retrieve(SqlRepository(db, principal), settings, case["query"], corpus=case["corpus"],
                                   methods=search.METHODS, k=DEPTH, transport=transport)
        for result in results:
            unauthorized = superseded = 0
            found = []
            for r in result["results"]:
                kind = r["kind"]
                item = files[r["id"]] if kind == "document" else incidents[r["id"]]
                unauthorized += not permitted(user, kind, item)
                superseded += kind == "document" and item["status"] == "superseded"
                found.append(r["id"] if kind == "document" else item["scenario"])
            rows[result["method"]].append({
                "id": case["id"], "type": case["type"], "corpus": case["corpus"], "user": case["user"],
                "returned": len(found), "top": [r["id"] for r in result["results"][:5]],
                "scores": score(case, found), "unauthorized": unauthorized, "superseded": superseded,
                "outcome": result["outcome"], "error": result["error"], "latency_ms": result["latency_ms"],
            })
    return {method: summarise(method_rows) for method, method_rows in rows.items()}


def build_database(path: Path, settings, dataset: dict, transport=None):
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "head")
    engine = make_engine(url)
    load(engine, dataset, DEFAULT_SEED)
    sessions = sessionmaker(engine)
    with sessions.begin() as db:
        info = index.build(db, settings, transport=transport)
    return engine, sessions, info


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate retrieval")
    parser.add_argument("--output", type=Path, default=RESULTS_PATH)
    args = parser.parse_args()
    settings = get_settings()
    content, digest = SUITE_PATH.read_bytes(), load_suite(SUITE_PATH)[1]
    suite = json.loads(content)
    dataset = generate(DEFAULT_SEED)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        engine, sessions, info = build_database(Path(folder) / "eval.db", settings, dataset)
        if info["error"]:
            raise SystemExit(f"The embedding model is not available ({info['error']}).")
        with sessions() as db:
            results = run_cases(db, settings, suite["cases"], suite["users"], dataset)
        engine.dispose()
    output = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "environment": {"machine": platform.machine(), "python": platform.python_version()},
        "suite": {"version": suite["version"], "sha256": digest, "cases": len(suite["cases"])},
        "index": {k: info[k] for k in ("index_version", "embed_model", "model_version", "dimension",
                                        "documents", "chunks", "texts")},
        "parameters": {"min_similarity": search.MIN_SIMILARITY, "rrf_k": search.RRF_K, "depth": DEPTH},
        "results": results,
    }
    args.output.write_bytes((json.dumps(output, indent=1) + "\n").encode())
    for method, r in results.items():
        d, i = r["documents"], r["incidents"]
        print(f"{method:8} documents R@1 {d['recall@1']} R@5 {d['recall@5']} P@5 {d['precision@5']} MRR {d['reciprocal_rank']}"
              f" | incidents R@5 {i['recall@5']} P@5 {i['precision@5']} MRR {i['reciprocal_rank']}")
        print(f"{'':8} unknown empty {r['unknown_returned_nothing']}/{r['unknown_cases']} unauthorized "
              f"{r['unauthorized_results']} superseded {r['superseded_results']} errors {r['errors']} "
              f"latency {r['latency_ms']}")
    print(f"Written to {args.output}")


if __name__ == "__main__":
    main()
