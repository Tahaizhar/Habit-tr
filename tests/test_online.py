"""Tests for the version 3 features: habit goals and skips, rewards, accounts and the WSGI app."""

import io
import json
from datetime import date, datetime, timedelta

import pytest

from habit_tracker import analytics as a, rewards
from habit_tracker.accounts import Accounts, AuthError
from habit_tracker.habit import Habit
from habit_tracker.web import App, parse_client_time

MON = datetime(2025, 2, 3, 12, 0)


# ------------------------------------------------------------ habit goals
def test_target_per_period(repository):
    from habit_tracker.tracker import HabitTracker
    t = HabitTracker(repository)
    t.create("Gym", "weekly", created_at=MON - timedelta(days=30), target=3)
    for d in (0, 2):
        t.check_off("Gym", at=MON + timedelta(days=d))
    h = t.get("Gym")
    assert h.count_in_period(MON) == 2 and not h.is_completed_in_period(MON)
    t.check_off("Gym", at=MON + timedelta(days=4))
    h = t.get("Gym")
    assert h.is_completed_in_period(MON) and a.current_streak(h, MON) == 1


def test_target_validation():
    with pytest.raises(ValueError):
        Habit("x", "daily", target=0)


def test_skip_keeps_streak(repository):
    from habit_tracker.tracker import HabitTracker
    t = HabitTracker(repository)
    t.create("Read", "daily", created_at=MON - timedelta(days=5))
    for d in (5, 4, 2, 1):  # day 3 missing
        t.check_off("Read", at=MON - timedelta(days=d))
    assert a.current_streak(t.get("Read"), MON) == 2
    t.skip("Read", MON - timedelta(days=3))
    h = t.get("Read")
    assert a.current_streak(h, MON) == 5 and h.is_skipped(MON - timedelta(days=3))
    t.skip("Read", MON - timedelta(days=3), skipped=False)
    assert a.current_streak(t.get("Read"), MON) == 2


def test_skip_before_creation_refused(repository):
    from habit_tracker.tracker import HabitTracker
    t = HabitTracker(repository)
    t.create("Read", "daily", created_at=MON)
    with pytest.raises(ValueError):
        t.skip("Read", MON - timedelta(days=3))


def test_edit_habit(seeded_tracker):
    h = seeded_tracker.edit("Meditate", new_name="Meditate 10 min", target=2)
    assert seeded_tracker.get("meditate 10 min").target == 2 and h.completions
    with pytest.raises(ValueError):
        seeded_tracker.edit("Meditate 10 min", new_name="Brush teeth")


def test_version1_database_upgrades(tmp_path):
    import sqlite3
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.executescript("""CREATE TABLE habit (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
        description TEXT NOT NULL DEFAULT '', periodicity TEXT NOT NULL, created_at TEXT NOT NULL);
        INSERT INTO habit (name, periodicity, created_at) VALUES ('Old', 'daily', '2025-01-01T00:00:00');""")
    conn.commit(); conn.close()
    from habit_tracker.db import HabitRepository
    with HabitRepository(path) as repo:
        assert repo.get("Old").target == 1


# ---------------------------------------------------------------- rewards
def test_levels():
    assert rewards.level_for(0)["level"] == 1
    assert rewards.level_for(100)["level"] == 2
    assert rewards.level_for(299) == {"level": 2, "xp": 299, "level_start": 100, "next_level": 300, "progress": 99}


def test_rewards_summary(habits):
    s = rewards.summary(habits, tasks_done=50, deadlines_done=5, routine_runs=[6, 4], study_minutes=600,
                        checkin_days=7)
    earned = {b["key"] for b in s["badges"] if b["earned"]}
    assert {"first", "week", "routine", "tasks", "deadline", "study", "checkin"} <= earned
    assert "month" not in earned
    assert s["xp"] > 0 and s["title"]


