"""Command line interface for the habit tracker.

Run ``python -m habit_tracker --help`` for every command, or start the
interactive menu with ``python -m habit_tracker`` (no arguments).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import sys
from datetime import date, datetime, timedelta
from typing import Callable, Dict, Iterable, List, Optional, Sequence, TextIO

from . import analytics, student_cli
from .db import HabitRepository
from .life import Life, seed_life
from .planner import Planner, seed_planner
from .fixtures import predefined_habits
from .periodicity import Periodicity
from .tracker import HabitNotFoundError, HabitTracker

DEFAULT_DB = os.environ.get("HABIT_DB", "habits.db")


# ------------------------------------------------------------------ helpers
def table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    """Format rows as a plain text table."""
    data = [list(map(str, headers))] + [list(map(str, r)) for r in rows]
    widths = [max(len(row[i]) for row in data) for i in range(len(headers))]

    def line(row: Sequence[str]) -> str:
        return "  ".join(cell.ljust(w) for cell, w in zip(row, widths)).rstrip()

    return "\n".join([line(data[0]), line(["-" * w for w in widths])] + list(map(line, data[1:])))


def parse_moment(text: Optional[str]) -> Optional[datetime]:
    """Parse ``YYYY-MM-DD`` or ``YYYY-MM-DD HH:MM`` (``None`` stays ``None``)."""
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid date/time '{text}', use YYYY-MM-DD[ HH:MM].") from exc


def positive_int(text: str) -> int:
    """argparse type for options such as ``--days`` that must be 1 or more."""
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError(f"'{text}' is not a whole number of 1 or more.")
    return value


def seed(repository: HabitRepository, recent: bool = True, out: Optional[TextIO] = None,
         today: Optional[date] = None) -> int:
    """Insert the five predefined habits that are not stored yet. Returns how many.

    With ``recent`` the example data ends the day before ``today`` (default:
    the real date), otherwise it keeps its original fixture dates.
    """
    out = out or sys.stdout
    end = (today or date.today()) - timedelta(days=1) if recent else None
    existing = {h.name.lower() for h in repository.all()}
    new = [h for h in predefined_habits(end=end) if h.name.lower() not in existing]
    for habit in new:
        repository.add(habit)
    if new:
        print(f"Loaded {len(new)} predefined habit(s) with 4 weeks of example data.", file=out)
    else:
        print("The predefined habits are already in the database.", file=out)
    return len(new)


def seed_student(tracker: HabitTracker, out: Optional[TextIO] = None, today: Optional[date] = None) -> None:
    """Add the example student planner data (routines, tasks, timetable, budget) where empty."""
    today = today or date.today()
    seed_planner(Planner(tracker), today)
    seed_life(Life(tracker.repository.connection), today)
    print("Loaded example routines, tasks, deadlines, timetable and budget.", file=out or sys.stdout)


def _plural(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


# ----------------------------------------------------------------- commands
class Commands:
    """Implements every CLI command on top of a :class:`HabitTracker`."""

    def __init__(self, tracker: HabitTracker, now: datetime, out: Optional[TextIO] = None) -> None:
        self.tracker = tracker
        self.now = now
        self.out = out or sys.stdout

    def say(self, text: str = "") -> None:
        print(text, file=self.out)

    # -- manage
    def create(self, name: str, periodicity: str, description: str = "", target: int = 1) -> None:
        habit = self.tracker.create(name, periodicity, description, created_at=self.now, target=target)
        goal = f" ({habit.target}x per {habit.periodicity.noun})" if habit.target > 1 else ""
        self.say(f"Created {habit.periodicity.value} habit '{habit.name}'{goal}. "
                 f"Check it off with: check \"{habit.name}\"")

    def delete(self, name: str) -> None:
        habit = self.tracker.get(name)
        self.tracker.delete(habit.name)
        self.say(f"Deleted '{habit.name}' and its history.")

    def check(self, name: str, note: Optional[str] = None, at: Optional[datetime] = None) -> None:
        moment = at or self.now
        if moment > self.now:
            raise ValueError(f"Cannot check off in the future ({moment:%Y-%m-%d %H:%M}).")
        habit = self.tracker.get(name)
        already = habit.is_completed_in_period(moment)
        self.tracker.check_off(name, at=moment, note=note)
        habit = self.tracker.get(name)
        streak = analytics.current_streak(habit, moment)
        unit = habit.periodicity.noun
        if not already and not habit.is_completed_in_period(moment):
            self.say(f"Logged '{habit.name}': {habit.count_in_period(moment)}/{habit.target} this {unit}.")
            return
        if already:
            self.say(f"Logged '{habit.name}' again. It was already done this {unit}; streak stays at "
                     f"{_plural(streak, unit)}.")
        else:
            self.say(f"Checked off '{habit.name}'. Current streak: {_plural(streak, unit)}.")
        reached, _ = analytics.milestones(streak)
        if not already and reached and reached[-1] == streak:
            self.say(f"Milestone unlocked: {_plural(streak, unit)} in a row!")

    # -- inspect
    def list(self, periodicity: Optional[str] = None) -> None:
        habits = self.tracker.habits()
        if periodicity:
            habits = analytics.habits_by_periodicity(habits, periodicity)
        if not habits:
            self.say("No habits yet. Create one with: create \"Drink water\" --periodicity daily")
            return
        rows = [
            (h.name, h.periodicity.value, "yes" if h.is_completed_in_period(self.now) else "no",
             analytics.current_streak(h, self.now), analytics.longest_streak(h), h.description)
            for h in habits
        ]
        self.say(table(["Habit", "Period", "Done now", "Streak", "Best", "Task"], rows))

    def show(self, name: str) -> None:
        h = self.tracker.get(name)
        streak = analytics.current_streak(h, self.now)
        reached, upcoming = analytics.milestones(streak)
        unit = h.periodicity.noun
        last = h.last_completion()
        self.say(f"{h.name} ({h.periodicity.value})")
        self.say(f"  Task:            {h.description or '-'}")
        self.say(f"  Created:         {h.created_at:%Y-%m-%d %H:%M}")
        self.say(f"  Check-offs:      {len(h.completions)}"
                 + (f" (last {last.completed_at:%Y-%m-%d %H:%M})" if last else ""))
        self.say(f"  {'Done this ' + unit + ':':<17}{'yes' if h.is_completed_in_period(self.now) else 'no'}")
        self.say(f"  Current streak:  {_plural(streak, unit)}")
        self.say(f"  Longest streak:  {_plural(analytics.longest_streak(h), unit)}")
        self.say(f"  Completion rate: {analytics.completion_rate(h, self.now):.0%}")
        self.say(f"  Momentum:        {analytics.momentum_score(h, self.now)}/100")
        self.say(f"  Best weekday:    {analytics.best_weekday(h) or '-'}")
        self.say(f"  Milestones:      {', '.join(map(str, reached)) or 'none yet'}"
                 + (f" (next: {upcoming})" if upcoming else ""))
        notes = [c for c in h.completions if c.note][-3:]
        if notes:
            self.say("  Recent notes:    " + "; ".join(f"{c.completed_at:%m-%d} {c.note}" for c in notes))
        self.say()
        self.say(analytics.heatmap(h, self.now))

    def history(self, name: str, limit: int = 20) -> None:
        h = self.tracker.get(name)
        rows = [(f"{c.completed_at:%Y-%m-%d %H:%M}", h.periodicity.label(h.periodicity.period_index(c.completed_at)),
                 c.note or "") for c in h.completions[-limit:]]
        self.say(table(["Completed at", "Period", "Note"], rows) if rows else f"'{h.name}' has no check-offs yet.")

    def today(self) -> None:
        habits = self.tracker.habits()
        done = [h for h in habits if h.is_completed_in_period(self.now)]
        risky = analytics.at_risk(habits, self.now)
        risky_names = {r.habit for r in risky}
        todo = [h for h in habits if h not in done and h.name not in risky_names]
        self.say(f"Status for {self.now:%A %Y-%m-%d}")
        self.say(f"  Done ({len(done)}): " + (", ".join(h.name for h in done) or "-"))
        self.say(f"  Streak at risk ({len(risky)}): " + (", ".join(
            f"{r.habit} ({r.streak} in a row, due by {r.deadline:%a %d %b})" for r in risky) or "-"))
        self.say(f"  Still to do ({len(todo)}): " + (", ".join(h.name for h in todo) or "-"))

    # -- analyse
    def longest(self, name: Optional[str] = None) -> None:
        if name:
            h = self.tracker.get(name)
            self.say(f"Longest streak for '{h.name}': {_plural(analytics.longest_streak(h), h.periodicity.noun)}.")
            return
        habits = self.tracker.habits()
        best = analytics.longest_streak_overall(habits)
        if best is None:
            self.say("No habits yet.")
            return
        noun = Periodicity(best.periodicity).noun
        self.say(f"Longest streak of all habits: '{best.habit}' with {_plural(best.length, noun)}.\n")
        self.say(table(["Habit", "Period", "Longest streak"],
                       [(r.habit, r.periodicity, r.length) for r in analytics.longest_streaks(habits)]))

    def struggle(self, days: int = 30) -> None:
        report = analytics.struggle_report(self.tracker.habits(), self.now, days)
        if not report:
            self.say("No habits yet.")
            return
        self.say(f"Habits you struggled with most in the last {days} days (worst first):")
        self.say(table(["Habit", "Period", "Missed", "Due", "Completion"],
                       [(e.habit, e.periodicity, e.missed, e.due, f"{e.completion_rate:.0%}") for e in report]))

    def momentum(self) -> None:
        habits = self.tracker.habits()
        if not habits:
            self.say("No habits yet.")
            return
        rows = sorted(((h.name, analytics.momentum_score(h, self.now)) for h in habits), key=lambda r: -r[1])

        def bar(score: int) -> str:
            return "█" * (score // 10) + "·" * (10 - score // 10)

        self.say(table(["Habit", "Momentum", ""], [(n, f"{s}/100", bar(s)) for n, s in rows]))

    def weekdays(self, name: str) -> None:
        h = self.tracker.get(name)
        profile = analytics.weekday_profile(h)
        peak = max((c for _, c in profile), default=0) or 1
        for day, count in profile:
            self.say(f"{day} {'█' * round(10 * count / peak):<10} {count}")
        self.say(f"Best day: {analytics.best_weekday(h) or '-'}")

    def heatmap(self, name: str, weeks: int = 8) -> None:
        self.say(analytics.heatmap(self.tracker.get(name), self.now, weeks))
        self.say("· missed   ░ period done   █ checked off that day")

    def export(self, path: str, fmt: str) -> None:
        habits = self.tracker.habits()
        if fmt == "json":
            payload = [{
                "name": h.name, "periodicity": h.periodicity.value, "description": h.description,
                "created_at": h.created_at.isoformat(),
                "completions": [{"completed_at": c.completed_at.isoformat(), "note": c.note} for c in h.completions],
            } for h in habits]
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
        else:
            with open(path, "w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(["habit", "periodicity", "completed_at", "note"])
                for h in habits:
                    writer.writerows((h.name, h.periodicity.value, c.completed_at.isoformat(), c.note or "")
                                     for c in h.completions)
        self.say(f"Exported {_plural(len(habits), 'habit')} to {path}.")


# ------------------------------------------------------------------- parser
def build_parser() -> argparse.ArgumentParser:
    """Create the argparse parser with all subcommands."""
    parser = argparse.ArgumentParser(
        prog="habit",
        description="Track daily, weekly and monthly habits from the command line.",
        epilog="Run without a command to open the interactive menu.",
    )
    parser.add_argument("--db", default=DEFAULT_DB, help=f"SQLite database file (default: {DEFAULT_DB}, or $HABIT_DB)")
    parser.add_argument("--as-of", type=parse_moment, metavar="DATE",
                        help="Pretend it is this date/time (useful to explore the fixture data)")
    sub = parser.add_subparsers(dest="command", metavar="command")

    p = sub.add_parser("create", help="create a new habit")
    p.add_argument("name")
    p.add_argument("-p", "--periodicity", required=True, help="daily, weekly or monthly (d/w/m)")
    p.add_argument("-d", "--description", default="", help="the task specification")
    p.add_argument("-t", "--target", type=int, default=1, help="check-offs needed per period, e.g. 3 (default 1)")

    p = sub.add_parser("skip", help="skip the current period of a habit (rest day); keeps the streak")
    p.add_argument("name")
    p.add_argument("--at", type=parse_moment, help="which day to skip (default: now)")
    p.add_argument("--undo", action="store_true", help="remove the skip")

    p = sub.add_parser("edit", help="rename a habit or change its description or target")
    p.add_argument("name")
    p.add_argument("--rename")
    p.add_argument("-d", "--description")
    p.add_argument("-t", "--target", type=int)

    p = sub.add_parser("delete", help="delete a habit and its history")
    p.add_argument("name")
    p.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")

    p = sub.add_parser("check", help="check off (complete) a habit's task")
    p.add_argument("name")
    p.add_argument("-n", "--note", help="optional note, e.g. 'ran 5 km'")
    p.add_argument("--at", type=parse_moment, help="completion time if not now (YYYY-MM-DD[ HH:MM])")

    p = sub.add_parser("list", help="list habits (optionally only one periodicity)")
    p.add_argument("-p", "--periodicity", help="only daily, weekly or monthly habits")

    p = sub.add_parser("show", help="all statistics and a heatmap for one habit")
    p.add_argument("name")

    p = sub.add_parser("history", help="list the check-offs of one habit")
    p.add_argument("name")
    p.add_argument("--limit", type=positive_int, default=20, help="how many check-offs (default: 20)")

    sub.add_parser("today", help="what is done, what is still to do, which streaks are at risk")

    p = sub.add_parser("longest", help="longest streak of all habits, or of one habit")
    p.add_argument("name", nargs="?")

    p = sub.add_parser("struggle", help="habits you struggled with most recently")
    p.add_argument("--days", type=positive_int, default=30, help="size of the window (default: 30)")

    sub.add_parser("momentum", help="recency weighted consistency score per habit")

    p = sub.add_parser("weekdays", help="on which weekdays you complete a habit")
    p.add_argument("name")

    p = sub.add_parser("heatmap", help="calendar heatmap of a habit")
    p.add_argument("name")
    p.add_argument("--weeks", type=positive_int, default=8, help="how many weeks to show (default: 8)")

    p = sub.add_parser("export", help="export all habits to JSON or CSV")
    p.add_argument("path")
    p.add_argument("--format", choices=["json", "csv"], help="default: from the file extension")

    p = sub.add_parser("seed", help="load the 5 predefined habits with 4 weeks of example data")
    p.add_argument("--fixed", action="store_true",
                   help="use the original fixture dates (2025-01-06..2025-02-02) instead of ending yesterday")
    p.add_argument("--student", action="store_true",
                   help="also add example routines, tasks, deadlines, timetable and budget")

    sub.add_parser("menu", help="interactive menu")
    student_cli.add_parsers(sub)
    return parser


def run(args: argparse.Namespace, tracker: HabitTracker, out: Optional[TextIO] = None,
        ask: Callable[[str], str] = input) -> int:
    """Execute one parsed command. Returns a process exit code."""
    out = out or sys.stdout
    now = args.as_of or datetime.now()
    cmd = Commands(tracker, now, out)
    student = student_cli.StudentCommands(Planner(tracker), Life(tracker.repository.connection), now, out)
    c = args.command
    if c in student_cli.COMMANDS:
        student.run(args)
    elif c == "web":
        from .web import serve
        serve(tracker.repository.path, args.port, open_browser=not args.no_browser, data_dir=args.accounts)
    elif c == "create":
        cmd.create(args.name, args.periodicity, args.description, args.target)
    elif c == "skip":
        h = tracker.skip(args.name, args.at or now, skipped=not args.undo)
        cmd.say(f"{'Removed the skip for' if args.undo else 'Skipped'} '{h.name}' this {h.periodicity.noun}. "
                f"Streak: {_plural(analytics.current_streak(h, args.at or now), h.periodicity.noun)}.")
    elif c == "edit":
        h = tracker.edit(args.name, args.rename, args.description, args.target)
        cmd.say(f"Updated '{h.name}' ({h.target}x per {h.periodicity.noun}).")
    elif c == "delete":
        tracker.get(args.name)  # fail before asking if the habit does not exist
        if not args.yes and ask(f"Delete '{args.name}' and all its history? [y/N] ").strip().lower() != "y":
            print("Cancelled.", file=out)
            return 1
        cmd.delete(args.name)
    elif c == "check":
        cmd.check(args.name, args.note, args.at)
    elif c == "list":
        cmd.list(args.periodicity)
    elif c == "show":
        cmd.show(args.name)
    elif c == "history":
        cmd.history(args.name, args.limit)
    elif c == "today":
        cmd.today()
        student.today_extra()
    elif c == "longest":
        cmd.longest(args.name)
    elif c == "struggle":
        cmd.struggle(args.days)
    elif c == "momentum":
        cmd.momentum()
    elif c == "weekdays":
        cmd.weekdays(args.name)
    elif c == "heatmap":
        cmd.heatmap(args.name, args.weeks)
    elif c == "export":
        cmd.export(args.path, args.format or ("csv" if args.path.lower().endswith(".csv") else "json"))
    elif c == "seed":
        seed(tracker.repository, recent=not args.fixed, out=out, today=now.date())
        if args.student:
            seed_student(tracker, out, today=now.date())
    else:
        interactive_menu(cmd, ask=ask)
    return 0


# --------------------------------------------------------- interactive menu
MENU = """
==== Habit Tracker ====
 1  List habits            7  Longest streaks
 2  Create a habit         8  Struggle report
 3  Check off a habit      9  Momentum scores
 4  Show habit details    10  Today's status
 5  Delete a habit        11  List habits by periodicity
 6  Heatmap                0  Quit
