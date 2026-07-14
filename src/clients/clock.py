"""SystemClock — Bogota-aware ``datetime.now()``."""

from __future__ import annotations

from datetime import datetime

from work_calendar import BOGOTA


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(tz=BOGOTA)
