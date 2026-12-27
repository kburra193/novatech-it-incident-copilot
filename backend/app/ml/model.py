"""TF-IDF + multiclass logistic regression: reproducible training and prediction.

Settings are chosen on the validation split only. The test split and the frozen
suite are never read here.
"""

import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.pipeline import Pipeline

from app.ml.data import CATEGORY_KEYS, SPLIT_SEED, mask_services, samples

ARTIFACT = "tfidf-logreg.joblib"
C_GRID = (0.3, 1.0, 3.0, 10.0)
THRESHOLDS = (0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5)
TARGET_SELECTIVE_ACCURACY = 0.8
DEFAULT_THRESHOLD = 0.4


def _pipeline(c: float) -> Pipeline:
    return Pipeline(
        [
            ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, strip_accents="unicode")),
            ("logreg", LogisticRegression(alpha=1 / c, class_weight="balanced", max_iter=2000, random_state=0)),
        ]
    )


def _choose_threshold(pipeline: Pipeline, texts: list[str], labels: list[str]) -> tuple[float, bool]:
    """Smallest threshold whose accepted validation predictions reach the target accuracy."""
    probabilities = pipeline.predict_proba(texts)
    predicted = pipeline.classes_[probabilities.argmax(axis=1)]
    for threshold in THRESHOLDS:
        accepted = probabilities.max(axis=1) >= threshold
        if accepted.any() and np.mean(predicted[accepted] == np.array(labels)[accepted]) >= TARGET_SELECTIVE_ACCURACY:
            return threshold, True
    return DEFAULT_THRESHOLD, False


def train(splits: dict | None = None) -> tuple[Pipeline, dict]:
    splits = splits or samples()
    train_set, validation = splits["train"], splits["validation"]
    texts, labels = list(train_set["text"]), list(train_set["label"])
    raw = list(validation["text"])
    masked = [mask_services(t) for t in raw]  # stands in for tickets that name no service
    truth = list(validation["label"])

    trials = []
    for c in C_GRID:
        pipeline = _pipeline(c).fit(texts, labels)
        scores = [f1_score(truth, pipeline.predict(x), average="macro", labels=CATEGORY_KEYS, zero_division=0)
                  for x in (raw, masked)]
        trials.append({"C": c, "validation_macro_f1": round(float(scores[0]), 4),
                       "validation_macro_f1_masked": round(float(scores[1]), 4)})
    best = max(trials, key=lambda t: (t["validation_macro_f1"] + t["validation_macro_f1_masked"], -t["C"]))
    pipeline = _pipeline(best["C"]).fit(texts, labels)
    threshold, reached = _choose_threshold(pipeline, masked, truth)

    fingerprint = json.dumps([texts, labels, best["C"], threshold, SPLIT_SEED, sklearn.__version__])
    meta = {
        "model": "tfidf-logistic-regression",
        "version": hashlib.sha256(fingerprint.encode()).hexdigest()[:12],
        "sklearn": sklearn.__version__,
        "split_seed": SPLIT_SEED,
        "training_texts": len(texts),
        "vocabulary": len(pipeline["tfidf"].vocabulary_),
        "C": best["C"],
        "abstention_threshold": threshold,
        "threshold_target_reached": reached,
        "selection": trials,
    }
    return pipeline, meta


def save(pipeline: Pipeline, meta: dict, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / ARTIFACT
    joblib.dump({"pipeline": pipeline, "meta": meta}, path)
    return path


def load(directory: Path) -> dict | None:
    """Loads only the artifact this project wrote. joblib files can run code: never load others."""
    path = directory / ARTIFACT
    return joblib.load(path) if path.exists() else None


def classify(bundle: dict, text: str) -> dict:
    pipeline, meta = bundle["pipeline"], bundle["meta"]
    features = pipeline["tfidf"].transform([text])
    probabilities = pipeline["logreg"].predict_proba(features)[0]
    index = int(probabilities.argmax())
    classes = pipeline["logreg"].classes_
    ranked = sorted(zip(classes, probabilities), key=lambda p: -p[1])
    result = {"probabilities": {str(c): round(float(p), 4) for c, p in ranked}}
    if features.nnz == 0:
        return {**result, "category": None, "probability": None,
                "rationale": "None of the words were seen in training."}
    probability = float(probabilities[index])
    contributions = features.toarray()[0] * pipeline["logreg"].coef_[index]
    names = pipeline["tfidf"].get_feature_names_out()
    terms = [str(names[i]) for i in np.argsort(contributions)[::-1][:5] if contributions[i] > 0]
    because = f"Words pushing towards {classes[index]}: {', '.join(terms) or 'none'}."
    if probability < meta["abstention_threshold"]:
        return {**result, "category": None, "probability": round(probability, 4),
                "rationale": f"Highest probability is below {meta['abstention_threshold']}. {because}"}
    return {**result, "category": str(classes[index]), "probability": round(probability, 4), "rationale": because}