"""


def interactive_menu(cmd: Commands, ask: Callable[[str], str] = input) -> None:
    """A simple ``input()`` based main loop around :class:`Commands`."""
    def pick_name() -> str:
        names = analytics.habit_names(cmd.tracker.habits())
        for i, name in enumerate(names, 1):
            cmd.say(f"  {i}. {name}")
        answer = ask("Habit (number or name): ").strip()
        return names[int(answer) - 1] if answer.isdigit() and 0 < int(answer) <= len(names) else answer

    actions: Dict[str, Callable[[], None]] = {
        "1": cmd.list,
        "2": lambda: cmd.create(ask("Name: "), ask("Periodicity (daily/weekly/monthly): "), ask("Task description: ")),
        "3": lambda: cmd.check(pick_name(), ask("Note (optional): ").strip() or None),
        "4": lambda: cmd.show(pick_name()),
        "5": lambda: (lambda n: cmd.delete(n) if ask(f"Really delete '{n}'? [y/N] ").strip().lower() == "y"
                      else cmd.say("Cancelled."))(pick_name()),
        "6": lambda: cmd.heatmap(pick_name()),
        "7": cmd.longest,
        "8": cmd.struggle,
        "9": cmd.momentum,
        "10": cmd.today,
        "11": lambda: cmd.list(ask("Periodicity (daily/weekly/monthly): ")),
    }
    while True:
        cmd.say(MENU)
        try:
            choice = ask("Choose an option: ").strip()
            if choice in ("0", "q", "quit", "exit"):
                break
            action = actions.get(choice)
            if action is None:
                cmd.say("Unknown option.")
                continue
            action()
        except (ValueError, HabitNotFoundError) as exc:
            cmd.say(f"Error: {exc}")
        except (EOFError, KeyboardInterrupt):  # Ctrl+D / Ctrl+C leave the menu cleanly
            cmd.say()
            break
    cmd.say("Bye! Keep the streaks going.")


# --------------------------------------------------------------------- main
def main(argv: Optional[List[str]] = None) -> int:
    """Entry point for ``python -m habit_tracker`` and the ``habit`` script."""
    parser = build_parser()
    args = parser.parse_args(argv)
    is_new = args.db == ":memory:" or not os.path.exists(args.db)
    today = (args.as_of or datetime.now()).date()
    try:
        with HabitRepository(args.db) as repository:
            if is_new and args.command != "seed":
                print(f"New database '{args.db}'.", end=" ")
                seed(repository, recent=True, today=today)
                seed_student(HabitTracker(repository), today=today)
            return run(args, HabitTracker(repository))
    except (ValueError, LookupError, OSError, sqlite3.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130
