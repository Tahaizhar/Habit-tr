"""Tests for daily tasks, routines, timetable, check-in, study, money and the web API."""

import io
import json
import threading
import urllib.request
from datetime import date, datetime, timedelta

import pytest

from habit_tracker import life as L
from habit_tracker.cli import build_parser, run
from habit_tracker.life import Life
from habit_tracker.planner import Planner, PlannerNotFoundError, RoutineStep, Task, parse_day
from habit_tracker.tracker import HabitTracker

DAY = date(2025, 2, 3)  # a Monday, the day after the fixture data
NOON = datetime(2025, 2, 3, 12, 0)


@pytest.fixture
def planner(seeded_tracker):
    return Planner(seeded_tracker)


@pytest.fixture
def life(repository):
    return Life(repository.connection)


# ------------------------------------------------------------------ tasks
def test_task_lifecycle(planner):
    t = planner.add_task("Buy groceries", DAY, category="personal")
    assert [x.title for x in planner.tasks_on(DAY)] == ["Buy groceries"]
    planner.complete_task(t.id, NOON)
    assert planner.task(t.id).done
    planner.reopen_task(t.id)
    assert not planner.task(t.id).done
    planner.move_task(t.id, DAY + timedelta(days=1))
    assert planner.tasks_on(DAY) == []
    planner.delete_task(t.id)
    with pytest.raises(PlannerNotFoundError):
        planner.task(t.id)


def test_overdue_and_carry_over(planner):
    old = planner.add_task("Reply to emails", DAY - timedelta(days=2))
    planner.add_task("Done already", DAY - timedelta(days=1))
    planner.complete_task(2, NOON)
    assert [t.id for t in planner.overdue(DAY)] == [old.id]
    planner.carry_over(DAY)
    assert planner.overdue(DAY) == [] and planner.tasks_on(DAY)[0].id == old.id


def test_tasks_sorted_open_first_then_priority(planner):
    planner.add_task("low", DAY, "low")
    planner.add_task("high", DAY, "high")
    done = planner.add_task("done", DAY, "high")
    planner.complete_task(done.id, NOON)
    assert [t.title for t in planner.tasks_on(DAY)] == ["high", "low", "done"]


def test_deadlines_only_open_assignments_and_exams_in_window(planner):
    planner.add_task("Essay", DAY + timedelta(days=3), kind="assignment", course="English")
    planner.add_task("Midterm", DAY + timedelta(days=20), kind="exam")
    planner.add_task("Groceries", DAY + timedelta(days=1))
    deadlines = planner.deadlines(DAY, 14)
    assert [t.title for t in deadlines] == ["Essay"]
    assert deadlines[0].category == "university" and deadlines[0].days_left(DAY) == 3


def test_task_validation():
    with pytest.raises(ValueError):
        Task("  ", DAY)
    with pytest.raises(ValueError):
        Task("x", DAY, priority="urgent")
    with pytest.raises(ValueError):
        Task("x", DAY, category="hobbies")


def test_parse_day():
    assert parse_day("tomorrow", DAY) == DAY + timedelta(days=1)
    assert parse_day("+3", DAY) == DAY + timedelta(days=3)
    assert parse_day("2025-03-01", DAY) == date(2025, 3, 1)
    with pytest.raises(ValueError):
        parse_day("someday", DAY)


# --------------------------------------------------------------- routines
def test_routine_ticks_linked_habits_and_counts_runs(planner, seeded_tracker):
    planner.create_routine("Morning", "morning", [RoutineStep("Make bed"), RoutineStep("", "Brush teeth")])
    assert not seeded_tracker.get("Brush teeth").is_completed_in_period(NOON)
    routine = planner.complete_routine("Morning", NOON)
    assert seeded_tracker.get("Brush teeth").is_completed_in_period(NOON)
    assert planner.is_routine_done(routine, NOON) and routine.runs == [DAY]
    # unticking a plain step removes today's run
    routine = planner.tick_step("Morning", 1, NOON, done=False)
    assert routine.runs == []


def test_routine_streak(planner):
    planner.create_routine("Evening", "evening", [RoutineStep("Plan tomorrow")])
    for offset in (3, 2, 1, 0):
        planner.tick_step("Evening", 1, NOON - timedelta(days=offset))
    r = planner.routine("Evening")
    assert r.streak(DAY) == 4 and r.longest_streak() == 4
    assert r.streak(DAY + timedelta(days=2)) == 0


def test_habit_done_outside_routine_counts_as_step(planner, seeded_tracker):
    planner.create_routine("Morning", steps=[RoutineStep("", "Meditate")])
    seeded_tracker.check_off("Meditate", at=NOON)
    r = planner.routine("Morning")
    assert planner.is_routine_done(r, NOON)


def test_routine_errors(planner):
    with pytest.raises(LookupError):
        planner.create_routine("X", steps=[RoutineStep("", "No such habit")])
    planner.create_routine("Y", steps=[RoutineStep("a")])
    with pytest.raises(ValueError):
        planner.create_routine("y")
    with pytest.raises(ValueError):
        planner.tick_step("Y", 5, NOON)


