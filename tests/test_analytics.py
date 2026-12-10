"""Tests for the functional analytics module against the 4-week fixture."""

from datetime import date, datetime, timedelta

import pytest

from habit_tracker import Habit, Periodicity
from habit_tracker import analytics as a
from habit_tracker.fixtures import FIXTURE_END, FIXTURE_START, predefined_habits

from .conftest import AFTER_FIXTURE


def test_fixture_has_five_habits_with_daily_and_weekly(habits):
    assert len(habits) == 5
    assert {h.periodicity for h in habits} >= {Periodicity.DAILY, Periodicity.WEEKLY}


def test_fixture_spans_four_weeks(habits):
    moments = [c.completed_at.date() for h in habits for c in h.completions]
    assert min(moments) == FIXTURE_START
    assert max(moments) == FIXTURE_END
    assert (FIXTURE_END - FIXTURE_START).days == 27


def test_all_habits(habits):
    assert a.habit_names(a.all_habits(habits)) == [
        "Brush teeth", "Read 20 pages", "Meditate", "Workout", "Call family"]


def test_habits_by_periodicity(habits):
    assert a.habit_names(a.habits_by_periodicity(habits, Periodicity.DAILY)) == [
        "Brush teeth", "Read 20 pages", "Meditate"]
    assert a.habit_names(a.habits_by_periodicity(habits, "weekly")) == ["Workout", "Call family"]
    assert a.habits_by_periodicity(habits, "monthly") == []


def test_runs():
    assert a.runs([5, 1, 2, 3, 6, 9, 2]) == ((1, 3), (5, 2), (9, 1))
    assert a.runs([]) == ()


@pytest.mark.parametrize("name,expected", [
    ("Brush teeth", 10), ("Read 20 pages", 12), ("Meditate", 6), ("Workout", 4), ("Call family", 2)])
def test_longest_streak_per_habit(by_name, name, expected):
    assert a.longest_streak(by_name[name]) == expected


def test_longest_streak_overall(habits):
    best = a.longest_streak_overall(habits)
    assert (best.habit, best.length) == ("Read 20 pages", 12)
    assert a.longest_streak_overall([]) is None


def test_longest_streaks_leaderboard(habits):
    assert [r.length for r in a.longest_streaks(habits)] == [12, 10, 6, 4, 2]


def test_longest_streak_of_new_habit_is_zero():
    assert a.longest_streak(Habit("New", "daily")) == 0


def test_current_streak_alive_until_period_ends(by_name):
    read = by_name["Read 20 pages"]
    # Last check-off on the final fixture day: still alive the day after...
    assert a.current_streak(read, AFTER_FIXTURE) == 12
    # ...but broken two days later.
    assert a.current_streak(read, datetime(2025, 2, 4, 12)) == 0


def test_current_streak_weekly(by_name):
    assert a.current_streak(by_name["Call family"], datetime(2025, 2, 5)) == 2


def test_missed_periods(by_name):
    brush = by_name["Brush teeth"]
    missed = a.missed_periods(brush, AFTER_FIXTURE)
    assert [date.fromordinal(p) for p in missed] == [date(2025, 1, 16), date(2025, 1, 26)]
    assert len(a.missed_periods(by_name["Call family"], AFTER_FIXTURE)) == 1


def test_running_period_is_never_missed():
    habit = Habit("Plan week", "weekly", created_at=datetime(2025, 1, 6))
    assert a.missed_periods(habit, datetime(2025, 1, 8)) == []


def test_completion_rate(by_name):
    assert a.completion_rate(by_name["Workout"], AFTER_FIXTURE) == 1.0
    assert a.completion_rate(by_name["Call family"], AFTER_FIXTURE) == 0.75
    assert a.completion_rate(by_name["Meditate"], AFTER_FIXTURE) == pytest.approx(22 / 28)


