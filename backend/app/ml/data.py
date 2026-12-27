"""Classification inputs, leakage-safe split and data profile.

The only model input is the text available when a ticket arrives. Root cause,
resolution notes, assignments and scenario identifiers are never inputs; the
scenario identifier is used solely to keep each text template in one split.
"""

import random
import re

import pandas as pd

from app import catalog
from app.generator import DEFAULT_SEED, generate

CATEGORY_KEYS = [key for key, _ in catalog.CATEGORIES]
CATEGORY_NAMES = dict(catalog.CATEGORIES)
SPLIT_SEED = 2026
FAMILIES_PER_CATEGORY = {"train": 6, "validation": 2, "test": 2}
_OFFICE = re.compile(r"\s*Reported from the [A-Za-z ]+ office\.\s*$")
_SERVICES = sorted(catalog.SERVICES, key=lambda s: -len(s[1]))  # longest names first
_SERVICE_PATTERNS = [(s, re.compile(rf"(?<!\w){re.escape(s[1])}(?!\w)", re.IGNORECASE)) for s in _SERVICES]


def clean_text(text: str) -> str:
    """Drop the generator's office sentence, which carries no signal about the fault."""
    return _OFFICE.sub("", text).strip()


def services_in(text: str) -> list[tuple]:
    """Catalog entries named in the text: (key, name, kind, tier, category, team)."""
    return [service for service, pattern in _SERVICE_PATTERNS if pattern.search(text)]


def mask_services(text: str) -> str:
    """Hide service names, to measure what a model learns beyond a name lookup."""
    for _, pattern in _SERVICE_PATTERNS:
        text = pattern.sub("the system", text)
    return text


def incidents_frame(dataset: dict | None = None) -> pd.DataFrame:
    dataset = dataset or generate(DEFAULT_SEED)
    frame = pd.DataFrame(dataset["incidents"])
    keys = {c["id"]: c["key"] for c in dataset["categories"]}
    return pd.DataFrame(
        {
            "incident_id": frame["id"],
            "text": frame["description"].map(clean_text),
            "title": frame["title"],
            "description": frame["description"],
            "label": frame["category_id"].map(keys),
            "family": frame["scenario_id"],
        }
    )


def family_splits(frame: pd.DataFrame, seed: int = SPLIT_SEED) -> dict[int, str]:
    """Assign whole template families to splits, stratified by category."""
    rng = random.Random(seed)
    assignment: dict[int, str] = {}
    for label in CATEGORY_KEYS:
        families = sorted(int(f) for f in frame.loc[frame["label"] == label, "family"].unique())
        rng.shuffle(families)
        start = 0
        for split, share in FAMILIES_PER_CATEGORY.items():
            count = round(len(families) * share / sum(FAMILIES_PER_CATEGORY.values()))
            for family in families[start : start + count]:
                assignment[family] = split
            start += count
        for family in families[start:]:
            assignment[family] = "train"
    return assignment


def samples(frame: pd.DataFrame | None = None) -> dict[str, pd.DataFrame]:
    """Unique texts per split. Repeated rows would only re-weight the same templates."""
    frame = incidents_frame() if frame is None else frame
    split = frame["family"].map(family_splits(frame))
    return {
        name: frame[split == name].drop_duplicates("text").sort_values("text").reset_index(drop=True)
        for name in FAMILIES_PER_CATEGORY
    }


def profile(frame: pd.DataFrame | None = None) -> dict:
    frame = incidents_frame() if frame is None else frame
    counts = frame["label"].value_counts()
    templates = frame["text"].map(mask_services)
    split = frame["family"].map(family_splits(frame))
    return {
        "rows": len(frame),
        "category_counts": {k: int(counts.get(k, 0)) for k in CATEGORY_KEYS},
        "imbalance_ratio": round(float(counts.max() / counts.min()), 2),
        "missing_values": {c: int(frame[c].isna().sum()) for c in ("title", "description", "label")},
        "duplicate_descriptions": int(frame["description"].duplicated().sum()),
        "unique_descriptions": int(frame["description"].nunique()),
        "unique_titles": int(frame["title"].nunique()),
        "template_families": int(frame["family"].nunique()),
        "unique_masked_templates": int(templates.nunique()),
        "median_rows_per_family": float(frame.groupby("family").size().median()),
        "split": {
            name: {
                "families": int(frame.loc[split == name, "family"].nunique()),
                "rows": int((split == name).sum()),
                "unique_texts": int(frame.loc[split == name, "text"].nunique()),
            }
            for name in FAMILIES_PER_CATEGORY
        },
    }