def test_calendar_cells(by_name):
    cells = rewards.calendar_cells(by_name["Brush teeth"], date(2025, 2, 2), weeks=2)
    assert len(cells) == 14 and cells[-1]["day"] == "2025-02-02"
    assert {c["state"] for c in cells} <= {"done", "miss", "period", "skip", "future", "before"}


# --------------------------------------------------------------- accounts
def test_accounts_flow(tmp_path):
    acc = Accounts(str(tmp_path))
    uid, token = acc.sign_up("taha", "correct horse")
    assert acc.user_for(token) == (uid, "taha")
    with pytest.raises(AuthError):
        acc.sign_up("TAHA", "another password")
    with pytest.raises(AuthError):
        acc.sign_up("ab", "longenough")
    with pytest.raises(AuthError):
        acc.sign_up("someone", "short")
    with pytest.raises(AuthError):
        acc.log_in("taha", "wrong password")
    uid2, token2 = acc.log_in("Taha", "correct horse")
    assert uid2 == uid
    acc.log_out(token)
    assert acc.user_for(token) is None and acc.user_for(token2)
    acc.change_password(uid, "correct horse", "new password!")
    assert acc.user_for(token2) is None  # logged out everywhere
    acc.log_in("taha", "new password!")


def test_login_rate_limit(tmp_path):
    acc = Accounts(str(tmp_path))
    acc.sign_up("taha", "correct horse")
    for _ in range(5):
        with pytest.raises(AuthError, match="Wrong"):
            acc.log_in("taha", "nope")
    with pytest.raises(AuthError, match="Too many"):
        acc.log_in("taha", "correct horse")


def test_tokens_are_not_stored_in_plain_text(tmp_path):
    import sqlite3
    acc = Accounts(str(tmp_path))
    _, token = acc.sign_up("taha", "correct horse")
    stored = sqlite3.connect(acc.path).execute("SELECT token_hash FROM session").fetchone()[0]
    assert token not in stored


# --------------------------------------------------------------- WSGI app
class Client:
    def __init__(self, app, host="planner.example"):
        self.app, self.host, self.cookie = app, host, ""

    def call(self, method, path, body=None, headers=None):
        raw = json.dumps(body).encode() if body is not None else b""
        env = {"REQUEST_METHOD": method, "PATH_INFO": path.split("?")[0],
               "QUERY_STRING": path.split("?")[1] if "?" in path else "", "HTTP_HOST": self.host,
               "wsgi.input": io.BytesIO(raw), "CONTENT_LENGTH": str(len(raw)), "wsgi.url_scheme": "https",
               "HTTP_COOKIE": self.cookie}
        if body is not None:
            env["CONTENT_TYPE"] = "application/json"
        env.update(headers or {})
        out = {}
        def start(status, hdrs):
            out["status"], out["headers"] = int(status[:3]), hdrs
        data = b"".join(self.app(env, start))
        for k, v in out["headers"]:
            if k == "Set-Cookie":
                self.cookie = v.split(";")[0]
                out["set_cookie"] = v
        ctype = dict(out["headers"])["Content-Type"]
        return out["status"], json.loads(data) if "json" in ctype else data


@pytest.fixture
def online(tmp_path):
    return App(data_dir=str(tmp_path / "data"), allowed_hosts=["planner.example"])


def test_online_signup_isolation_and_logout(online):
    alice, bob = Client(online), Client(online)
    assert alice.call("GET", "/api/state")[0] == 401
    status, me = alice.call("GET", "/api/me")
    assert me == {"multi_user": True, "user": None}
    alice.call("POST", "/api/signup", {"username": "alice", "password": "password-a", "examples": True})
    assert "HttpOnly" in alice.cookie or alice.cookie.startswith("planner_session=")
    bob.call("POST", "/api/signup", {"username": "bob", "password": "password-b"})
    s, state = alice.call("GET", "/api/state")
    assert s == 200 and len(state["habits"]) == 5 and state["routines"]
    s, state = bob.call("GET", "/api/state")
    assert state["habits"] == [] and state["tasks"] == []
    bob.call("POST", "/api/action", {"action": "task_add", "title": "Bob's secret"})
    assert all(t["title"] != "Bob's secret" for t in alice.call("GET", "/api/state")[1]["tasks"])
    bob.call("POST", "/api/logout", {})
    assert bob.call("GET", "/api/state")[0] == 401