def test_deleting_habit_keeps_routine_step(planner, seeded_tracker):
    planner.create_routine("Morning", steps=[RoutineStep("", "Meditate")])
    seeded_tracker.delete("Meditate")
    step = planner.routine("Morning").steps[0]
    assert step.label == "Meditate" and step.habit is None


# -------------------------------------------------------------- timetable
def test_weekly_and_one_off_events(life):
    life.add_event("Stats", "class", "09:00", "11:00", weekday="mon")
    life.add_event("Shift", "shift", "16:00", "22:00", weekday="fri", hourly_rate=13.5)
    life.add_event("Extra shift", "shift", "18:00", "20:00", on=DAY, hourly_rate=10)
    assert [e.title for e in life.agenda(DAY)] == ["Stats", "Extra shift"]
    week = L.days_of_week(DAY)
    assert L.work_summary(life.events(), week[0], week[-1]) == {"shifts": 2, "hours": 8.0, "pay": 101.0}
    assert L.class_hours(life.events(), DAY) == 2


def test_event_validation(life):
    with pytest.raises(ValueError):
        life.add_event("x", "class", "10:00", "09:00", weekday="mon")
    with pytest.raises(ValueError):
        life.add_event("x", "class", "09:00", "10:00")
    with pytest.raises(ValueError):
        life.add_event("x", "class", "9am", "10:00", weekday="mon")


# ----------------------------------------------------- check-in and study
def test_checkin_and_summary(life):
    life.check_in(DAY, {"sleep": 8, "water": 5, "screen": 3})
    life.check_in(DAY - timedelta(days=1), {"sleep": 6})
    assert life.checkin(DAY) == {"sleep": 8, "water": 5, "screen": 3}
    rows = {r["metric"]: r for r in life.checkin_summary(DAY)}
    assert rows["sleep"]["average"] == 7 and rows["sleep"]["on_target"] == 1
    assert rows["screen"]["on_target"] == 1  # lower is better
    with pytest.raises(ValueError):
        life.check_in(DAY, {"mood": 7})
    with pytest.raises(ValueError):
        life.check_in(DAY, {"happiness": 3})


def test_study_by_course(life):
    life.log_study(DAY, "OOFPP", 60)
    life.log_study(DAY + timedelta(days=1), "OOFPP", 30)
    life.log_study(DAY, "Stats", 45)
    life.log_study(DAY - timedelta(days=1), "Stats", 500)  # previous week
    assert life.study_week(DAY) == [("OOFPP", 90), ("Stats", 45)]


# ------------------------------------------------------------------ money
def test_money_summary_and_limits(life):
    life.add_money(DAY, 420, "salary", is_income=True)
    life.add_money(DAY, 30, "food")
    life.add_money(DAY, 25, "fun")
    life.add_money(DAY - timedelta(days=10), 99, "food")  # January
    life.set_limit("fun", 20)
    s = life.money_summary(DAY)
    assert (s["income"], s["expenses"], s["balance"]) == (420, 55, 365)
    fun = next(c for c in s["categories"] if c["category"] == "fun")
    assert fun["over"] and fun["limit"] == 20
    with pytest.raises(ValueError):
        life.add_money(DAY, -5, "food")
    with pytest.raises(ValueError):
        life.add_money(DAY, 5, "salary")  # salary is an income category


# -------------------------------------------------------------------- CLI
def cli(tracker, *argv):
    out = io.StringIO()
    args = build_parser().parse_args(["--as-of", "2025-02-03 12:00", *argv])
    assert run(args, tracker, out=out) == 0
    return out.getvalue()


def test_cli_student_commands(seeded_tracker):
    t = seeded_tracker
    assert "Added task #1" in cli(t, "task", "add", "Essay", "--kind", "assignment", "--day", "+2")
    assert "Essay" in cli(t, "deadlines")
    assert "Done: 'Essay'" in cli(t, "task", "done", "1")
    assert "2 step(s)" in cli(t, "routine", "create", "Morning", "-s", "Make bed", "--habit", "Brush teeth")
    assert "complete for today" in cli(t, "routine", "do", "Morning")
    assert "Added #1 shift" in cli(t, "timetable", "add", "Cafe", "-k", "shift", "--weekday", "mon",
                                   "--start", "16:00", "--end", "20:00", "--rate", "12")
    assert "48.00" in cli(t, "timetable", "day")
    assert "sleep 7" in cli(t, "checkin", "--sleep", "7")
    assert "OOFPP 0h45" in cli(t, "study", "OOFPP", "45")
    cli(t, "money", "spend", "12.5", "food")
    assert "spent 12.50" in cli(t, "money", "summary")
    today = cli(t, "today")
    assert "Schedule for Monday" in today and "Routines: Morning 2/2" in today


