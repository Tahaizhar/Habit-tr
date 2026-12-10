"""The core domain classes: :class:`Habit` and :class:`Completion`."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import FrozenSet, List, Optional

from .periodicity import Periodicity


@dataclass(frozen=True)
class Completion:
    """A single check-off of a habit's task.

    Attributes:
        completed_at: Date and time the task was completed.
        note: Optional free text the user attached (e.g. "ran 5 km").
    """

    completed_at: datetime
    note: Optional[str] = None


@dataclass
class Habit:
    """A clearly defined task that must be completed once per period.

    Attributes:
        name: Unique short name of the habit, e.g. ``"Brush teeth"``.
        periodicity: How often the task must be completed.
        description: The task specification.
        created_at: When the habit was created.
        completions: Every check-off, kept sorted by time.
        id: Database id, ``None`` until the habit is stored.
    """

    name: str
    periodicity: Periodicity
    description: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    completions: List[Completion] = field(default_factory=list)
    id: Optional[int] = None

    def __post_init__(self) -> None:
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("A habit needs a non-empty name.")
        if isinstance(self.periodicity, str):
            self.periodicity = Periodicity.parse(self.periodicity)
        self.completions = sorted(self.completions, key=lambda c: c.completed_at)

    # ------------------------------------------------------------------ actions
    def check_off(self, at: Optional[datetime] = None, note: Optional[str] = None) -> Completion:
        """Mark the task as completed at ``at`` (default: now).

        Completing a task more than once in the same period is allowed and
        recorded, but it only counts once towards streaks.

        Raises:
            ValueError: if ``at`` lies before the habit was created.
        """
        moment = at or datetime.now()
        if moment < self.created_at:
            raise ValueError(
                f"Cannot check off '{self.name}' before it was created "
                f"({self.created_at:%Y-%m-%d %H:%M})."
            )
        completion = Completion(moment, (note or "").strip() or None)
        self.completions.append(completion)
        self.completions.sort(key=lambda c: c.completed_at)
        return completion

    # ---------------------------------------------------------------- queries
    def completed_periods(self) -> FrozenSet[int]:
        """Indices of all periods in which the task was completed at least once."""
        return frozenset(self.periodicity.period_index(c.completed_at) for c in self.completions)

    def created_period(self) -> int:
        """Index of the period the habit was created in."""
        return self.periodicity.period_index(self.created_at)

    def is_completed_in_period(self, moment: Optional[datetime] = None) -> bool:
        """Whether the task has been done in the period containing ``moment``."""
        index = self.periodicity.period_index(moment or datetime.now())
        return index in self.completed_periods()

    def last_completion(self) -> Optional[Completion]:
        """The most recent check-off, or ``None``."""
        return self.completions[-1] if self.completions else None

    def __str__(self) -> str:
        return f"{self.name} ({self.periodicity.value})"
