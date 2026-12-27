"""Operational data API. Read-only; every data route needs a permission and is team scoped."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from sqlalchemy import String, case, cast, func, or_, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import audit, permissions, queries, schemas
from app.authz import Authenticated, Db, Principal, require
from app.models import (
    ACTIVE_STATUSES,
    Category,
    Employee,
    Engineer,
    Incident,
    IncidentEvent,
    Office,
    Service,
    ServiceDependency,
    SlaPolicy,
    Team,
)

router = APIRouter(prefix="/api/v1")

IncidentReader = Annotated[Principal, require(permissions.INCIDENTS_READ)]
DashboardReader = Annotated[Principal, require(permissions.DASHBOARD_READ)]
SlaReader = Annotated[Principal, require(permissions.SLA_READ)]
TeamReader = Annotated[Principal, require(permissions.TEAMS_READ)]
ServiceReader = Annotated[Principal, require(permissions.SERVICES_READ)]
EngineerReader = Annotated[Principal, require(permissions.ENGINEERS_READ)]

Order = Literal["asc", "desc"]
PageNumber = Annotated[int, Query(ge=1, le=10_000)]
PageSize = Annotated[int, Query(ge=1, le=100)]
Search = Annotated[str | None, Query(max_length=100)]
Id = Annotated[int | None, Query(ge=1)]


def _contains(column, term: str):
    escaped = term.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return func.lower(column).like(f"%{escaped}%", escape="\\")


def _total(db: Session, statement) -> int:
    return db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))


def _ordered(column, order: Order):
    return column.desc() if order == "desc" else column.asc()


@router.get("/health", tags=["health"])
def health() -> dict:
    """Liveness: the process is up. Does not touch the database."""
    return {"status": "ok"}


@router.get("/health/ready", tags=["health"])
def ready(request: Request) -> dict:
    """Readiness: database reachable, schema at the expected revision, data loaded."""
    checks = {"database": False, "schema": False, "data": False}
    try:
        with request.app.state.sessions() as db:
            db.execute(text("SELECT 1"))
            checks["database"] = True
            revision = db.scalar(text("SELECT version_num FROM alembic_version"))
            checks["schema"] = revision == request.app.state.schema_head
            checks["data"] = bool(db.scalar(select(func.count()).select_from(Incident)))
    except SQLAlchemyError:
        pass
    if not all(checks.values()):
        raise HTTPException(503, detail={"code": "not_ready", "checks": checks})
    return {"status": "ready", "checks": checks}


@router.get("/meta", response_model=schemas.Meta)
def meta(principal: Authenticated, db: Db):
    info = queries.dataset_info(db)
    backend = db.get_bind().dialect.name

    def refs(model, *conditions):
        rows = db.scalars(select(model).where(*conditions).order_by(model.name))
        return [{"id": r.id, "name": r.name} for r in rows]

    visible = db.scalar(select(func.count()).select_from(Incident).where(principal.incidents()))

    return {
        "dataset": {
            "synthetic": True, "as_of": info.as_of, "seed": info.seed,
            "generator_version": info.generator_version,
            "incident_count": visible if principal.can(permissions.INCIDENTS_READ) else 0,
        },
        "database_backend": backend,
        "database_is_fallback": backend == "sqlite",
        "integration_mode": "simulated",
        "categories": refs(Category),
        "services": refs(Service),
        "teams": refs(Team, principal.within(Team.id)),
    }


@router.get("/dashboard", response_model=schemas.Dashboard)
def dashboard(principal: DashboardReader, db: Db):
    return queries.dashboard(db, principal)


@router.get("/incidents", response_model=schemas.Page[schemas.IncidentSummary])
def list_incidents(
    principal: IncidentReader,
    db: Db,
    q: Search = None,
    status: Annotated[list[schemas.Status] | None, Query()] = None,
    priority: Annotated[list[schemas.Priority] | None, Query()] = None,
    category_id: Id = None,
    service_id: Id = None,
    team_id: Id = None,
    assignee_id: Id = None,
    opened_from: date | None = None,
    opened_to: date | None = None,
    sla: Literal["breached", "pending", "met"] | None = None,
    sort: Literal["opened_at", "number", "priority", "status", "resolution_due_at", "elapsed"] = "opened_at",
    order: Order = "desc",
    page: PageNumber = 1,
    page_size: PageSize = 25,
):
    if opened_from and opened_to and opened_from > opened_to:
        raise HTTPException(422, detail="opened_from must not be after opened_to")
    as_of = queries.dataset_info(db).as_of
    statement = queries.incident_select(principal, as_of)
    if q and q.strip():
        statement = statement.where(
            or_(_contains(Incident.number, q.strip()), _contains(Incident.title, q.strip()))
        )
    for column, value in (
        (Incident.category_id, category_id),
        (Incident.service_id, service_id),
        (Incident.team_id, team_id),
        (Incident.assignee_id, assignee_id),
    ):
        if value is not None:
            statement = statement.where(column == value)
    if status:
        statement = statement.where(Incident.status.in_(status))
    if priority:
        statement = statement.where(Incident.priority.in_(priority))
    if opened_from:
        statement = statement.where(Incident.opened_at >= datetime.combine(opened_from, time.min, UTC))
    if opened_to and opened_to < date.max:
        end = datetime.combine(opened_to + timedelta(days=1), time.min, UTC)
        statement = statement.where(Incident.opened_at < end)
    if sla:
        response = queries.response_state(as_of)
        resolution = queries.resolution_state(as_of)
        if sla == "breached":  # either clock missed
            statement = statement.where(or_(response == "breached", resolution == "breached"))
        elif sla == "met":  # both clocks met
            statement = statement.where(response == "met", resolution == "met")
        else:  # still running, nothing missed
            statement = statement.where(
                or_(response == "pending", resolution == "pending"),
                response != "breached",
                resolution != "breached",
            )
    total = _total(db, statement)
    columns = {
        "opened_at": Incident.opened_at,
        "number": Incident.number,
        "priority": Incident.priority,
        "status": case(
            {name: i for i, name in enumerate(("open", "assigned", "in_progress", "resolved", "closed"))},
            value=Incident.status,
        ),
        "resolution_due_at": Incident.resolution_due_at,
        "elapsed": Incident.elapsed_resolution_minutes,
    }
    primary = _ordered(columns[sort], order)
    if sort == "elapsed":  # unresolved incidents have no value; keep them last
        primary = primary.nulls_last()
    rows = db.execute(
        statement.order_by(primary, Incident.id.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return {
        "items": [queries.incident_summary(r) for r in rows],
        "total": total, "page": page, "page_size": page_size,
    }


@router.get("/incidents/{number}", response_model=schemas.IncidentDetail)
def get_incident(
    request: Request,
    principal: IncidentReader,
    db: Db,
    number: Annotated[str, Path(pattern=r"^INC-SIM-\d{6}$")],
):
    as_of = queries.dataset_info(db).as_of
    row = db.execute(queries.incident_select(principal, as_of).where(Incident.number == number)).first()
    if row is None:
        # Same answer whether the incident is missing or belongs to another team.
        if db.scalar(select(Incident.id).where(Incident.number == number)):
            audit.record(
                request, "access.denied", "denied", actor=principal.user,
                reason="outside_team_scope", target=f"incident:{number}",
            )
        raise HTTPException(404, detail=f"Incident {number} not found")
    incident = row.Incident
    requester, office = db.execute(
        select(Employee, Office.city)
        .join(Office, Office.id == Employee.office_id)
        .where(Employee.id == incident.requester_id)
    ).one()
    events = db.execute(
        select(IncidentEvent, Employee.full_name)
        .outerjoin(Engineer, Engineer.id == IncidentEvent.actor_engineer_id)
        .outerjoin(Employee, Employee.id == Engineer.employee_id)
        .where(IncidentEvent.incident_id == incident.id)
        .order_by(IncidentEvent.occurred_at, IncidentEvent.id)
    )
    related = db.scalars(
        select(Incident)
        .where(
            principal.incidents(),
            or_(Incident.id == incident.duplicate_of_id, Incident.duplicate_of_id == incident.id),
        )
        .order_by(Incident.id)
    )
    return {
        **queries.incident_summary(row),
        "as_of": as_of,
        "description": incident.description,
        "impact": incident.impact,
        "urgency": incident.urgency,
        "initial_category": db.get_one(Category, incident.initial_category_id).name,
        "service_id": incident.service_id,
        "service_tier": db.get_one(Service, incident.service_id).tier,
        **(
            {"requester": requester.full_name, "requester_department": requester.department, "requester_office": office}
            if principal.can(permissions.REQUESTER_READ)
            else {"requester": None, "requester_department": None, "requester_office": None}
        ),
        "assigned_at": incident.assigned_at,
        "first_responded_at": incident.first_responded_at,
        "closed_at": incident.closed_at,
        "response_due_at": incident.response_due_at,
        "sla_calendar": db.get_one(SlaPolicy, incident.priority).calendar,
        "active_handling_minutes": incident.active_handling_minutes,
        "root_cause": incident.root_cause,
        "resolution_notes": incident.resolution_notes,
        "events": [
            {"event_type": e.event_type, "occurred_at": e.occurred_at, "actor": name, "note": e.note}
            for e, name in events
        ],
        "related": [
            {
                "number": other.number, "title": other.title, "status": other.status,
                "relation": "duplicate_of" if other.id == incident.duplicate_of_id else "duplicated_by",
            }
            for other in related
        ],
    }


def _service_rows(db: Session, principal: Principal, services) -> list[dict]:
    as_of = queries.dataset_info(db).as_of
    mine = principal.incidents()
    totals = dict(
        db.execute(select(Incident.service_id, func.count()).where(mine).group_by(Incident.service_id)).all()
    )
    active = dict(
        db.execute(
            select(Incident.service_id, func.count())
            .where(mine, Incident.status.in_(ACTIVE_STATUSES))
            .group_by(Incident.service_id)
        ).all()
    )
    sla = queries.grouped_compliance(db, principal, queries.resolution_state(as_of), Incident.service_id)

    def figures(service) -> dict:
        # None means "not yours to see", which is different from zero.
        if not (principal.can(permissions.INCIDENTS_READ) and principal.sees_team(service.team_id)):
            return {"total_incidents": None, "active_incidents": None, "resolution_sla": None}
        return {
            "total_incidents": totals.get(service.id, 0),
            "active_incidents": active.get(service.id, 0),
            "resolution_sla": sla.get(service.id, queries.compliance({})),
        }

    return [
        {
            "id": s.id, "name": s.name, "kind": s.kind, "tier": s.tier,
            "category": s.category.name, "team": s.team.name, **figures(s),
        }
        for s in services
    ]


@router.get("/services", response_model=schemas.Page[schemas.ServiceSummary])
def list_services(
    principal: ServiceReader,
    db: Db,
    q: Search = None,
    tier: Annotated[int | None, Query(ge=1, le=3)] = None,
    kind: Literal["service", "application"] | None = None,
    team_id: Id = None,
    sort: Literal["name", "tier", "total_incidents", "active_incidents"] = "name",
    order: Order = "asc",
    page: PageNumber = 1,
    page_size: PageSize = 50,
):
    statement = select(Service)
    if q and q.strip():
        statement = statement.where(_contains(Service.name, q.strip()))
    if tier:
        statement = statement.where(Service.tier == tier)
    if kind:
        statement = statement.where(Service.kind == kind)
    if team_id:
        statement = statement.where(Service.team_id == team_id)
    rows = _service_rows(db, principal, db.scalars(statement.order_by(Service.name)).all())
    # The catalogue is small. Hidden figures sort as lowest, so order reveals nothing.
    rows.sort(key=lambda r: -1 if r[sort] is None else r[sort], reverse=order == "desc")
    start = (page - 1) * page_size
    return {"items": rows[start : start + page_size], "total": len(rows), "page": page, "page_size": page_size}


@router.get("/services/{service_id}", response_model=schemas.ServiceDetail)
def get_service(principal: ServiceReader, db: Db, service_id: Annotated[int, Path(ge=1)]):
    service = db.get(Service, service_id)
    if service is None:
        raise HTTPException(404, detail="Service not found")

    def linked(join_on, where):
        rows = db.execute(
            select(Service.id, Service.name).join(ServiceDependency, join_on).where(where).order_by(Service.name)
        )
        return [{"id": i, "name": n} for i, n in rows]

    return {
        **_service_rows(db, principal, [service])[0],
        "depends_on": linked(
            ServiceDependency.depends_on_id == Service.id, ServiceDependency.service_id == service_id
        ),
        "used_by": linked(
            ServiceDependency.service_id == Service.id, ServiceDependency.depends_on_id == service_id
        ),
    }


@router.get("/sla", response_model=schemas.SlaReport)
def sla_report(principal: SlaReader, db: Db):
    as_of = queries.dataset_info(db).as_of
    response_state = queries.response_state(as_of)
    resolution_state = queries.resolution_state(as_of)
    response = queries.grouped_compliance(db, principal, response_state, Incident.priority)
    resolution = queries.grouped_compliance(db, principal, resolution_state, Incident.priority)
    month = func.substr(cast(func.date(Incident.opened_at), String), 1, 7)
    month_response = queries.grouped_compliance(db, principal, response_state, month)
    month_resolution = queries.grouped_compliance(db, principal, resolution_state, month)
    empty = queries.compliance({})
    return {
        "as_of": as_of,
        "response": queries.grouped_compliance(db, principal, response_state).get(None, empty),
        "resolution": queries.grouped_compliance(db, principal, resolution_state).get(None, empty),
        "by_priority": [
            {
                "priority": p.priority, "response_minutes": p.response_minutes,
                "resolution_minutes": p.resolution_minutes, "calendar": p.calendar,
                "response": response.get(p.priority, empty),
                "resolution": resolution.get(p.priority, empty),
            }
            for p in db.scalars(select(SlaPolicy).order_by(SlaPolicy.priority))
        ],
        "by_team": queries.team_sla(db, principal, as_of),
        "by_month": [
            {"month": m, "response": month_response[m], "resolution": month_resolution[m]}
            for m in sorted(month_response)
        ],
        "active_breached": db.scalar(
            select(func.count()).select_from(Incident).where(
                principal.incidents(), Incident.status.in_(ACTIVE_STATUSES), queries.breached_filter(as_of)
            )
        ),
    }


@router.get("/teams", response_model=list[schemas.TeamSummary])
def list_teams(principal: TeamReader, db: Db):
    as_of = queries.dataset_info(db).as_of
    engineers = dict(db.execute(select(Engineer.team_id, func.count()).group_by(Engineer.team_id)).all())
    counts = {}
    for team_id, status, count in db.execute(
        select(Incident.team_id, Incident.status, func.count())
        .where(principal.incidents())
        .group_by(Incident.team_id, Incident.status)
    ):
        counts.setdefault(team_id, {})[status] = count
    sla = {row["team_id"]: row for row in queries.team_sla(db, principal, as_of)}
    return [
        {
            "id": t.id, "name": t.name, "description": t.description,
            "engineers": engineers.get(t.id, 0),
            "active_incidents": sum(counts.get(t.id, {}).get(s, 0) for s in ACTIVE_STATUSES),
            "unassigned_incidents": counts.get(t.id, {}).get("open", 0),
            "total_incidents": sum(counts.get(t.id, {}).values()),
            "response_sla": sla[t.id]["response"],
            "resolution_sla": sla[t.id]["resolution"],
        }
        for t in db.scalars(select(Team).where(principal.within(Team.id)).order_by(Team.name))
    ]


@router.get("/engineers", response_model=schemas.Page[schemas.Workload])
def list_engineers(
    principal: EngineerReader,
    db: Db,
    q: Search = None,
    team_id: Id = None,
    level: Literal["L1", "L2", "L3"] | None = None,
    sort: Literal["name", "active", "resolved", "level"] = "active",
    order: Order = "desc",
    page: PageNumber = 1,
    page_size: PageSize = 25,
):
    statement = queries.engineer_workload_query(principal)
    if q and q.strip():
        statement = statement.where(_contains(Employee.full_name, q.strip()))
    if team_id:
        statement = statement.where(Engineer.team_id == team_id)
    if level:
        statement = statement.where(Engineer.level == level)
    total = _total(db, statement)
    column = statement.selected_columns[sort]
    rows = db.execute(
        statement.order_by(_ordered(column, order), Engineer.id).offset((page - 1) * page_size).limit(page_size)
    )
    return {"items": [dict(r._mapping) for r in rows], "total": total, "page": page, "page_size": page_size}
