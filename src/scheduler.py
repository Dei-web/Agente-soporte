"""Cron scheduler + graceful shutdown."""

from __future__ import annotations

import contextlib
import signal
import threading
from datetime import datetime
from typing import TYPE_CHECKING, Final

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from app_logging import get_logger
from work_calendar import BOGOTA, is_business_day

if TYPE_CHECKING:
    from collections.abc import Callable

logger = get_logger(__name__)

_TIMEZONE: Final = BOGOTA


class AgentScheduler:
    def __init__(
        self,
        *,
        job: Callable[[], None],
        hour: int = 16,
        minute: int = 30,
        skip_non_business_days: bool = True,
        clock_now: Callable[[], datetime] | None = None,
    ) -> None:
        self._job = job
        self._hour = hour
        self._minute = minute
        self._skip_non_business = skip_non_business_days
        self._scheduler = BlockingScheduler(timezone=_TIMEZONE)
        self._shutting_down = threading.Event()
        if clock_now is None:
            def _default_now() -> datetime:
                return datetime.now(tz=_TIMEZONE)
            self._clock_now = _default_now
        else:
            self._clock_now = clock_now

    def start(self) -> None:
        self._install_signal_handlers()
        trigger = CronTrigger(
            hour=self._hour, minute=self._minute, timezone=_TIMEZONE
        )
        self._scheduler.add_job(
            self._wrapped_job,
            trigger=trigger,
            name="audit_batch",
            max_instances=1,
            coalesce=True,
        )
        logger.info("scheduler_start", hour=self._hour, minute=self._minute)
        try:
            self._scheduler.start()
        except (KeyboardInterrupt, SystemExit):
            self.stop()

    def stop(self) -> None:
        if self._shutting_down.is_set():
            return
        self._shutting_down.set()
        logger.info("scheduler_stopping")
        if self._scheduler.running:
            self._scheduler.shutdown(wait=True)

    def _wrapped_job(self) -> None:
        now = self._clock_now()
        if self._skip_non_business and not is_business_day(now.date()):
            logger.info("scheduler_skip_non_business_day", date=now.date().isoformat())
            return
        logger.info("scheduler_job_start", date=now.date().isoformat())
        try:
            self._job()
        except Exception:
            logger.exception("scheduler_job_error")
            raise
        else:
            logger.info("scheduler_job_end", date=now.date().isoformat())

    def _install_signal_handlers(self) -> None:
        def _handler(signum: int, _frame: object) -> None:
            logger.info("scheduler_signal", signal=signum)
            self.stop()

        for sig in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(ValueError, OSError):
                signal.signal(sig, _handler)
