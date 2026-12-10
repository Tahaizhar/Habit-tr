"""Tests for the Habit class and periodicity arithmetic."""

from datetime import date, datetime

import pytest

from habit_tracker import Habit, Periodicity


def test_period_index_daily_consecutive():
    p = Periodicity.DAILY
    assert p.period_index(date(2025, 1, 2)) - p.period_index(date(2025, 1, 1)) == 1


def test_period_index_weekly_monday_to_sunday():
    p = Periodicity.WEEKLY
    monday, sunday, next_monday = date(2025, 1, 6), date(2025, 1, 12), date(2025, 1, 13)
    assert p.period_index(monday) == p.period_index(sunday)
    assert p.period_index(next_monday) == p.period_index(monday) + 1
    assert p.period_start(p.period_index(sunday)) == monday
    assert p.period_end(p.period_index(monday)) == sunday


def test_period_index_monthly_across_year():
    p = Periodicity.MONTHLY
    assert p.period_index(date(2025, 1, 31)) == p.period_index(date(2024, 12, 1)) + 1
    assert p.period_end(p.period_index(date(2024, 2, 10))) == date(2024, 2, 29)


@pytest.mark.parametrize("text,expected", [("daily", Periodicity.DAILY), ("W", Periodicity.WEEKLY),
                                           (" Monthly ", Periodicity.MONTHLY)])
def test_parse_periodicity(text, expected):
    assert Periodicity.parse(text) is expected


def test_parse_periodicity_rejects_unknown():
    with pytest.raises(ValueError):
        Periodicity.parse("hourly")


def test_habit_tracks_creation_and_completion_times():
    created = datetime(2025, 1, 1, 8, 0)
    habit = Habit("Stretch", Periodicity.DAILY, "Stretch 5 min", created_at=created)
    done = habit.check_off(at=datetime(2025, 1, 1, 9, 30), note="morning")
    assert habit.created_at == created
    assert habit.completions == [done]
    assert done.completed_at == datetime(2025, 1, 1, 9, 30)
    assert done.note == "morning"


def test_check_off_completes_current_period_only():
    habit = Habit("Stretch", "daily", created_at=datetime(2025, 1, 1))
    habit.check_off(at=datetime(2025, 1, 2, 10))
    assert habit.is_completed_in_period(datetime(2025, 1, 2, 23, 59))
    assert not habit.is_completed_in_period(datetime(2025, 1, 3, 0, 1))


def test_multiple_check_offs_in_one_period_count_once():
    habit = Habit("Water", "daily", created_at=datetime(2025, 1, 1))
    habit.check_off(at=datetime(2025, 1, 1, 9))
    habit.check_off(at=datetime(2025, 1, 1, 18))
    assert len(habit.completions) == 2
    assert len(habit.completed_periods()) == 1


def test_cannot_check_off_before_creation():
    habit = Habit("Water", "daily", created_at=datetime(2025, 1, 5))
    with pytest.raises(ValueError):
        habit.check_off(at=datetime(2025, 1, 4))


def test_empty_name_rejected():
    with pytest.raises(ValueError):
        Habit("   ", Periodicity.DAILY)


def test_completions_are_kept_sorted():
    habit = Habit("Water", "daily", created_at=datetime(2025, 1, 1))
    habit.check_off(at=datetime(2025, 1, 3))
    habit.check_off(at=datetime(2025, 1, 2))
    assert habit.last_completion().completed_at == datetime(2025, 1, 3)


def test_blank_note_is_stored_as_none():
    habit = Habit("Water", "daily", created_at=datetime(2025, 1, 1))
    assert habit.check_off(at=datetime(2025, 1, 1, 9), note="   ").note is None
    assert habit.check_off(at=datetime(2025, 1, 1, 10), note=" 2 l ").note == "2 l"
