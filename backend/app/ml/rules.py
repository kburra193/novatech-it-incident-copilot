"""Deterministic keyword rules.

The lexicon is general IT support vocabulary. Its author had seen the generator's
templates and the frozen suite, so its scores are not a blind test; see
docs/06-evaluation-strategy.md. It was not revised after evaluation.
"""

import re

from app.ml.data import CATEGORY_KEYS, services_in

RULES_VERSION = "1.0.0"
SERVICE_WEIGHT = 3  # a named catalog service outweighs individual words

LEXICON = {
    "access": ["password", "sign in", "sign-in", "log in", "login", "log on", "locked", "account", "permission",
               "authenticat", "verification", "licence", "license", "token", "new starter", "new joiner"],
    "network": ["wi-fi", "wifi", "network", "vpn", "internet", "ip address", "dns", "resolve", "firewall",
                "packet", "disconnect", "proxy", "switch", "cable", "link"],
    "application": ["save", "button", "page", "screen", "app", "upload", "release", "feature", "record",
                    "error", "slow", "dashboard", "pipeline"],
    "endpoint": ["laptop", "computer", "device", "monitor", "docking", "dock", "printer", "print", "battery",
                 "boot", "restart", "driver", "antivirus", "machine", "mobile", "phone"],
    "database": ["database", "query", "queries", "deadlock", "backup", "replica", "index", "transaction",
                 "warehouse", "storage", "rows"],
    "integration": ["api", "gateway", "message", "queue", "partner", "file transfer", "feed", "webhook",
                    "handshake", "payload", "throttl", "dead letter"],
}
_PATTERNS = {
    category: [(term, re.compile(rf"(?<!\w){re.escape(term)}", re.IGNORECASE)) for term in terms]
    for category, terms in LEXICON.items()
}


def classify(text: str) -> dict:
    matches = {c: [term for term, pattern in _PATTERNS[c] if pattern.search(text)] for c in CATEGORY_KEYS}
    services = services_in(text)
    scores = {c: len(matches[c]) for c in CATEGORY_KEYS}
    for _, name, _, _, category, _ in services:
        scores[category] += SERVICE_WEIGHT
        matches[category] = [f"service: {name}", *matches[category]]
    best = max(scores.values())
    top = [c for c, score in scores.items() if score == best]
    if best == 0:
        return {"category": None, "rationale": "No rule matched.", "matches": []}
    if len(top) > 1:
        return {"category": None, "rationale": f"Rules tie between {', '.join(top)}.",
                "matches": sorted({m for c in top for m in matches[c]})}
    return {"category": top[0], "rationale": f"Matched: {', '.join(matches[top[0]])}.", "matches": matches[top[0]]}
