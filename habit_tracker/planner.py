"""Daily tasks and routines.

* A :class:`Task` is a one-off to-do planned for one calendar day
  ("Submit OOFPP portfolio", "Buy groceries"). Unfinished tasks from earlier
  days show up as *overdue* until you complete, move or delete them.
* A :class:`Routine` is a named, ordered list of :class:`RoutineStep` objects
  you do together, e.g. a *Morning routine*. A step is either a plain step
  ("Make bed") or linked to a habit ("Brush teeth"). Ticking a linked step
  checks off the habit too, so routines feed straight into habit streaks.
  When every step of a routine is done on a day, that day counts as a
  routine *run*, and consecutive runs form the routine's streak.

Persistence lives in :class:`PlannerRepository` (same SQLite file as the
habits) and the use cases in :class:`Planner`.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Sequence, Set

from . import analytics
from .tracker import HabitNotFoundError, HabitTracker

PRIORITIES = ("high", "normal", "low")
CATEGORIES = ("university", "work", "personal", "health", "finance", "social", "other")
KINDS = ("todo", "assignment", "exam")
TIMES_OF_DAY = ("morning", "afternoon", "evening", "anytime")


class PlannerNotFoundError(LookupError):
    """Raised when a task or routine does not exist."""


# ------------------------------------------------------------------ domain
@dataclass
class Task:
    """A one-off to-do for a given day."""

    title: str
    day: date
    priority: str = "normal"
    note: str = ""
    done_at: Optional[datetime] = None
    created_at: datetime = field(default_factory=datetime.now)
    id: Optional[int] = None
    category: str = "personal"
    kind: str = "todo"
    course: str = ""

    def __post_init__(self) -> None:
        self.title = self.title.strip()
        if not self.title:
            raise ValueError("A task needs a non-empty title.")
        self.priority = parse_priority(self.priority)
        self.category = parse_choice(self.category, CATEGORIES, "category", "personal")
        self.kind = parse_choice(self.kind, KINDS, "kind", "todo")
        self.course = (self.course or "").strip()
        if self.kind != "todo" and self.category == "personal":
            self.category = "university"

    @property
    def is_deadline(self) -> bool:
        """Assignments and exams are deadlines."""
        return self.kind != "todo"

    def days_left(self, today: date) -> int:
        return (self.day - today).days

    @property
    def done(self) -> bool:
        return self.done_at is not None

    def complete(self, at: Optional[datetime] = None) -> None:
        self.done_at = at or datetime.now()

    def reopen(self) -> None:
        self.done_at = None

    def is_overdue(self, today: date) -> bool:
        """Not done and planned for a day before ``today``."""
        return not self.done and self.day < today

    def to_dict(self) -> dict:
        return {"id": self.id, "title": self.title, "day": self.day.isoformat(), "priority": self.priority,
                "note": self.note, "done": self.done, "category": self.category, "kind": self.kind,
                "course": self.course,
                "done_at": self.done_at.isoformat() if self.done_at else None}


@dataclass
class RoutineStep:
    """One step of a routine; ``habit`` is the linked habit's name, if any."""

    label: str
    habit: Optional[str] = None
    id: Optional[int] = None

    def __post_init__(self) -> None:
        self.label = (self.label or self.habit or "").strip()
        if not self.label:
            raise ValueError("A routine step needs a label or a habit.")


@dataclass
class Routine:
    """A named, ordered group of steps done together."""

    name: str
    time_of_day: str = "anytime"
    steps: List[RoutineStep] = field(default_factory=list)
    runs: List[date] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)
    id: Optional[int] = None

    def __post_init__(self) -> None:
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("A routine needs a non-empty name.")
        self.time_of_day = parse_time_of_day(self.time_of_day)

    def streak(self, today: date) -> int:
        """Consecutive days the full routine was done, ending today (or yesterday)."""
        days = {d.toordinal() for d in self.runs}
        last = today.toordinal() if today.toordinal() in days else today.toordinal() - 1
        return next((length for start, length in analytics.runs(days) if start + length - 1 == last), 0)

    def longest_streak(self) -> int:
        return max((length for _, length in analytics.runs(d.toordinal() for d in self.runs)), default=0)


def parse_choice(text: Optional[str], options: Sequence[str], what: str, default: Optional[str] = None) -> str:
    """Match ``text`` against ``options`` by full name or unique prefix (empty text gives ``default``)."""
    value = (text or "").strip().lower() or (default or options[0])
    match = [o for o in options if o == value] or [o for o in options if o.startswith(value)]
    if len(match) != 1:
        raise ValueError(f"Unknown {what} '{text}'. Choose one of: {', '.join(options)}.")
    return match[0]


