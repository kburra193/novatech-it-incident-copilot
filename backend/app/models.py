from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    MetaData,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.db import UTCDateTime
from app.sla import PRIORITY_MATRIX

STATUSES = ("open", "assigned", "in_progress", "resolved", "closed")
ACTIVE_STATUSES = ("open", "assigned", "in_progress")

NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


def _in(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


_MATRIX_SQL = " OR ".join(
    f"(impact = '{i}' AND urgency = '{u}' AND priority = '{p}')"
    for (i, u), p in PRIORITY_MATRIX.items()
)


class Office(Base):
    __tablename__ = "offices"
    id: Mapped[int] = mapped_column(primary_key=True)
    city: Mapped[str] = mapped_column(String(60), unique=True)


class Team(Base):
    __tablename__ = "teams"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    description: Mapped[str] = mapped_column(String(200))


class Employee(Base):
    __tablename__ = "employees"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_number: Mapped[str] = mapped_column(String(12), unique=True)
    full_name: Mapped[str] = mapped_column(String(80))
    email: Mapped[str] = mapped_column(String(120), unique=True)
    department: Mapped[str] = mapped_column(String(60))
    office_id: Mapped[int] = mapped_column(ForeignKey("offices.id"))
    office: Mapped[Office] = relationship()


class Engineer(Base):
    __tablename__ = "engineers"
    __table_args__ = (
        UniqueConstraint("id", "team_id"),
        CheckConstraint(_in("level", ("L1", "L2", "L3")), name="level"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), unique=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), index=True)
    level: Mapped[str] = mapped_column(String(2))
    employee: Mapped[Employee] = relationship()
    team: Mapped[Team] = relationship()


class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(60))


class Service(Base):
    __tablename__ = "services"
    __table_args__ = (
        CheckConstraint("tier IN (1, 2, 3)", name="tier"),
        CheckConstraint(_in("kind", ("service", "application")), name="kind"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20))
    tier: Mapped[int]
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    category: Mapped[Category] = relationship()
    team: Mapped[Team] = relationship()


class ServiceDependency(Base):
    __tablename__ = "service_dependencies"
    __table_args__ = (CheckConstraint("service_id <> depends_on_id", name="not_self"),)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"), primary_key=True)
    depends_on_id: Mapped[int] = mapped_column(ForeignKey("services.id"), primary_key=True)


class ScenarioFamily(Base):
    """Ground truth behind generated incidents; later used to split evaluation data."""

    __tablename__ = "scenario_families"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(60), unique=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))


