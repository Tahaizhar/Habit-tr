"""Five predefined habits with four weeks of example tracking data.

The data covers the four ISO weeks from Monday 2025-01-06 to Sunday
2025-02-02 (28 days). It is deterministic so it can serve as a test fixture
with known answers, and it can be shifted in time (``end=...``) so the demo
data ends "yesterday" and current streaks show up in the CLI.

Known answers for the original dates (asserted in ``tests/``):

============== ======== ======================== ==============
Habit          Period   Missed                   Longest streak
============== ======== ======================== ==============
Brush teeth    daily    day 11, day 21           10 days
Read 20 pages  daily    days 4, 5, 16            12 days
Meditate       daily    days 7, 8, 15-17, 23     6 days
Workout        weekly   none                     4 weeks
Call family    weekly   week 2                   2 weeks
============== ======== ======================== ==============
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Iterable, List, Optional

from .habit import Completion, Habit
from .periodicity import Periodicity

FIXTURE_START = date(2025, 1, 6)  # a Monday
FIXTURE_DAYS = 28
FIXTURE_END = FIXTURE_START + timedelta(days=FIXTURE_DAYS - 1)  # Sunday 2025-02-02


def _daily(skip: Iterable[int], at: time, note: Optional[str] = None) -> List[tuple]:
    """(day offset, time, note) for every day of the fixture except ``skip`` (0-based)."""
    skipped = set(skip)
    return [(d, at, note) for d in range(FIXTURE_DAYS) if d not in skipped]


# (name, periodicity, description, [(day offset, time, note), ...])
_SPEC = [
    (
        "Brush teeth",
        Periodicity.DAILY,
        "Brush your teeth for two minutes.",
        _daily({10, 20}, time(7, 30)) + [(d, time(22, 15), "evening") for d in (0, 1, 2, 5, 6)],
    ),
    (
        "Read 20 pages",
        Periodicity.DAILY,
        "Read at least 20 pages of a book.",
        _daily({3, 4, 15}, time(21, 0)),
    ),
    (
        "Meditate",
        Periodicity.DAILY,
        "Meditate for 10 minutes.",
        _daily({6, 7, 14, 15, 16, 22}, time(6, 45)),
    ),
    (
        "Workout",
        Periodicity.WEEKLY,
        "Do one full-body workout session.",
        [(2, time(18, 0), "gym"), (9, time(18, 30), "gym"), (12, time(10, 0), "run 5 km"),
         (16, time(18, 0), "gym"), (26, time(9, 0), "swim")],
    ),
    (
        "Call family",
        Periodicity.WEEKLY,
        "Call your parents or siblings.",
        [(6, time(17, 0), None), (19, time(19, 0), None), (27, time(16, 30), None)],
    ),
]


def predefined_habits(end: Optional[date] = None) -> List[Habit]:
    """Return fresh copies of the five predefined habits with example data.

    Args:
        end: Last day of the example data. Defaults to ``FIXTURE_END``. Pass
            e.g. yesterday's date to get demo data that feels current.

    Daily habits are shifted day by day so that their data ends on ``end``.
    Weekly habits are shifted by whole weeks so that every check-off stays in
    the same ISO week relative to the others; the last week becomes the week
    containing ``end`` and check-offs that would land after ``end`` are moved
    to ``end``. This keeps the known answers in the table above (longest
    streaks, missed periods) for any ``end`` date, not only the default one.
    """
    end = end or FIXTURE_END
    day_shift = end - FIXTURE_END
    week_shift = timedelta(weeks=Periodicity.WEEKLY.period_index(end) - Periodicity.WEEKLY.period_index(FIXTURE_END))

    def build(name: str, periodicity: Periodicity, description: str, entries: List[tuple]) -> Habit:
        shift = day_shift if periodicity is Periodicity.DAILY else week_shift
        created = datetime.combine(FIXTURE_START + shift, time(6, 0))
        completions = [
            Completion(min(datetime.combine(FIXTURE_START + timedelta(days=d) + shift, at),
                           datetime.combine(end, at)), note)
            for d, at, note in entries
        ]
        return Habit(name, periodicity, description, created, completions)

    return [build(*spec) for spec in _SPEC]