def test_struggle_report_worst_first(habits):
    report = a.struggle_report(habits, AFTER_FIXTURE, days=28)
    # Call family: 3 of 4 weeks (75 %) is worse than Meditate: 22 of 28 days (79 %).
    assert [e.habit for e in report] == ["Call family", "Meditate", "Read 20 pages", "Brush teeth", "Workout"]
    assert report[1].missed == 6 and report[1].due == 28


def test_momentum_score_bounds_and_order(by_name):
    scores = {n: a.momentum_score(h, AFTER_FIXTURE) for n, h in by_name.items()}
    assert all(0 <= s <= 100 for s in scores.values())
    assert scores["Workout"] == 100
    assert scores["Read 20 pages"] > scores["Meditate"]


def test_momentum_rewards_recent_activity():
    created = datetime(2025, 1, 1)
    early = Habit("Early", "daily", created_at=created)
    late = Habit("Late", "daily", created_at=created)
    for day in range(1, 6):
        early.check_off(at=datetime(2025, 1, day))
    for day in range(6, 11):
        late.check_off(at=datetime(2025, 1, day))
    now = datetime(2025, 1, 11, 8)
    assert a.momentum_score(late, now) > a.momentum_score(early, now)


def test_weekday_profile(by_name):
    profile = dict(a.weekday_profile(by_name["Workout"]))
    assert profile == {"Mon": 0, "Tue": 0, "Wed": 3, "Thu": 0, "Fri": 0, "Sat": 2, "Sun": 0}
    assert a.best_weekday(by_name["Workout"]) == "Wed"
    assert a.best_weekday(Habit("x", "daily")) is None


def test_at_risk(habits):
    risky = a.at_risk(habits, AFTER_FIXTURE)
    names = [r.habit for r in risky]
    assert names[0] == "Read 20 pages"  # biggest daily streak at stake first
    assert set(names) == {"Read 20 pages", "Brush teeth", "Meditate", "Workout", "Call family"}
    assert risky[0].deadline == date(2025, 2, 3)


def test_milestones():
    assert a.milestones(0) == ((), 3)
    assert a.milestones(14) == ((3, 7, 14), 30)
    assert a.milestones(1000)[1] is None


def test_heatmap_shape(by_name):
    text = a.heatmap(by_name["Brush teeth"], datetime(2025, 2, 2, 23), weeks=4)
    lines = text.splitlines()
    assert len(lines) == 8  # month row + 7 weekdays
    assert lines[1].startswith("Mon")
    assert lines[4].split() == ["Thu", "█", "·", "█", "█"]  # Thu 2025-01-16 missed (week 2)
    assert lines[7].split() == ["Sun", "█", "█", "·", "█"]  # Sun 2025-01-26 missed (week 3)


def test_analytics_do_not_mutate_input(habits):
    before = [list(h.completions) for h in habits]
    a.struggle_report(habits, AFTER_FIXTURE)
    a.longest_streaks(habits)
    a.at_risk(habits, AFTER_FIXTURE)
    assert [list(h.completions) for h in habits] == before


def test_current_streak_ignores_check_offs_after_now(by_name):
    # As of Wed 2025-01-15, "Read 20 pages" was last missed on 2025-01-10, so the
    # running streak is 11..15 January = 5 days, even though it continues later.
    assert a.current_streak(by_name["Read 20 pages"], datetime(2025, 1, 15, 12)) == 5
    assert a.current_streak(by_name["Brush teeth"], datetime(2025, 1, 15, 12)) == 10


@pytest.mark.parametrize("offset", range(7))
def test_shifted_fixture_keeps_known_answers_for_any_weekday(offset):
    end = date(2026, 11, 30) + timedelta(days=offset)  # Monday ... Sunday
    shifted = predefined_habits(end=end)
    after = datetime.combine(end + timedelta(days=1), datetime.min.time())
    assert [a.longest_streak(h) for h in shifted] == [10, 12, 6, 4, 2]
    assert [len(a.missed_periods(h, after)) for h in shifted] == [2, 3, 6, 0, 1]
    assert all(h.created_at <= c.completed_at and c.completed_at.date() <= end
               for h in shifted for c in h.completions)
