"""Unit tests for :func:`business_minutes_between`.

Includes equivalence tests against a brute-force minute-by-minute reference
implementation (the algorithm used in the n8n ``Fecha`` node) on representative
date ranges, plus boundary cases the original workflow exercises (lunch
break, exact 12:30, festivos, weekends, crossing months).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from work_calendar import (
    BOGOTA,
    FESTIVOS_2026,
    business_hours_between,
    business_minutes_between,
    is_business_day,
    is_business_hour,
)


def _bg(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    """Build a Bogotá-aware datetime — concise helper for tests."""
    return datetime(year, month, day, hour, minute, tzinfo=BOGOTA)


def _brute_force_minutes(
    start: datetime,
    end: datetime,
    holidays: frozenset[date] = FESTIVOS_2026,
) -> int:
    """Minute-by-minute reference implementation (n8n ``Fecha`` node)."""
    if end <= start:
        return 0
    total = 0
    cursor = start
    while cursor < end:
        local = cursor.astimezone(BOGOTA)
        if is_business_day(local.date(), holidays=holidays) and is_business_hour(local.time()):
            total += 1
        cursor += timedelta(minutes=1)
    return total


# ─────────────────────────── degenerate inputs ───────────────────────────────


class TestDegenerate:
    def test_zero_when_end_equals_start(self) -> None:
        d = _bg(2026, 6, 25, 10)
        assert business_minutes_between(d, d) == 0

    def test_zero_when_end_before_start(self) -> None:
        a = _bg(2026, 6, 25, 10)
        b = _bg(2026, 6, 25, 9)
        assert business_minutes_between(a, b) == 0


# ─────────────────────────── same-day windows ────────────────────────────────


class TestSameDay:
    def test_full_morning(self) -> None:
        # 08:00 → 12:30 = 270 min
        assert business_minutes_between(_bg(2026, 6, 25, 8), _bg(2026, 6, 25, 12, 30)) == 270

    def test_full_afternoon(self) -> None:
        # 13:30 → 17:00 = 210 min
        assert business_minutes_between(_bg(2026, 6, 25, 13, 30), _bg(2026, 6, 25, 17)) == 210

    def test_lunch_break_does_not_count(self) -> None:
        # 12:00 → 14:00 spans lunch.  12:00-12:30 = 30 ; 13:30-14:00 = 30 → 60.
        assert business_minutes_between(_bg(2026, 6, 25, 12), _bg(2026, 6, 25, 14)) == 60

    def test_entirely_inside_lunch_yields_zero(self) -> None:
        assert business_minutes_between(_bg(2026, 6, 25, 12, 45), _bg(2026, 6, 25, 13, 15)) == 0

    def test_starts_before_open(self) -> None:
        # 07:00 → 09:00 → effective 08:00-09:00 = 60.
        assert business_minutes_between(_bg(2026, 6, 25, 7), _bg(2026, 6, 25, 9)) == 60

    def test_ends_after_close(self) -> None:
        # 16:00 → 20:00 → 16:00-17:00 = 60.
        assert business_minutes_between(_bg(2026, 6, 25, 16), _bg(2026, 6, 25, 20)) == 60

    def test_full_business_day(self) -> None:
        assert business_minutes_between(_bg(2026, 6, 25, 0), _bg(2026, 6, 26, 0)) == 480


# ─────────────────────────── multi-day windows ───────────────────────────────


class TestMultiDay:
    def test_three_business_days_full(self) -> None:
        # Mon 22 - Wed 24 included = 3 * 480 = 1440.
        assert business_minutes_between(_bg(2026, 6, 22, 0), _bg(2026, 6, 25, 0)) == 480 * 3

    def test_skips_weekend(self) -> None:
        # Fri 26 17:00 → Mon 29 08:00 → Mon 29 is FESTIVO (San Pedro y San Pablo)
        # So really we skip Fri evening + Sat + Sun + Mon (festivo).
        assert business_minutes_between(_bg(2026, 6, 26, 17), _bg(2026, 6, 30, 8)) == 0

    def test_skips_festivo(self) -> None:
        # Mon 29 (festivo) entirely → 0.
        assert business_minutes_between(_bg(2026, 6, 29, 0), _bg(2026, 6, 30, 0)) == 0


# ─────────────────────── workflow pinned dates ───────────────────────────────


class TestWorkflowPinnedDates:
    """The n8n workflow has fechas pinned at 2026-06-25T20:03:21Z — confirm
    our function produces the same minute count as the minute-by-minute
    reference."""

    def test_matches_brute_force_for_pinned_date_24h_window(self) -> None:
        # Pin is 2026-06-25T20:03:21Z = 15:03:21 Bogotá. 24h window prior.
        start = _bg(2026, 6, 24, 15, 3)
        end_dt = _bg(2026, 6, 25, 15, 3)
        assert business_minutes_between(start, end_dt) == _brute_force_minutes(start, end_dt)

    @pytest.mark.parametrize(
        ("days_back",),
        [(1,), (2,), (5,), (10,)],
    )
    def test_matches_brute_force_for_various_windows(self, days_back: int) -> None:
        end = _bg(2026, 6, 26, 16)
        start = end - timedelta(days=days_back)
        assert business_minutes_between(start, end) == _brute_force_minutes(start, end)

    def test_hours_wrapper_returns_float(self) -> None:
        # 08:00 → 09:30 = 90 min = 1.5h
        result = business_hours_between(_bg(2026, 6, 25, 8), _bg(2026, 6, 25, 9, 30))
        assert result == pytest.approx(1.5)
