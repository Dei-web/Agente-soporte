"""Calendario laboral, horas habiles y formatters de duracion.

Festivos Colombia 2026, jornada 08:00-12:30 y 13:30-17:00, zona America/Bogota.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

BOGOTA = ZoneInfo("America/Bogota")

_SATURDAY = 5

FESTIVOS_2026: frozenset[date] = frozenset(
    {
        date(2026, 1, 1),
        date(2026, 1, 12),
        date(2026, 3, 23),
        date(2026, 4, 2),
        date(2026, 4, 3),
        date(2026, 5, 1),
        date(2026, 5, 18),
        date(2026, 6, 8),
        date(2026, 6, 15),
        date(2026, 6, 29),
        date(2026, 7, 20),
        date(2026, 8, 7),
        date(2026, 8, 17),
        date(2026, 10, 12),
        date(2026, 11, 2),
        date(2026, 11, 16),
        date(2026, 12, 8),
        date(2026, 12, 25),
    }
)

MORNING_START_MIN = 8 * 60
MORNING_END_MIN = 12 * 60 + 30
AFTERNOON_START_MIN = 13 * 60 + 30
AFTERNOON_END_MIN = 17 * 60

DAILY_MINUTES = (MORNING_END_MIN - MORNING_START_MIN) + (AFTERNOON_END_MIN - AFTERNOON_START_MIN)

_TURNS: tuple[tuple[int, int], ...] = (
    (MORNING_START_MIN, MORNING_END_MIN),
    (AFTERNOON_START_MIN, AFTERNOON_END_MIN),
)


def is_business_day(d: date, *, holidays: frozenset[date] = FESTIVOS_2026) -> bool:
    if d.weekday() >= _SATURDAY:
        return False
    return d not in holidays


def is_business_hour(t: time) -> bool:
    total = t.hour * 60 + t.minute
    return (
        MORNING_START_MIN <= total < MORNING_END_MIN
        or AFTERNOON_START_MIN <= total < AFTERNOON_END_MIN
    )


def to_bogota(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(BOGOTA)


def business_minutes_between(
    start: datetime,
    end: datetime,
    *,
    holidays: frozenset[date] = FESTIVOS_2026,
) -> int:
    if end <= start:
        return 0

    start_local = to_bogota(start)
    end_local = to_bogota(end)
    start_date = start_local.date()
    end_date = end_local.date()
    start_minute = start_local.hour * 60 + start_local.minute
    end_minute = end_local.hour * 60 + end_local.minute

    total = 0
    current = start_date
    while current <= end_date:
        if is_business_day(current, holidays=holidays):
            is_first = current == start_date
            is_last = current == end_date
            for turn_start, turn_end in _TURNS:
                lo = max(start_minute, turn_start) if is_first else turn_start
                hi = min(end_minute, turn_end) if is_last else turn_end
                if hi > lo:
                    total += hi - lo
        current = current + timedelta(days=1)
    return total


def business_hours_between(
    start: datetime,
    end: datetime,
    *,
    holidays: frozenset[date] = FESTIVOS_2026,
) -> float:
    return business_minutes_between(start, end, holidays=holidays) / 60.0


def format_hm(*, minutes: int | None = None, hours: float | None = None) -> str:
    if (minutes is None) == (hours is None):
        raise ValueError("pass exactly one of: minutes, hours")
    total_min = minutes if minutes is not None else round((hours or 0.0) * 60)
    h, m = divmod(int(total_min), 60)
    return f"{h}h {m}min"


def format_dhm(*, minutes: int | None = None, hours: float | None = None) -> str:
    if (minutes is None) == (hours is None):
        raise ValueError("pass exactly one of: minutes, hours")
    total_min = minutes if minutes is not None else round((hours or 0.0) * 60)
    total_min = max(int(total_min), 0)
    days, rem = divmod(total_min, 24 * 60)
    h, m = divmod(rem, 60)
    return f"{days}d {h}h {m}m"
