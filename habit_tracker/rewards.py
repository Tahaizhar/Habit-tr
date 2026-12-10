"""Levels, XP and badges, computed from your data (pure functions, nothing is stored).

Inspired by gamified trackers such as Habitica: every completed habit period,
finished task, full routine, study session and check-in earns XP; XP adds up
to levels; badges mark milestones. Because everything is derived from the
history, the numbers can never drift out of sync with your data.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, Iterable, List, NamedTuple, Sequence

from . import analytics
from .habit import Habit

XP_HABIT_PERIOD = 10
XP_TASK = 5
XP_DEADLINE = 25
XP_ROUTINE_RUN = 15
XP_STUDY_PER_10_MIN = 1
XP_CHECKIN_DAY = 3
XP_MILESTONE = 20

TITLES = ("Freshman", "Sophomore", "Junior", "Senior", "Graduate", "Master", "Doctor", "Professor", "Dean",
          "Legend")


class Badge(NamedTuple):
    key: str
    icon: str
    name: str
    description: str
    earned: bool


def level_for(xp: int) -> Dict[str, int]:
    """Level ``n`` starts at ``50 * n * (n - 1)`` XP (0, 100, 300, 600, ...)."""
    level = 1
    while 50 * (level + 1) * level <= xp:
        level += 1
    start, end = 50 * level * (level - 1), 50 * (level + 1) * level
    return {"level": level, "xp": xp, "level_start": start, "next_level": end,
            "progress": 100 * (xp - start) // (end - start)}


def habit_xp(habits: Iterable[Habit]) -> int:
    def one(h: Habit) -> int:
        earned_periods = len(h.completed_periods() - h.skips)
        milestones = len(analytics.milestones(analytics.longest_streak(h))[0])
        return earned_periods * XP_HABIT_PERIOD + milestones * XP_MILESTONE
    return sum(map(one, habits))


def summary(habits: Sequence[Habit], tasks_done: int, deadlines_done: int, routine_runs: Sequence[int],
            study_minutes: int, checkin_days: int) -> dict:
    """XP, level, title and badges.

    Args:
        routine_runs: number of completed runs per routine.
    """
    xp = (habit_xp(habits) + tasks_done * XP_TASK + deadlines_done * XP_DEADLINE
          + sum(routine_runs) * XP_ROUTINE_RUN + (study_minutes // 10) * XP_STUDY_PER_10_MIN
          + checkin_days * XP_CHECKIN_DAY)
    info = level_for(xp)
    info["title"] = TITLES[min(info["level"], len(TITLES)) - 1]
    best = {p: max((analytics.longest_streak(h) for h in habits if h.periodicity.value == p), default=0)
            for p in ("daily", "weekly", "monthly")}
    any_completion = any(h.completions for h in habits)
    badges: List[Badge] = [
        Badge("first", "🌱", "First step", "Check off a habit for the first time", any_completion),
        Badge("week", "🔥", "Week warrior", "Keep a daily habit going 7 days in a row", best["daily"] >= 7),
        Badge("month", "🏆", "Month master", "Keep a daily habit going 30 days in a row", best["daily"] >= 30),
        Badge("weekly", "📅", "Steady weeks", "Complete a weekly habit 4 weeks in a row", best["weekly"] >= 4),
        Badge("routine", "🧭", "Routine regular", "Complete routines 10 times", sum(routine_runs) >= 10),
        Badge("tasks", "✅", "Task crusher", "Finish 50 tasks", tasks_done >= 50),
        Badge("deadline", "🎓", "Deadline slayer", "Hand in 5 assignments or exams", deadlines_done >= 5),
        Badge("study", "📚", "Bookworm", "Log 10 hours of study time", study_minutes >= 600),
        Badge("checkin", "💚", "Self-aware", "Do the daily check-in on 7 days", checkin_days >= 7),
        Badge("level5", "⭐", "Graduate", "Reach level 5", info["level"] >= 5),
    ]
    info["badges"] = [b._asdict() for b in badges]
    info["badges_earned"] = sum(b.earned for b in badges)
    return info


def calendar_cells(habit: Habit, today: date, weeks: int = 16) -> List[dict]:
    """Day cells for a GitHub-style calendar, Monday-aligned, oldest first.

    ``state``: ``"future"``, ``"before"`` (habit did not exist), ``"done"``
    (checked off that day), ``"period"`` (period completed on another day),
    ``"skip"`` (period skipped) or ``"miss"``.
    """
    start = today - timedelta(days=today.weekday()) - timedelta(weeks=weeks - 1)
    days_done = {c.completed_at.date() for c in habit.completions}
    done_periods = habit.completed_periods()
    created = habit.created_at.date()

    def state(day: date) -> str:
        if day > today:
            return "future"
        if day < created:
            return "before"
        index = habit.periodicity.period_index(day)
        if day in days_done:
            return "done"
        if index in habit.skips:
            return "skip"
        return "period" if index in done_periods else "miss"

    return [{"day": d.isoformat(), "state": state(d)}
            for d in (start + timedelta(days=i) for i in range(weeks * 7))]
