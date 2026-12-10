"""User accounts for the online version: sign up, log in, sessions.

Design:

* Each user gets their **own SQLite file** (``<data_dir>/users/<id>.db``) with
  exactly the same schema as the single-user app, so all existing code runs
  unchanged and one user's data can never leak into another's queries.
* Passwords are hashed with PBKDF2-HMAC-SHA256 (310,000 iterations, random
  16-byte salt) from the standard library and compared in constant time.
* Sessions are random 32-byte tokens. Only their SHA-256 hash is stored, so a
  copy of the database does not let anyone log in. They expire after 30 days.
* Repeated wrong passwords for a username are slowed down (5 failures per
  15 minutes, then a lock until the window passes).
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ITERATIONS = 310_000
SESSION_DAYS = 30
MAX_FAILURES = 5
FAILURE_WINDOW = 15 * 60
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS user (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    username   TEXT NOT NULL UNIQUE COLLATE NOCASE,
    salt       BLOB NOT NULL,
    pw_hash    BLOB NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS session (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL
);
"""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class AuthError(ValueError):
    """Wrong credentials, invalid input or an expired session."""


def hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Accounts:
    """The account database plus the per-user database files."""

    def __init__(self, data_dir: str) -> None:
        self.data_dir = Path(data_dir)
        (self.data_dir / "users").mkdir(parents=True, exist_ok=True)
        self.path = str(self.data_dir / "accounts.db")
        self._failures: Dict[str, List[float]] = {}
        self._lock = threading.Lock()
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def user_db(self, user_id: int) -> str:
        return str(self.data_dir / "users" / f"{int(user_id)}.db")

    # ------------------------------------------------------------- sign up
    def sign_up(self, username: str, password: str) -> Tuple[int, str]:
        """Create an account. Returns ``(user_id, session_token)``."""
        username = (username or "").strip()
        if not USERNAME_RE.match(username):
            raise AuthError("Username: 3-32 characters, letters, digits, dot, dash or underscore.")
        if len(password or "") < 8:
            raise AuthError("Password: at least 8 characters.")
        if password.lower() == username.lower():
            raise AuthError("Password must be different from the username.")
        salt = os.urandom(16)
        try:
            with self._connect() as conn:
                cur = conn.execute("INSERT INTO user (username, salt, pw_hash, created_at) VALUES (?, ?, ?, ?)",
                                   (username, salt, hash_password(password, salt), _utcnow().isoformat()))
                user_id = cur.lastrowid
        except sqlite3.IntegrityError as exc:
            raise AuthError("That username is taken.") from exc
        return user_id, self._new_session(user_id)

    # -------------------------------------------------------------- log in
    def log_in(self, username: str, password: str) -> Tuple[int, str]:
        key = (username or "").strip().lower()
        now = time.time()
        with self._lock:
            recent = [t for t in self._failures.get(key, []) if now - t < FAILURE_WINDOW]
            self._failures[key] = recent
            if len(recent) >= MAX_FAILURES:
                wait = int(FAILURE_WINDOW - (now - recent[0])) // 60 + 1
                raise AuthError(f"Too many wrong passwords. Try again in {wait} minutes.")
        with self._connect() as conn:
            row = conn.execute("SELECT id, salt, pw_hash FROM user WHERE username = ?", (key,)).fetchone()
        # Hash even for unknown users so response time does not reveal which usernames exist.
        salt, stored = (row[1], row[2]) if row else (b"0" * 16, b"")
        ok = hmac.compare_digest(hash_password(password or "", salt), stored) and row is not None
        if not ok:
            with self._lock:
                self._failures.setdefault(key, []).append(now)
            raise AuthError("Wrong username or password.")
        with self._lock:
            self._failures.pop(key, None)
        return row[0], self._new_session(row[0])

    def _new_session(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        expires = _utcnow() + timedelta(days=SESSION_DAYS)
        with self._connect() as conn:
            conn.execute("DELETE FROM session WHERE expires_at < ?", (_utcnow().isoformat(),))
            conn.execute("INSERT INTO session (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                         (_token_hash(token), user_id, expires.isoformat()))
        return token

    def user_for(self, token: Optional[str]) -> Optional[Tuple[int, str]]:
        """``(user_id, username)`` of a valid session token, else ``None``."""
        if not token:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT u.id, u.username FROM session s JOIN user u ON u.id = s.user_id "
                "WHERE s.token_hash = ? AND s.expires_at > ?", (_token_hash(token), _utcnow().isoformat())
            ).fetchone()
        return (row[0], row[1]) if row else None

    def log_out(self, token: Optional[str]) -> None:
        if token:
            with self._connect() as conn:
                conn.execute("DELETE FROM session WHERE token_hash = ?", (_token_hash(token),))

    # ------------------------------------------------------------ account
    def _check_password(self, user_id: int, password: str) -> None:
        with self._connect() as conn:
            salt, stored = conn.execute("SELECT salt, pw_hash FROM user WHERE id = ?", (user_id,)).fetchone()
        if not hmac.compare_digest(hash_password(password or "", salt), stored):
            raise AuthError("Current password is wrong.")

    def change_password(self, user_id: int, old: str, new: str) -> None:
        self._check_password(user_id, old)
        if len(new or "") < 8:
            raise AuthError("New password: at least 8 characters.")
        salt = os.urandom(16)
        with self._connect() as conn:
            conn.execute("UPDATE user SET salt = ?, pw_hash = ? WHERE id = ?", (salt, hash_password(new, salt), user_id))
            conn.execute("DELETE FROM session WHERE user_id = ?", (user_id,))  # log out everywhere

    def delete_account(self, user_id: int, password: str) -> None:
        """Delete the account, its sessions and its data file. Cannot be undone."""
        self._check_password(user_id, password)
        with self._connect() as conn:
            conn.execute("DELETE FROM user WHERE id = ?", (user_id,))
        db = Path(self.user_db(user_id))
        for path in (db, db.with_suffix(".db-journal")):
            if path.exists():
                path.unlink()
