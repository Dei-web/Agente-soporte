"""Unit tests for :mod:`domain.calendar`."""

from __future__ import annotations

from datetime import date, time

import pytest

from work_calendar import (
    AFTERNOON_END_MIN,
    AFTERNOON_START_MIN,
    DAILY_MINUTES,
    FESTIVOS_2026,
    MORNING_END_MIN,
    MORNING_START_MIN,
    is_business_day,
    is_business_hour,
)


class TestFestivos2026:
    def test_has_eighteen_holidays(self) -> None:
        assert len(FESTIVOS_2026) == 18

    def test_includes_new_year_and_christmas(self) -> None:
        assert date(2026, 1, 1) in FESTIVOS_2026
        assert date(2026, 12, 25) in FESTIVOS_2026

    def test_includes_san_pedro_y_san_pablo(self) -> None:
        """2026-06-29 — pin date used by the workflow."""
        assert date(2026, 6, 29) in FESTIVOS_2026


class TestIsBusinessDay:
    @pytest.mark.parametrize(
        ("d", "expected"),
        [
            (date(2026, 6, 22), True),  # Monday
            (date(2026, 6, 23), True),  # Tuesday
            (date(2026, 6, 24), True),  # Wednesday
            (date(2026, 6, 25), True),  # Thursday
            (date(2026, 6, 26), True),  # Friday
            (date(2026, 6, 27), False),  # Saturday
            (date(2026, 6, 28), False),  # Sunday
            (date(2026, 6, 29), False),  # Monday but festivo
            (date(2026, 1, 1), False),  # Año Nuevo
            (date(2026, 12, 25), False),  # Navidad
        ],
    )
    def test_classification(self, d: date, expected: bool) -> None:
        assert is_business_day(d) is expected


class TestIsBusinessHour:
    @pytest.mark.parametrize(
        ("t", "expected"),
        [
            (time(7, 59), False),  # antes de abrir
            (time(8, 0), True),  # apertura
            (time(8, 1), True),
            (time(12, 29), True),
            (time(12, 30), False),  # inicio almuerzo (exclusive)
            (time(13, 0), False),  # mitad almuerzo
            (time(13, 29), False),
            (time(13, 30), True),  # reapertura tarde
            (time(16, 59), True),
            (time(17, 0), False),  # cierre (exclusive)
            (time(17, 1), False),
        ],
    )
    def test_window_boundaries(self, t: time, expected: bool) -> None:
        assert is_business_hour(t) is expected


def test_daily_minutes_total_is_480() -> None:
    """08:00-12:30 = 270 min, 13:30-17:00 = 210 min, total 480."""
    assert MORNING_END_MIN - MORNING_START_MIN == 270
    assert AFTERNOON_END_MIN - AFTERNOON_START_MIN == 210
    assert DAILY_MINUTES == 480
