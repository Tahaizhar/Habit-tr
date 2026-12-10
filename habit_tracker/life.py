"""Student life tracking: timetable, daily check-in, study sessions and money.

Built for a student who also works:

* :class:`Event`: a class, lecture, work shift or other fixed slot. Either
  weekly (every Monday 10:00-12:00) or one-off (on 2026-12-14).
  Shifts can carry an hourly rate, so the app can tell you hours worked and
  expected pay.
* Daily check-in: sleep, water, mood, energy, exercise, meals and screen
  time, each with a target (see :data:`METRICS`).
* :class:`StudySession`: minutes studied per course.
* :class:`MoneyEntry`: income and expenses by category, with optional
  monthly limits per expense category.

Summaries are pure functions over these objects (functional style, like
:mod:`habit_tracker.analytics`). Persistence is :class:`LifeRepository`.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

from .planner import parse_choice

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
EVENT_KINDS = ("class", "shift", "study", "exam", "social", "other")
EXPENSE_CATEGORIES = ("food", "rent", "transport", "uni", "bills", "shopping", "fun", "health", "other")
INCOME_CATEGORIES = ("salary", "allowance", "scholarship", "gift", "other")


class Metric(NamedTuple):
    key: str
    label: str
    unit: str
    target: float
    higher_is_better: bool = True
    minimum: float = 0
    maximum: float = 24 * 60


#: What the daily check-in tracks, with sensible targets for a student.
METRICS: Tuple[Metric, ...] = (
    Metric("sleep", "Sleep", "h", 8, True, 0, 24),
    Metric("water", "Water", "glasses", 8, True, 0, 40),
    Metric("mood", "Mood", "/5", 4, True, 1, 5),
    Metric("energy", "Energy", "/5", 4, True, 1, 5),
    Metric("exercise", "Exercise", "min", 30, True, 0, 600),
    Metric("meals", "Proper meals", "", 3, True, 0, 10),
    Metric("screen", "Phone screen time", "h", 4, False, 0, 24),
)
METRIC_BY_KEY = {m.key: m for m in METRICS}


# ------------------------------------------------------------------ domain
def parse_hhmm(text: str) -> time:
    try:
        hour, minute = (int(x) for x in text.strip().split(":"))
        return time(hour, minute)
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"Invalid time '{text}', use HH:MM.") from exc


def parse_weekday(text: str) -> int:
    return WEEKDAYS.index(parse_choice(text.strip()[:3], WEEKDAYS, "weekday"))


@dataclass
class Event:
    """A timetable slot: weekly (``weekday`` set) or one-off (``on`` set)."""

    title: str
    kind: str
    start: time
    end: time
    weekday: Optional[int] = None
    on: Optional[date] = None
    location: str = ""
    hourly_rate: float = 0.0
    id: Optional[int] = None

    def __post_init__(self) -> None:
        self.title = self.title.strip()
        if not self.title:
            raise ValueError("An event needs a title.")
        self.kind = parse_choice(self.kind, EVENT_KINDS, "event kind")
        if (self.weekday is None) == (self.on is None):
            raise ValueError("Give either a weekday (weekly) or a date (one-off), not both.")
        if self.end <= self.start:
            raise ValueError("An event must end after it starts.")
        if self.hourly_rate < 0:
            raise ValueError("Hourly rate cannot be negative.")

    def occurs_on(self, day: date) -> bool:
        return self.on == day if self.on else day.weekday() == self.weekday

    @property
    def hours(self) -> float:
        start = datetime.combine(date.min, self.start)
        return (datetime.combine(date.min, self.end) - start).seconds / 3600

    @property
    def pay(self) -> float:
        return round(self.hours * self.hourly_rate, 2)

    @property
    def when(self) -> str:
        day = WEEKDAYS[self.weekday].title() + " weekly" if self.on is None else self.on.isoformat()
        return f"{day} {self.start:%H:%M}-{self.end:%H:%M}"

    def to_dict(self) -> dict:
        return {"id": self.id, "title": self.title, "kind": self.kind, "start": f"{self.start:%H:%M}",
                "end": f"{self.end:%H:%M}", "weekday": self.weekday, "on": self.on.isoformat() if self.on else None,
                "location": self.location, "hourly_rate": self.hourly_rate, "hours": self.hours,
                "pay": self.pay, "when": self.when}


@dataclass(frozen=True)
class StudySession:
    day: date
    course: str
    minutes: int
    note: str = ""
    id: Optional[int] = None


@dataclass(frozen=True)
class MoneyEntry:
    day: date
    amount: float
    category: str
    is_income: bool = False
    note: str = ""
    id: Optional[int] = None

    @property
    def signed(self) -> float:
        return self.amount if self.is_income else -self.amount


# ---------------------------------------------------- pure summary functions
def agenda(events: Iterable[Event], day: date) -> List[Event]:
    """Events happening on ``day``, by start time."""
    return sorted((e for e in events if e.occurs_on(day)), key=lambda e: (e.start, e.title))


def clashes(events: Sequence[Event]) -> List[int]:
    """Ids of events on the same day whose times overlap (e.g. a shift during a class)."""
    ordered = sorted(events, key=lambda e: e.start)
    return sorted({e.id for i, a in enumerate(ordered) for b in ordered[i + 1:] if b.start < a.end
                   for e in (a, b)})


def days_of_week(day: date) -> List[date]:
    monday = day - timedelta(days=day.weekday())
    return [monday + timedelta(days=i) for i in range(7)]


def week_agenda(events: Sequence[Event], day: date) -> List[Tuple[date, List[Event]]]:
    return [(d, agenda(events, d)) for d in days_of_week(day)]


def work_summary(events: Sequence[Event], start: date, end: date) -> Dict[str, float]:
    """Planned shift count, hours and pay between ``start`` and ``end`` (inclusive)."""
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    shifts = [e for d in days for e in agenda(events, d) if e.kind == "shift"]
    return {"shifts": len(shifts), "hours": round(sum(e.hours for e in shifts), 2),
            "pay": round(sum(e.pay for e in shifts), 2)}


def class_hours(events: Sequence[Event], day: date) -> float:
    return round(sum(e.hours for _, evs in week_agenda(events, day) for e in evs if e.kind == "class"), 2)


def metric_hit(metric: Metric, value: float) -> bool:
    return value >= metric.target if metric.higher_is_better else value <= metric.target


def checkin_summary(checkins: Dict[date, Dict[str, float]], end: date, days: int = 7) -> List[dict]:
    """Average and how many days hit the target, per metric, for the last ``days`` days."""
    window = [end - timedelta(days=i) for i in range(days)]
    rows = []
    for m in METRICS:
        values = [checkins[d][m.key] for d in window if m.key in checkins.get(d, {})]
        rows.append({"metric": m.key, "label": m.label, "unit": m.unit, "target": m.target,
                     "higher_is_better": m.higher_is_better, "logged_days": len(values),
                     "average": round(sum(values) / len(values), 1) if values else None,
                     "on_target": sum(1 for v in values if metric_hit(m, v))})
    return rows


def study_by_course(sessions: Iterable[StudySession], start: date, end: date) -> List[Tuple[str, int]]:
    """Minutes studied per course between two days, most first."""
    totals: Dict[str, int] = defaultdict(int)
    for s in sessions:
        if start <= s.day <= end:
            totals[s.course] += s.minutes
    return sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))


def month_bounds(day: date) -> Tuple[date, date]:
    first = day.replace(day=1)
    nxt = (first + timedelta(days=32)).replace(day=1)
    return first, nxt - timedelta(days=1)


def money_summary(entries: Iterable[MoneyEntry], day: date, limits: Dict[str, float]) -> dict:
    """Income, spending, balance and spending per category for ``day``'s month."""
    first, last = month_bounds(day)
    month = [e for e in entries if first <= e.day <= last]
    spent: Dict[str, float] = defaultdict(float)
    for e in month:
        if not e.is_income:
            spent[e.category] += e.amount
    income = round(sum(e.amount for e in month if e.is_income), 2)
    expenses = round(sum(spent.values()), 2)
    categories = sorted(set(spent) | set(limits), key=lambda c: -spent.get(c, 0))
    return {
        "month": first.strftime("%Y-%m"), "income": income, "expenses": expenses,
        "balance": round(income - expenses, 2),
        "categories": [{"category": c, "spent": round(spent.get(c, 0), 2), "limit": limits.get(c),
                        "over": bool(limits.get(c)) and spent.get(c, 0) > limits[c]} for c in categories],
    }