# -------------------------------------------------------------------- web
def test_web_api_round_trip(tmp_path):
    from habit_tracker.web import make_local_server

    server = make_local_server(str(tmp_path / "w.db"), 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def post(**payload):
        req = urllib.request.Request(base + "/api/action", json.dumps(payload).encode(),
                                     {"Content-Type": "application/json"})
        try:
            return json.load(urllib.request.urlopen(req))
        except urllib.error.HTTPError as exc:
            return json.load(exc)

    try:
        assert b"Student Planner" in urllib.request.urlopen(base + "/").read()
        state = post(action="task_add", title="Read chapter 3", category="university")
        assert state["tasks"][0]["title"] == "Read chapter 3"
        state = post(action="task_toggle", id=state["tasks"][0]["id"])
        assert state["tasks"][0]["done"]
        assert "error" in post(action="checkin", values={"mood": 9})
        assert "error" in post(action="does_not_exist")
    finally:
        server.shutdown()
        server.server_close()


# ------------------------------------------------------- polish / edge cases
def test_edit_task_keeps_other_fields(planner):
    t = planner.add_task("Essay", DAY, kind="assignment", course="English")
    edited = planner.edit_task(t.id, title="Essay draft", priority="high")
    stored = planner.task(t.id)
    assert (stored.title, stored.priority, stored.kind, stored.course) == ("Essay draft", "high", "assignment", "English")
    assert edited.category == "university"


def test_empty_choice_uses_sensible_default(planner):
    assert planner.add_task("x", DAY, category="", kind="").category == "personal"


def test_untick_step_of_checked_off_habit_is_refused(planner):
    planner.create_routine("Morning", steps=[RoutineStep("", "Meditate")])
    planner.complete_routine("Morning", NOON)
    with pytest.raises(ValueError, match="already checked off"):
        planner.tick_step("Morning", 1, NOON, done=False)


def test_routine_done_through_habits_counts_for_streak(planner, seeded_tracker):
    planner.create_routine("Morning", steps=[RoutineStep("", "Meditate")])
    seeded_tracker.check_off("Meditate", at=NOON)
    assert planner.routine("Morning").runs == []
    assert planner.routines(NOON)[0].runs == [DAY]


def test_empty_routine_cannot_be_completed(planner):
    planner.create_routine("Empty")
    with pytest.raises(ValueError, match="no steps"):
        planner.complete_routine("Empty", NOON)


def test_clashes(life):
    a = life.add_event("Lecture", "class", "09:00", "11:00", weekday="mon")
    b = life.add_event("Shift", "shift", "10:30", "14:00", weekday="mon")
    life.add_event("Tutorial", "class", "14:00", "15:00", weekday="mon")  # touches, does not overlap
    assert L.clashes(life.agenda(DAY)) == sorted([a.id, b.id])


def test_remove_budget_limit(life):
    life.set_limit("fun", 50)
    life.remove_limit("fun")
    assert life.money_summary(DAY)["categories"] == []


# ------------------------------------------------------------ web security
@pytest.fixture
def web(tmp_path):
    from habit_tracker.web import make_local_server

    server = make_local_server(str(tmp_path / "w.db"), 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def call(path="/api/action", payload=None, headers=None):
        data = json.dumps(payload).encode() if payload is not None else None
        hdrs = {"Content-Type": "application/json"} if data else {}
        hdrs.update(headers or {})
        req = urllib.request.Request(base + path, data, hdrs)
        try:
            resp = urllib.request.urlopen(req)
        except urllib.error.HTTPError as exc:
            resp = exc
        return resp.status, json.loads(resp.read() or b"{}") if "json" in resp.headers.get("Content-Type", "") else {}

    yield call
    server.shutdown()
    server.server_close()


def test_web_blocks_other_websites(web):
    assert web(payload={"action": "task_add", "title": "x"}, headers={"Origin": "https://evil.example"})[0] == 403
    assert web(payload={"action": "task_add", "title": "x"}, headers={"Content-Type": "text/plain"})[0] == 403
    assert web("/api/state", headers={"Host": "evil.example:80"})[0] == 403
    assert web(payload={"action": "task_add", "title": "ok"})[0] == 200


def test_web_refuses_ticking_future_days(web):
    future = (date.today() + timedelta(days=3)).isoformat()
    status, body = web(payload={"action": "checkin", "day": future, "values": {"sleep": 8}})
    assert status == 400 and "hasn't happened" in body["error"]
    status, body = web(payload={"action": "task_add", "day": future, "title": "Plan ahead"})
    assert status == 200 and body["tasks"][0]["day"] == future


def test_web_reset_all_needs_confirmation(web):
    web(payload={"action": "habit_add", "name": "Floss"})
    assert web(payload={"action": "reset_all", "confirm": "yes"})[0] == 400
    status, body = web(payload={"action": "reset_all", "confirm": "ERASE"})
    assert status == 200 and body["habits"] == [] and body["events"] == []


def test_serve_falls_back_to_next_free_port(tmp_path):
    import socket
    from habit_tracker import web as webmod

    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen()
    taken = blocker.getsockname()[1]
    started = []
    t = threading.Thread(target=webmod.serve, args=(str(tmp_path / "p.db"), taken, False, started.append), daemon=True)
    t.start()
    for _ in range(50):
        if started:
            break
        threading.Event().wait(0.05)
    try:
        assert started and started[0].server_address[1] != taken
    finally:
        started[0].shutdown()
        blocker.close()
