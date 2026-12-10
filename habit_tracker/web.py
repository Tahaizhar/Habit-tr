"""Web dashboard and API for the Student Planner (standard library only, WSGI).

Two modes:

* **Local, single user** (``habit web``): no login, one database file,
  served on http://127.0.0.1:8765 and only reachable from this computer.
* **Online, multi user** (``wsgi.py`` on a host such as PythonAnywhere):
  sign up and log in; every user has a private database file (see
  :mod:`habit_tracker.accounts`).

The page (``static/index.html``) talks to a small JSON API:

* ``GET  /api/me``: mode and logged-in user
* ``GET  /api/state?day=YYYY-MM-DD``: everything shown for one day
* ``POST /api/action``: ``{"action": "...", "day": "...", ...}``; returns the new state
* ``GET  /api/export``: download all your data as JSON
* ``POST /api/signup``, ``/api/login``, ``/api/logout``, ``/api/password``, ``/api/delete_account``

The browser sends its local time in ``X-Client-Time``, so "today" is the
user's today even when the server runs in another time zone.

Security: POSTs must be JSON (so plain cross-site forms cannot submit) and
any ``Origin`` header must match the host; the local server also rejects
foreign ``Host`` headers (DNS rebinding). Session cookies are HttpOnly,
SameSite=Lax and Secure over HTTPS. Responses carry a Content-Security-Policy.
"""

from __future__ import annotations

import json
import mimetypes
import sqlite3
import webbrowser
from datetime import date, datetime, time, timedelta
from http.cookies import SimpleCookie
from pathlib import Path
from socketserver import ThreadingMixIn
from typing import Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import parse_qs
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from . import analytics, life as lifemod, planner as plannermod, rewards
from .accounts import Accounts, AuthError
from .db import HabitRepository
from .fixtures import predefined_habits
from .life import Life, seed_life
from .planner import Planner, PlannerNotFoundError, RoutineStep, seed_planner
from .tracker import HabitNotFoundError, HabitTracker

STATIC = Path(__file__).parent / "static"
STATIC_FILES = {"/manifest.webmanifest", "/sw.js", "/icon.svg", "/icon-192.png", "/icon-512.png"}
COOKIE = "planner_session"
MAX_BODY = 1_000_000
#: Actions that record something as done; they make no sense for a future day.
NOT_IN_FUTURE = {"habit_check", "habit_skip", "routine_tick", "routine_complete", "checkin", "study_add"}
TABLES = ("routine_run", "routine_step_log", "routine_step", "routine", "task", "event", "checkin",
          "study_session", "money", "budget_limit", "habit_skip", "completion", "habit")
SECURITY_HEADERS = [
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "same-origin"),
    ("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                                "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                                "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
]


def parse_client_time(value: Optional[str]) -> datetime:
    """The browser's local time, if it is plausible (within 2 days of the server's clock)."""
    now = datetime.now()
    try:
        client = datetime.fromisoformat((value or "").strip()[:19])
    except ValueError:
        return now
    return client if abs(client - now) <= timedelta(days=2) else now


