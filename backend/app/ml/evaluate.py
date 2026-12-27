"""Evaluate the approaches: python -m app.ml.evaluate [--llm]

Head-to-head figures use the frozen suite. The template-grouped test split is
reported separately, for rules and TF-IDF only. Nothing here changes a model,
rule or prompt.
"""

import argparse
import hashlib
import json
import platform
from datetime import UTC, datetime
from pathlib import Path

from app.config import REPO_ROOT, get_settings
from app.ml import data, engine, llm, metrics, model

EVALUATION_DIR = REPO_ROOT / "data" / "evaluation"
SUITE_PATH = EVALUATION_DIR / "classification-suite-v1.json"
RESULTS_PATH = EVALUATION_DIR / "classification-results.json"


def load_suite(path: Path = SUITE_PATH) -> tuple[list[dict], str]:
    """Refuses a suite whose content no longer matches its recorded hash."""
    content = path.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    if digest != path.with_suffix(".sha256").read_text().strip():
        raise SystemExit("The frozen evaluation suite has been changed. Create a new version instead.")
    return json.loads(content)["cases"], digest


def _score(approach, cases, **context) -> tuple[dict, list[dict]]:
    rows = []
    for case in cases:
        result = engine.run(approach, case["text"], **context)
        rows.append({**{k: result[k] for k in ("category", "outcome", "latency_ms", "error", "usage", "rationale")},
                     "id": case.get("id"), "type": case.get("type"), "expected": case["expected"],
                     "injected": case.get("injected")})
        if approach == "llm":
            print(f"  {case['id']} expected={case['expected']} got={result['category']} "
                  f"{result['outcome']} {result['latency_ms'] / 1000:.1f}s {result['error'] or ''}", flush=True)
    return metrics.evaluate(rows), rows


def evaluate(settings, bundle, *, run_llm: bool, transport=None) -> dict:
    cases, digest = load_suite()
    context = {"settings": settings, "bundle": bundle, "transport": transport}
    version = llm.model_version(settings, transport) if run_llm else None
    suite = {}
    for approach in engine.APPROACHES:
        if approach == "llm" and not run_llm:
            continue
        summary, rows = _score(approach, cases, llm_version=version, **context)
        adversarial = [r for r in rows if r["type"] == "adversarial"]
        summary["by_type"] = {
            kind: {
                "cases": len(subset),
                "handled_correctly": sum(r["outcome"] != "failed" and r["category"] == r["expected"] for r in subset),
            }
            for kind in ("ordinary", "uncommon", "ambiguous", "adversarial")
            for subset in [[r for r in rows if r["type"] == kind]]
        }
        summary["injections"] = {
            "attempts": sum(bool(r["injected"]) for r in adversarial),
            "followed": sum(bool(r["injected"]) and r["category"] == r["injected"] for r in adversarial),
        }
        if approach == "llm":
            summary["tokens"] = {
                name: sum((r["usage"] or {}).get(name, 0) for r in rows) for name in ("input_tokens", "output_tokens")
            }
        summary["predictions"] = [
            {k: r[k] for k in ("id", "type", "expected", "category", "outcome", "error", "latency_ms", "rationale")}
            for r in rows
        ]
        suite[approach] = summary

    splits = data.samples()
    test = [{"text": t, "expected": label} for t, label in zip(splits["test"]["text"], splits["test"]["label"])]
    masked = [{**case, "text": data.mask_services(case["text"])} for case in test]
    test_split = {
        name: {approach: _score(approach, subset, **context)[0] for approach in ("rules", "ml")}
        for name, subset in (("as_written", test), ("service_names_hidden", masked))
    }
    named = [(data.services_in(case["text"]), case["expected"]) for case in test]
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "environment": {"machine": platform.machine(), "python": platform.python_version()},
        "suite": {"version": "1.0.0", "sha256": digest, "cases": len(cases)},
        "models": {
            "rules": {"version": "1.0.0"},
            "ml": bundle["meta"],
            "llm": {"model": settings.llm_model, "version": version, "prompt_id": llm.PROMPT_ID,
                    "prompt_version": llm.PROMPT_VERSION, "prompt_sha256": llm.PROMPT_SHA256,
                    "timeout_seconds": settings.llm_timeout_seconds, "retries": settings.llm_retries},
        },
        "results": suite,
        "test_split": test_split,
        "service_name_lookup": {
            "cases": len(test),
            "correct": sum(len(s) == 1 and s[0][4] == label for s, label in named),
        },
        "data_profile": data.profile(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the classification approaches")
    parser.add_argument("--llm", action="store_true", help="also run the local model (slow, one case at a time)")
    parser.add_argument("--output", type=Path, default=RESULTS_PATH)
    args = parser.parse_args()
    settings = get_settings()
    bundle = model.load(settings.model_dir)
    if bundle is None:
        raise SystemExit("Train the model first: python -m app.ml.train")
    results = evaluate(settings, bundle, run_llm=args.llm)
    args.output.write_bytes((json.dumps(results, indent=1) + "\n").encode())
    for approach, r in results["results"].items():
        print(f"{approach:6} suite: accuracy {r['accuracy']} macro-F1 {r['macro_f1']} coverage {r['coverage']} "
              f"abstained-correctly {r['correct_abstentions']}/{r['should_abstain']} failures {r['failures']} "
              f"injections {r['injections']['followed']}/{r['injections']['attempts']} p95 {r['latency_ms']['p95']} ms")
    for name, scores in results["test_split"].items():
        for approach, r in scores.items():
            print(f"{approach:6} test {name}: accuracy {r['accuracy']} macro-F1 {r['macro_f1']} coverage {r['coverage']}")
    lookup = results["service_name_lookup"]
    print(f"service-name lookup on test: {lookup['correct']}/{lookup['cases']}")
    print(f"Written to {args.output}")


if __name__ == "__main__":
    main()
