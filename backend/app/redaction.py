"""Heuristic detection and redaction of credentials and personal data.

Pattern matching only. It will miss secrets with no recognisable shape, personal
names, postal addresses and much else: it reduces exposure, it does not prevent
data loss. Matches are never logged, only counted by type.
"""

import re
from dataclasses import dataclass, field

VERSION = "1"

_SECRET_WORD = r"(?:password|passwd|pwd|passphrase)"
_KEY_WORD = r"(?:api[_ -]?key|client[_ -]?secret|secret[_ -]?key|secret|access[_ -]?token|refresh[_ -]?token|auth[_ -]?token|token)"


def _group(match: re.Match, label: str) -> str:
    """Replace only the captured secret, keeping the words around it."""
    start, end = match.span("value")
    return match.string[match.start() : start] + f"[REDACTED:{label}]" + match.string[end : match.end()]


_PATTERNS = [
    ("PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)),
    ("CONNECTION_STRING", re.compile(r"\b[a-z][a-z0-9+.\-]{1,20}://[^\s/:@'\"]*:[^\s/'\"]+@[^\s'\"<>]+", re.I)),
    ("ACCESS_TOKEN", re.compile(r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]+")),
    ("ACCESS_TOKEN", re.compile(r"\bBearer\s+(?P<value>[A-Za-z0-9._~+/=-]{16,})", re.I)),
    ("ACCESS_TOKEN", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{20,}|xox[abprs]-[A-Za-z0-9-]{10,})")),
    ("API_KEY", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,})")),
    ("PASSWORD", re.compile(rf"\b\w*{_SECRET_WORD}\b[\"']?\s*[:=]\s*[\"']?(?P<value>(?!\[REDACTED)[^\s\"';,]{{3,}})", re.I)),
    # "password is Winter2026!": only values with a digit or symbol, so "password is wrong" stays.
    ("PASSWORD", re.compile(rf"\b{_SECRET_WORD}\s+(?:is|was)\s+[\"']?(?P<value>(?=[^\s\"']*[0-9!@#$%^&*])[^\s\"';,]{{4,}}?)(?=[.,;:]?(?:\s|[\"']|$))", re.I)),
    ("API_KEY", re.compile(rf"\b\w*{_KEY_WORD}\b[\"']?\s*[:=]\s*[\"']?(?P<value>(?!\[REDACTED)[^\s\"';,]{{6,}})", re.I)),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("PHONE", re.compile(r"(?<![\w.+-])(?:\+\d{8,15}|0\d{9,10})(?![\w-]|\.\d)")),
    ("PHONE", re.compile(r"(?<![\w.:+-])(?:\+\d{1,3}[ -])?(?:\(\d{2,5}\)[ -]?)?\d{2,5}(?:[ -]\d{2,6}){1,4}(?![\w:-]|\.\d)")),
]
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")


@dataclass
class Redaction:
    text: str
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def redact(text: str) -> Redaction:
    counts: dict[str, int] = {}
    for label, pattern in _PATTERNS:

        def replace(match, label=label):
            found = match.group(0)
            # A phone number has at least nine digits, and is not a date.
            if label == "PHONE" and (sum(c.isdigit() for c in found) < 9 or _DATE.match(found)):
                return found
            counts[label] = counts.get(label, 0) + 1
            return _group(match, label) if "value" in match.re.groupindex else f"[REDACTED:{label}]"

        text = pattern.sub(replace, text)
    return Redaction(text, counts)


def clean(text: str) -> str:
    return redact(text).text


def must_reject(text: str) -> bool:
    """A private key in a question means the wrong thing was pasted: refuse, do not edit."""
    return bool(_PATTERNS[0][1].search(text))