class Session:
    """One database connection with all services, used for one request."""

    def __init__(self, db_path: str, now: Optional[datetime] = None) -> None:
        self.now = now or self.now
        self.today = self.now.date()
        self.repository = HabitRepository(db_path)
        self.tracker = HabitTracker(self.repository)
        self.planner = Planner(self.tracker)
        self.life = Life(self.repository.connection)

    def close(self) -> None:
        self.repository.close()

    def moment_for(self, day: date) -> datetime:
        """The user's current time when ``day`` is their today, otherwise noon of that day."""
        return self.now if day == self.today else datetime.combine(day, time(12, 0))

    # ------------------------------------------------------------ read model
    def rewards(self, habits: list, routines: list) -> dict:
        tasks = self.planner.repository.all_tasks()
        conn = self.repository.connection
        study = conn.execute("SELECT COALESCE(SUM(minutes), 0) FROM study_session").fetchone()[0]
        checkin_days = conn.execute("SELECT COUNT(DISTINCT day) FROM checkin").fetchone()[0]
        return rewards.summary(habits, sum(t.done and t.kind == "todo" for t in tasks),
                               sum(t.done and t.kind != "todo" for t in tasks), [len(r.runs) for r in routines],
                               study, checkin_days)

    def state(self, day: date, with_calendar: bool = True) -> dict:
        moment = self.moment_for(day)
        habits = self.tracker.habits()
        risky = {r.habit for r in analytics.at_risk(habits, moment)}
        events = self.life.events()
        routines = self.planner.routines(moment) if day <= self.today else self.planner.routines()
        week = lifemod.days_of_week(day)

        def events_of(evs: list) -> list:
            clash = set(lifemod.clashes(evs))
            return [dict(e.to_dict(), clash=e.id in clash) for e in evs]
        month_first, month_last = lifemod.month_bounds(day)

        def routine_dict(r: plannermod.Routine) -> dict:
            status = self.planner.step_status(r, moment)
            return {"id": r.id, "name": r.name, "time_of_day": r.time_of_day,
                    "done": bool(status) and all(status.values()), "streak": r.streak(day),
                    "best": r.longest_streak(),
                    "steps": [{"n": i, "label": s.label, "habit": s.habit, "done": status[s.id]}
                              for i, s in enumerate(r.steps, 1)]}

        deadlines = [dict(t.to_dict(), days_left=t.days_left(day)) for t in self.planner.deadlines(day, 30)]
        return {
            "day": day.isoformat(), "label": f"{day:%A, %d %B %Y}", "is_today": day == self.today,
            "habits": [{"name": h.name, "periodicity": h.periodicity.value, "description": h.description,
                        "done": h.is_completed_in_period(moment), "streak": analytics.current_streak(h, moment),
                        "best": analytics.longest_streak(h), "unit": h.periodicity.noun,
                        "at_risk": h.name in risky, "momentum": analytics.momentum_score(h, moment),
                        "target": h.target, "count": h.count_in_period(moment), "skipped": h.is_skipped(moment),
                        "rate30": round(100 * analytics.completion_rate(h, moment, day - timedelta(days=30))),
                        "calendar": rewards.calendar_cells(h, day) if with_calendar else []}
                       for h in habits],
            "rewards": self.rewards(habits, routines),
            "tasks": [t.to_dict() for t in self.planner.tasks_on(day)],
            "overdue": [t.to_dict() for t in self.planner.overdue(day)],
            "deadlines": deadlines,
            "routines": [routine_dict(r) for r in routines],
            "agenda": events_of(lifemod.agenda(events, day)),
            "week": [{"day": d.isoformat(), "label": f"{d:%a %d %b}", "events": events_of(evs)}
                     for d, evs in lifemod.week_agenda(events, day)],
            "events": [e.to_dict() for e in events],
            "work_week": lifemod.work_summary(events, week[0], week[-1]),
            "work_month": lifemod.work_summary(events, month_first, month_last),
            "class_hours_week": lifemod.class_hours(events, day),
            "checkin": self.life.checkin(day),
            "checkin_summary": self.life.checkin_summary(day, 7),
            "metrics": [m._asdict() for m in lifemod.METRICS],
            "study_week": [{"course": c, "minutes": m} for c, m in self.life.study_week(day)],
            "money": self.life.money_summary(day),
            "recent_money": [{"id": e.id, "day": e.day.isoformat(), "amount": e.amount, "category": e.category,
                              "is_income": e.is_income, "note": e.note} for e in self.life.recent_money(12)],
            "is_future": day > self.today,
            "options": {"categories": plannermod.CATEGORIES, "kinds": plannermod.KINDS,
                        "priorities": plannermod.PRIORITIES, "times_of_day": plannermod.TIMES_OF_DAY,
                        "event_kinds": lifemod.EVENT_KINDS, "weekdays": lifemod.WEEKDAYS,
                        "expense_categories": lifemod.EXPENSE_CATEGORIES,
                        "income_categories": lifemod.INCOME_CATEGORIES},
        }

    # --------------------------------------------------------------- actions
    def act(self, payload: dict) -> dict:
        day = plannermod.parse_day(payload.get("day"), self.today)
        moment = self.moment_for(day)
        p, pl, lf = payload, self.planner, self.life
        if p.get("action") in NOT_IN_FUTURE and day > self.today:
            raise ValueError("That day hasn't happened yet. You can plan tasks and shifts for it, "
                             "but not tick things off.")
        opt_day = lambda key: plannermod.parse_day(p.get(key), day)
        actions: Dict[str, Callable[[], object]] = {
            "task_add": lambda: pl.add_task(p["title"], opt_day("task_day"), p.get("priority", "normal"),
                                            p.get("note", ""), p.get("category", "personal"),
                                            p.get("kind", "todo"), p.get("course", "")),
            "task_toggle": lambda: (pl.reopen_task(int(p["id"])) if pl.task(int(p["id"])).done
                                    else pl.complete_task(int(p["id"]), moment)),
            "task_delete": lambda: pl.delete_task(int(p["id"])),
            "task_edit": lambda: pl.edit_task(int(p["id"]), p.get("title"), p.get("priority"), p.get("category"),
                                              p.get("note")),
            "task_move": lambda: pl.move_task(int(p["id"]), opt_day("to")),
            "task_tomorrow": lambda: pl.move_task(int(p["id"]), day + timedelta(days=1)),
            "carry_over": lambda: pl.carry_over(day),
            "habit_add": lambda: self.tracker.create(p["name"], p.get("periodicity", "daily"),
                                                     p.get("description", ""), created_at=min(moment, self.now),
                                                     target=int(p.get("target") or 1)),
            "habit_skip": lambda: self.tracker.skip(p["name"], moment, bool(p.get("skip", True))),
            "habit_edit": lambda: self.tracker.edit(p["name"], p.get("new_name") or None,
                                                    p.get("description"),
                                                    int(p["target"]) if p.get("target") else None),
            "habit_check": lambda: self.tracker.check_off(p["name"], at=moment, note=p.get("note") or None),
            "habit_delete": lambda: self.tracker.delete(p["name"]),
            "routine_add": lambda: pl.create_routine(
                p["name"], p.get("time_of_day", "anytime"),
                [RoutineStep(s.get("label", ""), s.get("habit") or None) for s in p.get("steps", [])]),
            "routine_step_add": lambda: pl.add_step(p["name"], p.get("label", ""), p.get("habit") or None),
            "routine_step_remove": lambda: pl.remove_step(p["name"], int(p["n"])),
            "routine_tick": lambda: pl.tick_step(p["name"], int(p["n"]), moment, bool(p.get("done", True))),
            "routine_complete": lambda: pl.complete_routine(p["name"], moment),
            "routine_delete": lambda: pl.delete_routine(p["name"]),
            "event_add": lambda: lf.add_event(p["title"], p.get("kind", "class"), p["start"], p["end"],
                                              p.get("weekday") or None,
                                              opt_day("on") if p.get("on") else None,
                                              p.get("location", ""), float(p.get("hourly_rate") or 0)),
            "event_delete": lambda: lf.delete_event(int(p["id"])),
            "checkin": lambda: lf.check_in(day, p.get("values", {})),
            "study_add": lambda: lf.log_study(day, p["course"], int(p["minutes"]), p.get("note", "")),
            "money_add": lambda: lf.add_money(day, float(p["amount"]), p["category"], bool(p.get("is_income")),
                                              p.get("note", "")),
            "money_delete": lambda: lf.delete_money(int(p["id"])),
            "limit_set": lambda: lf.set_limit(p["category"], float(p["monthly"])),
            "limit_remove": lambda: lf.remove_limit(p["category"]),
            "reset_all": lambda: self.reset_all(p.get("confirm")),
        }
        action = actions.get(p.get("action", ""))
        if action is None:
            raise ValueError(f"Unknown action '{p.get('action')}'.")
        action()
        return self.state(day)

    def reset_all(self, confirm: Optional[str]) -> None:
        """Erase every habit, task, routine, timetable entry, check-in and money entry."""
        if confirm != "ERASE":
            raise ValueError("Type ERASE to confirm.")
        with self.repository.connection as conn:
            for table in TABLES:
                conn.execute(f"DELETE FROM {table}")


    def export(self) -> dict:
        """Everything in the user's database, table by table."""
        conn = self.repository.connection
        conn.row_factory = sqlite3.Row
        try:
            return {"exported_at": self.now.isoformat(timespec="seconds"), "app": "Student Planner",
                    "tables": {t: [dict(r) for r in conn.execute(f"SELECT * FROM {t}")] for t in TABLES}}
        finally:
            conn.row_factory = None


