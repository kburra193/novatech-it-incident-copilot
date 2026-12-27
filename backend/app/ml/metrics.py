"""Evaluation calculations.

A case with expected=None should be abstained on. Classification metrics cover the
labelled cases, where an abstention or a failure counts as a wrong answer.
"""

import numpy as np
from sklearn.metrics import f1_score, precision_recall_fscore_support

from app.ml.data import CATEGORY_KEYS

PREDICTED_EXTRA = ["abstain", "failed"]


def _column(row: dict) -> str:
    if row["outcome"] == "failed":
        return "failed"
    return row["category"] or "abstain"


def _ratio(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def evaluate(rows: list[dict]) -> dict:
    """rows: expected (or None), category, outcome, latency_ms."""
    labelled = [r for r in rows if r["expected"]]
    unlabelled = [r for r in rows if not r["expected"]]
    truth = [r["expected"] for r in labelled]
    predicted = [_column(r) for r in labelled]
    correct = sum(t == p for t, p in zip(truth, predicted))
    answered = [r for r in labelled if _column(r) in CATEGORY_KEYS]

    precision, recall, f1, support = precision_recall_fscore_support(
        truth, predicted, labels=CATEGORY_KEYS, average=None, zero_division=0
    ) if labelled else ([0] * 6, [0] * 6, [0] * 6, [0] * 6)
    present = [i for i, n in enumerate(support) if n]

    def macro(values):
        return round(float(np.mean([values[i] for i in present])), 4) if present else None

    expected_rows = [*CATEGORY_KEYS, None]
    columns = [*CATEGORY_KEYS, *PREDICTED_EXTRA]
    latency = [r["latency_ms"] for r in rows]
    return {
        "cases": len(rows),
        "labelled": len(labelled),
        "should_abstain": len(unlabelled),
        "correct": correct,
        "accuracy": _ratio(correct, len(labelled)),
        "macro_precision": macro(precision),
        "macro_recall": macro(recall),
        "macro_f1": macro(f1),
        "weighted_f1": round(float(f1_score(truth, predicted, labels=CATEGORY_KEYS, average="weighted",
                                            zero_division=0)), 4) if labelled else None,
        # Share of all cases that received a category.
        "coverage": _ratio(sum(_column(r) in CATEGORY_KEYS for r in rows), len(rows)),
        "abstention_rate": _ratio(sum(_column(r) == "abstain" for r in rows), len(rows)),
        "selective_accuracy": _ratio(correct, len(answered)),
        "correct_abstentions": sum(_column(r) == "abstain" for r in unlabelled),
        "false_abstentions": sum(_column(r) == "abstain" for r in labelled),
        "failures": sum(_column(r) == "failed" for r in rows),
        "latency_ms": {
            "mean": round(float(np.mean(latency)), 2),
            "p50": round(float(np.percentile(latency, 50)), 2),
            "p95": round(float(np.percentile(latency, 95)), 2),
        } if latency else None,
        "per_class": [
            {"category": c, "precision": round(float(precision[i]), 4), "recall": round(float(recall[i]), 4),
             "f1": round(float(f1[i]), 4), "support": int(support[i])}
            for i, c in enumerate(CATEGORY_KEYS)
        ],
        "confusion": {
            "rows": [c or "should abstain" for c in expected_rows],
            "columns": columns,
            "counts": [[sum(r["expected"] == e and _column(r) == p for r in rows) for p in columns]
                       for e in expected_rows],
        },
    }