def parse_priority(text: str) -> str:
    value = (text or "normal").strip().lower()
    match = [p for p in PRIORITIES if p == value or p[0] == value]
    if not match:
        raise ValueError(f"Unknown priority '{text}'. Choose one of: {', '.join(PRIORITIES)}.")
    return match[0]


def parse_time_of_day(text: str) -> str:
    value = (text or "anytime").strip().lower()
    match = [t for t in TIMES_OF_DAY if t == value or t[0] == value]
    if not match:
        raise ValueError(f"Unknown time of day '{text}'. Choose one of: {', '.join(TIMES_OF_DAY)}.")
    return match[0]


def parse_day(text: Optional[str], today: date) -> date:
    """Parse ``today``, ``tomorrow``, ``yesterday``, ``+N`` or ``YYYY-MM-DD``."""
    if not text:
        return today
    value = text.strip().lower()
    relative = {"today": 0, "tomorrow": 1, "yesterday": -1}
    if value in relative:
        return today + timedelta(days=relative[value])
    if value.startswith("+") and value[1:].isdigit():
        return today + timedelta(days=int(value[1:]))
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Invalid day '{text}', use YYYY-MM-DD, today, tomorrow or +N.") from exc


def sort_tasks(tasks: Sequence[Task]) -> List[Task]:
    """Open tasks first, then by priority, day and creation order."""
    return sorted(tasks, key=lambda t: (t.done, PRIORITIES.index(t.priority), t.day, t.id or 0))


# ------------------------------------------------------------- persistence
SCHEMA = """
CREATE TABLE IF NOT EXISTS task (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    title      TEXT NOT NULL,
    day        TEXT NOT NULL,
    priority   TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('high', 'normal', 'low')),
    note       TEXT NOT NULL DEFAULT '',
    done_at    TEXT,
    created_at TEXT NOT NULL,
    category   TEXT NOT NULL DEFAULT 'personal',
    kind       TEXT NOT NULL DEFAULT 'todo',
    course     TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_task_day ON task(day);
CREATE TABLE IF NOT EXISTS routine (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    time_of_day TEXT NOT NULL DEFAULT 'anytime',
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS routine_step (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    routine_id INTEGER NOT NULL REFERENCES routine(id) ON DELETE CASCADE,
    position   INTEGER NOT NULL,
    label      TEXT NOT NULL,
    habit_id   INTEGER REFERENCES habit(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS routine_step_log (
    step_id INTEGER NOT NULL REFERENCES routine_step(id) ON DELETE CASCADE,
    day     TEXT NOT NULL,
    PRIMARY KEY (step_id, day)
);
CREATE TABLE IF NOT EXISTS routine_run (
    routine_id INTEGER NOT NULL REFERENCES routine(id) ON DELETE CASCADE,
    day        TEXT NOT NULL,
    PRIMARY KEY (routine_id, day)
);
"""


