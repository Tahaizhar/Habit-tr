"""CLI commands for the student planner: tasks, routines, timetable, check-in, study, money, web.

Examples::

    habit task add "Buy groceries"
    habit task add "Databases assignment 2" --kind assignment --course Databases --day 2026-12-14
    habit task list                      # today, plus overdue
    habit task done 3
    habit deadlines                      # assignments and exams in the next 14 days
    habit routine create "Morning routine" --time morning --habit "Brush teeth" --step "Make bed"
    habit routine do "Morning routine"   # or: --step 2
    habit timetable add "Statistics lecture" --kind class --weekday tue --start 09:00 --end 11:00
    habit timetable add "Café shift" --kind shift --weekday fri --start 16:00 --end 22:00 --rate 13.5
    habit timetable week
    habit checkin --sleep 7.5 --water 6 --mood 4
    habit study OOFPP 50 -n "streak tests"
    habit money spend 12.5 food -n "pizza"
    habit money earn 420 salary
    habit money summary
    habit web
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
from typing import Optional, TextIO

from . import life as lifemod
from .life import Life
from .planner import Planner, PlannerNotFoundError, RoutineStep, parse_day


def add_parsers(sub: argparse._SubParsersAction) -> None:
    """Register the student planner commands on the main parser."""
    # tasks
    task = sub.add_parser("task", help="daily tasks (to-dos, assignments, exams)")
    ts = task.add_subparsers(dest="task_cmd", metavar="action", required=True)
    p = ts.add_parser("add", help="add a task")
    p.add_argument("title")
    p.add_argument("--day", help="YYYY-MM-DD, today, tomorrow or +N (default: today)")
    p.add_argument("-c", "--category", default="personal", help="university, work, personal, health, finance, social, other")
    p.add_argument("-p", "--priority", default="normal", help="high, normal or low")
    p.add_argument("-k", "--kind", default="todo", help="todo, assignment or exam")
    p.add_argument("--course", default="", help="course name for assignments and exams")
    p.add_argument("-n", "--note", default="")
    p = ts.add_parser("list", help="tasks for a day plus overdue ones")
    p.add_argument("--day")
    for name, helptext in (("done", "mark a task done"), ("undo", "mark a task not done"), ("delete", "delete a task")):
        ts.add_parser(name, help=helptext).add_argument("id", type=int)
    p = ts.add_parser("edit", help="change a task's title, priority, category or note")
    p.add_argument("id", type=int)
    p.add_argument("--title")
    p.add_argument("-p", "--priority")
    p.add_argument("-c", "--category")
    p.add_argument("-n", "--note")
    p = ts.add_parser("move", help="move a task to another day")
    p.add_argument("id", type=int)
    p.add_argument("day")
    ts.add_parser("carry", help="move all overdue tasks to today")

    p = sub.add_parser("deadlines", help="upcoming assignments and exams")
    p.add_argument("--days", type=int, default=14)

    # routines
    routine = sub.add_parser("routine", help="routines: named groups of steps and habits")
    rs = routine.add_subparsers(dest="routine_cmd", metavar="action", required=True)
    p = rs.add_parser("create", help="create a routine")
    p.add_argument("name")
    p.add_argument("-t", "--time", default="anytime", help="morning, afternoon, evening or anytime")
    p.add_argument("-s", "--step", action="append", default=[], help="a plain step (repeatable)")
    p.add_argument("--habit", action="append", default=[], help="a step linked to a habit (repeatable)")
    rs.add_parser("list", help="all routines with today's progress")
    p = rs.add_parser("do", help="tick a step, or the whole routine")
    p.add_argument("name")
    p.add_argument("--step", type=int, help="step number (default: all remaining steps)")
    p = rs.add_parser("undo", help="untick a step")
    p.add_argument("name")
    p.add_argument("step", type=int)
    p = rs.add_parser("add-step", help="append a step to a routine")
    p.add_argument("name")
    p.add_argument("label", nargs="?", default="")
    p.add_argument("--habit")
    p = rs.add_parser("remove-step", help="remove step number N")
    p.add_argument("name")
    p.add_argument("step", type=int)
    p = rs.add_parser("delete", help="delete a routine")
    p.add_argument("name")

    # timetable
    tt = sub.add_parser("timetable", help="classes, work shifts and other fixed slots")
    tts = tt.add_subparsers(dest="tt_cmd", metavar="action", required=True)
    p = tts.add_parser("add", help="add a weekly or one-off slot")
    p.add_argument("title")
    p.add_argument("-k", "--kind", default="class", help=", ".join(lifemod.EVENT_KINDS))
    p.add_argument("--weekday", help="mon..sun for a weekly slot")
    p.add_argument("--on", help="date for a one-off slot")
    p.add_argument("--start", required=True, help="HH:MM")
    p.add_argument("--end", required=True, help="HH:MM")
    p.add_argument("--where", default="", help="room or place")
    p.add_argument("--rate", type=float, default=0.0, help="hourly pay, for shifts")
    tts.add_parser("list", help="all timetable entries")
    p = tts.add_parser("day", help="agenda for one day")
    p.add_argument("--day")
    p = tts.add_parser("week", help="the whole week, with class and work hours")
    p.add_argument("--day")
    tts.add_parser("delete", help="delete an entry").add_argument("id", type=int)

    # check-in
    p = sub.add_parser("checkin", help="daily check-in: sleep, water, mood, energy, exercise, meals, screen time")
    p.add_argument("--day")
    for m in lifemod.METRICS:
        p.add_argument(f"--{m.key}", type=float, help=f"{m.label} ({m.unit}, target {m.target:g})")
    p.add_argument("--summary", action="store_true", help="show the last 7 days")

    # study
    p = sub.add_parser("study", help="log a study session, or show this week's study time")
    p.add_argument("course", nargs="?")
    p.add_argument("minutes", nargs="?", type=int)
    p.add_argument("-n", "--note", default="")
    p.add_argument("--day")

    # money
    money = sub.add_parser("money", help="income, expenses and monthly budget")
    ms = money.add_subparsers(dest="money_cmd", metavar="action", required=True)
    for name, helptext in (("spend", "record an expense"), ("earn", "record income")):
        p = ms.add_parser(name, help=helptext)
        p.add_argument("amount", type=float)
        p.add_argument("category", help=", ".join(lifemod.EXPENSE_CATEGORIES if name == "spend"
                                                  else lifemod.INCOME_CATEGORIES))
        p.add_argument("-n", "--note", default="")
        p.add_argument("--day")
    p = ms.add_parser("summary", help="this month's income, spending and limits")
    p.add_argument("--day")
    p = ms.add_parser("limit", help="set a monthly spending limit for a category (0 removes it)")
    p.add_argument("category")
    p.add_argument("amount", type=float)
    ms.add_parser("delete", help="delete an entry").add_argument("id", type=int)

    # web
    p = sub.add_parser("web", help="open the local web dashboard")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--accounts", metavar="DIR", help="try the online multi-user mode locally, storing accounts in DIR")


COMMANDS = {"task", "deadlines", "routine", "timetable", "checkin", "study", "money"}


class StudentCommands:
    """Implements the student planner commands."""

    def __init__(self, planner: Planner, life: Life, now: datetime, out: TextIO) -> None:
        self.planner, self.life, self.now, self.out = planner, life, now, out
        self.today = now.date()

    def say(self, text: str = "") -> None:
        print(text, file=self.out)

    def day(self, text: Optional[str]) -> date:
        return parse_day(text, self.today)

    def moment(self, day: date) -> datetime:
        return self.now if day == self.today else datetime.combine(day, self.now.time())

    # ------------------------------------------------------------- tasks
    def task_line(self, t) -> str:
        box = "[x]" if t.done else "[ ]"
        extra = [t.category]
        if t.kind != "todo":
            extra.append(f"{t.kind}{' ' + t.course if t.course else ''}")
        if t.priority != "normal":
            extra.append(f"{t.priority} priority")
        return f"  {box} #{t.id:<3} {t.title}  ({', '.join(extra)})"

    def list_tasks(self, day: date) -> None:
        tasks = self.planner.tasks_on(day)
        overdue = self.planner.overdue(day)
        self.say(f"Tasks for {day:%A %Y-%m-%d}: {sum(t.done for t in tasks)}/{len(tasks)} done")
        for t in tasks:
            self.say(self.task_line(t))
        if not tasks:
            self.say("  (none) Add one with: task add \"Buy groceries\"")
        if overdue:
            self.say(f"Overdue ({len(overdue)}), move them with: task carry")
            for t in overdue:
                self.say(self.task_line(t) + f"  from {t.day}")

    def deadlines(self, days: int) -> None:
        items = self.planner.deadlines(self.today, days)
        if not items:
            self.say(f"No assignments or exams due in the next {days} days.")
            return
        self.say(f"Due in the next {days} days:")
        for t in items:
            left = t.days_left(self.today)
            when = "TODAY" if left == 0 else f"in {left} day{'s' if left != 1 else ''}"
            self.say(f"  #{t.id:<3} {t.day:%a %d %b}  {t.kind:<10} {t.course + ': ' if t.course else ''}{t.title}  ({when})")

    # ---------------------------------------------------------- routines
    def show_routines(self) -> None:
        routines = self.planner.routines(self.now)
        if not routines:
            self.say("No routines yet. Create one with: routine create \"Morning routine\" --time morning --step \"Make bed\"")
        for r in routines:
            status = self.planner.step_status(r, self.now)
            done = sum(status.values())
            self.say(f"{r.name} ({r.time_of_day}) {done}/{len(r.steps)} done today, "
                     f"streak {r.streak(self.today)} day(s), best {r.longest_streak()}")
            for i, s in enumerate(r.steps, 1):
                self.say(f"  {i}. [{'x' if status[s.id] else ' '}] {s.label}{'  (habit)' if s.habit else ''}")

    # ---------------------------------------------------------- timetable
    def agenda(self, day: date) -> None:
        events = self.life.agenda(day)
        overlaps = set(lifemod.clashes(events))
        self.say(f"Schedule for {day:%A %Y-%m-%d}:")
        for e in events:
            pay = f"  {e.hours:g}h, {e.pay:.2f}" if e.kind == "shift" and e.hourly_rate else ""
            clash = "  << overlaps another entry" if e.id in overlaps else ""
            self.say(f"  {e.start:%H:%M}-{e.end:%H:%M}  {e.kind:<7} {e.title}"
                     f"{'  @ ' + e.location if e.location else ''}{pay}{clash}")
        if not events:
            self.say("  (free)")

    def week(self, day: date) -> None:
        events = self.life.events()
        for d, evs in lifemod.week_agenda(events, day):
            items = ", ".join(f"{e.start:%H:%M} {e.title}" for e in evs) or "free"
            self.say(f"{d:%a %d %b}: {items}")
        days = lifemod.days_of_week(day)
        work = lifemod.work_summary(events, days[0], days[-1])
        self.say(f"\nClasses: {lifemod.class_hours(events, day):g}h   Work: {work['hours']:g}h in "
                 f"{work['shifts']} shift(s), expected pay {work['pay']:.2f}")

    # ------------------------------------------------------------ check-in
    def checkin_summary(self, day: date) -> None:
        self.say(f"Check-in, last 7 days up to {day}:")
        for r in self.life.checkin_summary(day):
            avg = "-" if r["average"] is None else f"{r['average']:g} {r['unit']}"
            self.say(f"  {r['label']:<18} avg {avg:<12} on target {r['on_target']}/{r['logged_days']} days")

    # --------------------------------------------------------------- money
    def money_summary(self, day: date) -> None:
        s = self.life.money_summary(day)
        self.say(f"{s['month']}: income {s['income']:.2f}, spent {s['expenses']:.2f}, balance {s['balance']:.2f}")
        for c in s["categories"]:
            limit = f" / {c['limit']:.2f}" if c["limit"] else ""
            self.say(f"  {c['category']:<10} {c['spent']:>8.2f}{limit}{'  OVER LIMIT' if c['over'] else ''}")
        first, last = lifemod.month_bounds(day)
        work = lifemod.work_summary(self.life.events(), first, last)
        self.say(f"Planned shift pay this month: {work['pay']:.2f} ({work['hours']:g}h)")

    # ---------------------------------------------------------- dispatcher
    def run(self, args: argparse.Namespace) -> None:
        c, pl, lf = args.command, self.planner, self.life
        if c == "task":
            a = args.task_cmd
            if a == "add":
                t = pl.add_task(args.title, self.day(args.day), args.priority, args.note, args.category,
                                args.kind, args.course)
                self.say(f"Added task #{t.id} '{t.title}' for {t.day:%a %Y-%m-%d}.")
            elif a == "list":
                self.list_tasks(self.day(args.day))
            elif a == "done":
                self.say(f"Done: '{pl.complete_task(args.id, self.now).title}'. Nice!")
            elif a == "undo":
                self.say(f"Reopened '{pl.reopen_task(args.id).title}'.")
            elif a == "delete":
                pl.delete_task(args.id)
                self.say(f"Deleted task #{args.id}.")
            elif a == "edit":
                t = pl.edit_task(args.id, args.title, args.priority, args.category, args.note)
                self.say(f"Updated task #{t.id}: {t.title} ({t.category}, {t.priority} priority).")
            elif a == "move":
                t = pl.move_task(args.id, self.day(args.day))
                self.say(f"Moved '{t.title}' to {t.day:%a %Y-%m-%d}.")
            elif a == "carry":
                self.say(f"Moved {len(pl.carry_over(self.today))} overdue task(s) to today.")
        elif c == "deadlines":
            self.deadlines(args.days)
        elif c == "routine":
            a = args.routine_cmd
            if a == "create":
                steps = [RoutineStep(s) for s in args.step] + [RoutineStep("", h) for h in args.habit]
                r = pl.create_routine(args.name, args.time, steps)
                self.say(f"Created routine '{r.name}' with {len(r.steps)} step(s).")
            elif a == "list":
                self.show_routines()
            elif a == "do":
                r = (pl.tick_step(args.name, args.step, self.now) if args.step
                     else pl.complete_routine(args.name, self.now))
                done = pl.is_routine_done(r, self.now)
                self.say(f"'{r.name}' complete for today! Streak: {r.streak(self.today)} day(s)." if done
                         else f"Ticked step {args.step} of '{r.name}'.")
            elif a == "undo":
                pl.tick_step(args.name, args.step, self.now, done=False)
                self.say(f"Unticked step {args.step}.")
            elif a == "add-step":
                s = pl.add_step(args.name, args.label, args.habit)
                self.say(f"Added step '{s.label}'.")
            elif a == "remove-step":
                self.say(f"Removed step '{pl.remove_step(args.name, args.step).label}'.")
            elif a == "delete":
                pl.delete_routine(args.name)
                self.say(f"Deleted routine '{args.name}'.")
        elif c == "timetable":
            a = args.tt_cmd
            if a == "add":
                e = lf.add_event(args.title, args.kind, args.start, args.end, args.weekday,
                                 self.day(args.on) if args.on else None, args.where, args.rate)
                self.say(f"Added #{e.id} {e.kind} '{e.title}' ({e.when}).")
            elif a == "list":
                for e in lf.events():
                    rate = f"  {e.hourly_rate:.2f}/h" if e.hourly_rate else ""
                    self.say(f"  #{e.id:<3} {e.kind:<7} {e.when:<24} {e.title}{rate}")
            elif a == "day":
                self.agenda(self.day(args.day))
            elif a == "week":
                self.week(self.day(args.day))
            elif a == "delete":
                lf.delete_event(args.id)
                self.say(f"Deleted timetable entry #{args.id}.")
        elif c == "checkin":
            day = self.day(args.day)
            values = {m.key: getattr(args, m.key) for m in lifemod.METRICS if getattr(args, m.key) is not None}
            if values:
                lf.check_in(day, values)
                self.say(f"Saved check-in for {day}: " + ", ".join(f"{k} {v:g}" for k, v in values.items()))
            if args.summary or not values:
                self.checkin_summary(day)
        elif c == "study":
            day = self.day(args.day)
            if args.course and args.minutes:
                lf.log_study(day, args.course, args.minutes, args.note)
                self.say(f"Logged {args.minutes} min of {args.course}.")
            elif args.course:
                raise ValueError("Give the minutes too, e.g.: study OOFPP 45")
            rows = lf.study_week(day)
            self.say("Study time this week: " + (", ".join(f"{c} {m // 60}h{m % 60:02d}" for c, m in rows) or "none yet"))
        elif c == "money":
            a = args.money_cmd
            if a in ("spend", "earn"):
                e = lf.add_money(self.day(args.day), args.amount, args.category, a == "earn", args.note)
                self.say(f"Recorded #{e.id}: {'+' if e.is_income else '-'}{e.amount:.2f} {e.category}.")
            elif a == "summary":
                self.money_summary(self.day(args.day))
            elif a == "limit" and args.amount == 0:
                lf.remove_limit(args.category)
                self.say(f"Removed the monthly limit for {args.category}.")
            elif a == "limit":
                lf.set_limit(args.category, args.amount)
                self.say(f"Monthly limit for {args.category} set to {args.amount:.2f}.")
            elif a == "delete":
                lf.delete_money(args.id)
                self.say(f"Deleted entry #{args.id}.")

    def today_extra(self) -> None:
        """Lines added to the ``today`` command."""
        self.say()
        self.agenda(self.today)
        self.say()
        self.list_tasks(self.today)
        routines = self.planner.routines(self.now)
        if routines:
            self.say("\nRoutines: " + ", ".join(
                f"{r.name} {sum(self.planner.step_status(r, self.now).values())}/{len(r.steps)}" for r in routines))
        soon = self.planner.deadlines(self.today, 7)
        if soon:
            self.say("Due this week: " + ", ".join(f"{t.title} ({t.day:%a})" for t in soon))
