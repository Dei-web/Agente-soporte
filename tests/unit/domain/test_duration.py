"""Unit tests for :mod:`domain.duration`."""

from __future__ import annotations

import pytest

from work_calendar import format_dhm, format_hm


class TestFormatHM:
    @pytest.mark.parametrize(
        ("minutes", "expected"),
        [
            (0, "0h 0min"),
            (1, "0h 1min"),
            (59, "0h 59min"),
            (60, "1h 0min"),
            (330, "5h 30min"),
            (1500, "25h 0min"),
        ],
    )
    def test_from_minutes(self, minutes: int, expected: str) -> None:
        assert format_hm(minutes=minutes) == expected

    @pytest.mark.parametrize(
        ("hours", "expected"),
        [
            (0.0, "0h 0min"),
            (5.5, "5h 30min"),
            (1.0, "1h 0min"),
            (0.25, "0h 15min"),
        ],
    )
    def test_from_hours(self, hours: float, expected: str) -> None:
        assert format_hm(hours=hours) == expected

    def test_requires_exactly_one_arg(self) -> None:
        with pytest.raises(ValueError, match="exactly one"):
            format_hm()
        with pytest.raises(ValueError, match="exactly one"):
            format_hm(minutes=10, hours=1.0)


class TestFormatDHM:
    @pytest.mark.parametrize(
        ("minutes", "expected"),
        [
            (0, "0d 0h 0m"),
            (59, "0d 0h 59m"),
            (60, "0d 1h 0m"),
            (24 * 60, "1d 0h 0m"),
            (26 * 60 + 15, "1d 2h 15m"),
            (3 * 24 * 60, "3d 0h 0m"),
        ],
    )
    def test_from_minutes(self, minutes: int, expected: str) -> None:
        assert format_dhm(minutes=minutes) == expected

    def test_from_hours(self) -> None:
        assert format_dhm(hours=26.25) == "1d 2h 15m"

    def test_negative_minutes_clamp_to_zero(self) -> None:
        assert format_dhm(minutes=-5) == "0d 0h 0m"

    def test_requires_exactly_one_arg(self) -> None:
        with pytest.raises(ValueError, match="exactly one"):
            format_dhm()
        with pytest.raises(ValueError, match="exactly one"):
            format_dhm(minutes=10, hours=1.0)
