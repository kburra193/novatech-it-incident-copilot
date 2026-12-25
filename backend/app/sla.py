"""Priority matrix and SLA clock rules (docs/07-architecture.md).

P1 and P2 run on a 24x7 clock. P3 and P4 count business minutes only:
Monday to Friday, 09:00 to 17:00 UTC, no holiday calendar.
"""

from datetime import datetime, time, timedelta

BUSINESS_START = time(9, 0)
BUSINESS_END = time(17, 0)
BUSINESS_DAY_MINUTES = 8 * 60

LEVELS = ("high", "medium", "low")
PRIORITIES = ("P1", "P2", "P3", "P4")

# (impact, urgency) -> priority
PRIORITY_MATRIX = {
    ("high", "high"): "P1",
    ("high", "medium"): "P2",
    ("high", "low"): "P3",
    ("medium", "high"): "P2",
    ("medium", "medium"): "P3",
    ("medium", "low"): "P4",
    ("low", "high"): "P3",
    ("low", "medium"): "P4",
    ("low", "low"): "P4",
}

# priority -> (response minutes, resolution minutes, calendar)
SLA_POLICIES = {
    "P1": (15, 4 * 60, "24x7"),
    "P2": (30, 8 * 60, "24x7"),
    "P3": (4 * 60, 3 * BUSINESS_DAY_MINUTES, "business"),
    "P4": (BUSINESS_DAY_MINUTES, 5 * BUSINESS_DAY_MINUTES, "business"),
}


def add_business_minutes(start: datetime, minutes: int) -> datetime:
    current = start
    remaining = minutes
    while True:
        day_start = datetime.combine(current.date(), BUSINESS_START, current.tzinfo)
        day_end = datetime.combine(current.date(), BUSINESS_END, current.tzinfo)
        if current.weekday() < 5 and current < day_end:
            current = max(current, day_start)
            available = (day_end - current).total_seconds() / 60
            if remaining <= available:
                return current + timedelta(minutes=remaining)
            remaining -= available
        current = datetime.combine(current.date() + timedelta(days=1), BUSINESS_START, current.tzinfo)


def due_times(priority: str, opened_at: datetime) -> tuple[datetime, datetime]:
    response, resolution, calendar = SLA_POLICIES[priority]
    if calendar == "24x7":
        return opened_at + timedelta(minutes=response), opened_at + timedelta(minutes=resolution)
    return add_business_minutes(opened_at, response), add_business_minutes(opened_at, resolution)


def sla_status(completed_at: datetime | None, due_at: datetime, as_of: datetime) -> str:
    if completed_at is not None:
        return "met" if completed_at <= due_at else "breached"
    return "breached" if as_of > due_at else "pending"
