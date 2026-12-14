"""One server-side lock on a session's input while it moves between devices.

A session being moved out (core.placement_handoff.move) or handed in and not
yet released is HELD: nothing may type into its agent until the move ends.
Every path that types checks it here, by title or by tmux session name:

* ``agent_sessions._send_to_agent`` — /send, the prompt queue's drain, mailbox
  delivery, model downshift, window refresh, …;
* ``agent_io.send_answer`` and live dictation — /answer, voice;
* the terminal websocket's keystrokes (``server.terminal_ws``);
* the routes: /send queues a prompt (and says so), live keys, /answer,
  /wake and Send now answer 409 ``{"moving": true}``.

What waits is kept, never typed: a queued prompt stays queued, a message
stays unread, and they go in once the hold ends (or the move rolls back
because of them). Stdlib only; the owner of the hold (placement) registers a
sweeper that drops holds whose move is over (a record that expired, a
session that failed to start).
"""

from __future__ import annotations

import threading
from typing import Callable, Dict, List, Tuple

_LOCK = threading.Lock()
#: key (a title or its tmux session name) → (title, why)
_HELD: Dict[str, Tuple[str, str]] = {}
_SWEEPERS: List[Callable[[], None]] = []


def _tmux_name(title: str) -> str:
    try:
        from backend.session.tmux import tmux as _tmux

        return _tmux.to_mindflock_tmux_name(title)
    except Exception:  # noqa: BLE001
        return ""


def add_sweeper(fn: Callable[[], None]) -> None:
    """``fn()`` runs before every read: it drops holds that have ended."""
    with _LOCK:
        if fn not in _SWEEPERS:
            _SWEEPERS.append(fn)


def hold(title: str, why: str) -> None:
    """Hold ``title``'s input (and its tmux session's) with reason ``why``."""
    keys = {title, _tmux_name(title)} - {""}
    with _LOCK:
        for k in keys:
            _HELD[k] = (title, why)


def release(title: str) -> None:
    with _LOCK:
        for k in [k for k, (t, _w) in _HELD.items() if t == title]:
            _HELD.pop(k, None)


def reason(key: str) -> str:
    """Why ``key`` (a title or a tmux session name) may not be typed into now,
    or "" when it may."""
    if not key:
        return ""
    with _LOCK:
        if not _HELD:
            return ""
        sweepers = list(_SWEEPERS)
    for fn in sweepers:
        try:
            fn()
        except Exception:  # noqa: BLE001 — a sweeper never blocks input checks
            pass
    with _LOCK:
        got = _HELD.get(key)
        return got[1] if got else ""


def held_titles() -> List[str]:
    with _LOCK:
        return sorted({t for t, _w in _HELD.values()})


def _reset_for_tests() -> None:
    with _LOCK:
        _HELD.clear()
