"""Seeded synthetic data. The same seed always yields the same rows.

Nothing here reads the clock: all times are relative to AS_OF.
"""

import hashlib
import json
import math
import random
from datetime import UTC, datetime, timedelta

from app import catalog
from app.sla import PRIORITY_MATRIX, SLA_POLICIES, due_times

GENERATOR_VERSION = "1.0.0"
DEFAULT_SEED = 20261224
AS_OF = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)  # a Tuesday
HISTORY_DAYS = 180
INCIDENT_COUNT = 3000
EMPLOYEE_COUNT = 10_000

PRIORITY_WEIGHTS = {"P1": 2, "P2": 10, "P3": 48, "P4": 40}
# (recent, aged) unresolved incidents per status
BACKLOG = {"open": (30, 5), "assigned": (25, 5), "in_progress": (40, 15)}
RECENT_DAYS = 9
MEDIAN_RESPONSE = {"P1": 5, "P2": 10, "P3": 7, "P4": 9}
MEDIAN_WORK = {"P1": 75, "P2": 90, "P3": 14, "P4": 12}
RESPONSE_BREACH = {"P1": 0.08, "P2": 0.06, "P3": 0.0025, "P4": 0.001}
RESOLUTION_BREACH = {"P1": 0.12, "P2": 0.07, "P3": 0.001, "P4": 0.0004}


def _lognormal(rng: random.Random, median: float, sigma: float = 0.7) -> float:
    return median * math.exp(rng.gauss(0, sigma))