def seed_examples(db_path: str, today: date) -> None:
    """Fill an empty database with the example habits, routines, tasks, timetable and budget."""
    with HabitRepository(db_path) as repo:
        if not repo.all():
            for habit in predefined_habits(end=today - timedelta(days=1)):
                repo.add(habit)
        tracker = HabitTracker(repo)
        seed_planner(Planner(tracker), today)
        seed_life(Life(repo.connection), today)



class HttpError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


STATUS = {200: "200 OK", 400: "400 Bad Request", 401: "401 Unauthorized", 403: "403 Forbidden",
          404: "404 Not Found", 405: "405 Method Not Allowed", 413: "413 Payload Too Large"}


class App:
    """The WSGI application.

    Args:
        db_path: database file for local single-user mode.
        data_dir: folder for accounts and per-user databases (online mode).
        allowed_hosts: online mode, optional list of host names the app answers to.
        local_only: reject Host headers other than 127.0.0.1/localhost (local mode).
    """

    def __init__(self, db_path: Optional[str] = None, data_dir: Optional[str] = None,
                 allowed_hosts: Iterable[str] = (), local_only: bool = False) -> None:
        if (db_path is None) == (data_dir is None):
            raise ValueError("Give either db_path (local) or data_dir (online).")
        self.db_path = db_path
        self.accounts = Accounts(data_dir) if data_dir else None
        self.allowed_hosts = {h.lower() for h in allowed_hosts}
        self.local_only = local_only

    # ------------------------------------------------------------- helpers
    def _check_host(self, env: dict) -> None:
        host = (env.get("HTTP_HOST") or "").lower()
        hostname = host.rsplit(":", 1)[0] if not host.endswith("]") else host
        if self.local_only and hostname not in ("127.0.0.1", "localhost"):
            raise HttpError(403, "forbidden")
        if self.allowed_hosts and hostname not in self.allowed_hosts:
            raise HttpError(403, "forbidden")
        origin = env.get("HTTP_ORIGIN")
        if origin and origin.split("://", 1)[-1].lower() != host:
            raise HttpError(403, "forbidden")

    @staticmethod
    def _body(env: dict) -> dict:
        if not (env.get("CONTENT_TYPE") or "").startswith("application/json"):
            raise HttpError(403, "forbidden")
        try:
            length = int(env.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY:
            raise HttpError(413, "Request too large.")
        try:
            data = json.loads(env["wsgi.input"].read(length) or b"{}")
        except ValueError as exc:
            raise HttpError(400, "Invalid JSON.") from exc
        if not isinstance(data, dict):
            raise HttpError(400, "Invalid JSON.")
        return data

    @staticmethod
    def _token(env: dict) -> Optional[str]:
        cookie = SimpleCookie()
        try:
            cookie.load(env.get("HTTP_COOKIE") or "")
        except Exception:  # malformed cookie header
            return None
        return cookie[COOKIE].value if COOKIE in cookie else None

    @staticmethod
    def _cookie(env: dict, token: str, max_age: int) -> Tuple[str, str]:
        https = env.get("wsgi.url_scheme") == "https" or env.get("HTTP_X_FORWARDED_PROTO") == "https"
        return ("Set-Cookie", f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={max_age}"
                              + ("; Secure" if https else ""))

    def _user(self, env: dict) -> Optional[Tuple[int, str]]:
        return self.accounts.user_for(self._token(env)) if self.accounts else None

    def _db_for(self, env: dict) -> str:
        if not self.accounts:
            return self.db_path
        user = self._user(env)
        if user is None:
            raise HttpError(401, "Please log in.")
        return self.accounts.user_db(user[0])

    def _session(self, env: dict) -> Session:
        return Session(self._db_for(env), parse_client_time(env.get("HTTP_X_CLIENT_TIME")))

    # --------------------------------------------------------------- WSGI
    def __call__(self, env: dict, start_response: Callable) -> List[bytes]:
        headers: List[Tuple[str, str]] = []
        try:
            self._check_host(env)
            status, content_type, body = self.route(env, headers)
        except HttpError as exc:
            status, content_type, body = exc.status, "application/json", json.dumps({"error": exc.message}).encode()
        except (ValueError, KeyError, TypeError, LookupError) as exc:
            message = f"Missing field {exc}" if isinstance(exc, KeyError) else str(exc)
            status, content_type, body = 400, "application/json", json.dumps({"error": message}).encode()
        headers += [("Content-Type", content_type), ("Content-Length", str(len(body))),
                    ("Cache-Control", "no-store")] + SECURITY_HEADERS
        start_response(STATUS.get(status, f"{status} Error"), headers)
        return [body]

    def route(self, env: dict, headers: list) -> Tuple[int, str, bytes]:
        method, path = env.get("REQUEST_METHOD", "GET"), env.get("PATH_INFO", "/")
        js = lambda data: (200, "application/json", json.dumps(data).encode())
        if method == "GET":
            if path in ("/", "/index.html"):
                return 200, "text/html; charset=utf-8", (STATIC / "index.html").read_bytes()
            if path in STATIC_FILES:
                kind = "application/manifest+json" if path.endswith("webmanifest") else \
                    mimetypes.guess_type(path)[0] or "application/octet-stream"
                return 200, kind, (STATIC / path.lstrip("/")).read_bytes()
            if path == "/api/me":
                user = self._user(env)
                return js({"multi_user": bool(self.accounts), "user": user[1] if user else None})
            if path == "/api/state":
                query = parse_qs(env.get("QUERY_STRING", ""))
                session = self._session(env)
                try:
                    return js(session.state(plannermod.parse_day(query.get("day", [None])[0], session.today)))
                finally:
                    session.close()
            if path == "/api/export":
                session = self._session(env)
                try:
                    data = session.export()
                finally:
                    session.close()
                headers.append(("Content-Disposition",
                                f'attachment; filename="student-planner-{session.today}.json"'))
                return 200, "application/json", json.dumps(data, indent=2).encode()
            raise HttpError(404, "not found")
        if method != "POST":
            raise HttpError(405, "method not allowed")
        payload = self._body(env)
        if path == "/api/action":
            session = self._session(env)
            try:
                return js(session.act(payload))
            finally:
                session.close()
        if not self.accounts:
            raise HttpError(404, "not found")
        if path in ("/api/signup", "/api/login"):
            username, password = str(payload.get("username", "")), str(payload.get("password", ""))
            if path == "/api/signup":
                user_id, token = self.accounts.sign_up(username, password)
                if payload.get("examples"):
                    seed_examples(self.accounts.user_db(user_id),
                                  parse_client_time(env.get("HTTP_X_CLIENT_TIME")).date())
            else:
                user_id, token = self.accounts.log_in(username, password)
            headers.append(self._cookie(env, token, 30 * 24 * 3600))
            return js({"ok": True, "user": username.strip()})
        if path == "/api/logout":
            self.accounts.log_out(self._token(env))
            headers.append(self._cookie(env, "", 0))
            return js({"ok": True})
        user = self._user(env)
        if user is None:
            raise HttpError(401, "Please log in.")
        if path == "/api/password":
            self.accounts.change_password(user[0], str(payload.get("old", "")), str(payload.get("new", "")))
            headers.append(self._cookie(env, "", 0))
            return js({"ok": True})
        if path == "/api/delete_account":
            self.accounts.delete_account(user[0], str(payload.get("password", "")))
            headers.append(self._cookie(env, "", 0))
            return js({"ok": True})
        raise HttpError(404, "not found")


class _QuietHandler(WSGIRequestHandler):
    def log_message(self, *args) -> None:  # keep the terminal quiet
        pass


class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


def make_local_server(db_path: Optional[str], port: int = 8765, data_dir: Optional[str] = None) -> WSGIServer:
    """A server on 127.0.0.1; if ``port`` is taken, the next free one is used.

    Single user with ``db_path``; with ``data_dir`` the online multi-user mode runs locally (for trying it out).
    """
    app = App(db_path=None if data_dir else db_path, data_dir=data_dir, local_only=True)
    for candidate in range(port, port + 20) if port else [0]:
        try:
            return make_server("127.0.0.1", candidate, app, ThreadingWSGIServer, _QuietHandler)
        except OSError:
            continue
    raise ValueError(f"Ports {port}-{port + 19} are all in use. Try: habit web --port 9000")


def serve(db_path: str, port: int = 8765, open_browser: bool = True,
          ready: Optional[Callable[[WSGIServer], None]] = None, data_dir: Optional[str] = None) -> None:
    """Run the local dashboard until Ctrl+C."""
    server = make_local_server(db_path, port, data_dir)
    url = f"http://127.0.0.1:{server.server_address[1]}"
    where = f"accounts in {data_dir}" if data_dir else f"database: {db_path}"
    print(f"Student Planner running at {url}  ({where})")
    print("Press Ctrl+C to stop.")
    if ready:
        ready(server)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