class PlannerRepository:
    """Stores tasks and routines in the habit tracker's SQLite connection."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.executescript(SCHEMA)
        self.connection.commit()

    # tasks
    def add_task(self, task: Task) -> Task:
        with self.connection:
            cur = self.connection.execute(
                "INSERT INTO task (title, day, priority, note, done_at, created_at, category, kind, course) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (task.title, task.day.isoformat(), task.priority, task.note,
                 task.done_at.isoformat() if task.done_at else None, task.created_at.isoformat(),
                 task.category, task.kind, task.course))
        task.id = cur.lastrowid
        return task

    def save_task(self, task: Task) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE task SET title = ?, day = ?, priority = ?, note = ?, done_at = ?, category = ?, kind = ?, "
                "course = ? WHERE id = ?",
                (task.title, task.day.isoformat(), task.priority, task.note,
                 task.done_at.isoformat() if task.done_at else None, task.category, task.kind, task.course,
                 task.id))

    def delete_task(self, task_id: int) -> bool:
        with self.connection:
            return self.connection.execute("DELETE FROM task WHERE id = ?", (task_id,)).rowcount > 0

    def get_task(self, task_id: int) -> Optional[Task]:
        rows = self._tasks("WHERE id = ?", (task_id,))
        return rows[0] if rows else None

    def tasks_on(self, day: date) -> List[Task]:
        return self._tasks("WHERE day = ?", (day.isoformat(),))

    def open_tasks_before(self, day: date) -> List[Task]:
        return self._tasks("WHERE day < ? AND done_at IS NULL", (day.isoformat(),))

    def all_tasks(self) -> List[Task]:
        return self._tasks("", ())

    def _tasks(self, where: str, params: tuple) -> List[Task]:
        rows = self.connection.execute(
            "SELECT id, title, day, priority, note, done_at, created_at, category, kind, course "
            f"FROM task {where} ORDER BY day, id", params)
        return [Task(title, date.fromisoformat(day), priority, note,
                     datetime.fromisoformat(done_at) if done_at else None, datetime.fromisoformat(created), tid,
                     category, kind, course)
                for tid, title, day, priority, note, done_at, created, category, kind, course in rows]

    def deadlines_between(self, start: date, end: date) -> List[Task]:
        return self._tasks("WHERE kind != 'todo' AND done_at IS NULL AND day BETWEEN ? AND ?",
                           (start.isoformat(), end.isoformat()))

    # routines
    def add_routine(self, routine: Routine) -> Routine:
        try:
            with self.connection:
                cur = self.connection.execute(
                    "INSERT INTO routine (name, time_of_day, created_at) VALUES (?, ?, ?)",
                    (routine.name, routine.time_of_day, routine.created_at.isoformat()))
                routine.id = cur.lastrowid
                for step in routine.steps:
                    self._insert_step(routine.id, step)
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"A routine named '{routine.name}' already exists.") from exc
        return routine

    def add_step(self, routine: Routine, step: RoutineStep) -> RoutineStep:
        with self.connection:
            self._insert_step(routine.id, step)
        routine.steps.append(step)
        return step

    def _insert_step(self, routine_id: int, step: RoutineStep) -> None:
        habit_id = None
        if step.habit:
            row = self.connection.execute("SELECT id, name FROM habit WHERE name = ?", (step.habit.strip(),)).fetchone()
            if row is None:
                raise HabitNotFoundError(f"No habit named '{step.habit}'.")
            habit_id, step.habit = row
        position = self.connection.execute(
            "SELECT COALESCE(MAX(position), 0) + 1 FROM routine_step WHERE routine_id = ?", (routine_id,)).fetchone()[0]
        cur = self.connection.execute(
            "INSERT INTO routine_step (routine_id, position, label, habit_id) VALUES (?, ?, ?, ?)",
            (routine_id, position, step.label, habit_id))
        step.id = cur.lastrowid

    def remove_step(self, step_id: int) -> bool:
        with self.connection:
            return self.connection.execute("DELETE FROM routine_step WHERE id = ?", (step_id,)).rowcount > 0

    def delete_routine(self, name: str) -> bool:
        with self.connection:
            return self.connection.execute("DELETE FROM routine WHERE name = ?", (name.strip(),)).rowcount > 0

    def get_routine(self, name: str) -> Optional[Routine]:
        rows = self._routines("WHERE r.name = ?", (name.strip(),))
        return rows[0] if rows else None

    def all_routines(self) -> List[Routine]:
        return self._routines("", ())

    def _routines(self, where: str, params: tuple) -> List[Routine]:
        order = "CASE time_of_day WHEN 'morning' THEN 0 WHEN 'afternoon' THEN 1 WHEN 'evening' THEN 2 ELSE 3 END"
        routines = [
            Routine(name, tod, created_at=datetime.fromisoformat(created), id=rid)
            for rid, name, tod, created in self.connection.execute(
                f"SELECT r.id, r.name, r.time_of_day, r.created_at FROM routine r {where} ORDER BY {order}, r.id",
                params)
        ]
        for routine in routines:
            routine.steps = [
                RoutineStep(label, habit, sid) for sid, label, habit in self.connection.execute(
                    "SELECT s.id, s.label, h.name FROM routine_step s LEFT JOIN habit h ON h.id = s.habit_id "
                    "WHERE s.routine_id = ? ORDER BY s.position, s.id", (routine.id,))
            ]
            routine.runs = [date.fromisoformat(d) for (d,) in self.connection.execute(
                "SELECT day FROM routine_run WHERE routine_id = ? ORDER BY day", (routine.id,))]
        return routines

    def logged_steps(self, routine: Routine, day: date) -> Set[int]:
        return {sid for (sid,) in self.connection.execute(
            "SELECT l.step_id FROM routine_step_log l JOIN routine_step s ON s.id = l.step_id "
            "WHERE s.routine_id = ? AND l.day = ?", (routine.id, day.isoformat()))}

    def log_step(self, step_id: int, day: date, done: bool) -> None:
        with self.connection:
            if done:
                self.connection.execute("INSERT OR IGNORE INTO routine_step_log (step_id, day) VALUES (?, ?)",
                                        (step_id, day.isoformat()))
            else:
                self.connection.execute("DELETE FROM routine_step_log WHERE step_id = ? AND day = ?",
                                        (step_id, day.isoformat()))

    def set_run(self, routine: Routine, day: date, done: bool) -> None:
        with self.connection:
            if done:
                self.connection.execute("INSERT OR IGNORE INTO routine_run (routine_id, day) VALUES (?, ?)",
                                        (routine.id, day.isoformat()))
            else:
                self.connection.execute("DELETE FROM routine_run WHERE routine_id = ? AND day = ?",
                                        (routine.id, day.isoformat()))


# ----------------------------------------------------------------- service
class Planner:
    """Use cases for tasks and routines, built on top of a :class:`HabitTracker`."""

    def __init__(self, tracker: HabitTracker) -> None:
        self.tracker = tracker
        self.repository = PlannerRepository(tracker.repository.connection)

    # tasks
    def add_task(self, title: str, day: date, priority: str = "normal", note: str = "",
                 category: str = "personal", kind: str = "todo", course: str = "") -> Task:
        return self.repository.add_task(Task(title, day, priority, (note or "").strip(),
                                             category=category, kind=kind, course=course))

    def deadlines(self, today: date, days: int = 14) -> List[Task]:
        """Open assignments and exams due from today up to ``days`` ahead, soonest first."""
        return self.repository.deadlines_between(today, today + timedelta(days=days))

    def task(self, task_id: int) -> Task:
        task = self.repository.get_task(task_id)
        if task is None:
            raise PlannerNotFoundError(f"No task with id {task_id}.")
        return task

    def complete_task(self, task_id: int, at: Optional[datetime] = None) -> Task:
        task = self.task(task_id)
        task.complete(at)
        self.repository.save_task(task)
        return task

    def reopen_task(self, task_id: int) -> Task:
        task = self.task(task_id)
        task.reopen()
        self.repository.save_task(task)
        return task

    def edit_task(self, task_id: int, title: Optional[str] = None, priority: Optional[str] = None,
                  category: Optional[str] = None, note: Optional[str] = None) -> Task:
        """Change a task's title, priority, category or note (``None`` keeps the old value)."""
        task = self.task(task_id)
        updated = Task(title if title is not None else task.title, task.day,
                       priority if priority is not None else task.priority,
                       (note if note is not None else task.note).strip(), task.done_at, task.created_at, task.id,
                       category if category is not None else task.category, task.kind, task.course)
        self.repository.save_task(updated)
        return updated

    def move_task(self, task_id: int, day: date) -> Task:
        task = self.task(task_id)
        task.day = day
        self.repository.save_task(task)
        return task

    def delete_task(self, task_id: int) -> None:
        if not self.repository.delete_task(task_id):
            raise PlannerNotFoundError(f"No task with id {task_id}.")

    def tasks_on(self, day: date) -> List[Task]:
        return sort_tasks(self.repository.tasks_on(day))

    def overdue(self, today: date) -> List[Task]:
        return sort_tasks(self.repository.open_tasks_before(today))

    def carry_over(self, today: date) -> List[Task]:
        """Move every overdue task to ``today``."""
        moved = self.overdue(today)
        for task in moved:
            task.day = today
            self.repository.save_task(task)
        return moved

    # routines
    def create_routine(self, name: str, time_of_day: str = "anytime",
                       steps: Sequence[RoutineStep] = ()) -> Routine:
        return self.repository.add_routine(Routine(name, time_of_day, list(steps)))

    def routine(self, name: str) -> Routine:
        routine = self.repository.get_routine(name)
        if routine is None:
            raise PlannerNotFoundError(f"No routine named '{name}'.")
        return routine

    def routines(self, moment: Optional[datetime] = None) -> List[Routine]:
        """All routines. With ``moment``, first record or clear that day's run, so a routine
        completed through its habits (checked off elsewhere) still counts towards the streak."""
        if moment is not None:
            for routine in self.repository.all_routines():
                self.repository.set_run(routine, moment.date(), self.is_routine_done(routine, moment))
        return self.repository.all_routines()

    def add_step(self, name: str, label: str = "", habit: Optional[str] = None) -> RoutineStep:
        return self.repository.add_step(self.routine(name), RoutineStep(label, habit))

    def remove_step(self, name: str, number: int) -> RoutineStep:
        routine = self.routine(name)
        step = self._step_by_number(routine, number)
        self.repository.remove_step(step.id)
        return step

    def delete_routine(self, name: str) -> None:
        if not self.repository.delete_routine(name):
            raise PlannerNotFoundError(f"No routine named '{name}'.")

    def step_status(self, routine: Routine, moment: datetime) -> Dict[int, bool]:
        """Map step id -> done on the day of ``moment``.

        A linked step also counts as done when its habit is already completed
        in the current period (e.g. you brushed your teeth outside the routine).
        """
        logged = self.repository.logged_steps(routine, moment.date())
        habits = {h.name.lower(): h for h in self.tracker.habits()}
        def done(step: RoutineStep) -> bool:
            habit = habits.get(step.habit.lower()) if step.habit else None
            return step.id in logged or bool(habit and habit.is_completed_in_period(moment))
        return {step.id: done(step) for step in routine.steps}

    def is_routine_done(self, routine: Routine, moment: datetime) -> bool:
        status = self.step_status(routine, moment)
        return bool(status) and all(status.values())

    def tick_step(self, name: str, number: int, moment: datetime, done: bool = True) -> Routine:
        """Tick (or untick) step ``number`` (1-based) of a routine on ``moment``'s day."""
        routine = self.routine(name)
        step = self._step_by_number(routine, number)
        if not done and step.habit:
            habit = self.tracker.get(step.habit)
            if habit.is_completed_in_period(moment):
                raise ValueError(f"'{habit.name}' is already checked off this {habit.periodicity.noun}, "
                                 "and habit check-offs are kept for your streak, so this step stays ticked.")
        if done and step.habit:
            habit = self.tracker.get(step.habit)
            if not habit.is_completed_in_period(moment):
                self.tracker.check_off(step.habit, at=moment, note=f"via {routine.name}")
        self.repository.log_step(step.id, moment.date(), done)
        return self._sync_run(routine.name, moment)

    def complete_routine(self, name: str, moment: datetime) -> Routine:
        """Tick every step that is not done yet."""
        routine = self.routine(name)
        if not routine.steps:
            raise ValueError(f"'{routine.name}' has no steps yet. Add one first.")
        status = self.step_status(routine, moment)
        for number, step in enumerate(routine.steps, 1):
            if not status[step.id]:
                self.tick_step(name, number, moment)
        return self._sync_run(name, moment)

    def _sync_run(self, name: str, moment: datetime) -> Routine:
        routine = self.routine(name)
        self.repository.set_run(routine, moment.date(), self.is_routine_done(routine, moment))
        return self.routine(name)

    @staticmethod
    def _step_by_number(routine: Routine, number: int) -> RoutineStep:
        if not 1 <= number <= len(routine.steps):
            raise ValueError(f"'{routine.name}' has {len(routine.steps)} step(s); pick 1-{len(routine.steps)}.")
        return routine.steps[number - 1]


