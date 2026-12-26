"""Usage-limit holds that survive a restart, and paced starts when a limit
resets (SPEC §13.2).

**The holds.** The queue's usage-limit gate (``queue_driver._LIMIT_STATE``:
title -> the time the limit is known to hold until) used to live in memory
only, so a restart during a hold forgot when the session's account comes
back: the row lost its "Waits · 3:40 pm" and the next pass re-armed a guess
(a 10-minute fallback) from whatever the pane still showed. :data:`HOLDS` is
that dict, kept in ``limit_holds.json``: the queue driver reads and writes it
exactly as before, and every change is saved. :func:`restore` reads the file
back once, when the drain loop starts. A hold whose time has passed is kept
too (for :data:`KEEP_EXPIRED_S`): the gate tells "a hold I set has ended"
apart from "a brand-new limit" by it, which is what lets the queue carry on
when the window reopens while the CLI's limit banner is still on screen.

**The real reset times.** :data:`RESETS` is the queue driver's
``_LIMIT_RESET``: title -> its hold's end when that end is a REAL reset time
(the pane's or the usage meter's), not the 10-minute fallback. The account
switch (core.limit_switch) marks the spent account cooling until it. It is
kept in the same file under ``resets``, and only while it equals the title's
hold: a hold that is removed or set to another time drops it, so it is
pruned, renamed and forgotten with its hold. A file without ``resets`` (from
before) restores the holds as before; an older MindFlock reads the keys it
knows and ignores this one.

**The pacing.** When an account resets, every session waiting on it would
carry on in the same pass. :func:`may_start` lets at most :data:`PACE_N` such
turns start per :data:`PACE_S` seconds across the whole fleet; the rest go on
later passes, a few seconds apart. A turn is paced when it follows a hold:
the queue's send or the "continue" nudge on a session still showing its limit
screen (``after_limit``), or the first send to a session whose hold just
ended (it is *owed* a paced start from the moment its hold is removed). Any
other send is never held here.

**Once.** A turn started after a limit is remembered per session
(:func:`started`), on disk: for :data:`REPEAT_S` no second one starts on that
session from a limit screen, so a restart right after a "continue" does not
type it again while the old banner is still on the pane.

Nothing here reads a login, a token or a pane: titles and times only.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Dict, List, Optional

from backend import log
from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.fsutil import atomic_write_json, read_json

__all__ = [
    "HOLDS",
    "RESETS",
    "PACE_N",
    "PACE_S",
    "REPEAT_S",
    "restore",
    "may_start",
    "started",
    "pace_room",
    "note_paced",
    "owed",
    "rename_session",
    "store_path",
]

#: Pacing (SPEC §13.2): at most this many turns start after a limit in
#: PACE_S seconds, across the whole fleet.
PACE_N = 2
PACE_S = 10.0
#: After a turn started on a session's limit screen, no second one starts
#: there for this long (the queue's own re-arm wait, ``_QUEUE_REARM_IDLE``).
REPEAT_S = 300.0
#: A hold whose time has passed is kept this long (see the module doc).
KEEP_EXPIRED_S = 6 * 3600.0
#: A session owed a paced start that never sends forgets it after this long.
OWED_S = 3600.0

_FILE = "limit_holds.json"
_LOCK = threading.RLock()
#: Saving starts only once :func:`restore` has run in this process (the
#: server's drain loop): a test or a tool that pokes the dict never writes.
_ARMED = False
#: Monotonic-free wall times of the paced turns started in the last PACE_S.
_PACE: List[float] = []
#: title -> when its hold was removed (it is owed a paced start).
_OWED: Dict[str, float] = {}
#: title -> when the last turn after a limit started on it.
_TURNS: Dict[str, float] = {}


def store_path() -> str:
    env = os.environ.get("MINDFLOCK_LIMIT_HOLDS_FILE")
    if env:
        return guard(env, "limit holds")
    return guard(os.path.join(GetConfigDir(), _FILE), "limit holds")


_MISSING = object()


class _Holds(dict):
    """``title -> until``: a plain dict to its readers; each change is saved
    (setting the time it already holds is no change), removing a title marks
    it owed a paced start, and removing or changing a hold drops its real
    reset time (:data:`RESETS`)."""

    def __setitem__(self, key, value) -> None:
        with _LOCK:
            changed = dict.get(self, key, _MISSING) != value
            super().__setitem__(key, value)
            changed = _OWED.pop(key, None) is not None or changed
            if key in RESETS and dict.__getitem__(RESETS, key) != value:
                dict.__delitem__(RESETS, key)
        if changed:
            _save()

    def __delitem__(self, key) -> None:
        with _LOCK:
            super().__delitem__(key)
            _OWED[key] = time.time()
            dict.pop(RESETS, key, None)
        _save()

    def pop(self, key, *default):
        with _LOCK:
            had = key in self
            value = super().pop(key, *default)
            if had:
                _OWED[key] = time.time()
                dict.pop(RESETS, key, None)
        if had:
            _save()
        return value

    def setdefault(self, key, default=None):
        if key in self:
            return self[key]
        self[key] = default
        return default

    def update(self, *args, **kwargs) -> None:
        for k, v in dict(*args, **kwargs).items():
            self[k] = v

    def clear(self) -> None:
        with _LOCK:
            super().clear()
            dict.clear(RESETS)
        _save()


class _Resets(dict):
    """``title -> until``, valid while it equals ``HOLDS[title]``. Saved only
    when a change alters what the file holds (set it before its hold and the
    hold's own save writes both)."""

    def _valid(self, key, value) -> bool:
        return key in HOLDS and dict.__getitem__(HOLDS, key) == value

    def __setitem__(self, key, value) -> None:
        with _LOCK:
            old = dict.get(self, key, _MISSING)
            super().__setitem__(key, value)
            changed = old != value and (
                self._valid(key, value) or self._valid(key, old)
            )
        if changed:
            _save()

    def __delitem__(self, key) -> None:
        with _LOCK:
            was = self._valid(key, dict.__getitem__(self, key))
            super().__delitem__(key)
        if was:
            _save()

    def pop(self, key, *default):
        with _LOCK:
            was = key in self and self._valid(key, dict.__getitem__(self, key))
            value = super().pop(key, *default)
        if was:
            _save()
        return value

    def setdefault(self, key, default=None):
        if key in self:
            return self[key]
        self[key] = default
        return default

    def update(self, *args, **kwargs) -> None:
        for k, v in dict(*args, **kwargs).items():
            self[k] = v

    def clear(self) -> None:
        with _LOCK:
            had = any(self._valid(k, v) for k, v in dict.items(self))
            super().clear()
        if had:
            _save()


#: The queue driver's ``_LIMIT_STATE``.
HOLDS: Dict[str, float] = _Holds()
#: The queue driver's ``_LIMIT_RESET`` (see the module doc).
RESETS: Dict[str, float] = _Resets()


def _num(v) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


def _save() -> None:
    """Write the store (atomic, 0600). Never raises: a disk that refuses
    keeps the holds in memory, as before this module."""
    if not _ARMED:
        return
    with _LOCK:
        holds = {t: float(u) for t, u in dict.items(HOLDS) if _num(u)}
        doc = {
            "holds": holds,
            "owed": dict(_OWED),
            "turns": dict(_TURNS),
            # A key of its own: an older MindFlock reads the three above.
            "resets": {
                t: holds[t]
                for t, r in dict.items(RESETS)
                if t in holds and _num(r) == holds[t]
            },
        }
    try:
        path = store_path()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        atomic_write_json(path, doc, mode=0o600, prefix=".limit_holds.")
    except Exception as err:  # noqa: BLE001
        if log.ErrorLog is not None:
            log.ErrorLog.Printf("limit holds not saved: %s", err)


def _pruned(src, now: float, keep_s: float, ahead: bool = False) -> Dict[str, float]:
    out: Dict[str, float] = {}
    if not isinstance(src, dict):
        return out
    for title, at in src.items():
        t = _num(at)
        if isinstance(title, str) and title and t is not None:
            if (ahead and t > now) or now - t < keep_s:
                out[title] = t
    return out


def restore(now: Optional[float] = None) -> int:
    """Read the saved holds back (once per process; later calls do nothing)
    and start saving changes. Returns how many holds came back. A hold set
    in memory before this ran (a pass that beat the loop) wins over the
    file's. Never raises."""
    global _ARMED
    with _LOCK:
        if _ARMED:
            return 0
        now = time.time() if now is None else float(now)
        try:
            doc = read_json(store_path(), {}, expect=dict)
        except Exception:  # noqa: BLE001 — unreadable: start empty, as before
            doc = {}
        holds = _pruned(doc.get("holds"), now, KEEP_EXPIRED_S, ahead=True)
        for title, until in holds.items():
            if title not in HOLDS:
                dict.__setitem__(HOLDS, title, until)
        resets = doc.get("resets")
        for title, until in (resets.items() if isinstance(resets, dict) else ()):
            if isinstance(until, bool) or title in RESETS:
                continue
            t = _num(until)
            # Valid only as the hold's own time (after a JSON round trip the
            # same float): a damaged or stale one is ignored.
            if t is not None and title in HOLDS and dict.get(HOLDS, title) == t:
                dict.__setitem__(RESETS, title, t)
        for title, at in _pruned(doc.get("owed"), now, OWED_S).items():
            if title not in HOLDS:
                _OWED.setdefault(title, at)
        for title, at in _pruned(doc.get("turns"), now, REPEAT_S).items():
            _TURNS.setdefault(title, at)
        _ARMED = True
    if holds and log.InfoLog is not None:
        log.InfoLog.Printf("restored %d usage-limit hold(s)", len(holds))
    _save()
    return len(holds)


def owed(title: str, now: Optional[float] = None) -> bool:
    """Whether ``title``'s hold ended and its next send is a paced start."""
    now = time.time() if now is None else float(now)
    with _LOCK:
        at = _OWED.get(title)
        if at is None:
            return False
        if now - at >= OWED_S:
            _OWED.pop(title, None)
            return False
        return True


def pace_room(now: float) -> bool:
    """Whether one more paced start fits now. One count for the whole fleet:
    a turn after a reset and a switch to another account
    (core.limit_switch) both take from it."""
    with _LOCK:
        _PACE[:] = [t for t in _PACE if 0 <= now - t < PACE_S]
        return len(_PACE) < PACE_N


def note_paced(now: float) -> None:
    """Count a start that is not a turn on a limit screen (an account
    switch) in the shared pace."""
    with _LOCK:
        _PACE.append(now)


def may_start(title: str, now: Optional[float] = None, after_limit=False) -> bool:
    """Whether a send to ``title`` may go now. True at once for a send that
    follows no hold. A paced one (``after_limit``: typed on the limit screen;
    or a session :func:`owed` a start) waits while :data:`PACE_N` paced turns
    already started in the last :data:`PACE_S` seconds, and an
    ``after_limit`` one also while one started on the same session less than
    :data:`REPEAT_S` ago. Changes nothing: call :func:`started` once the
    send went in."""
    now = time.time() if now is None else float(now)
    with _LOCK:
        if not after_limit and not owed(title, now):
            return True
        if after_limit:
            last = _TURNS.get(title)
            if last is not None and 0 <= now - last < REPEAT_S:
                return False
        return pace_room(now)


def started(title: str, now: Optional[float] = None, after_limit=False) -> None:
    """Record that a paced send went into ``title`` (nothing for a send that
    was not paced)."""
    now = time.time() if now is None else float(now)
    with _LOCK:
        if not after_limit and title not in _OWED:
            return
        _PACE.append(now)
        _OWED.pop(title, None)
        _TURNS[title] = now
        for t in [t for t, at in _TURNS.items() if now - at >= REPEAT_S]:
            _TURNS.pop(t, None)
    _save()


def rename_session(old: str, new: str) -> None:
    """A renamed session keeps its hold with its real reset time, its owed
    start and its last paced turn: one move, one save. (The only place a
    rename moves the queue driver's ``_LIMIT_STATE`` and ``_LIMIT_RESET``;
    rename_stores does not move them again.)"""
    with _LOCK:
        if old in HOLDS:
            dict.__setitem__(HOLDS, new, dict.pop(HOLDS, old))
            _OWED.pop(new, None)
        if old in RESETS:
            dict.__setitem__(RESETS, new, dict.pop(RESETS, old))
        if old in _OWED:
            at = _OWED.pop(old)
            if new not in HOLDS:
                _OWED[new] = at
        if old in _TURNS:
            _TURNS[new] = _TURNS.pop(old)
    _save()


def _reset_for_tests() -> None:
    global _ARMED
    with _LOCK:
        _ARMED = False
        dict.clear(HOLDS)
        dict.clear(RESETS)
        _PACE.clear()
        _OWED.clear()
        _TURNS.clear()
