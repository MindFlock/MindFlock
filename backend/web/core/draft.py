"""Unsent text in an idle session's prompt box: the rows' ``draft``.

A half-written prompt fires no agent hook, so a session whose person typed
into its box and walked away reads plain "idle". The web UI says "Writing…"
for it instead (lib/sessionState.ts ``writingState``), from this field:
``{"at": <epoch of the last human input>}`` while the box holds typed text
and nobody has put input into the session for :data:`QUIET_S`, else None.
The quiet wait is decided HERE, not in the browser: the row then changes when
it is crossed, so every surface re-renders into "Writing…" on its own, and a
browser whose clock is off cannot hide it.

The evidence is the agent's input box on screen, read by the provider
(``BaseProvider.input_draft`` — Claude Code tells its dim placeholder from
typed text by colour; a CLI that can't read its box answers None and never
shows Writing…). It is cheap by construction: a capture happens only for a
session whose activity is ``idle`` AND that a person put input into in the
last :data:`RECENT_S` (``state_events._HUMAN_INPUT_AT``), and its answer is
kept until that stamp or the activity changes — the box only changes through
input (a reading taken :data:`QUIET_S` after the last one has long seen its
echo). A kept answer older than :data:`RECHECK_S` is read again.

A keystroke into a session whose row says Writing… takes ``draft`` off the
published row at once (:func:`note_input`), so sending or clearing the text
ends the pill on the next poll, not the next tick.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Dict, Optional, Set, Tuple

#: Only a session a person typed into this recently can hold their draft.
RECENT_S = 3600.0
#: Untouched this long, an unsent prompt reads "Writing…".
QUIET_S = 5.0
#: Re-read a kept answer this often anyway (input from outside the web UI).
RECHECK_S = 30.0

#: title → (typed_at, activity, read_at, held)
_MEMO: Dict[str, Tuple[float, str, float, bool]] = {}
#: Titles whose last answer was a draft (what the published row says).
_SHOWN: Set[str] = set()
_LOCK = threading.Lock()


def _capture(title: str) -> Optional[str]:
    from backend.session import tmux
    from backend.web.core import agent_io

    screen, err = agent_io.capture_screen(
        tmux.to_mindflock_tmux_name(title), colors=True
    )
    return None if err else screen


def for_row(
    title: str,
    inst,
    activity: str,
    typed_at: float,
    now: Optional[float] = None,
    capture: Callable[[str], Optional[str]] = _capture,
) -> Optional[dict]:
    """The row's ``draft`` for ``title``: ``{"at": typed_at}`` while its idle
    agent's input box holds typed, unsent text and the last input is
    :data:`QUIET_S` old; None otherwise (not idle, typed too recently or too
    long ago, a provider that can't read its box, no box found).
    Never raises."""
    try:
        now = time.time() if now is None else now
        typed_at = float(typed_at or 0.0)
        quiet = now - typed_at
        if activity != "idle" or typed_at <= 0 or quiet > RECENT_S:
            with _LOCK:
                _MEMO.pop(title, None)
                _SHOWN.discard(title)
            return None
        if quiet < QUIET_S:
            with _LOCK:
                _SHOWN.discard(title)
            return None  # still typing (or just left): not yet, no capture
        from backend import providers
        from backend.providers.base import BaseProvider

        with _LOCK:
            _SHOWN.discard(title)

        provider = providers.resolve(getattr(inst, "Program", "") or "")
        if type(provider).input_draft is BaseProvider.input_draft:
            return None  # can't read its box: don't pay for a capture
        with _LOCK:
            hit = _MEMO.get(title)
        if (
            hit
            and hit[0] == typed_at
            and hit[1] == activity
            and now - hit[2] < RECHECK_S
        ):
            held = hit[3]
        else:
            screen = capture(title)
            held = bool(screen) and provider.input_draft(screen) is True
            with _LOCK:
                _MEMO[title] = (typed_at, activity, now, held)
        if not held:
            return None
        with _LOCK:
            _SHOWN.add(title)
        return {"at": typed_at}
    except Exception:  # noqa: BLE001 — a probe never fails a poll
        return None


def note_input(title: str) -> None:
    """A person just put input into ``title`` (``state_events.
    _note_human_input``, every keystroke): whatever its box held may be sent
    or cleared now. When its published row says Writing…, take ``draft`` off
    that row at once — the next poll drops the pill instead of waiting for
    the 4 s tick — and the quiet wait starts over. Never raises."""
    try:
        with _LOCK:
            _MEMO.pop(title, None)
            if title not in _SHOWN:
                return
            _SHOWN.discard(title)
        from backend.web.core import events

        for row in events.sessions_snapshot():
            if row.get("title") == title and not row.get("device") and row.get("draft"):
                row["draft"] = None
                events.patch_session_snapshot(title, row)
                break
    except Exception:  # noqa: BLE001 — presence stamping must never fail
        pass
