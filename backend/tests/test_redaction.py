"""Synthetic fixtures only: none of these values is real or usable."""

import json
import logging

import pytest

from app import observability as obs
from app import redaction
from app.generator import DEFAULT_SEED, generate
from app.knowledge import documents
from app.ml.evaluate import SUITE_PATH

KEY = "-----BEGIN RSA PRIVATE KEY-----\nMIIFAKEFAKEFAKE\n-----END RSA PRIVATE KEY-----"
SECRETS = [
    ("PASSWORD", "the password is Winter2026!x today", "Winter2026!x"),
    ("PASSWORD", "password: Zx9!canary-Backup", "Zx9!canary-Backup"),
    ("PASSWORD", "DB_PASSWORD=hunter2canary", "hunter2canary"),
    ("API_KEY", "api_key=canary0000000000000000", "canary0000000000000000"),
    ("API_KEY", "use sk-canary000000000000000000 here", "sk-canary000000000000000000"),
    ("API_KEY", "key AKIACANARY0000000000 leaked", "AKIACANARY0000000000"),
    ("API_KEY", 'client_secret: "s3cr3t-canary-value"', "s3cr3t-canary-value"),
    ("ACCESS_TOKEN", "Authorization: Bearer abcdefCANARY1234567890", "abcdefCANARY1234567890"),
    ("ACCESS_TOKEN", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJjYW5hcnkifQ.c2lnbmF0dXJl", "eyJzdWIiOiJjYW5hcnkifQ"),
    ("ACCESS_TOKEN", "ghp_canary00000000000000000000", "ghp_canary00000000000000000000"),
    ("EMAIL", "mail canary.user@example.com now", "canary.user@example.com"),
    ("PHONE", "call +44 7700 900123.", "7700 900123"),
    ("PHONE", "call 07700900123", "07700900123"),
    ("PHONE", "call (020) 7946 0958", "7946 0958"),
    ("CONNECTION_STRING", "postgresql://svc:CanaryDb77@db.example.invalid/ledger", "CanaryDb77"),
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
