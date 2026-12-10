"""The core domain classes: :class:`Habit` and :class:`Completion`."""

from __future__ import annotations

from collections import Counter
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
        target: How many check-offs a period needs to count as done
            (e.g. 3 for "work out 3 times a week"). Defaults to 1.
        skips: Indices of periods marked as skipped (rest day, sick, holiday).
            A skipped period keeps the streak alive.
    """

    name: str
    periodicity: Periodicity
    description: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    completions: List[Completion] = field(default_factory=list)
    id: Optional[int] = None
    target: int = 1
    skips: FrozenSet[int] = frozenset()

    def __post_init__(self) -> None:
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("A habit needs a non-empty name.")
        self.target = int(self.target)
        if not 1 <= self.target <= 50:
            raise ValueError("The target must be between 1 and 50 check-offs per period.")
        self.skips = frozenset(self.skips)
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
        completion = Completion(moment, note.strip() if note else None)
        self.completions.append(completion)
        self.completions.sort(key=lambda c: c.completed_at)
        return completion

    # ---------------------------------------------------------------- queries
    def completed_periods(self) -> FrozenSet[int]:
        """Indices of all periods whose target was reached (once, by default), plus skipped periods."""
        counts = Counter(self.periodicity.period_index(c.completed_at) for c in self.completions)
        return frozenset(p for p, n in counts.items() if n >= self.target) | self.skips

    def count_in_period(self, moment: Optional[datetime] = None) -> int:
        """Number of check-offs in the period containing ``moment``."""
        index = self.periodicity.period_index(moment or datetime.now())
        return sum(1 for c in self.completions if self.periodicity.period_index(c.completed_at) == index)

    def is_skipped(self, moment: Optional[datetime] = None) -> bool:
        return self.periodicity.period_index(moment or datetime.now()) in self.skips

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
