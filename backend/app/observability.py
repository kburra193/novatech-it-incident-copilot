"""Request and correlation IDs with JSON logs (see docs/10-agentops-integration-design.md)."""

import json
import logging
import re
import sys
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime

from app import __version__, redaction

CONTRACT_VERSION = "1.0.0"
SERVICE_NAME = "novatech-operations-api"
REQUEST_HEADER = "X-Request-ID"
CORRELATION_HEADER = "X-Correlation-ID"
_SAFE_ID = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")

_RECORD_ID = re.compile(r"(INC-SIM-\d+)|(KB-\d+(?:@[\d.]+)?)", re.IGNORECASE)

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
correlation_id_var: ContextVar[str | None] = ContextVar("correlation_id", default=None)


def clean_id(value: str | None) -> str | None:
    """Accept a caller's ID only if it cannot forge log content."""
    return value if value and _SAFE_ID.match(value) else None


def safe_path(path: str) -> str:
    """Logs may leave the machine, so incident numbers and document keys are masked."""
    return _RECORD_ID.sub(lambda m: "{incident}" if m.group(1) else "{document}", path)


_STRUCTURAL = re.compile(r"(^timestamp$|\.id$|_hash$|version$|_ids$)")


def scrub(value):
    """Every free-text value is redacted before it is written."""
    if isinstance(value, str):
        return redaction.clean(value)
    if isinstance(value, dict):
        return {k: v if _STRUCTURAL.search(str(k)) else scrub(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [scrub(v) for v in value]
    return value


def new_id() -> str:
    return uuid.uuid4().hex


class JsonFormatter(logging.Formatter):
    def __init__(self, environment: str):
        super().__init__()
        self.environment = environment

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
            "service.name": SERVICE_NAME,
            "service.version": __version__,
            "deployment.environment.name": self.environment,
            "novatech.contract.version": CONTRACT_VERSION,
            "novatech.request.id": request_id_var.get(),
            "novatech.correlation.id": correlation_id_var.get(),
            **getattr(record, "fields", {}),
        }
        if record.exc_info:
            entry["error.type"] = record.exc_info[0].__name__
            entry["error.stack"] = self.formatException(record.exc_info)
        return json.dumps(scrub(entry))


def configure_logging(level: str, environment: str) -> logging.Logger:
    logger = logging.getLogger("novatech")
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(environment))
    logger.handlers = [handler]
    logger.setLevel(level.upper())
    logger.propagate = False
    return logger