def _opened_between(rng: random.Random, start: datetime, end: datetime) -> datetime:
    """Random minute in [start, end), favouring weekday working hours."""
    span = int((end - start).total_seconds() // 60)
    while True:
        moment = start + timedelta(minutes=rng.randrange(span))
        busy = moment.weekday() < 5 and 7 <= moment.hour < 19
        if busy or rng.random() < 0.18:
            return moment


def _people(rng: random.Random):
    offices = [{"id": i, "city": c} for i, c in enumerate(catalog.OFFICES, 1)]
    employees = []
    for i in range(1, EMPLOYEE_COUNT + 1):
        first, last = rng.choice(catalog.FIRST_NAMES), rng.choice(catalog.LAST_NAMES)
        employees.append(
            {
                "id": i,
                "employee_number": f"NT{i:06d}",
                "full_name": f"{first} {last}",
                "email": f"{first}.{last}.{i}@novatech.example".lower(),
                "department": rng.choice(catalog.DEPARTMENTS),
                "office_id": rng.randrange(len(offices)) + 1,
            }
        )
    teams, engineers = [], []
    for team_id, (name, size, description) in enumerate(catalog.TEAMS, 1):
        teams.append({"id": team_id, "name": name, "description": description})
        for position in range(size):
            engineer_id = len(engineers) + 1
            level = "L3" if position % 6 == 0 else "L2" if position % 2 == 0 else "L1"
            # The first 80 employees are the support engineers.
            employees[engineer_id - 1]["department"] = "IT Support"
            engineers.append(
                {"id": engineer_id, "employee_id": engineer_id, "team_id": team_id, "level": level}
            )
    return offices, employees, teams, engineers


def _services(teams):
    team_ids = {t["name"]: t["id"] for t in teams}
    categories = [{"id": i, "key": k, "name": n} for i, (k, n) in enumerate(catalog.CATEGORIES, 1)]
    category_ids = {c["key"]: c["id"] for c in categories}
    services = [
        {
            "id": i, "key": key, "name": name, "kind": kind, "tier": tier,
            "category_id": category_ids[category], "team_id": team_ids[team],
        }
        for i, (key, name, kind, tier, category, team) in enumerate(catalog.SERVICES, 1)
    ]
    ids = {s["key"]: s["id"] for s in services}
    dependencies = [
        {"service_id": ids[source], "depends_on_id": ids[target]}
        for source, targets in catalog.DEPENDENCIES.items()
        for target in targets
    ]
    return categories, services, dependencies


def _event(events, incident_id, kind, at, actor, note):
    events.append(
        {
            "id": len(events) + 1, "incident_id": incident_id, "event_type": kind,
            "occurred_at": at, "actor_engineer_id": actor, "note": note,
        }
    )


def generate(seed: int = DEFAULT_SEED, incident_count: int = INCIDENT_COUNT) -> dict[str, list[dict]]:
    rng = random.Random(seed)
    offices, employees, teams, engineers = _people(rng)
    categories, services, dependencies = _services(teams)
    by_team = {t["id"]: [e for e in engineers if e["team_id"] == t["id"]] for t in teams}
    # Uneven workload and uneven team performance, so comparisons are meaningful.
    load = {e["id"]: rng.uniform(0.5, 1.8) for e in engineers}
    difficulty = {t["id"]: rng.uniform(0.5, 1.8) for t in teams}

    scenarios, by_category = [], {}
    for category in categories:
        for key, symptom, cause, fix in catalog.SCENARIOS[category["key"]]:
            row = {"id": len(scenarios) + 1, "key": f"{category['key']}.{key}", "category_id": category["id"]}
            scenarios.append(row)
            by_category.setdefault(category["id"], []).append((row["id"], symptom, cause, fix))

    slots = []
    for status, (recent, aged) in BACKLOG.items():
        slots += [(status, "recent")] * recent + [(status, "aged")] * aged
    slots += [("done", None)] * (incident_count - len(slots))

    drafts = []
    start = AS_OF - timedelta(days=HISTORY_DAYS)
    for status, age in slots:
        priority = rng.choices(list(PRIORITY_WEIGHTS), list(PRIORITY_WEIGHTS.values()))[0]
        impact, urgency = rng.choice([k for k, v in PRIORITY_MATRIX.items() if v == priority])
        service = rng.choice(services)
        team_id = service["team_id"]

        response_target, resolution_target, _ = SLA_POLICIES[priority]
        late_response = rng.random() < RESPONSE_BREACH[priority] * difficulty[team_id]
        late_resolution = rng.random() < RESOLUTION_BREACH[priority] * difficulty[team_id]

        if status == "done":
            opened = _opened_between(rng, start, AS_OF)
            # Unresolved work fills part of the latest days, so place fewer resolved ones there.
            if opened > AS_OF - timedelta(days=RECENT_DAYS) and rng.random() < 0.5:
                opened = _opened_between(rng, start, AS_OF - timedelta(days=RECENT_DAYS))
        elif age == "recent":  # urgent work is hours old; routine work can be days old
            window = timedelta(hours=8) if priority in ("P1", "P2") else timedelta(days=RECENT_DAYS)
            opened = _opened_between(rng, AS_OF - window, AS_OF - timedelta(minutes=10))
        else:
            opened = _opened_between(rng, AS_OF - timedelta(days=40), AS_OF - timedelta(days=RECENT_DAYS))
        response_due, resolution_due = due_times(priority, opened)

        if late_response:
            late_by = response_target * rng.uniform(0.05, 0.8)
            responded = response_due + timedelta(minutes=int(late_by) + 1)
        else:
            responded = opened + timedelta(minutes=max(1, int(_lognormal(rng, MEDIAN_RESPONSE[priority]))))
            responded = min(responded, response_due)

        resolved = None
        if status == "done":
            if late_resolution:
                late_by = resolution_target * rng.uniform(0.02, 0.15)
                resolved = resolution_due + timedelta(minutes=int(late_by) + 1)
            else:
                work = max(2, int(_lognormal(rng, MEDIAN_WORK[priority], 0.8)))
                resolved = max(min(responded + timedelta(minutes=work), resolution_due), responded)
            resolved = max(resolved, responded)
            if resolved >= AS_OF:  # shift the whole incident into the past
                shift = timedelta(days=(resolved - AS_OF).days + 7)
                opened, responded, resolved = opened - shift, responded - shift, resolved - shift
                response_due, resolution_due = due_times(priority, opened)

        assigned = None
        if status != "open":
            gap = (responded - opened).total_seconds() / 60
            assigned = opened + timedelta(minutes=int(gap * rng.uniform(0.2, 0.8)))
        if status in ("open", "assigned") or responded > AS_OF:
            responded = None
        if assigned and assigned > AS_OF:
            assigned = AS_OF
        if status == "in_progress" and responded is None:
            responded = assigned

        drafts.append(
            {
                "opened": opened, "status": status, "priority": priority, "impact": impact,
                "urgency": urgency, "service": service, "assigned": assigned, "responded": responded,
                "resolved": resolved, "response_due": response_due, "resolution_due": resolution_due,
            }
        )

    drafts.sort(key=lambda d: d["opened"])

    incidents, events, recent_by_key = [], [], {}
    for incident_id, draft in enumerate(drafts, 1):
        service = draft["service"]
        team_id = service["team_id"]
        category_id = service["category_id"]
        scenario_id, symptom, cause, fix = rng.choice(by_category[category_id])
        opened, resolved = draft["opened"], draft["resolved"]

        assignee = None
        if draft["assigned"] is not None:
            pool = by_team[team_id]
            if draft["priority"] == "P1":
                pool = [e for e in pool if e["level"] != "L1"]
            assignee = rng.choices(pool, [load[e["id"]] for e in pool])[0]["id"]

        status, closed, elapsed, handling = draft["status"], None, None, None
        if status == "done":
            elapsed = int((resolved - opened).total_seconds() // 60)
            closed = resolved + timedelta(days=5)
            status = "closed" if closed <= AS_OF else "resolved"
            closed = closed if status == "closed" else None
            if rng.random() >= 0.12:  # some handling times are never recorded
                handling = min(elapsed, 240, max(1, int(elapsed * rng.uniform(0.15, 0.6))))

        duplicate_of = None
        previous = recent_by_key.get((scenario_id, service["id"]))
        if previous and opened - previous[1] <= timedelta(days=21) and rng.random() < 0.045:
            duplicate_of = previous[0]
        recent_by_key[(scenario_id, service["id"])] = (incident_id, opened)

        initial_category = category_id
        if rng.random() < 0.08:  # logged under the wrong category at first
            initial_category = rng.choice([c["id"] for c in categories if c["id"] != category_id])

        requester = rng.randrange(len(engineers) + 1, EMPLOYEE_COUNT + 1)
        office = offices[employees[requester - 1]["office_id"] - 1]["city"]
        title = symptom.format(service=service["name"])

        notes = None
        if resolved:
            notes = rng.choice(catalog.THIN_NOTES) if rng.random() < 0.15 else f"{fix}."

        incidents.append(
            {
                "id": incident_id,
                "number": f"INC-SIM-{incident_id:06d}",
                "title": title,
                "description": f"{title}. Reported from the {office} office.",
                "status": status,
                "priority": draft["priority"],
                "impact": draft["impact"],
                "urgency": draft["urgency"],
                "category_id": category_id,
                "initial_category_id": initial_category,
                "service_id": service["id"],
                "team_id": team_id,
                "assignee_id": assignee,
                "requester_id": requester,
                "scenario_id": scenario_id,
                "duplicate_of_id": duplicate_of,
                "opened_at": opened,
                "assigned_at": draft["assigned"],
                "first_responded_at": draft["responded"],
                "resolved_at": resolved,
                "closed_at": closed,
                "response_due_at": draft["response_due"],
                "resolution_due_at": draft["resolution_due"],
                "elapsed_resolution_minutes": elapsed,
                "active_handling_minutes": handling,
                "root_cause": cause if resolved else None,
                "resolution_notes": notes,
            }
        )

        _event(events, incident_id, "created", opened, None, "Incident logged")
        if draft["assigned"]:
            _event(events, incident_id, "assigned", draft["assigned"], assignee, "Assigned to engineer")
        if draft["responded"]:
            _event(events, incident_id, "first_response", draft["responded"], assignee, "Engineer responded to requester")
        if resolved:
            _event(events, incident_id, "resolved", resolved, assignee, "Marked resolved")
        if closed:
            _event(events, incident_id, "closed", closed, None, "Closed after confirmation period")

    policies = [
        {"priority": p, "response_minutes": r, "resolution_minutes": s, "calendar": c}
        for p, (r, s, c) in SLA_POLICIES.items()
    ]
    return {
        "offices": offices, "teams": teams, "employees": employees, "engineers": engineers,
        "categories": categories, "services": services, "service_dependencies": dependencies,
        "scenario_families": scenarios, "sla_policies": policies,
        "incidents": incidents, "incident_events": events,
    }


def checksum(dataset: dict[str, list[dict]]) -> str:
    digest = hashlib.sha256()
    for table in sorted(dataset):
        digest.update(table.encode())
        for row in dataset[table]:
            digest.update(json.dumps(row, sort_keys=True, default=datetime.isoformat).encode())
    return digest.hexdigest()


def manifest(dataset: dict[str, list[dict]], seed: int) -> dict:
    return {
        "generator_version": GENERATOR_VERSION,
        "seed": seed,
        "as_of": AS_OF.isoformat(),
        "history_days": HISTORY_DAYS,
        "rows": {table: len(rows) for table, rows in sorted(dataset.items())},
        "checksum_sha256": checksum(dataset),
    }
