"""The relay's log: one file per UTC day, deleted after ``Limits.log_days`` days.

WHAT-THE-RELAY-SEES.md promises that log files are deleted after 14 days, so
the relay enforces it itself instead of leaving it to the host's log rotation
(Docker's, for one, rotates by size, not by age). The lines hold no address,
push address, label or token (``test_disclosure.py``); this module only decides
where they go and when they are deleted.

``serve`` writes here unless ``MFR_LOG_DIR`` is ``-`` (stderr, local trials).
Old files are deleted when a day's first line is written and by the hourly
clean-up, so a quiet relay deletes them too.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from datetime import datetime, timezone
from typing import Callable

NAME = re.compile(r"relay-(\d{4}-\d{2}-\d{2})\.log")


def _day(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")


def prune(directory: str, keep_days: int, now: float) -> int:
    """Delete day files older than ``keep_days`` days (today counts as one)."""
    oldest = _day(now - (keep_days - 1) * 86400)
    removed = 0
    try:
        names = os.listdir(directory)
    except FileNotFoundError:
        return 0
    for name in names:
        m = NAME.fullmatch(name)
        if m and m.group(1) < oldest:
            try:
                os.remove(os.path.join(directory, name))
            except FileNotFoundError:
                continue  # another prune (the hourly one, or a day's first line) got it
            removed += 1
    return removed


class DailyFiles(logging.Handler):
    """Append each record to ``relay-YYYY-MM-DD.log`` (UTC) in ``directory``."""

    def __init__(
        self,
        directory: str,
        keep_days: int,
        clock: Callable[[], float] = time.time,
    ) -> None:
        super().__init__()
        self.directory, self.keep_days, self.clock = directory, keep_days, clock
        self._day = ""
        self._io = threading.Lock()
        os.makedirs(directory, mode=0o700, exist_ok=True)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = self.format(record) + "\n"
            now = self.clock()
            day = _day(now)
            with self._io:
                if day != self._day:
                    self._day = day
                    prune(self.directory, self.keep_days, now)
                path = os.path.join(self.directory, f"relay-{day}.log")
                fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
                with os.fdopen(fd, "a", encoding="utf-8") as fh:
                    fh.write(line)
        except Exception:
            self.handleError(record)
