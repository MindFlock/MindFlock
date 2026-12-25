"""The relay's storage: one SQLite file, two small tables (WHAT-THE-RELAY-SEES.md).

What is stored, and nothing else (``tests/unit/relay/test_disclosure.py`` pins
the columns):

* ``registrations``: the SHA-256 of the sender token (``reg_key``), Apple's
  environment, the phone's push address for notifications, its Live Activity
  start address if any, and two times: ``updated_at``, when the push address
  was last registered, and ``used_at``, when Apple last accepted a
  notification for it (0 until the first one: the registration is then
  "unproven" and is deleted a day after it was registered, DECISIONS.md D13).
  An unproven registration's ``updated_at`` never moves forward, whatever is
  registered again, so it is the start of that one day.
* ``activities``: per registration, a random activity id, that Live Activity's
  push address, and when it was last updated.

No network address, no creation date, no card kind and no blob is stored.

Deleted data leaves no copy in any of SQLite's files (DECISIONS.md D37):
``secure_delete = ON`` makes SQLite overwrite deleted content, freed pages
included, with zeros; the rollback journal (``journal_mode = DELETE``, never
WAL) holds old pages only while a write runs and is deleted when it commits,
whereas a WAL file keeps every old page until a checkpoint, and a checkpoint
cannot finish while another connection reads. The database file is created
mode 0600, and SQLite gives its journal the database file's mode.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from dataclasses import dataclass
from typing import List, Optional, Tuple

SCHEMA = """
CREATE TABLE IF NOT EXISTS registrations (
    reg_key BLOB PRIMARY KEY,
    env TEXT NOT NULL,
    device_token TEXT NOT NULL,
    la_start_token TEXT,
    updated_at INTEGER NOT NULL,
    used_at INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS registrations_device ON registrations(device_token);
CREATE INDEX IF NOT EXISTS registrations_age ON registrations(used_at, updated_at);
CREATE TABLE IF NOT EXISTS activities (
    reg_key BLOB NOT NULL,
    activity_id TEXT NOT NULL,
    token TEXT NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (reg_key, activity_id)
);
CREATE INDEX IF NOT EXISTS activities_token ON activities(token);
CREATE INDEX IF NOT EXISTS activities_updated ON activities(updated_at);
"""


@dataclass(frozen=True)
class Registration:
    reg_key: bytes
    env: str
    device_token: str
    la_start_token: Optional[str]
    updated_at: int
    used_at: int


def _private_file(path: str) -> None:
    """Create the database file mode 0600, or take group and other access off
    one that exists. SQLite creates its journal with the database file's mode."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        if os.fstat(fd).st_mode & 0o077:
            os.fchmod(fd, 0o600)
    finally:
        os.close(fd)


class Store:
    def __init__(self, path: str) -> None:
        if path != ":memory:":
            _private_file(path)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._lock = threading.Lock()
        with self._lock:
            self._db.execute("PRAGMA secure_delete = ON")
            if path != ":memory:":
                # Not WAL: its file keeps deleted rows until a checkpoint. WAL
                # also stays set in the file, so a database made with it is
                # turned back here (D37).
                mode = self._db.execute("PRAGMA journal_mode = DELETE").fetchone()[0]
                if mode != "delete":
                    self._db.close()
                    raise RuntimeError(
                        "the relay database could not leave WAL mode: stop "
                        "anything else that has it open"
                    )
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

    def count_device(self, device_token: str) -> int:
        return self._x(
            "SELECT COUNT(*) FROM registrations WHERE device_token = ?",
            (device_token,),
        ).fetchone()[0]

    def upsert(
        self,
        reg_key: bytes,
        env: str,
        device_token: str,
        la_start_token: Optional[str],
        now: int,
    ) -> None:
        """Register or replace (DECISIONS.md D13).

        * New: unproven (``used_at`` 0) from ``now``.
        * Unproven: keeps its ``updated_at`` whatever is registered, a new push
          address or environment included, so registering again can never keep
          a row nobody sends to alive past its first day.
        * Proven, same address and environment: ``updated_at`` refreshes.
        * Proven, a new address or environment: unproven again from ``now``.
          The caller charges this to the new-registration buckets, like a new
          row (app.py ``h_register``).

        A move to a new address or environment also deletes the registration's
        Live Activities: their push addresses belong to the old app install or
        environment, and Apple would get them on the wrong host.
        """
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                self._db.execute(
                    "DELETE FROM activities WHERE reg_key = ? AND EXISTS"
                    " (SELECT 1 FROM registrations r WHERE r.reg_key = ?"
                    "  AND (r.env != ? OR r.device_token != ?))",
                    (reg_key, reg_key, env, device_token),
                )
                self._db.execute(
                    "INSERT INTO registrations"
                    " (reg_key, env, device_token, la_start_token, updated_at, used_at)"
                    " VALUES (?, ?, ?, ?, ?, 0)"
                    " ON CONFLICT(reg_key) DO UPDATE SET"
                    " la_start_token = excluded.la_start_token,"
                    " updated_at = CASE WHEN registrations.used_at = 0"
                    "  THEN registrations.updated_at ELSE excluded.updated_at END,"
                    " used_at = CASE"
                    "  WHEN registrations.env = excluded.env"
                    "   AND registrations.device_token = excluded.device_token"
                    "  THEN registrations.used_at ELSE 0 END,"
                    " env = excluded.env, device_token = excluded.device_token",
                    (reg_key, env, device_token, la_start_token, now),
                )
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise

    def touch(self, reg_key: bytes, device_token: str, env: str, now: int) -> bool:
        """Apple accepted a notification for this push address in ``env``.

        Only if the registration still holds that address and environment: a
        phone may register a new one while the push is with Apple, and the new
        one is not proven by a push that went to the old (DECISIONS.md D31)."""
        cur = self._x(
            "UPDATE registrations SET used_at = ?"
            " WHERE reg_key = ? AND device_token = ? AND env = ?",
            (now, reg_key, device_token, env),
        )
        return cur.rowcount > 0

    def delete(self, reg_key: bytes) -> bool:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                self._db.execute("DELETE FROM activities WHERE reg_key = ?", (reg_key,))
                cur = self._db.execute(
                    "DELETE FROM registrations WHERE reg_key = ?", (reg_key,)
                )
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return cur.rowcount > 0

    def delete_if(self, reg_key: bytes, device_token: str, env: str) -> bool:
        """Delete the registration only if it still holds this push address in
        ``env`` (Apple called that address bad; DECISIONS.md D17, D31)."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                cur = self._db.execute(
                    "DELETE FROM registrations"
                    " WHERE reg_key = ? AND device_token = ? AND env = ?",
                    (reg_key, device_token, env),
                )
                gone = cur.rowcount > 0
                if gone:
                    self._db.execute(
                        "DELETE FROM activities WHERE reg_key = ?", (reg_key,)
                    )
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return gone

    def delete_prefix(self, hex_prefix: str) -> int:
        """Operator deletion by the push id a phone shows (OPERATIONS.md §8)."""
        keys = [
            k
            for (k,) in self._x("SELECT reg_key FROM registrations").fetchall()
            if bytes(k).hex().startswith(hex_prefix)
        ]
        return sum(self.delete(bytes(k)) for k in keys)

    def gone_device(self, device_token: str, env: str, not_after: Optional[int]) -> int:
        """Apple answered 410 for this push address in ``env``: drop every
        registration holding it in that environment (one phone, several
        computers). Never another environment: a development push answered for
        a production address says nothing about it (DECISIONS.md D17).

        ``not_after`` (seconds) is when Apple found it dead; a registration
        refreshed after that moment is the phone registering again, and stays.
        An unproven registration's ``updated_at`` is when it was first
        registered and never moves (``upsert``), so registering it again after
        Apple's moment does not save it: the phone's next register makes it
        anew (DECISIONS.md D17).
        """
        which = "device_token = ? AND env = ?"
        args: tuple = (device_token, env)
        if not_after is not None:
            which += " AND updated_at <= ?"
            args += (not_after,)
        # One transaction: a register between choosing the rows and deleting
        # them cannot be lost to a verdict that came before it.
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                self._db.execute(
                    "DELETE FROM activities WHERE reg_key IN"
                    f" (SELECT reg_key FROM registrations WHERE {which})",
                    args,
                )
                gone = self._db.execute(
                    f"DELETE FROM registrations WHERE {which}", args
                ).rowcount
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return gone

    def gone_start_token(self, reg_key: bytes, token: str, env: str) -> None:
        """The sending registration's start address is dead in ``env``; no other
        row changes, nor this one if it has since moved to another environment."""
        self._x(
            "UPDATE registrations SET la_start_token = NULL"
            " WHERE reg_key = ? AND la_start_token = ? AND env = ?",
            (reg_key, token, env),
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

    def touch_activity(
        self, reg_key: bytes, activity_id: str, token: str, now: int
    ) -> None:
        """Apple took an update for this activity's address ``token``; nothing
        changes if the phone has sent another address for it meanwhile."""
        self._x(
            "UPDATE activities SET updated_at = ?"
            " WHERE reg_key = ? AND activity_id = ? AND token = ?",
            (now, reg_key, activity_id, token),
        )

    def delete_activity(self, reg_key: bytes, activity_id: str, token: str) -> None:
        """Apple took the end for ``token``; a newer address the phone sent for
        the same activity meanwhile stays."""
        self._x(
            "DELETE FROM activities WHERE reg_key = ? AND activity_id = ? AND token = ?",
            (reg_key, activity_id, token),
        )

    def gone_activity_token(self, reg_key: bytes, token: str, env: str) -> None:
        """The sending registration's activity address is dead in ``env``; no
        other row changes, nor this one if the registration has since moved to
        another environment."""
        self._x(
            "DELETE FROM activities WHERE reg_key = ? AND token = ? AND EXISTS"
            " (SELECT 1 FROM registrations r WHERE r.reg_key = ? AND r.env = ?)",
            (reg_key, token, reg_key, env),
        )

    # --- retention -------------------------------------------------------------

    def purge_batch(
        self,
        now: int,
        registration_ttl: int,
        activity_ttl: int,
        unproven_ttl: int,
        limit: int,
    ) -> Tuple[int, bool]:
        """One short step of the retention clean-up, in one transaction: at most
        ``limit`` registrations past their window, with their Live Activities,
        and at most ``limit`` Live Activities past theirs. Returns how many
        registrations went and whether there may be more (DECISIONS.md D33).

        A registration goes when it never carried a notification and was
        registered more than ``unproven_ttl`` ago, or when neither a register
        nor a notification touched it for ``registration_ttl``
        (``MAX(updated_at, used_at) < cutoff``, written as two comparisons so
        the ``registrations_age`` index serves it). A Live Activity goes
        ``activity_ttl`` after its last update, or with its registration.
        """
        old = now - registration_ttl
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                keys = [
                    k
                    for (k,) in self._db.execute(
                        "SELECT reg_key FROM registrations"
                        " WHERE (used_at = 0 AND updated_at < ?)"
                        " OR (used_at > 0 AND used_at < ? AND updated_at < ?)"
                        " LIMIT ?",
                        (now - unproven_ttl, old, old, limit),
                    ).fetchall()
                ]
                if keys:
                    marks = ",".join("?" * len(keys))
                    self._db.execute(
                        f"DELETE FROM activities WHERE reg_key IN ({marks})", keys
                    )
                    self._db.execute(
                        f"DELETE FROM registrations WHERE reg_key IN ({marks})", keys
                    )
                acts = self._db.execute(
                    "DELETE FROM activities WHERE rowid IN (SELECT rowid FROM"
                    " activities WHERE updated_at < ? LIMIT ?)",
                    (now - activity_ttl, limit),
                ).rowcount
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return len(keys), len(keys) == limit or acts == limit

    def purge(
        self,
        now: int,
        registration_ttl: int,
        activity_ttl: int,
        unproven_ttl: int,
        batch: int = 500,
    ) -> int:
        """The whole clean-up in this thread, batch after batch (the operator's
        ``purge`` command and tests; the app runs ``purge_batch`` itself so
        requests can use the database between batches)."""
        removed, more = 0, True
        while more:
            n, more = self.purge_batch(
                now, registration_ttl, activity_ttl, unproven_ttl, batch
            )
            removed += n
        return removed

    def columns(self, table: str) -> List[str]:
        return [row[1] for row in self._x(f"PRAGMA table_info({table})").fetchall()]
