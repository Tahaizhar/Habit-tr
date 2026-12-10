"""Shared pytest fixtures: the 4-week example data and an in-memory database."""

from datetime import datetime

import pytest

from habit_tracker.db import HabitRepository
from habit_tracker.fixtures import predefined_habits
from habit_tracker.tracker import HabitTracker

# One day after the fixture ends (Monday 2025-02-03, 12:00).
AFTER_FIXTURE = datetime(2025, 2, 3, 12, 0)


@pytest.fixture
def habits():
    """Fresh copies of the five predefined habits."""
    return predefined_habits()


@pytest.fixture
def by_name(habits):
    """The predefined habits keyed by name."""
    return {h.name: h for h in habits}


@pytest.fixture
def repository():
    """An empty in-memory database."""
    repo = HabitRepository(":memory:")
    yield repo
    repo.close()


@pytest.fixture
def seeded_tracker(repository, habits):
    """A tracker whose database holds the predefined habits."""
    for habit in habits:
        repository.add(habit)
    return HabitTracker(repository)
