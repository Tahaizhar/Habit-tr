"""Analytics over habits, written in the functional programming style.

Every function here is *pure*: it takes habits (and, where time matters, an
explicit ``now``) and returns a new value without mutating its inputs or
touching the database. Iteration is expressed with ``map``, ``filter``,
``reduce``, ``sorted``, comprehensions and generator expressions rather than
stateful loops, which keeps every function trivially testable.

Required analytics (from the brief):
    * :func:`all_habits`
    * :func:`habits_by_periodicity`
    * :func:`longest_streak_overall`
    * :func:`longest_streak`

Extra analytics:
    * :func:`current_streak`, :func:`missed_periods`, :func:`completion_rate`
    * :func:`struggle_report` ("which habits did I struggle with most last month?")
    * :func:`momentum_score` (recency weighted consistency, 0-100)
    * :func:`weekday_profile` / :func:`best_weekday`
    * :func:`at_risk` (streaks that break unless you act this period)
    * :func:`milestones`
    * :func:`heatmap`
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
from functools import reduce
from typing import Iterable, List, NamedTuple, Optional, Sequence, Tuple

from .habit import Habit
from .periodicity import Periodicity

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MILESTONES = (3, 7, 14, 30, 50, 100, 365)


class StreakRecord(NamedTuple):
    """A habit together with a streak length."""

    habit: str
    periodicity: str
    length: int


class StruggleEntry(NamedTuple):
    """How a habit did inside an analysis window."""

    habit: str
    periodicity: str
    missed: int
    due: int
    completion_rate: float


class RiskEntry(NamedTuple):
    """A habit whose running streak breaks if not checked off before ``deadline``."""

    habit: str
    streak: int
    deadline: date


# --------------------------------------------------------------------- basics
def all_habits(habits: Iterable[Habit]) -> List[Habit]:
    """Return a list of all currently tracked habits."""
    return list(habits)


def habit_names(habits: Iterable[Habit]) -> List[str]:
    """Return the names of the given habits."""
    return list(map(lambda h: h.name, habits))


def habits_by_periodicity(habits: Iterable[Habit], periodicity: "Periodicity | str") -> List[Habit]:
    """Return all habits with the given periodicity."""
    wanted = periodicity if isinstance(periodicity, Periodicity) else Periodicity.parse(periodicity)
    return list(filter(lambda h: h.periodicity is wanted, habits))


# -------------------------------------------------------------------- streaks
def runs(indices: Iterable[int]) -> Tuple[Tuple[int, int], ...]:
    """Group period indices into runs of consecutive values.

    Returns a tuple of ``(start_index, length)`` pairs in ascending order.

    >>> runs([1, 2, 3, 5, 6, 9])
    ((1, 3), (5, 2), (9, 1))
    """

    def step(acc: Tuple[Tuple[int, int], ...], index: int) -> Tuple[Tuple[int, int], ...]:
        if acc and acc[-1][0] + acc[-1][1] == index:
            start, length = acc[-1]
            return acc[:-1] + ((start, length + 1),)
        return acc + ((index, 1),)

    return reduce(step, sorted(set(indices)), ())


def longest_streak(habit: Habit) -> int:
    """Return the longest run streak (in periods) ever achieved for ``habit``."""
    return max(map(lambda run: run[1], runs(habit.completed_periods())), default=0)


def longest_streak_overall(habits: Iterable[Habit]) -> Optional[StreakRecord]:
    """Return the habit with the longest run streak of all defined habits.

    Ties are resolved in favour of the habit listed first. Returns ``None``
    if there are no habits.
    """
    records = map(lambda h: StreakRecord(h.name, h.periodicity.value, longest_streak(h)), habits)
    return reduce(lambda best, rec: rec if best is None or rec.length > best.length else best, records, None)


def longest_streaks(habits: Iterable[Habit]) -> List[StreakRecord]:
    """Longest streak of every habit, best first (a leaderboard)."""
    records = map(lambda h: StreakRecord(h.name, h.periodicity.value, longest_streak(h)), habits)
    return sorted(records, key=lambda r: r.length, reverse=True)


def current_streak(habit: Habit, now: datetime) -> int:
    """Length of the streak that is still alive at ``now``.

    A streak is alive if the task was completed in the current period, or in
    the previous period (the user still has until the end of the current
    period to extend it). Check-offs after ``now`` are ignored, so the result
    is also correct when ``now`` lies in the past (e.g. with ``--as-of``).
    """
    current = habit.periodicity.period_index(now)
    done = filter(lambda p: p <= current, habit.completed_periods())
    alive = [run for run in runs(done) if run[0] + run[1] - 1 in (current, current - 1)]
    return alive[-1][1] if alive else 0


# ---------------------------------------------------------- windows & misses
def _due_periods(habit: Habit, start: date, now: datetime) -> List[int]:
    """Fully elapsed periods since ``start`` (and since creation) up to ``now``."""
    period = habit.periodicity
    first = max(period.period_index(start), habit.created_period())
    return list(range(first, period.period_index(now)))


def missed_periods(habit: Habit, now: datetime, since: Optional[date] = None) -> List[int]:
    """Indices of elapsed periods in which the habit was broken (not completed).

    The current, still running period never counts as missed.
    """
    done = habit.completed_periods()
    return list(filter(lambda p: p not in done, _due_periods(habit, since or habit.created_at.date(), now)))


def completion_rate(habit: Habit, now: datetime, since: Optional[date] = None) -> float:
    """Share (0.0 to 1.0) of elapsed periods since ``since`` that were completed."""
    due = _due_periods(habit, since or habit.created_at.date(), now)
    if not due:
        return 1.0 if habit.is_completed_in_period(now) else 0.0
    return 1 - len(missed_periods(habit, now, since)) / len(due)


def struggle_report(habits: Iterable[Habit], now: datetime, days: int = 30) -> List[StruggleEntry]:
    """Rank habits by how much the user struggled with them in the last ``days`` days.

    Habits are sorted by lowest completion rate first, then most missed periods.
    """
    since = (now - timedelta(days=days)).date()
    entries = map(
        lambda h: StruggleEntry(
            h.name,
            h.periodicity.value,
            len(missed_periods(h, now, since)),
            len(_due_periods(h, since, now)),
            completion_rate(h, now, since),
        ),
        habits,
    )
    return sorted(entries, key=lambda e: (e.completion_rate, -e.missed))


def momentum_score(habit: Habit, now: datetime, window: int = 12, decay: float = 0.8) -> int:
    """Recency weighted consistency score between 0 and 100.

    Looks at the last ``window`` elapsed periods plus the current one; the most
    recent period has weight 1, the one before ``decay``, then ``decay**2``
    and so on. Recent behaviour therefore matters more than old history, so a
    comeback after a bad patch is rewarded quickly. The current period only
    counts in your favour (it is never treated as a miss while it is running).
    """
    period = habit.periodicity
    current = period.period_index(now)
    first = max(current - window, habit.created_period())
    done = habit.completed_periods()
    # (age, completed) for elapsed periods, plus the running period if done.
    elapsed = [(current - 1 - p, p in done) for p in range(first, current)]
    running = [(-1, True)] if current in done else []
    scored = [(decay ** (age + 1), hit) for age, hit in elapsed + running]
    total = sum(map(lambda s: s[0], scored))
    if total == 0:
        return 0
    return round(100 * sum(w for w, hit in scored if hit) / total)


# ------------------------------------------------------------ behaviour mix
def weekday_profile(habit: Habit) -> Tuple[Tuple[str, int], ...]:
    """Number of check-offs per weekday, Monday first."""
    counts = Counter(map(lambda c: c.completed_at.weekday(), habit.completions))
    return tuple((name, counts.get(i, 0)) for i, name in enumerate(WEEKDAYS))


def best_weekday(habit: Habit) -> Optional[str]:
    """Weekday on which the habit is checked off most often, or ``None``."""
    profile = weekday_profile(habit)
    best = max(profile, key=lambda item: item[1])
    return best[0] if best[1] > 0 else None


def at_risk(habits: Iterable[Habit], now: datetime) -> List[RiskEntry]:
    """Habits with a running streak that are not yet done in the current period.

    These streaks break when the current period ends, so they are sorted by
    deadline, then by the size of the streak at stake.
    """
    pending = filter(lambda h: not h.is_completed_in_period(now) and current_streak(h, now) > 0, habits)
    entries = map(
        lambda h: RiskEntry(
            h.name, current_streak(h, now), h.periodicity.period_end(h.periodicity.period_index(now))
        ),
        pending,
    )
    return sorted(entries, key=lambda e: (e.deadline, -e.streak))


def milestones(streak: int, levels: Sequence[int] = MILESTONES) -> Tuple[Tuple[int, ...], Optional[int]]:
    """Return ``(reached_levels, next_level)`` for a streak length."""
    reached = tuple(filter(lambda level: streak >= level, levels))
    upcoming = next(filter(lambda level: streak < level, levels), None)
    return reached, upcoming


# ------------------------------------------------------------------ heatmap
def heatmap(habit: Habit, now: datetime, weeks: int = 8, symbols: str = "·░█") -> str:
    """Render a GitHub style text calendar of the last ``weeks`` weeks.

    Rows are weekdays, columns are weeks (oldest left). For daily habits a cell
    is filled when the task was done that day. For weekly/monthly habits a
    cell is shaded (``░``) when its period was completed and filled (``█``) on
    the actual check-off day, so you can see both the period and the timing.
    Days in the future or before the habit existed are blank.
    """
    empty, period_done, day_done = symbols
    today = now.date()
    last_monday = today - timedelta(days=today.weekday())
    first_monday = last_monday - timedelta(weeks=weeks - 1)
    days_done = frozenset(map(lambda c: c.completed_at.date(), habit.completions))
    periods_done = habit.completed_periods()
    created = habit.created_at.date()

    def cell(day: date) -> str:
        if day > today or day < created:
            return " "
        if day in days_done:
            return day_done
        if habit.periodicity is not Periodicity.DAILY and habit.periodicity.period_index(day) in periods_done:
            return period_done
        return empty

    def row(weekday: int) -> str:
        cells = (cell(first_monday + timedelta(weeks=w, days=weekday)) for w in range(weeks))
        return f"{WEEKDAYS[weekday]} " + " ".join(cells)

    def month_mark(week: int) -> str:
        monday = first_monday + timedelta(weeks=week)
        return monday.strftime("%b")[0] if monday.day <= 7 else " "

    months = "    " + " ".join(map(month_mark, range(weeks)))
    return "\n".join([months] + list(map(row, range(7))))