def test_cookie_flags(online):
    c = Client(online)
    c.call("POST", "/api/signup", {"username": "carol", "password": "password-c"})
    status, _ = c.call("POST", "/api/logout", {})
    c2 = Client(online)
    env_cookie = {}
    c2.call("POST", "/api/login", {"username": "carol", "password": "password-c"})
    # inspect the header directly
    raw = json.dumps({"username": "carol", "password": "password-c"}).encode()
    hdrs = {}
    online({"REQUEST_METHOD": "POST", "PATH_INFO": "/api/login", "HTTP_HOST": "planner.example",
            "CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(raw)), "wsgi.input": io.BytesIO(raw),
            "wsgi.url_scheme": "https"}, lambda s, h: hdrs.update(h))
    cookie = hdrs["Set-Cookie"]
    assert all(flag in cookie for flag in ("HttpOnly", "SameSite=Lax", "Secure"))
    assert "Content-Security-Policy" in hdrs


def test_online_rejects_cross_site_and_unknown_hosts(online):
    c = Client(online)
    assert c.call("POST", "/api/signup", {"username": "dave", "password": "password-d"},
                  {"HTTP_ORIGIN": "https://evil.example"})[0] == 403
    assert Client(online, host="evil.example").call("GET", "/api/me")[0] == 403


def test_delete_account_removes_data(online, tmp_path):
    c = Client(online)
    c.call("POST", "/api/signup", {"username": "erin", "password": "password-e", "examples": True})
    user_db = tmp_path / "data" / "users" / "1.db"
    assert user_db.exists()
    assert c.call("POST", "/api/delete_account", {"password": "wrong"})[0] == 400
    assert c.call("POST", "/api/delete_account", {"password": "password-e"})[0] == 200
    assert not user_db.exists()
    assert Client(online).call("POST", "/api/login", {"username": "erin", "password": "password-e"})[0] == 400


def test_export_and_static_files(online):
    c = Client(online)
    c.call("POST", "/api/signup", {"username": "fay", "password": "password-f", "examples": True})
    status, data = c.call("GET", "/api/export")
    assert status == 200 and data["tables"]["habit"]
    for path in ("/", "/manifest.webmanifest", "/sw.js", "/icon-192.png"):
        assert Client(online).call("GET", path)[0] == 200


def test_client_time_sets_today(online):
    c = Client(online)
    c.call("POST", "/api/signup", {"username": "gus", "password": "password-g"})
    tomorrow = datetime.now() + timedelta(days=1)
    s, state = c.call("GET", "/api/state", headers={"HTTP_X_CLIENT_TIME": tomorrow.strftime("%Y-%m-%dT%H:%M:%S")})
    assert state["day"] == tomorrow.date().isoformat() and state["is_today"]


def test_parse_client_time_rejects_nonsense():
    assert abs(parse_client_time("1999-01-01T00:00:00") - datetime.now()) < timedelta(seconds=5)
    assert abs(parse_client_time("garbage") - datetime.now()) < timedelta(seconds=5)


def test_local_mode_has_no_accounts(tmp_path):
    app = App(db_path=str(tmp_path / "l.db"), local_only=True)
    c = Client(app, host="127.0.0.1:8765")
    assert c.call("GET", "/api/me")[1] == {"multi_user": False, "user": None}
    assert c.call("GET", "/api/state")[0] == 200
    assert c.call("POST", "/api/signup", {"username": "x", "password": "y"})[0] == 404
