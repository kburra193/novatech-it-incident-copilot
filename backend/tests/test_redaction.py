"""Synthetic fixtures only: none of these values is real or usable."""

import base64
import json
import logging

import pytest

from app import observability as obs
from app import redaction
from app.generator import DEFAULT_SEED, generate
from app.knowledge import documents
from app.ml.evaluate import SUITE_PATH


def _join(*parts: str) -> str:
    """Secret-shaped values are assembled when the tests run, so no scanner finds one in this file."""
    return "".join(parts)


def _part(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


_CLAIMS = _part(b'{"sub":"canary"}')
JWT = ".".join([_part(b'{"alg":"HS256"}'), _CLAIMS, _part(b"signature")])
SK = _join("sk-", "canary", "0" * 18)
AWS = _join("AKIA", "CANARY", "0" * 10)
BEARER = _join("abcdef", "CANARY", "1234567890")
GITHUB = _join("ghp", "_canary", "0" * 20)
MARKER = "PRIVATE KEY"
KEY = f"-----BEGIN RSA {MARKER}-----\nMIIFAKEFAKEFAKE\n-----END RSA {MARKER}-----"
SECRETS = [
    ("PASSWORD", "the password is Winter2026!x today", "Winter2026!x"),
    ("PASSWORD", "password: Zx9!canary-Backup", "Zx9!canary-Backup"),
    ("PASSWORD", "DB_PASSWORD=hunter2canary", "hunter2canary"),
    ("API_KEY", _join("api_", "key=", "canary", "0" * 16), _join("canary", "0" * 16)),
    ("API_KEY", f"use {SK} here", SK),
    ("API_KEY", f"key {AWS} leaked", AWS),
    ("API_KEY", _join("client_", 'secret: "', "s3cr3t-canary-value", '"'), "s3cr3t-canary-value"),
    ("ACCESS_TOKEN", f"Authorization: Bearer {BEARER}", BEARER),
    ("ACCESS_TOKEN", JWT, _CLAIMS),
    ("ACCESS_TOKEN", GITHUB, GITHUB),
    ("EMAIL", "mail canary.user@example.com now", "canary.user@example.com"),
    ("PHONE", "call +44 7700 900123.", "7700 900123"),
    ("PHONE", "call 07700900123", "07700900123"),
    ("PHONE", "call (020) 7946 0958", "7946 0958"),
    ("CONNECTION_STRING", _join("postgresql:", "//svc:", "CanaryDb77", "@db.example.invalid/ledger"), "CanaryDb77"),
    ("PRIVATE_KEY", KEY, "MIIFAKEFAKEFAKE"),
]


@pytest.mark.parametrize("kind, text, secret", SECRETS)
def test_detects_and_removes(kind, text, secret):
    result = redaction.redact(text)
    assert secret not in result.text and result.counts.get(kind), (result.text, result.counts)
    assert redaction.redact(result.text).total == 0  # stable


@pytest.mark.parametrize("text", [
    "The password is wrong and the user is locked out.", "Reset the password through self-service.",
    "INC-SIM-000123 opened 2026-12-27 11:30:00, version 2.1", "Gateway 10.20.30.40 and 192.168.100.200 time out",
    "P1 response 15 minutes and resolution 4 hours.", "request 9970548d6e724b95842f25ef773d3e48",
    "The token expired and a new certificate is needed.", "https://intranet.example.com/help",
])
def test_leaves_ordinary_it_text_alone(text):
    assert redaction.redact(text).text == text


def test_private_keys_are_refused():
    assert redaction.must_reject(KEY) and not redaction.must_reject("my private key stopped working")


def test_the_synthetic_corpus_has_no_false_positives():
    """Documents, incidents and the classification suite are unchanged, so earlier results still apply."""
    texts = [d["body"] for d in documents.load()]
    dataset = generate(DEFAULT_SEED)
    texts += [f"{i['title']} {i['description']} {i['root_cause']} {i['resolution_notes']}" for i in dataset["incidents"]]
    texts += [c["text"] for c in json.loads(SUITE_PATH.read_bytes())["cases"]]
    assert [t for t in texts if redaction.redact(t).total] == []


def test_log_lines_are_scrubbed():
    record = logging.LogRecord("novatech", logging.ERROR, "", 0, "failed for canary.user@example.com", None, None)
    record.fields = {"error.type": "password=hunter2canary", "nested": ["call +447700900123"],
                     "novatech.request.id": "0" * 32}
    line = obs.JsonFormatter("test").format(record)
    assert "canary" not in line and "7700900123" not in line and "0" * 32 in line