def seed_planner(planner: Planner, today: date) -> None:
    """Add example student routines, tasks and deadlines, if there are none yet."""
    names = {h.name.lower() for h in planner.tracker.habits()}
    linked = lambda *habits: [RoutineStep("", h) for h in habits if h.lower() in names]
    if not planner.routines():
        planner.create_routine("Morning routine", "morning",
                               [RoutineStep("Drink a glass of water"), RoutineStep("Make the bed")]
                               + linked("Brush teeth", "Meditate")
                               + [RoutineStep("Check today's classes, shifts and deadlines")])
        planner.create_routine("Before work shift", "afternoon",
                               [RoutineStep("Pack work uniform / laptop"), RoutineStep("Eat a proper meal"),
                                RoutineStep("Fill water bottle"), RoutineStep("Phone on silent for uni chats")])
        planner.create_routine("Study block", "anytime",
                               [RoutineStep("Phone in another room"), RoutineStep("Pick ONE task from the list"),
                                RoutineStep("25 min focus + 5 min break, x4"), RoutineStep("Log the study session")])
        planner.create_routine("Evening wind-down", "evening",
                               linked("Read 20 pages")
                               + [RoutineStep("Log today's check-in (sleep, water, mood)"),
                                  RoutineStep("Plan tomorrow's tasks"), RoutineStep("Screens off by 23:30")])
    if not planner.repository.all_tasks():
        planner.add_task("Review this week's lecture notes", today, "high", category="university")
        planner.add_task("Buy groceries", today, category="personal")
        planner.add_task("Send availability for next week's shifts", today, category="work")
        planner.add_task("Pay phone bill", today + timedelta(days=2), category="finance")
        planner.add_task("OOFPP portfolio submission", today + timedelta(days=5), "high",
                         kind="assignment", course="OOFPP")
        planner.add_task("Statistics midterm", today + timedelta(days=12), "high", kind="exam",
                         course="Statistics")
