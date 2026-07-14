"""Unit tests for :mod:`platform.scheduler`."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import MagicMock, patch

from scheduler import AgentScheduler


class TestAgentScheduler:
    def test_skips_non_business_day(self) -> None:
        # 2026-01-04 is a Sunday (not a business day in calendar)
        job = MagicMock()
        scheduler = AgentScheduler(
            job=job,
            skip_non_business_days=True,
            clock_now=lambda: datetime(2026, 1, 4, 16, 30),
        )
        scheduler._wrapped_job()
        job.assert_not_called()

    def test_runs_on_business_day(self) -> None:
        # 2026-06-25 is a Thursday (business day)
        job = MagicMock()
        scheduler = AgentScheduler(
            job=job,
            skip_non_business_days=True,
            clock_now=lambda: datetime(2026, 6, 25, 16, 30),
        )
        scheduler._wrapped_job()
        job.assert_called_once()

    def test_skip_check_disabled_runs_anyway(self) -> None:
        job = MagicMock()
        scheduler = AgentScheduler(
            job=job,
            skip_non_business_days=False,
            clock_now=lambda: datetime(2026, 1, 4, 16, 30),  # Sunday
        )
        scheduler._wrapped_job()
        job.assert_called_once()

    def test_start_schedules_cron_at_configured_time(self) -> None:
        job = MagicMock()
        scheduler = AgentScheduler(
            job=job, hour=18, minute=15,
            clock_now=lambda: datetime(2026, 6, 25, 12, 0),
        )
        with patch.object(scheduler._scheduler, "start") as start_mock:
            scheduler.start()
            assert start_mock.called

        jobs = scheduler._scheduler.get_jobs()
        assert len(jobs) == 1
        trigger_repr = str(jobs[0].trigger)
        assert "hour='18'" in trigger_repr
        assert "minute='15'" in trigger_repr

    def test_stop_is_idempotent(self) -> None:
        scheduler = AgentScheduler(job=MagicMock())
        scheduler.stop()
        scheduler.stop()  # second call should not raise
