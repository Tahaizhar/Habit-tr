"""Application service that ties the domain objects to persistence."""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from .db import HabitRepository
from .habit import Completion, Habit
from .periodicity import Periodicity


class HabitNotFoundError(LookupError):
    """Raised when a habit name does not exist."""


class HabitTracker:
    """High level API used by the CLI: create, delete, check off and list habits."""

    def __init__(self, repository: HabitRepository) -> None:
        self.repository = repository

    def create(
        self,
        name: str,
        periodicity: "Periodicity | str",
        description: str = "",
        created_at: Optional[datetime] = None,
        target: int = 1,
    ) -> Habit:
        """Create and store a new habit (``target``: check-offs needed per period)."""
        habit = Habit(
            name=name,
            periodicity=periodicity if isinstance(periodicity, Periodicity) else Periodicity.parse(periodicity),
            description=description,
            created_at=created_at or datetime.now(),
            target=target,
        )
        return self.repository.add(habit)

    def get(self, name: str) -> Habit:
        """Return the habit called ``name`` or raise :class:`HabitNotFoundError`."""
        habit = self.repository.get(name)
        if habit is None:
            raise HabitNotFoundError(f"No habit named '{name}'.")
        return habit

    def delete(self, name: str) -> None:
        """Delete a habit and its history."""
        if not self.repository.delete(name):
            raise HabitNotFoundError(f"No habit named '{name}'.")

    def check_off(self, name: str, at: Optional[datetime] = None, note: Optional[str] = None) -> Completion:
        """Complete the task of habit ``name`` now (or at ``at``) and persist it."""
        habit = self.get(name)
        completion = habit.check_off(at=at, note=note)
        self.repository.add_completion(habit, completion)
        return completion

    def skip(self, name: str, at: Optional[datetime] = None, skipped: bool = True) -> Habit:
        """Mark the period containing ``at`` as skipped (rest day, holiday); it keeps the streak alive."""
        habit = self.get(name)
        moment = at or datetime.now()
        if skipped and moment < habit.created_at.replace(hour=0, minute=0, second=0, microsecond=0):
            raise ValueError(f"'{habit.name}' did not exist yet on {moment:%Y-%m-%d}.")
        self.repository.set_skip(habit, habit.periodicity.period_index(moment), skipped)
        return self.get(name)

    def edit(self, name: str, new_name: Optional[str] = None, description: Optional[str] = None,
             target: Optional[int] = None) -> Habit:
        """Rename a habit or change its description or target."""
        habit = self.get(name)
        updated = Habit(new_name if new_name is not None else habit.name, habit.periodicity,
                        description if description is not None else habit.description, habit.created_at,
                        habit.completions, habit.id, target if target is not None else habit.target, habit.skips)
        self.repository.update(updated)
        return updated

    def habits(self) -> List[Habit]:
        """All stored habits."""
        return self.repository.all()
