"""A session whose agent can't do its task: not installed here, or installed
but not signed in. ONE reading, published on the session row as
``agent_block`` and read by every surface:

* the web's one session state (frontend ``lib/sessionState``
  ``deriveSessionState`` / ``agentBlocked``): the rail, the pane, the Canvas,
  the pop-out, the title badge, the top box;
* the phone and the CLI (:func:`backend.words.row_status`);
* Needs you (:mod:`backend.web.core.decisions`): one "Sign in to Codex" card
  per agent and account, naming every session that waits for it.

``agent_block`` is ``{"name", "why": "missing" | "signed_out", "exited"}``
(``exited``: the agent's terminal is gone, so the fix is to sign in, then
start it again), plus ``"reported"`` when the CLI itself said its login
failed mid-session (the row's ``turn_failure`` of kind ``auth``), or null.

A session that has done its work is never blocked by the probe alone
(judge 8 review): one probe that finds no login file (a key in the
environment, the keychain, another home, a sign-out later) would turn every
finished session of that agent into "Waits for sign-in" and hide its Ready
to review. So the probe blocks only a session that has not completed a turn
(:func:`has_done_a_turn`: nothing done yet, or its start stopped at the
login screen). A session that has done a turn is blocked only on what can
really be seen:

* the CLI's own word: its last turn failed on its login (``turn_failure``
  of kind ``auth``);
* its agent standing at its sign-in screen now (a revived or reopened
  session): a dialog on its screen that the provider's own
  ``signed_out_patterns`` match (:func:`backend.web.core.unattended.
  signed_out_screen`);
* its agent no longer installed AND the person trying to go on: a prompt
  waits in its queue, or a start of its agent was tried (``agent_start``).

Otherwise its review card, state and answers stay as they are. The web's
``agentBlocked`` (a row from an older server) follows the same rule, from
the one shared fixture (``frontend/src/__tests__/fixtures/agentBlock.json``).

The login reading is Setup's (:func:`backend.web.core.setup_steps.
provider_login`), so New's picker, Setup and a waiting session can never
disagree. ``logged_in`` None ("can't tell") never blocks. It is kept
:data:`TTL` seconds per agent: the session row is published every few
seconds, and a probe is a few file checks, so a finished sign-in clears the
card and the row by itself within about ten seconds.

Never a key, a token or login output: only the agent's name and a reason.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Dict, Optional, Tuple

__all__ = ["TTL", "login", "row_block", "forget", "has_done_a_turn", "goes_on"]

#: Seconds one agent's login reading is reused.
TTL = 5.0

_lock = threading.Lock()
_cache: Dict[str, Tuple[float, Optional[dict]]] = {}


def login(name: str) -> Optional[dict]:
    """Agent ``name``'s Setup row (``{name, installed, logged_in, …}``), or
    None for an agent the server does not know. Never raises."""
    name = str(name or "").strip()
    if not name or name == "generic":
        return None
    now = time.monotonic()
    with _lock:
        hit = _cache.get(name)
        if hit and now - hit[0] < TTL:
            return hit[1]
    row: Optional[dict] = None
    try:
        from backend import providers
        from backend.web.core import setup_steps

        p = providers.get(name)
        if p is not None and getattr(p, "name", "") == name:
            row = setup_steps.provider_login(p)
    except Exception:  # noqa: BLE001 — an unreadable probe blocks nothing
        row = None
    with _lock:
        _cache[name] = (now, row)
    return row


def forget() -> None:
    """Drop every kept reading (a sign-in just finished; tests)."""
    with _lock:
        _cache.clear()


def _agent(row: dict) -> str:
    return str(row.get("provider") or row.get("program") or "").strip()


def has_done_a_turn(row: dict) -> bool:
    """Has the session's agent completed a turn (its latest turn's words, a
    report, or tokens spent)? A session at its login screen has none."""
    if str(row.get("last_turn") or "").strip() or row.get("last_report"):
        return True
    try:
        return float(row.get("tokens") or 0) > 0
    except (TypeError, ValueError):
        return False


def goes_on(row: dict) -> bool:
    """Is the person trying to go on with the session: a prompt waits in its
    queue, or a start of its agent was tried?"""
    queue = row.get("queue") if isinstance(row.get("queue"), dict) else {}
    try:
        waiting = int(queue.get("pending") or 0) > 0
    except (TypeError, ValueError):
        waiting = False
    return waiting or bool(row.get("agent_start"))


def _screen(row: dict) -> bool:
    """Its agent stands at its sign-in screen now: a dialog on its screen
    that the provider's own signed-out patterns match."""
    asking = row.get("asking") if isinstance(row.get("asking"), dict) else None
    if not asking or asking.get("kind") != "dialog":
        return False
    from backend.web.core.unattended import signed_out_screen

    return signed_out_screen(
        str(row.get("program") or _agent(row)), str(asking.get("text") or "")
    )


def row_block(
    row: dict,
    login_of: Callable[[str], Optional[dict]] = login,
    screen_of: Callable[[dict], bool] = _screen,
) -> Optional[dict]:
    """The row's block, or None. Mirrors the web's ``agentBlocked``, step
    for step, over the row's raw activity. Never for another computer's
    session, one still being made, one asleep, paused or held after a crash
    (each says its own state), or one whose folder is gone."""
    if not isinstance(row, dict):
        return None
    if row.get("device") or row.get("pending") or row.get("status") == "loading":
        return None
    if row.get("sleeping") or row.get("status") == "paused":
        return None
    if row.get("workspace_missing") or row.get("held_offline"):
        return None
    name = _agent(row)
    if not name:
        return None
    activity = str(row.get("activity") or "idle")
    exited = activity == "offline"
    try:
        info = login_of(name) or {}
    except Exception:  # noqa: BLE001
        info = {}
    done = has_done_a_turn(row)
    if (
        info.get("installed") is False
        and activity not in ("working", "clarify", "limit")
        and (not done or goes_on(row))
    ):
        return {"name": name, "why": "missing", "exited": exited}
    # The CLI's own word: its last turn failed on its login. It holds for a
    # session on an account profile too: that session's own login failed.
    failure = row.get("turn_failure")
    if isinstance(failure, dict) and failure.get("kind") == "auth":
        if activity == "idle":
            return {
                "name": name,
                "why": "signed_out",
                "exited": False,
                "reported": str(failure.get("error") or "auth")[:80],
            }
    if activity in ("working", "limit"):
        return None
    # What can really be seen: its sign-in screen is up now (a revived or
    # reopened session too, and one on an account profile).
    try:
        at_sign_in = bool(screen_of(row))
    except Exception:  # noqa: BLE001
        at_sign_in = False
    if at_sign_in:
        return {"name": name, "why": "signed_out", "exited": False}
    if row.get("profile_effective"):
        return None
    # The probe alone: only a session that has not completed a turn.
    if not done and info.get("installed") and info.get("logged_in") is False:
        return {"name": name, "why": "signed_out", "exited": exited}
    return None
