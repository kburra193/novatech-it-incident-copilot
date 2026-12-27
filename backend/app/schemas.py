from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Status = Literal["open", "assigned", "in_progress", "resolved", "closed"]
Priority = Literal["P1", "P2", "P3", "P4"]
SlaState = Literal["met", "breached", "pending"]


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int


class Ref(BaseModel):
    id: int
    name: str


class Compliance(BaseModel):
    met: int
    breached: int
    pending: int
    percent: float | None  # None when nothing has been decided yet


class DatasetMeta(BaseModel):
    synthetic: bool
    as_of: datetime
    seed: int
    generator_version: str
    incident_count: int


class Meta(BaseModel):
    dataset: DatasetMeta
    database_backend: str
    database_is_fallback: bool
    integration_mode: Literal["simulated"]
    categories: list[Ref]
    services: list[Ref]
    teams: list[Ref]


class Kpis(BaseModel):
    total_incidents: int
    open_incidents: int
    backlog: int
    resolved_incidents: int
    p1_p2_total: int
    p1_p2_active: int
    avg_elapsed_resolution_minutes: float | None
    median_elapsed_resolution_minutes: float | None
    avg_active_handling_minutes: float | None
    handling_recorded_count: int
    response_sla: Compliance
    resolution_sla: Compliance
    breached_incidents: int


class Count(BaseModel):
    key: str
    label: str
    count: int


class VolumePoint(BaseModel):
    week_start: str
    count: int
    days: int


class TeamCompliance(BaseModel):
    team_id: int
    team: str
    response: Compliance
    resolution: Compliance


class Workload(BaseModel):
    engineer_id: int
    name: str
    team: str
    level: str
    active: int
    resolved: int


class Dashboard(BaseModel):
    as_of: datetime
    kpis: Kpis
    volume_by_week: list[VolumePoint]
    by_priority: list[Count]
    by_category: list[Count]
    by_service: list[Count]
    by_status: list[Count]
    team_sla: list[TeamCompliance]
    engineer_workload: list[Workload] | None  # None when the role may not see it


class IncidentSummary(BaseModel):
    number: str
    title: str
    status: Status
    priority: Priority
    category: str
    service: str
    team: str
    assignee: str | None
    opened_at: datetime
    resolution_due_at: datetime
    resolved_at: datetime | None
    elapsed_resolution_minutes: int | None
    response_sla: SlaState
    resolution_sla: SlaState


class Event(BaseModel):
    event_type: str
    occurred_at: datetime
    actor: str | None
    note: str


class Related(BaseModel):
    number: str
    title: str
    status: Status
    relation: Literal["duplicate_of", "duplicated_by"]


class IncidentDetail(IncidentSummary):
    as_of: datetime
    description: str
    impact: str
    urgency: str
    initial_category: str
    service_id: int
    service_tier: int
    requester: str | None
    requester_department: str | None
    requester_office: str | None
    assigned_at: datetime | None
    first_responded_at: datetime | None
    closed_at: datetime | None
    response_due_at: datetime
    sla_calendar: str
    active_handling_minutes: int | None
    root_cause: str | None
    resolution_notes: str | None
    events: list[Event]
    related: list[Related]


class ServiceSummary(BaseModel):
    id: int
    name: str
    kind: str
    tier: int
    category: str
    team: str
    total_incidents: int | None  # None: outside the caller's team scope
    active_incidents: int | None
    resolution_sla: Compliance | None


class ServiceDetail(ServiceSummary):
    depends_on: list[Ref]
    used_by: list[Ref]


class PrioritySla(BaseModel):
    priority: Priority
    response_minutes: int
    resolution_minutes: int
    calendar: str
    response: Compliance
    resolution: Compliance


class MonthCompliance(BaseModel):
    month: str
    response: Compliance
    resolution: Compliance


class SlaReport(BaseModel):
    as_of: datetime
    response: Compliance
    resolution: Compliance
    by_priority: list[PrioritySla]
    by_team: list[TeamCompliance]
    by_month: list[MonthCompliance]
    active_breached: int


class TeamSummary(BaseModel):
    id: int
    name: str
    description: str
    engineers: int
    active_incidents: int
    unassigned_incidents: int
    total_incidents: int
    response_sla: Compliance
    resolution_sla: Compliance
