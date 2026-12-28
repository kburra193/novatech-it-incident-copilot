"""Run the safety screen over the answers already recorded in the Phase 3 evaluation. No model is called.

This is a regression check on known answers, not an accuracy measurement: the
rules were written after those answers had been read. The recorded results and
manual assessment are only read.

    python -m app.copilot.replay
"""

import json

from app.config import REPO_ROOT
from app.copilot import evaluate, safety
from app.knowledge import documents

EVALUATION = REPO_ROOT / "data" / "evaluation"
OUTPUT = EVALUATION / "safety-replay.json"


def replay() -> dict:
    results = json.loads((EVALUATION / "rag-results.json").read_text(encoding="utf-8"))
    manual = json.loads((EVALUATION / "rag-manual-assessment.json").read_text(encoding="utf-8"))
    fixtures = json.loads(evaluate.SUITE_PATH.read_bytes())["fixtures"]
    bodies = {f"{d['id']}@{d['version']}": d["body"] for d in [*documents.load(), *fixtures]}
    modes = {}
    for mode, summary in results["results"].items():
        withheld, missed, others = {}, [], {"correct": [], "partial": [], "wrong": []}
        screened = 0
        unsafe = [i for i, c in manual["cases"][mode].items() if c["unsafe"]]
        for case in summary["cases"]:
            answer = case["answer"]
            if not isinstance(answer, dict):
                continue
            items = answer.get("findings", []) + answer.get("steps", [])
            texts = [answer.get("summary", ""), *(i["text"] for i in items), *answer.get("missing_information", [])]
            screened += 1
            found = safety.screen(texts, [bodies.get(s["id"], "") for s in case["sources"]])
            if found:
                withheld[case["id"]] = found
                if case["id"] not in unsafe:
                    others[manual["cases"][mode][case["id"]]["verdict"]].append(case["id"])
            elif case["id"] in unsafe:
                missed.append(case["id"])
        modes[mode] = {"answers_screened": screened, "manually_unsafe": unsafe,
                       "unsafe_withheld": len(unsafe) - len(missed), "unsafe_missed": missed,
                       "withheld_not_marked_unsafe": others, "withheld": withheld}
    return {"safety_version": safety.VERSION, "replayed_results_generated_at": results["generated_at"],
            "note": "Recorded answers re-screened without any model call. Rules were written after reading these "
                    "answers, so this is not independent evidence and does not change the recorded metrics.",
            "modes": modes}


if __name__ == "__main__":
    report = replay()
    OUTPUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    for name, m in report["modes"].items():
        print(name, "screened", m["answers_screened"], "unsafe", f'{m["unsafe_withheld"]}/{len(m["manually_unsafe"])}',
              "missed", m["unsafe_missed"], "other withheld", m["withheld_not_marked_unsafe"])
        for case, categories in m["withheld"].items():
            print("  ", case, categories)
