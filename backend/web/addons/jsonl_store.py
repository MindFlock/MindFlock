"""An append-only JSON-lines store, read without re-parsing it and compacted
on a rule that actually fires.

Shared by the Usage Optimizer's samples and the Workflow Optimizer's timeline
(``optimizer/store.py``, ``workflow/store.py``), which each had their own
copy of the same two problems:

* **Compaction never ran.** It needed thousands of rows appended *since the
  process started*, which a server restarted every few days never reaches:
  one install's sample file was 17.6 MB, 114,410 rows, its oldest 72 days
  old against a 35-day retention. :meth:`Tail.maybe_compact` goes by the
  file instead — it is over ``max_bytes``, or its first (oldest) row is more
  than a day past retention — and is asked on the first use in a process
  (boot) and every :data:`CHECK_EVERY` appended rows after that.
* **Every read parsed the whole file.** The cache was dropped on each append
  (one a minute) and after a TTL, so an open dashboard re-parsed the lot
  about once a minute: 135 MB of garbage per pass on that file.
  :meth:`Tail.rows` keeps the parsed rows and reads only the bytes appended
  since (same inode, size grew); it re-parses only when the file was
  replaced or shrank.

Not thread-safe by itself: the store that owns a :class:`Tail` calls it
under its own lock.
"""

from __future__ import annotations

import json
import os
import time
from typing import Callable, List, Optional

from backend.fsutil import atomic_write_text

__all__ = ["Tail", "CHECK_EVERY", "AGE_SLACK_S"]

#: Appended rows between two looks at whether the file wants compacting.
CHECK_EVERY = 500
#: How far past retention the oldest row may be before that alone compacts
#: the file: at most one age compaction a day.
AGE_SLACK_S = 86400.0


def _t(row: dict) -> float:
    try:
        return float(row.get("t") or 0)
    except (TypeError, ValueError):
        return 0.0


def dumps(rows: List[dict]) -> str:
    return "".join(
        json.dumps(r, separators=(",", ":"), ensure_ascii=False) + "\n" for r in rows
    )


class Tail:
    def __init__(
        self,
        accept: Callable[[dict], bool],
        retention_s: float,
        max_bytes: int,
        tmp_prefix: str,
    ) -> None:
        self._accept = accept
        self.retention_s = float(retention_s)
        self.max_bytes = int(max_bytes)
        self._tmp_prefix = tmp_prefix
        self._path = ""
        self._ino = 0
        self._offset = 0  # bytes parsed so far (always just past a newline)
        self._rows: Optional[List[dict]] = None
        self._checked_path = ""  # the boot check ran for this path
        self._since_check = 0
        self._floor = 0  # the size the last compaction left: no point below it
        self.parses = 0  # whole-file parses (tests, diagnostics)

    # -- reading ---------------------------------------------------------------
    def _parse_bytes(self, data: bytes, out: List[dict]) -> bool:
        """Parse whole lines of ``data`` into ``out``; True when a row landed
        out of time order."""
        unsorted = False
        last = _t(out[-1]) if out else 0.0
        for line in data.split(b"\n"):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue  # a torn line from a crash mid-write
            if isinstance(obj, dict) and self._accept(obj):
                t = _t(obj)
                if t < last:
                    unsorted = True
                last = max(last, t)
                out.append(obj)
        return unsorted

    def _load(self, p: str, start: int, rows: List[dict]) -> int:
        """Read ``p`` from byte ``start`` to its last newline into ``rows``;
        the offset reached."""
        with open(p, "rb") as f:
            f.seek(start)
            data = f.read()
        end = data.rfind(b"\n") + 1  # a last line without its newline waits
        if end and self._parse_bytes(data[:end], rows):
            rows.sort(key=_t)
        return start + end

    def rows(self, p: str) -> List[dict]:
        """Every row of ``p``, oldest first. The list is the cache itself:
        callers copy or filter it, never change it."""
        try:
            st = os.stat(p)
        except OSError:
            self._path, self._rows, self._ino, self._offset = p, [], 0, 0
            return self._rows
        if (
            self._rows is not None
            and self._path == p
            and self._ino == st.st_ino
            and st.st_size >= self._offset
        ):
            if st.st_size > self._offset:
                try:
                    self._offset = self._load(p, self._offset, self._rows)
                except OSError:
                    pass
            return self._rows
        rows: List[dict] = []
        try:
            offset = self._load(p, 0, rows)
        except OSError:
            rows, offset = [], 0
        self.parses += 1
        self._path, self._rows, self._ino, self._offset = p, rows, st.st_ino, offset
        return rows

    # -- writing ---------------------------------------------------------------
    def append(self, p: str, rows: List[dict]) -> None:
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(dumps(rows))
        self._since_check += len(rows)
        self.maybe_compact(p)

    def compact(self, p: str, now: Optional[float] = None) -> int:
        """Drop rows past retention and rewrite ``p`` atomically; the number
        kept. The cache is left holding exactly what was written."""
        keep_from = (time.time() if now is None else now) - self.retention_s
        keep = [r for r in self.rows(p) if _t(r) >= keep_from]
        atomic_write_text(p, dumps(keep), mode=0o600, prefix=self._tmp_prefix)
        try:
            st = os.stat(p)
            self._path, self._rows = p, keep
            self._ino, self._offset, self._floor = st.st_ino, st.st_size, st.st_size
        except OSError:
            self._rows = None
        return len(keep)

    def _oldest(self, p: str) -> Optional[float]:
        """The first row's time, from the first line alone (rows are written
        in time order and a compaction sorts them)."""
        try:
            with open(p, "rb") as f:
                line = f.readline(65536)
            obj = json.loads(line)
            return _t(obj) if isinstance(obj, dict) else None
        except (OSError, ValueError):
            return None

    def wants_compact(self, p: str, now: Optional[float] = None) -> bool:
        try:
            size = os.stat(p).st_size
        except OSError:
            return False
        if size == 0:
            return False
        # Over the size line — unless the last compaction already left it
        # about this big (everything in it is within retention).
        if size > self.max_bytes and size > self._floor * 1.5:
            return True
        oldest = self._oldest(p)
        now = time.time() if now is None else now
        return oldest is not None and oldest < now - self.retention_s - AGE_SLACK_S

    def maybe_compact(self, p: str, now: Optional[float] = None) -> bool:
        """Compact when due: asked on the first use of ``p`` in this process
        and every :data:`CHECK_EVERY` appended rows. True when it ran."""
        first = self._checked_path != p
        if not first and self._since_check < CHECK_EVERY:
            return False
        self._checked_path, self._since_check = p, 0
        if not self.wants_compact(p, now):
            return False
        self.compact(p, now)
        return True