# ------------------------------------------------------------- persistence
SCHEMA = """
CREATE TABLE IF NOT EXISTS event (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    kind        TEXT NOT NULL,
    start       TEXT NOT NULL,
    "end"       TEXT NOT NULL,
    weekday     INTEGER,
    on_day      TEXT,
    location    TEXT NOT NULL DEFAULT '',
    hourly_rate REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS checkin (
    day    TEXT NOT NULL,
    metric TEXT NOT NULL,
    value  REAL NOT NULL,
    PRIMARY KEY (day, metric)
);
CREATE TABLE IF NOT EXISTS study_session (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    day     TEXT NOT NULL,
    course  TEXT NOT NULL,
    minutes INTEGER NOT NULL CHECK (minutes > 0),
    note    TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS money (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    day       TEXT NOT NULL,
    amount    REAL NOT NULL CHECK (amount > 0),
    category  TEXT NOT NULL,
    is_income INTEGER NOT NULL DEFAULT 0,
    note      TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS budget_limit (
    category TEXT PRIMARY KEY,
    monthly  REAL NOT NULL CHECK (monthly > 0)
);
"""


class LifeRepository:
    """Stores timetable, check-ins, study sessions and money in the shared SQLite connection."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.executescript(SCHEMA)
        self.connection.commit()

    def _write(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self.connection:
            return self.connection.execute(sql, params)

    # timetable
    def add_event(self, e: Event) -> Event:
        cur = self._write(
            'INSERT INTO event (title, kind, start, "end", weekday, on_day, location, hourly_rate) '
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (e.title, e.kind, f"{e.start:%H:%M}", f"{e.end:%H:%M}", e.weekday,
             e.on.isoformat() if e.on else None, e.location.strip(), e.hourly_rate))
        e.id = cur.lastrowid
        return e

    def delete_event(self, event_id: int) -> bool:
        return self._write("DELETE FROM event WHERE id = ?", (event_id,)).rowcount > 0

    def events(self) -> List[Event]:
        rows = self.connection.execute(
            'SELECT id, title, kind, start, "end", weekday, on_day, location, hourly_rate FROM event ORDER BY id')
        return [Event(title, kind, parse_hhmm(start), parse_hhmm(end), weekday,
                      date.fromisoformat(on) if on else None, location, rate, eid)
                for eid, title, kind, start, end, weekday, on, location, rate in rows]

    # check-in
    def set_checkin(self, day: date, metric: str, value: float) -> None:
        self._write("INSERT OR REPLACE INTO checkin (day, metric, value) VALUES (?, ?, ?)",
                    (day.isoformat(), metric, value))

    def checkins(self, start: date, end: date) -> Dict[date, Dict[str, float]]:
        result: Dict[date, Dict[str, float]] = defaultdict(dict)
        for day, metric, value in self.connection.execute(
                "SELECT day, metric, value FROM checkin WHERE day BETWEEN ? AND ?",
                (start.isoformat(), end.isoformat())):
            result[date.fromisoformat(day)][metric] = value
        return dict(result)

    # study
    def add_study(self, s: StudySession) -> StudySession:
        cur = self._write("INSERT INTO study_session (day, course, minutes, note) VALUES (?, ?, ?, ?)",
                          (s.day.isoformat(), s.course, s.minutes, s.note))
        return StudySession(s.day, s.course, s.minutes, s.note, cur.lastrowid)

    def study_sessions(self) -> List[StudySession]:
        return [StudySession(date.fromisoformat(d), c, m, n, i) for i, d, c, m, n in self.connection.execute(
            "SELECT id, day, course, minutes, note FROM study_session ORDER BY day, id")]

    # money
    def add_money(self, e: MoneyEntry) -> MoneyEntry:
        cur = self._write("INSERT INTO money (day, amount, category, is_income, note) VALUES (?, ?, ?, ?, ?)",
                          (e.day.isoformat(), e.amount, e.category, int(e.is_income), e.note))
        return MoneyEntry(e.day, e.amount, e.category, e.is_income, e.note, cur.lastrowid)

    def delete_money(self, entry_id: int) -> bool:
        return self._write("DELETE FROM money WHERE id = ?", (entry_id,)).rowcount > 0

    def money(self) -> List[MoneyEntry]:
        return [MoneyEntry(date.fromisoformat(d), a, c, bool(inc), n, i) for i, d, a, c, inc, n in
                self.connection.execute("SELECT id, day, amount, category, is_income, note FROM money ORDER BY day, id")]

    def set_limit(self, category: str, monthly: float) -> None:
        self._write("INSERT OR REPLACE INTO budget_limit (category, monthly) VALUES (?, ?)", (category, monthly))

    def limits(self) -> Dict[str, float]:
        return dict(self.connection.execute("SELECT category, monthly FROM budget_limit"))


# ----------------------------------------------------------------- service
class Life:
    """Use cases for the student-life features."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.repository = LifeRepository(connection)

    # timetable
    def add_event(self, title: str, kind: str, start: str, end: str, weekday: Optional[str] = None,
                  on: Optional[date] = None, location: str = "", hourly_rate: float = 0.0) -> Event:
        wd = parse_weekday(weekday) if weekday else None
        return self.repository.add_event(Event(title, kind, parse_hhmm(start), parse_hhmm(end), wd, on,
                                               location, float(hourly_rate or 0)))

    def delete_event(self, event_id: int) -> None:
        if not self.repository.delete_event(event_id):
            raise LookupError(f"No timetable entry with id {event_id}.")

    def events(self) -> List[Event]:
        return self.repository.events()

    def agenda(self, day: date) -> List[Event]:
        return agenda(self.events(), day)

    # check-in
    def check_in(self, day: date, values: Dict[str, float]) -> Dict[str, float]:
        cleaned = {}
        for key, value in values.items():
            if value is None or value == "":
                continue
            metric = METRIC_BY_KEY.get(key)
            if metric is None:
                raise ValueError(f"Unknown check-in metric '{key}'. Choose from: {', '.join(METRIC_BY_KEY)}.")
            number = float(value)
            if not metric.minimum <= number <= metric.maximum:
                raise ValueError(f"{metric.label} must be between {metric.minimum:g} and {metric.maximum:g}.")
            cleaned[key] = number
        for key, number in cleaned.items():
            self.repository.set_checkin(day, key, number)
        return self.checkin(day)

    def checkin(self, day: date) -> Dict[str, float]:
        return self.repository.checkins(day, day).get(day, {})

    def checkin_summary(self, end: date, days: int = 7) -> List[dict]:
        return checkin_summary(self.repository.checkins(end - timedelta(days=days - 1), end), end, days)

    # study
    def log_study(self, day: date, course: str, minutes: int, note: str = "") -> StudySession:
        course = course.strip()
        if not course:
            raise ValueError("Name the course you studied for.")
        if int(minutes) <= 0:
            raise ValueError("Study minutes must be positive.")
        return self.repository.add_study(StudySession(day, course, int(minutes), (note or "").strip()))

    def study_week(self, day: date) -> List[Tuple[str, int]]:
        week = days_of_week(day)
        return study_by_course(self.repository.study_sessions(), week[0], week[-1])

    # money
    def add_money(self, day: date, amount: float, category: str, is_income: bool = False,
                  note: str = "") -> MoneyEntry:
        amount = float(amount)
        if amount <= 0:
            raise ValueError("Amount must be positive.")
        options = INCOME_CATEGORIES if is_income else EXPENSE_CATEGORIES
        category = parse_choice(category, options, "category", options[-1])
        return self.repository.add_money(MoneyEntry(day, round(amount, 2), category, is_income, (note or "").strip()))

    def delete_money(self, entry_id: int) -> None:
        if not self.repository.delete_money(entry_id):
            raise LookupError(f"No money entry with id {entry_id}.")

    def set_limit(self, category: str, monthly: float) -> None:
        if float(monthly) <= 0:
            raise ValueError("Monthly limit must be positive.")
        self.repository.set_limit(parse_choice(category, EXPENSE_CATEGORIES, "category"), float(monthly))

    def remove_limit(self, category: str) -> None:
        self.repository._write("DELETE FROM budget_limit WHERE category = ?",
                               (parse_choice(category, EXPENSE_CATEGORIES, "category"),))

    def money_summary(self, day: date) -> dict:
        return money_summary(self.repository.money(), day, self.repository.limits())

    def recent_money(self, limit: int = 10) -> List[MoneyEntry]:
        return self.repository.money()[-limit:][::-1]


