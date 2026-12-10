"""SQLite persistence for habits and their completions."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import List, Optional

from .habit import Completion, Habit
from .periodicity import Periodicity

SCHEMA = """
CREATE TABLE IF NOT EXISTS habit (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    description TEXT    NOT NULL DEFAULT '',
    periodicity TEXT    NOT NULL CHECK (periodicity IN ('daily', 'weekly', 'monthly')),
    created_at  TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS completion (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    habit_id     INTEGER NOT NULL REFERENCES habit(id) ON DELETE CASCADE,
    completed_at TEXT    NOT NULL,
    note         TEXT
);
CREATE INDEX IF NOT EXISTS idx_completion_habit ON completion(habit_id, completed_at);
CREATE TABLE IF NOT EXISTS habit_skip (
    habit_id     INTEGER NOT NULL REFERENCES habit(id) ON DELETE CASCADE,
    period_index INTEGER NOT NULL,
    PRIMARY KEY (habit_id, period_index)
);
"""


class HabitRepository:
    """Stores and loads :class:`Habit` objects in an SQLite database.

    Args:
        path: File path of the database, or ``":memory:"`` for a throwaway
            in-memory database (used by the tests).
    """

    def __init__(self, path: str = "habits.db") -> None:
        self.path = path
        self.connection = sqlite3.connect(path)
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.executescript(SCHEMA)
        columns = {row[1] for row in self.connection.execute("PRAGMA table_info(habit)")}
        if "target" not in columns:  # upgrade a version 1 database
            self.connection.execute("ALTER TABLE habit ADD COLUMN target INTEGER NOT NULL DEFAULT 1")
        self.connection.commit()

    # --------------------------------------------------------------- writes
    def add(self, habit: Habit) -> Habit:
        """Insert a new habit (and any completions it already has).

        Raises:
            ValueError: if a habit with the same name already exists.
        """
        try:
            with self.connection:
                cursor = self.connection.execute(
                    "INSERT INTO habit (name, description, periodicity, created_at, target) VALUES (?, ?, ?, ?, ?)",
                    (habit.name, habit.description, habit.periodicity.value, habit.created_at.isoformat(),
                     habit.target),
                )
                habit.id = cursor.lastrowid
                self.connection.executemany(
                    "INSERT INTO completion (habit_id, completed_at, note) VALUES (?, ?, ?)",
                    [(habit.id, c.completed_at.isoformat(), c.note) for c in habit.completions],
                )
                self.connection.executemany("INSERT INTO habit_skip (habit_id, period_index) VALUES (?, ?)",
                                            [(habit.id, p) for p in habit.skips])
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"A habit named '{habit.name}' already exists.") from exc
        return habit

    def add_completion(self, habit: Habit, completion: Completion) -> None:
        """Persist one completion of a stored habit."""
        if habit.id is None:
            raise ValueError("Store the habit before adding completions.")
        with self.connection:
            self.connection.execute(
                "INSERT INTO completion (habit_id, completed_at, note) VALUES (?, ?, ?)",
                (habit.id, completion.completed_at.isoformat(), completion.note),
            )

    def set_skip(self, habit: Habit, period_index: int, skipped: bool) -> None:
        """Mark (or unmark) one period of a stored habit as skipped."""
        with self.connection:
            if skipped:
                self.connection.execute("INSERT OR IGNORE INTO habit_skip (habit_id, period_index) VALUES (?, ?)",
                                        (habit.id, period_index))
            else:
                self.connection.execute("DELETE FROM habit_skip WHERE habit_id = ? AND period_index = ?",
                                        (habit.id, period_index))

    def update(self, habit: Habit) -> None:
        """Save a stored habit's name, description and target."""
        try:
            with self.connection:
                self.connection.execute("UPDATE habit SET name = ?, description = ?, target = ? WHERE id = ?",
                                        (habit.name, habit.description, habit.target, habit.id))
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"A habit named '{habit.name}' already exists.") from exc

    def delete(self, name: str) -> bool:
        """Delete a habit and all its completions. Returns ``True`` if found."""
        with self.connection:
            cursor = self.connection.execute("DELETE FROM habit WHERE name = ?", (name.strip(),))
        return cursor.rowcount > 0

    # ---------------------------------------------------------------- reads
    def get(self, name: str) -> Optional[Habit]:
        """Load one habit by name (case insensitive), or ``None``."""
        row = self.connection.execute(
            "SELECT id, name, description, periodicity, created_at, target FROM habit WHERE name = ?",
            (name.strip(),),
        ).fetchone()
        return self._build(row) if row else None

    def all(self) -> List[Habit]:
        """Load every habit, ordered by creation time."""
        rows = self.connection.execute(
            "SELECT id, name, description, periodicity, created_at, target FROM habit ORDER BY created_at, id"
        ).fetchall()
        return [self._build(row) for row in rows]

    def _build(self, row: tuple) -> Habit:
        habit_id, name, description, periodicity, created_at, target = row
        completions = [
            Completion(datetime.fromisoformat(at), note)
            for at, note in self.connection.execute(
                "SELECT completed_at, note FROM completion WHERE habit_id = ? ORDER BY completed_at",
                (habit_id,),
            )
        ]
        return Habit(
            name=name,
            periodicity=Periodicity(periodicity),
            description=description,
            created_at=datetime.fromisoformat(created_at),
            completions=completions,
            id=habit_id,
            target=target,
            skips=frozenset(p for (p,) in self.connection.execute(
                "SELECT period_index FROM habit_skip WHERE habit_id = ?", (habit_id,))),
        )

    def close(self) -> None:
        """Close the database connection."""
        self.connection.close()

    def __enter__(self) -> "HabitRepository":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()
