"""Every tmux pane's facts from ONE ``tmux list-panes -a``.

The always-on ticks used to ask tmux about each session separately: a
``has-session`` and a ``display-message`` per session from the activity probe
every 4 s, and the same pair again from the Ctrl+F pre-index loop every
1.5 s. Each is a child process (on macOS a ``fork()`` of the whole server),
and at 30 sessions that was most of what the server did while idle. One
listing answers all of it: which sessions exist, when each was created, what
runs in its pane, its size, whether a screen is attached, whether the app
grabbed the mouse, and when it last printed. The same pattern as
:func:`backend.web.core.scrollback_store.fingerprints` and
:func:`backend.web.core.memory_watch.pane_pids`.

Rules a reader must keep (they are what makes one shared listing safe):

* **A listing only ever says "live".** A session it does not hold may have
  been created after it was read, so "not in the table" is never "gone": the
  caller asks tmux about that one session, as before
  (:func:`backend.web.core.agent_sessions.session_probe`, which keeps *gone*
  and *unknown* apart).
* **None is "no answer".** :func:`read` returns None when tmux timed out or
  failed in a way that says nothing (and always on native Windows, whose
  session host is asked per session as before); ``{}`` only when tmux said
  there is no server.
* **Short-lived.** :func:`fresh` serves a listing at most ``max_age`` seconds
  old, and never one from before this server created, killed, renamed or
  respawned a session (:func:`backend.session.mux.sessions_gen`).
"""

from __future__ import annotations

import subprocess
import threading
import time
from typing import Dict, NamedTuple, Optional

from backend.session import mux
from backend.web.core import proc as _proc

_FIELDS = (
    "#{session_name}",
    "#{window_active}#{pane_active}",
    "#{session_created}",
    "#{session_attached}",
    "#{window_activity}",
    "#{history_size}",
    "#{pane_pid}",
    "#{pane_width}x#{pane_height}",
    "#{mouse_any_flag}",
    "#{alternate_on}",
    # Last: a command name is the one field that could hold a tab.
    "#{pane_current_command}",
)
_FORMAT = "\t".join(_FIELDS)

#: What tmux says when there is no server at all (so: no sessions).
_NO_SERVER = (
    "no server running",
    "no such file or directory",
    "connection refused",
)


class Pane(NamedTuple):
    """The active pane of one session's current window (what ``=name:``
    targets), as of :attr:`at`."""

    name: str
    created: Optional[float]  # session_created, epoch
    attached: int  # clients attached to the session
    activity: float  # window_activity, epoch of its last output (0 = unknown)
    history: int  # history_size, lines
    pid: Optional[str]  # pane_pid
    size: Optional[str]  # "<width>x<height>"
    mouse: bool  # the app grabbed the mouse (any mode)
    alternate: bool  # alternate screen on
    command: Optional[str]  # pane_current_command
    at: float  # epoch the listing was read


def _num(text: str, default=0.0):
    try:
        return float(text)
    except (TypeError, ValueError):
        return default


def parse(out: str, at: float) -> Dict[str, Pane]:
    """``{session name: Pane}`` from the listing's stdout. A session with
    several panes or windows is its ACTIVE pane in its ACTIVE window (the
    first row seen, when tmux marks none)."""
    table: Dict[str, Pane] = {}
    n = len(_FIELDS)
    for line in out.splitlines():
        parts = line.split("\t", n - 1)
        if len(parts) != n or not parts[0]:
            continue
        name, active = parts[0], parts[1] == "11"
        if name in table and not active:
            continue
        created = _num(parts[2], None)
        table[name] = Pane(
            name=name,
            created=created,
            attached=int(_num(parts[3])),
            activity=_num(parts[4]),
            history=int(_num(parts[5])),
            pid=parts[6].strip() or None,
            size=parts[7].strip() or None,
            mouse=parts[8] == "1",
            alternate=parts[9] == "1",
            command=parts[10].strip() or None,
            at=at,
        )
    return table


def read(timeout: float = 10) -> Optional[Dict[str, Pane]]:
    """One ``tmux list-panes -a``: ``{session name: Pane}``; ``{}`` when tmux
    answered that no server runs; None when it gave no answer (timeout, any
    other failure, native Windows). Never raises."""
    if mux.IS_WINDOWS:
        return None
    at = time.time()
    try:
        cp = _proc.run_capped(
            ["tmux", "list-panes", "-a", "-F", _FORMAT],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
    except Exception:  # noqa: BLE001
        return None
    rc = getattr(cp, "returncode", None)
    if rc == 0:
        out = cp.stdout or b""
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        return parse(out, at)
    if rc != 1:
        return None
    err = cp.stderr or b""
    if isinstance(err, bytes):
        err = err.decode("utf-8", "replace")
    err = str(err).strip().lower()
    if any(s in err for s in _NO_SERVER):
        return {}
    return None


_LOCK = threading.Lock()
#: (read monotonic, mux.sessions_gen() before the read, table)
_LAST: Optional[tuple] = None


def fresh(max_age: float = 2.0) -> Optional[Dict[str, Pane]]:
    """The listing, read now unless one at most ``max_age`` seconds old is
    held and this server changed no session since it was read. Single-flight:
    callers arriving together share one read. None as :func:`read`."""
    global _LAST
    with _LOCK:
        hit = _LAST
        if (
            hit is not None
            and hit[2] is not None
            and time.monotonic() - hit[0] <= max_age
            and hit[1] == mux.sessions_gen()
        ):
            return hit[2]
        if hit is not None and hit[2] is None and time.monotonic() - hit[0] <= 1.0:
            return None  # tmux just failed to answer: don't queue up behind it
        gen = mux.sessions_gen()
        table = read()
        _LAST = (time.monotonic(), gen, table)
        return table


def held(max_age: float = 3.0) -> Optional[Dict[str, Pane]]:
    """The listing already held, when it is at most ``max_age`` seconds old
    and this server changed no session since: never a read. None otherwise.
    For a caller that can do without (the dialog watch's "has this pane
    printed since I last read it"), so it adds no tmux call of its own."""
    with _LOCK:
        hit = _LAST
        if (
            hit is not None
            and hit[2] is not None
            and time.monotonic() - hit[0] <= max_age
            and hit[1] == mux.sessions_gen()
        ):
            return hit[2]
    return None


def forget() -> None:
    """Drop the held listing (tests; a caller that knows it is stale)."""
    global _LAST
    with _LOCK:
        _LAST = None
