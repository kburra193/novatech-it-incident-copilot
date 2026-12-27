"""Security audit records. Never pass passwords, tokens or secrets to this module."""

import json
import logging

from fastapi import Request

from app import observability as obs, security
from app.models import AuditEvent, User

logger = logging.getLogger("novatech")


def record(
    request: Request | None,
    event_type: str,
    outcome: str,
    *,
    sessions=None,
    actor: User | None = None,
    actor_label: str | None = None,
    subject_hash: str | None = None,
    target: str | None = None,
    reason: str | None = None,
    detail: dict | None = None,
) -> None:
    """Write in its own transaction so the record survives a rejected request."""
    sessions = sessions or request.app.state.sessions
    event = AuditEvent(
        occurred_at=security.now(),
        event_type=event_type,
        outcome=outcome,
        reason=reason,
        actor_user_id=actor.id if actor else None,
        actor_label=actor_label or (actor.username if actor else "anonymous"),
        subject_hash=subject_hash,
        target=target[:200] if target else None,
        detail=json.dumps(detail, sort_keys=True) if detail else None,
        request_id=obs.request_id_var.get(),
        correlation_id=obs.correlation_id_var.get(),
    )
    with sessions.begin() as db:
        db.add(event)
    # Logs may leave the machine later, so they carry a pseudonym, never a username.
    fields = {"event.name": event_type, "event.outcome": outcome, "event.reason": reason}
    if actor and request is not None:
        fields["novatech.user.id_hash"] = security.keyed_hash(request.app.state.settings, f"user:{actor.id}")
    logger.info("security event", extra={"fields": fields})