def seed_life(life: Life, today: date) -> None:
    """Example timetable, budget limits and a few entries, if the timetable is empty."""
    if life.events():
        return
    for title, wd, start, end, loc in [("Object-Oriented & Functional Programming", "mon", "10:00", "12:00", "Online"),
                                       ("Statistics lecture", "tue", "09:00", "11:00", "Room B2"),
                                       ("Statistics tutorial", "thu", "14:00", "15:30", "Room B4"),
                                       ("Databases", "wed", "13:00", "15:00", "Online")]:
        life.add_event(title, "class", start, end, weekday=wd, location=loc)
    for wd, start, end in [("tue", "17:00", "21:00"), ("fri", "16:00", "22:00"), ("sat", "10:00", "16:00")]:
        life.add_event("Café shift", "shift", start, end, weekday=wd, location="Work", hourly_rate=13.5)
    life.add_event("Gym", "other", "07:00", "08:00", weekday="wed")
    for category, monthly in [("food", 250), ("fun", 80), ("transport", 60), ("shopping", 50)]:
        life.set_limit(category, monthly)
    life.add_money(today, 4.2, "food", note="lunch on campus")
    life.add_money(today - timedelta(days=1), 29.0, "transport", note="monthly student pass top-up")
    life.add_money(today.replace(day=1), 420, "salary", is_income=True, note="café wages")
    life.log_study(today - timedelta(days=1), "OOFPP", 90, "portfolio: analytics module")
    life.log_study(today - timedelta(days=2), "Statistics", 45, "exercise sheet 6")
