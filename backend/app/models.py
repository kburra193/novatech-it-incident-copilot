from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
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
