"""The relay's storage: one SQLite file, two small tables (WHAT-THE-RELAY-SEES.md).

What is stored, and nothing else (``tests/unit/relay/test_disclosure.py`` pins
the columns):

* ``registrations``: the SHA-256 of the sender token (``reg_key``), Apple's
  environment, the phone's push address for notifications, its Live Activity
  start address if any, and two times (last registered, last used).
* ``activities``: per registration, a random activity id, that Live Activity's
  push address, and when it was last updated.

No network address, no creation date, no card kind and no blob is stored.
``secure_delete`` makes SQLite overwrite deleted rows, so deleting a phone's
data removes it from the file, not only from the index.
"""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from typing import List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS registrations (
    reg_key BLOB PRIMARY KEY,
    env TEXT NOT NULL,
    device_token TEXT NOT NULL,
    la_start_token TEXT,
    updated_at INTEGER NOT NULL,
    used_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS registrations_device ON registrations(device_token);
CREATE INDEX IF NOT EXISTS registrations_used ON registrations(used_at);
CREATE TABLE IF NOT EXISTS activities (
    reg_key BLOB NOT NULL,
    activity_id TEXT NOT NULL,
    token TEXT NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (reg_key, activity_id)
);
CREATE INDEX IF NOT EXISTS activities_token ON activities(token);
"""


@dataclass(frozen=True)
class Registration:
    reg_key: bytes
    env: str
    device_token: str
    la_start_token: Optional[str]
    updated_at: int
    used_at: int


class Store:
    def __init__(self, path: str) -> None:
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._lock = threading.Lock()
        with self._lock:
            self._db.execute("PRAGMA secure_delete = ON")
            if path != ":memory:":
                self._db.execute("PRAGMA journal_mode = WAL")
            self._db.executescript(SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _x(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._db.execute(sql, args)

    # --- registrations ---------------------------------------------------------

    def count(self) -> int:
        return self._x("SELECT COUNT(*) FROM registrations").fetchone()[0]

    def get(self, reg_key: bytes) -> Optional[Registration]:
        row = self._x(
            "SELECT reg_key, env, device_token, la_start_token, updated_at, used_at"
            " FROM registrations WHERE reg_key = ?",
            (reg_key,),
        ).fetchone()
        return Registration(*row) if row else None

    def upsert(
        self,
        reg_key: bytes,
        env: str,
        device_token: str,
        la_start_token: Optional[str],
        now: int,
    ) -> None:
        self._x(
            "INSERT INTO registrations"
            " (reg_key, env, device_token, la_start_token, updated_at, used_at)"
            " VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(reg_key) DO UPDATE SET env = excluded.env,"
            " device_token = excluded.device_token,"
            " la_start_token = excluded.la_start_token,"
            " updated_at = excluded.updated_at, used_at = excluded.used_at",
            (reg_key, env, device_token, la_start_token, now, now),
        )

    def touch(self, reg_key: bytes, now: int) -> None:
        self._x(
            "UPDATE registrations SET used_at = ? WHERE reg_key = ?", (now, reg_key)
        )

    def delete(self, reg_key: bytes) -> bool:
        with self._lock:
            self._db.execute("DELETE FROM activities WHERE reg_key = ?", (reg_key,))
            cur = self._db.execute(
                "DELETE FROM registrations WHERE reg_key = ?", (reg_key,)
            )
        return cur.rowcount > 0

    def delete_prefix(self, hex_prefix: str) -> int:
        """Operator deletion by the push id a phone shows (OPERATIONS.md §8)."""
        keys = [
            k
            for (k,) in self._x("SELECT reg_key FROM registrations").fetchall()
            if bytes(k).hex().startswith(hex_prefix)
        ]
        return sum(self.delete(bytes(k)) for k in keys)

    def gone_device(self, device_token: str, not_after: Optional[int]) -> int:
        """Apple said this push address is dead: drop every registration with it.

        ``not_after`` (seconds) is when Apple found it dead; a registration
        refreshed after that moment is the phone registering again, and stays.
        """
        sql = "SELECT reg_key FROM registrations WHERE device_token = ?"
        args: tuple = (device_token,)
        if not_after is not None:
            sql += " AND updated_at <= ?"
            args += (not_after,)
        keys = [bytes(k) for (k,) in self._x(sql, args).fetchall()]
        return sum(self.delete(k) for k in keys)

    def gone_start_token(self, token: str) -> None:
        self._x(
            "UPDATE registrations SET la_start_token = NULL WHERE la_start_token = ?",
            (token,),
        )

    # --- activities ------------------------------------------------------------

    def activity_count(self, reg_key: bytes) -> int:
        return self._x(
            "SELECT COUNT(*) FROM activities WHERE reg_key = ?", (reg_key,)
        ).fetchone()[0]

    def put_activity(
        self, reg_key: bytes, activity_id: str, token: str, now: int
    ) -> None:
        self._x(
            "INSERT INTO activities (reg_key, activity_id, token, updated_at)"
            " VALUES (?, ?, ?, ?) ON CONFLICT(reg_key, activity_id)"
            " DO UPDATE SET token = excluded.token, updated_at = excluded.updated_at",
            (reg_key, activity_id, token, now),
        )

    def get_activity(self, reg_key: bytes, activity_id: str) -> Optional[str]:
        row = self._x(
            "SELECT token FROM activities WHERE reg_key = ? AND activity_id = ?",
            (reg_key, activity_id),
        ).fetchone()
        return row[0] if row else None

    def touch_activity(self, reg_key: bytes, activity_id: str, now: int) -> None:
        self._x(
            "UPDATE activities SET updated_at = ? WHERE reg_key = ? AND activity_id = ?",
            (now, reg_key, activity_id),
        )

    def delete_activity(self, reg_key: bytes, activity_id: str) -> None:
        self._x(
            "DELETE FROM activities WHERE reg_key = ? AND activity_id = ?",
            (reg_key, activity_id),
        )

    def gone_activity_token(self, token: str) -> None:
        self._x("DELETE FROM activities WHERE token = ?", (token,))

    # --- retention -------------------------------------------------------------

    def purge(self, now: int, registration_ttl: int, activity_ttl: int) -> int:
        """Delete what has not been used within the retention windows."""
        cutoff = now - registration_ttl
        with self._lock:
            old = [
                bytes(k)
                for (k,) in self._db.execute(
                    "SELECT reg_key FROM registrations WHERE used_at < ?", (cutoff,)
                ).fetchall()
            ]
        removed = sum(self.delete(k) for k in old)
        self._x("DELETE FROM activities WHERE updated_at < ?", (now - activity_ttl,))
        # An activity whose registration is gone (deleted above or by hand).
        self._x(
            "DELETE FROM activities WHERE reg_key NOT IN (SELECT reg_key FROM registrations)"
        )
        return removed

    def columns(self, table: str) -> List[str]:
        return [row[1] for row in self._x(f"PRAGMA table_info({table})").fetchall()]
