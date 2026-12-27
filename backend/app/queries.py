"""Every metric is computed here from database rows.

Each function takes the caller's Principal and limits rows to its teams.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import median

from sqlalchemy import Select, and_, case, func, or_, select
from sqlalchemy.orm import Session, aliased

from app import permissions
from app.authz import Principal
from app.models import (
    ACTIVE_STATUSES,
    Category,
    DatasetInfo,
    Employee,
    Engineer,
    Incident,
    Service,
    Team,
)

_STATUS_LABELS = {
    "open": "Open", "assigned": "Assigned", "in_progress": "In progress",
    "resolved": "Resolved", "closed": "Closed",
}


def dataset_info(db: Session) -> DatasetInfo:
    return db.get_one(DatasetInfo, 1)


def sla_state(completed, due, as_of: datetime):
    """SQL form of app.sla.sla_status."""
    return case(
        (and_(completed.is_not(None), completed <= due), "met"),
        (completed.is_not(None), "breached"),
        (due < as_of, "breached"),
        else_="pending",
    )


def response_state(as_of):
    return sla_state(Incident.first_responded_at, Incident.response_due_at, as_of)


def resolution_state(as_of):
    return sla_state(Incident.resolved_at, Incident.resolution_due_at, as_of)


def compliance(counts: dict[str, int]) -> dict:
    met, breached = counts.get("met", 0), counts.get("breached", 0)
    decided = met + breached
    return {
        "met": met,
        "breached": breached,
        "pending": counts.get("pending", 0),
        "percent": round(100 * met / decided, 1) if decided else None,
    }


def grouped_compliance(db: Session, scope: Principal, state, group=None) -> dict:
    """compliance per group value, or a single entry under None."""
    columns = [state.label("state")] + ([group.label("grp")] if group is not None else [])
    # Group on a subquery so the CASE expression is written once (required by PostgreSQL).
    rows = select(*columns).select_from(Incident).where(scope.incidents()).subquery()
    keys = [rows.c.state] + ([rows.c.grp] if group is not None else [])
    counts: dict = defaultdict(dict)
    for row in db.execute(select(*keys, func.count()).group_by(*keys)):
        counts[row[1] if group is not None else None][row[0]] = row[-1]
    return {key: compliance(value) for key, value in counts.items()}


def _count_by(db: Session, scope: Principal, column) -> dict:
    return dict(db.execute(select(column, func.count()).where(scope.incidents()).group_by(column)).all())


def breached_filter(as_of):
    return or_(response_state(as_of) == "breached", resolution_state(as_of) == "breached")


def kpis(db: Session, scope: Principal, as_of: datetime) -> dict:
    mine = scope.incidents()
    statuses = _count_by(db, scope, Incident.status)
    priorities = _count_by(db, scope, Incident.priority)
    active_p1_p2 = db.scalar(
        select(func.count()).select_from(Incident).where(
            mine, Incident.priority.in_(("P1", "P2")), Incident.status.in_(ACTIVE_STATUSES)
        )
    )
    elapsed = db.scalars(
        select(Incident.elapsed_resolution_minutes).where(mine, Incident.resolved_at.is_not(None))
    ).all()
    handling_avg, handling_count = db.execute(
        select(func.avg(Incident.active_handling_minutes), func.count(Incident.active_handling_minutes)).where(mine)
    ).one()
    return {
        "total_incidents": sum(statuses.values()),
        "open_incidents": statuses.get("open", 0),
        "backlog": sum(statuses.get(s, 0) for s in ACTIVE_STATUSES),
        "resolved_incidents": statuses.get("resolved", 0) + statuses.get("closed", 0),
        "p1_p2_total": priorities.get("P1", 0) + priorities.get("P2", 0),
        "p1_p2_active": active_p1_p2,
        "avg_elapsed_resolution_minutes": round(sum(elapsed) / len(elapsed), 1) if elapsed else None,
        "median_elapsed_resolution_minutes": median(elapsed) if elapsed else None,
        "avg_active_handling_minutes": round(float(handling_avg), 1) if handling_avg is not None else None,
        "handling_recorded_count": handling_count,
        "response_sla": grouped_compliance(db, scope, response_state(as_of)).get(None, compliance({})),
        "resolution_sla": grouped_compliance(db, scope, resolution_state(as_of)).get(None, compliance({})),
        "breached_incidents": db.scalar(
            select(func.count()).select_from(Incident).where(mine, breached_filter(as_of))
        ),
    }


def volume_by_week(db: Session, scope: Principal, as_of: datetime) -> list[dict]:
    """Incidents opened per ISO week. 'days' marks partial first and last weeks."""
    rows = db.execute(
        select(func.date(Incident.opened_at), func.count())
        .where(scope.incidents())
        .group_by(func.date(Incident.opened_at))
    ).all()
    daily = {date.fromisoformat(str(day)): count for day, count in rows}
    if not daily:
        return []
    weeks: dict[date, list[int]] = defaultdict(lambda: [0, 0])
    day = min(daily)
    while day <= as_of.date():
        week = weeks[day - timedelta(days=day.weekday())]
        week[0] += daily.get(day, 0)
        week[1] += 1
        day += timedelta(days=1)
    return [{"week_start": k.isoformat(), "count": c, "days": d} for k, (c, d) in sorted(weeks.items())]


def team_sla(db: Session, scope: Principal, as_of: datetime) -> list[dict]:
    response = grouped_compliance(db, scope, response_state(as_of), Incident.team_id)
    resolution = grouped_compliance(db, scope, resolution_state(as_of), Incident.team_id)
    return [
        {
            "team_id": team.id,
            "team": team.name,
            "response": response.get(team.id, compliance({})),
            "resolution": resolution.get(team.id, compliance({})),
        }
        for team in db.scalars(select(Team).where(scope.within(Team.id)).order_by(Team.name))
    ]


def engineer_workload_query(scope: Principal) -> Select:
    active = func.count(case((Incident.status.in_(ACTIVE_STATUSES), 1)))
    resolved = func.count(case((Incident.status.in_(("resolved", "closed")), 1)))
    return (
        select(
            Engineer.id.label("engineer_id"),
            Employee.full_name.label("name"),
            Team.name.label("team"),
            Engineer.level.label("level"),
            active.label("active"),
            resolved.label("resolved"),
        )
        .join(Employee, Employee.id == Engineer.employee_id)
        .join(Team, Team.id == Engineer.team_id)
        .outerjoin(Incident, Incident.assignee_id == Engineer.id)
        .where(scope.within(Engineer.team_id))
        .group_by(Engineer.id, Employee.full_name, Team.name, Engineer.level)
    )


def dashboard(db: Session, scope: Principal) -> dict:
    as_of = dataset_info(db).as_of
    priorities = _count_by(db, scope, Incident.priority)
    statuses = _count_by(db, scope, Incident.status)
    categories = db.execute(
        select(Category.key, Category.name, func.count(Incident.id))
        .outerjoin(Incident, and_(Incident.category_id == Category.id, scope.incidents()))
        .group_by(Category.id, Category.key, Category.name)
        .order_by(func.count(Incident.id).desc(), Category.name)
    ).all()
    services = db.execute(
        select(Service.id, Service.name, func.count(Incident.id))
        .join(Incident, Incident.service_id == Service.id)
        .where(scope.incidents())
        .group_by(Service.id, Service.name)
        .order_by(func.count(Incident.id).desc(), Service.name)
        .limit(10)
    ).all()
    top_engineers = None  # not part of every role
    if scope.can(permissions.ENGINEERS_READ):
        workload = engineer_workload_query(scope)
        workload = workload.order_by(
            workload.selected_columns.active.desc(), workload.selected_columns.name
        ).limit(15)
        top_engineers = [dict(row._mapping) for row in db.execute(workload)]
    return {
        "as_of": as_of,
        "kpis": kpis(db, scope, as_of),
        "volume_by_week": volume_by_week(db, scope, as_of),
        "by_priority": [
            {"key": p, "label": p, "count": priorities.get(p, 0)} for p in ("P1", "P2", "P3", "P4")
        ],
        "by_category": [{"key": k, "label": n, "count": c} for k, n, c in categories],
        "by_service": [{"key": str(i), "label": n, "count": c} for i, n, c in services],
        "by_status": [
            {"key": k, "label": v, "count": statuses.get(k, 0)} for k, v in _STATUS_LABELS.items()
        ],
        "team_sla": team_sla(db, scope, as_of),
        "engineer_workload": top_engineers,
    }


# --- incidents ---------------------------------------------------------------

assignee_employee = aliased(Employee)


def incident_select(scope: Principal, as_of: datetime) -> Select:
    """The only way incident rows are read: always limited to the caller's teams."""
    return (
        select(
            Incident,
            Category.name.label("category"),
            Service.name.label("service"),
            Team.name.label("team"),
            assignee_employee.full_name.label("assignee"),
            response_state(as_of).label("response_sla"),
            resolution_state(as_of).label("resolution_sla"),
        )
        .join(Category, Category.id == Incident.category_id)
        .join(Service, Service.id == Incident.service_id)
        .join(Team, Team.id == Incident.team_id)
        .outerjoin(Engineer, Engineer.id == Incident.assignee_id)
        .outerjoin(assignee_employee, assignee_employee.id == Engineer.employee_id)
        .where(scope.incidents())
    )


def incident_summary(row) -> dict:
    incident = row.Incident
    return {
        "number": incident.number,
        "title": incident.title,
        "status": incident.status,
        "priority": incident.priority,
        "category": row.category,
        "service": row.service,
        "team": row.team,
        "assignee": row.assignee,
        "opened_at": incident.opened_at,
        "resolution_due_at": incident.resolution_due_at,
        "resolved_at": incident.resolved_at,
        "elapsed_resolution_minutes": incident.elapsed_resolution_minutes,
        "response_sla": row.response_sla,
        "resolution_sla": row.resolution_sla,
    }