class SlaPolicy(Base):
    __tablename__ = "sla_policies"
    priority: Mapped[str] = mapped_column(String(2), primary_key=True)
    response_minutes: Mapped[int]
    resolution_minutes: Mapped[int]
    calendar: Mapped[str] = mapped_column(String(10))


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        ForeignKeyConstraint(["assignee_id", "team_id"], ["engineers.id", "engineers.team_id"]),
        CheckConstraint(_in("status", STATUSES), name="status"),
        CheckConstraint(_MATRIX_SQL, name="priority_matrix"),
        CheckConstraint("(status = 'open') = (assignee_id IS NULL)", name="assignee_status"),
        CheckConstraint("(assignee_id IS NULL) = (assigned_at IS NULL)", name="assigned_at_present"),
        CheckConstraint(
            "(status IN ('open') AND first_responded_at IS NULL) OR status = 'assigned' "
            "OR (status IN ('in_progress', 'resolved', 'closed') AND first_responded_at IS NOT NULL)",
            name="response_status",
        ),
        CheckConstraint(
            "(status IN ('resolved', 'closed')) = (resolved_at IS NOT NULL)", name="resolved_status"
        ),
        CheckConstraint("(status = 'closed') = (closed_at IS NOT NULL)", name="closed_status"),
        CheckConstraint("assigned_at IS NULL OR assigned_at >= opened_at", name="assigned_order"),
        CheckConstraint(
            "first_responded_at IS NULL OR first_responded_at >= assigned_at", name="response_order"
        ),
        CheckConstraint(
            "resolved_at IS NULL OR resolved_at >= first_responded_at", name="resolved_order"
        ),
        CheckConstraint("closed_at IS NULL OR closed_at >= resolved_at", name="closed_order"),
        CheckConstraint(
            "(resolved_at IS NULL) = (elapsed_resolution_minutes IS NULL)", name="elapsed_present"
        ),
        CheckConstraint(
            "active_handling_minutes IS NULL OR (active_handling_minutes >= 0 "
            "AND active_handling_minutes <= elapsed_resolution_minutes)",
            name="handling_range",
        ),
        CheckConstraint("duplicate_of_id IS NULL OR duplicate_of_id <> id", name="not_own_duplicate"),
        Index("ix_incidents_status_priority", "status", "priority"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(16), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12))
    priority: Mapped[str] = mapped_column(String(2), ForeignKey("sla_policies.priority"))
    impact: Mapped[str] = mapped_column(String(6))
    urgency: Mapped[str] = mapped_column(String(6))
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), index=True)
    initial_category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"), index=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), index=True)
    assignee_id: Mapped[int | None] = mapped_column(index=True)
    requester_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    scenario_id: Mapped[int] = mapped_column(ForeignKey("scenario_families.id"))
    duplicate_of_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id"))
    opened_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    assigned_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    first_responded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    response_due_at: Mapped[datetime] = mapped_column(UTCDateTime)
    resolution_due_at: Mapped[datetime] = mapped_column(UTCDateTime)
    # Wall-clock minutes from opened to resolved, including waiting.
    elapsed_resolution_minutes: Mapped[int | None]
    # Minutes of hands-on engineer work. Synthetic; None means not recorded.
    active_handling_minutes: Mapped[int | None]
    root_cause: Mapped[str | None] = mapped_column(Text)
    resolution_notes: Mapped[str | None] = mapped_column(Text)


class IncidentEvent(Base):
    __tablename__ = "incident_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), index=True
    )
    event_type: Mapped[str] = mapped_column(String(20))
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime)
    actor_engineer_id: Mapped[int | None] = mapped_column(ForeignKey("engineers.id"))
    note: Mapped[str] = mapped_column(String(300))


class DatasetInfo(Base):
    __tablename__ = "dataset_info"
    id: Mapped[int] = mapped_column(primary_key=True)
    seed: Mapped[int]
    generator_version: Mapped[str] = mapped_column(String(20))
    as_of: Mapped[datetime] = mapped_column(UTCDateTime)
    incident_count: Mapped[int]
    checksum: Mapped[str] = mapped_column(String(64))


# --- identity, access and security audit (Phase 2A) --------------------------
# These tables are never touched by a dataset reload.


class Role(Base):
    __tablename__ = "roles"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(String(200))
    permissions: Mapped[list["Permission"]] = relationship(secondary="role_permissions", order_by="Permission.key")


class Permission(Base):
    __tablename__ = "permissions"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    description: Mapped[str] = mapped_column(String(200))


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), primary_key=True)
    permission_id: Mapped[int] = mapped_column(ForeignKey("permissions.id"), primary_key=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    full_name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(String(255))
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"))
    is_active: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    role: Mapped[Role] = relationship()


class UserTeam(Base):
    """Which support teams' incidents a user may see."""

    __tablename__ = "user_teams"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), primary_key=True)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)  # absolute limit
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    revoked_reason: Mapped[str | None] = mapped_column(String(40))


class RefreshToken(Base):
    """Only a hash is stored. Each token works once."""

    __tablename__ = "refresh_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("auth_sessions.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)  # idle limit
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class AuditEvent(Base):
    """Append-only by application convention: there is no update or delete path."""

    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint(_in("outcome", ("success", "failure", "denied")), name="outcome"),
        Index("ix_audit_events_type_time", "event_type", "occurred_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    event_type: Mapped[str] = mapped_column(String(40))
    outcome: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str | None] = mapped_column(String(60))
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    actor_label: Mapped[str] = mapped_column(String(60))
    subject_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    target: Mapped[str | None] = mapped_column(String(200))
    detail: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(String(128))
    correlation_id: Mapped[str | None] = mapped_column(String(128))


