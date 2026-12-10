"""Periodicity of a habit and the date arithmetic that goes with it."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from enum import Enum
from typing import Union

DateLike = Union[date, datetime]


def _as_date(value: DateLike) -> date:
    """Return the calendar date of a ``date`` or ``datetime``."""
    return value.date() if isinstance(value, datetime) else value


class Periodicity(Enum):
    """How often a habit's task must be checked off.

    Every point in time belongs to exactly one *period*. Periods are numbered
    with an integer *period index* so that consecutive periods have
    consecutive indices. This makes streak computation a simple matter of
    looking for runs of consecutive integers.
    """

    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"

    @classmethod
    def parse(cls, value: str) -> "Periodicity":
        """Parse a user supplied string such as ``"Daily"`` or ``"w"``."""
        text = value.strip().lower()
        for member in cls:
            if member.value == text or member.value[0] == text:
                return member
        valid = ", ".join(m.value for m in cls)
        raise ValueError(f"Unknown periodicity '{value}'. Choose one of: {valid}.")

    def period_index(self, moment: DateLike) -> int:
        """Return the integer index of the period that ``moment`` falls in.

        * daily: the proleptic Gregorian ordinal of the day
        * weekly: ISO weeks (Monday to Sunday), counted since day 1
        * monthly: ``year * 12 + month``
        """
        day = _as_date(moment)
        if self is Periodicity.DAILY:
            return day.toordinal()
        if self is Periodicity.WEEKLY:
            monday = day - timedelta(days=day.weekday())
            return (monday.toordinal() - 1) // 7  # ordinal 1 (0001-01-01) is a Monday
        return day.year * 12 + (day.month - 1)

    def period_start(self, index: int) -> date:
        """Return the first day of the period with the given index."""
        if self is Periodicity.DAILY:
            return date.fromordinal(index)
        if self is Periodicity.WEEKLY:
            return date.fromordinal(index * 7 + 1)
        year, month0 = divmod(index, 12)
        return date(year, month0 + 1, 1)

    def period_end(self, index: int) -> date:
        """Return the last day of the period with the given index."""
        return self.period_start(index + 1) - timedelta(days=1)

    def label(self, index: int) -> str:
        """Human readable name of a period, e.g. ``2025-W03``."""
        start = self.period_start(index)
        if self is Periodicity.DAILY:
            return start.isoformat()
        if self is Periodicity.WEEKLY:
            year, week, _ = start.isocalendar()
            return f"{year}-W{week:02d}"
        return start.strftime("%Y-%m")

    @property
    def noun(self) -> str:
        """Singular unit name: day, week or month."""
        return {"daily": "day", "weekly": "week", "monthly": "month"}[self.value]