# --- classification (Phase 2B) -----------------------------------------------


class ClassificationRecord(Base):
    """History and telemetry of predictions. Ticket text is deliberately not stored.

    Never changes an incident; `incident_number` is not a foreign key so that a
    dataset reload is unaffected.
    """

    __tablename__ = "classification_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    incident_number: Mapped[str | None] = mapped_column(String(16))
    input_chars: Mapped[int]
    impact: Mapped[str | None] = mapped_column(String(6))
    urgency: Mapped[str | None] = mapped_column(String(6))
    priority: Mapped[str | None] = mapped_column(String(2))
    needs_review: Mapped[bool]
    results: Mapped[str] = mapped_column(Text)  # JSON
    request_id: Mapped[str | None] = mapped_column(String(128))
    correlation_id: Mapped[str | None] = mapped_column(String(128))


# --- knowledge base and retrieval index (Phase 2C) ----------------------------
# Built by `python -m app.knowledge.index`. No foreign keys to dataset tables,
# so that a dataset reload does not affect them.


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        CheckConstraint(_in("access", ("internal", "team", "restricted")), name="access"),
        CheckConstraint(_in("status", ("current", "superseded")), name="status"),
        UniqueConstraint("document_id", "version"),
    )
    key: Mapped[str] = mapped_column(String(30), primary_key=True)  # id@version
    document_id: Mapped[str] = mapped_column(String(16))
    version: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(60))
    service: Mapped[str] = mapped_column(String(80))
    team: Mapped[str] = mapped_column(String(60))
    access: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10))
    effective_date: Mapped[date] = mapped_column(Date)
    last_reviewed: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text)


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    document_key: Mapped[str] = mapped_column(
        ForeignKey("knowledge_documents.key", ondelete="CASCADE"), primary_key=True
    )
    ordinal: Mapped[int] = mapped_column(primary_key=True)
    heading: Mapped[str] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(Text)
    text_sha256: Mapped[str] = mapped_column(String(64))


class TextEmbedding(Base):
    """A unit vector as float32 bytes. PostgreSQL would use a pgvector column."""

    __tablename__ = "text_embeddings"
    model_version: Mapped[str] = mapped_column(String(20), primary_key=True)
    text_sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    vector: Mapped[bytes] = mapped_column(LargeBinary)


class KnowledgeIndex(Base):
    __tablename__ = "knowledge_index"
    id: Mapped[int] = mapped_column(primary_key=True)
    index_version: Mapped[str] = mapped_column(String(20))
    embed_model: Mapped[str] = mapped_column(String(60))
    model_version: Mapped[str | None] = mapped_column(String(20))
    dimension: Mapped[int | None]
    documents: Mapped[int]
    chunks: Mapped[int]
    built_at: Mapped[datetime] = mapped_column(UTCDateTime)


class CopilotRun(Base):
    """A copilot answer, for the asker's history. The question and answer are stored redacted."""

    __tablename__ = "copilot_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    incident_number: Mapped[str | None] = mapped_column(String(16))
    mode: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(30))
    question: Mapped[str] = mapped_column(Text)
    response: Mapped[str] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(String(128))
    correlation_id: Mapped[str | None] = mapped_column(String(128))


class IntakeIncident(Base):
    """A manually reported ticket. Kept apart from the generated history, so metrics are unaffected."""

    __tablename__ = "intake_incidents"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    service_id: Mapped[int | None] = mapped_column(ForeignKey("services.id"))
    team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"), index=True)
    impact: Mapped[str | None] = mapped_column(String(6))
    urgency: Mapped[str | None] = mapped_column(String(6))
    redactions: Mapped[int] = mapped_column(default=0)

    @property
    def number(self) -> str:
        return f"INT-{self.id:06d}"


class WorkflowRun(Base):
    """One pass through the investigation graph, saved after every node."""

    __tablename__ = "workflow_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    intake_id: Mapped[int] = mapped_column(ForeignKey("intake_incidents.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(30))
    state: Mapped[str] = mapped_column(Text)
    trace: Mapped[str] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(String(128))
    correlation_id: Mapped[str | None] = mapped_column(String(128))
