"""Home's agent: the Assistant, answering in Home's thread (HOME-DESIGN.md
"Server parts" 4).

* **Asked.** :func:`ask` types an entry's question into the Assistant's
  tmux session, framed with the entry's id, so the agent answers through
  its ``home_reply`` tool (``POST /api/home/reply``): structured text and a
  short table, never scraped from a terminal.
* **Asleep.** After :data:`SLEEP_AFTER_S` idle the session is ended without
  a clean quit, so the next start resumes the same conversation
  (``--continue``; ``addons/assistant`` decides from the exit marker). The
  next question wakes it; the entry's reply says ``waking`` meanwhile.
* **Asks first.** Close, delete, merge and push are refused at the server
  for requests from Home's agent (:class:`Guard`, marked by its MindFlock
  tools: ``X-MindFlock-Agent: home``). The agent asks with
  ``home_reply(confirm=…)``; only the person's press on that card in Home
  (``POST /api/home/confirm``, refused to every agent) does the act.

What this cannot hold: the agent runs as the same user on the same
computer, so a shell command it runs outside its MindFlock tools is not
marked. Its seed forbids that, and the acts it would most likely reach for
(``kill_session``, ``ship_session``) are refused at the tool boundary.
"""

from __future__ import annotations

import json
import re
import threading
import time
from typing import Callable, Dict, Optional

#: The header an agent's MindFlock tools put on every request (``backend.
#: client.set_agent_marker``): ``home`` (Home's agent), ``session`` (a
#: session's own agent), ``external`` (an agent client MindFlock did not
#: attach). A browser, the CLI and the phone send none.
AGENT_HEADER = "x-mindflock-agent"
HOME = "home"

#: Idle seconds before Home's agent sleeps.
SLEEP_AFTER_S = 600.0
#: Seconds a wake may take before the question is typed anyway.
WAKE_WAIT_S = 45.0
#: Already awake but its input box not drawn (just started for another
#: question, or redrawing): the question waits at most this long for it.
READY_WAIT_AWAKE_S = 10.0
#: How often the wait looks at the agent's screen.
READY_POLL_S = 0.5
#: How often the sleeper looks.
SLEEP_LOOK_S = 30.0

#: ``(method, path pattern, act)``: what Home's agent may only ask for.
GUARDED = (
    ("DELETE", r"/api/instances/[^/]+", "delete"),
    ("POST", r"/api/instances/[^/]+/close", "close"),
    ("POST", r"/api/instances/[^/]+/cleanup", "delete"),
    ("POST", r"/api/instances/[^/]+/team/close", "close"),
    ("POST", r"/api/instances/[^/]+/push-branch", "push"),
    ("POST", r"/api/instances/[^/]+/make-pr", "push"),
    ("POST", r"/api/instances/[^/]+/merge-pr", "merge"),
    ("POST", r"/api/instances/[^/]+/ship-now", "merge"),
    ("POST", r"/api/leftovers/close", "close"),
    ("POST", r"/api/cleanup/remove", "delete"),
    ("POST", r"/api/cleanup/finished/clear", "close"),
    ("POST", r"/api/workspaces/delete", "delete"),
    ("POST", r"/api/tickets/merge", "merge"),
    ("POST", r"/api/home/confirm", "confirm"),
    ("POST", r"/api/home/move", "move"),
)
_GUARDED_RX = [(m, re.compile(p), act) for m, p, act in GUARDED]
_FWD_RX = re.compile(r"/api/devices/[^/]+/fwd(/.*)")

#: The acts a confirmed card carries out: ``(method, path suffix)`` on the
#: session's own route.
ACT_ROUTES = {
    "close": ("POST", "/close"),
    "delete": ("DELETE", ""),
    "merge": ("POST", "/merge-pr"),
    "push": ("POST", "/push-branch"),
}

REFUSAL = (
    "Home's agent may not %s on its own. Ask with home_reply(entry, text, "
    "confirm={act, targets, words}): the person's press on that card in Home "
    "does it."
)

_STATE: Dict[str, float] = {"last_ask": 0.0, "woke_at": 0.0}
_LOCK = threading.Lock()


# --------------------------------------------------------------------------- #
# Who asks, and what it may not do
# --------------------------------------------------------------------------- #
def marker(scope) -> str:
    """The agent marker a request or websocket carries ("" for none)."""
    s = getattr(scope, "scope", scope) or {}
    for k, v in s.get("headers") or []:
        if k == AGENT_HEADER.encode():
            return v.decode("latin-1").strip().lower()
    return ""


def from_agent(scope) -> bool:
    """Whether an agent's MindFlock tools made this request."""
    return bool(marker(scope))


def from_home_agent(scope) -> bool:
    return marker(scope) == HOME


def guarded_act(method: str, path: str) -> str:
    """The act a request is ("close", "merge", …) when Home's agent may only
    ask for it, else "". A device forwarder's inner path counts."""
    method = (method or "").upper()
    m = _FWD_RX.fullmatch(path or "")
    inner = m.group(1) if m else path
    for want, rx, act in _GUARDED_RX:
        if want == method and rx.fullmatch(inner or ""):
            return act
    return ""


class Guard:
    """ASGI middleware: a guarded act from Home's agent is refused (403
    ``{"error", "code": "home_confirm"}``) before any route runs; every other
    request passes untouched."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and from_home_agent(scope):
            act = guarded_act(scope.get("method", ""), scope.get("path", ""))
            if act:
                words = {
                    "confirm": "press a confirm card",
                    "move": "move Home",
                }.get(act, act + " a session")
                body = json.dumps(
                    {"error": REFUSAL % words, "code": "home_confirm", "act": act}
                ).encode()
                await send(
                    {
                        "type": "http.response.start",
                        "status": 403,
                        "headers": [(b"content-type", b"application/json")],
                    }
                )
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)


# --------------------------------------------------------------------------- #
# The Assistant's session (module-level: tests replace these)
# --------------------------------------------------------------------------- #
def _assistant():
    from backend.web.addons import assistant as _a

    return _a


def _running() -> bool:
    """Whether the Assistant's tmux session exists."""
    try:
        import subprocess

        from backend.session import mux

        a = _assistant()
        return (
            mux.run(
                ["tmux", "has-session", "-t=" + a.ASSIST_TMUX],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            ).returncode
            == 0
        )
    except Exception:  # noqa: BLE001
        return False


def _activity() -> str:
    try:
        return _assistant()._assistant_activity()
    except Exception:  # noqa: BLE001
        return "offline"


def _program() -> str:
    try:
        return _assistant()._assistant_program()
    except Exception:  # noqa: BLE001
        return ""


def _enabled() -> bool:
    """Home's agent can run: its CLI is installed and the Assistant setting
    (Settings › Agents › Assistant) is not "off"."""
    try:
        from backend.config.settings import load_settings

        if (load_settings().coding_cli.assistant_provider or "").strip() == "off":
            return False
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.addons import templates as _t

        return _t._agent_installed(_program())
    except Exception:  # noqa: BLE001
        return True


def _start() -> Optional[str]:
    """Start (or resume) the Assistant → an error, or None."""
    _name, err = _assistant()._ensure_assistant_session()
    return err


def _type(text: str) -> bool:
    """Type ``text`` into the Assistant and press Enter."""
    from backend.web.core import agent_sessions as _as

    return _as._send_to_agent(_assistant().ASSIST_TMUX, text)


def input_box(text: str = "") -> str:
    """Home's agent's input box on a fresh screen, by its provider's own
    signs (a declared ``ready_pattern``, else its box reader): ``"ready"``
    (drawn and empty: it takes typing), ``"holds"`` (``text`` sits in it
    unsent), ``"draft"`` (a person's own unsent words in it), ``"busy"``
    (not drawn yet: the CLI is still starting) or ``"unknown"`` (no sign
    can tell, or no screen). Never raises."""
    try:
        from backend import providers
        from backend.providers import dialogs
        from backend.web.core import agent_io as _io
        from backend.web.core import send_outcome as _so

        provider = providers.resolve(_program() or "")
        ansi, err = _io.capture_screen(_assistant().ASSIST_TMUX, colors=True)
        if err is not None or not ansi:
            return "unknown"
        screen = "\n".join(dialogs.strip_ansi(ln) for ln in ansi.split("\n"))
        holds = provider.input_holds(screen, text) if text else None
        if holds:
            return "holds"
        pattern = _so.ready_pattern_of(provider)
        if pattern:
            ready = _so.ready_on_screen(pattern, screen)
            return "unknown" if ready is None else ("ready" if ready else "busy")
        if holds is False:
            return "ready"
        if provider.reads_input_box():
            draft = provider.input_draft(ansi)
            if draft is None:
                return "busy"
            return "draft" if draft else "ready"
        return "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def _box() -> str:
    """The input box, for the ready gate. Module-level: tests replace it."""
    return input_box()


#: Said when Home's agent never reached its prompt: its CLI shows something
#: else (a sign-in, a folder-trust question, a menu), where typing would
#: pick a row.
NOT_AT_PROMPT = (
    "Home's agent is not at its prompt: its terminal shows something else "
    "(a sign-in or a question). Open Home's agent, then ask again."
)


def _wait_ready(deadline: float) -> str:
    """THE READY GATE: wait until Home's agent can take a question, its
    state idle or working and its input box drawn with no one's words in it
    (a box no sign can see goes on the state alone) → ``"ready"``. At
    ``deadline``: ``"late"`` (typed anyway: the routes' follower checks it
    arrived), or ``"busy"`` when its provider says its prompt is not on
    screen (never typed: typing there would pick a menu row)."""
    box = None  # the screen is looked at only once its state reads ready
    while True:
        if _activity() in ("idle", "working"):
            box = _box()
            if box in ("ready", "unknown"):
                return "ready"
        if time.time() >= deadline:
            if box is None:
                box = _box()
            return "busy" if box == "busy" else "late"
        time.sleep(READY_POLL_S)


def _end() -> None:
    """End the session without a clean quit: the next start resumes it."""
    _assistant()._restart_assistant_session()


# --------------------------------------------------------------------------- #
# State, asking, sleeping
# --------------------------------------------------------------------------- #
LINES = {
    "asleep": "Asleep · wakes on your next message",
    "waking": "Waking Home's agent…",
    "idle": "Ready",
    "working": "Working on an answer",
    "asks": "Asks you something in its terminal",
    "limit": "At its usage limit",
    "off": "Off · Home still sends",
}
#: Not running, and it never has: nothing was ever started on this install
#: and Home has not woken it since the server started. "Asleep" there read
#: as something gone wrong before the first word (the desktop walk).
FIRST_LINE = "Starts when you ask it something"
#: Idle by its state, but its screen shows no input box (a sign-in, a theme
#: or trust menu, a question of its own): it says so, never "Ready".
SCREEN_LINE = "At a screen of its own (a sign-in or a question)"
#: The screen is read at most this often (a tmux capture), and only while
#: the state says idle; no box this long before the header says so (a
#: redraw between turns is not a screen).
SCREEN_LOOK_S = 2.0
SCREEN_AFTER_S = 3.0
_SCREEN: Dict[str, float] = {"at": 0.0, "busy_since": 0.0}


def _at_screen(now: Optional[float] = None) -> bool:
    """Idle Home's agent sits at a screen of its own: its provider's box
    sign has seen no input box for :data:`SCREEN_AFTER_S` (``input_box`` says
    ``busy``). A box no sign can read is never called a screen."""
    now = time.time() if now is None else now
    with _LOCK:
        due = now - _SCREEN["at"] >= SCREEN_LOOK_S
        if due:
            _SCREEN["at"] = now
    if due:
        busy = _box() == "busy"
        with _LOCK:
            if not busy:
                _SCREEN["busy_since"] = 0.0
            elif not _SCREEN["busy_since"]:
                _SCREEN["busy_since"] = now
    with _LOCK:
        since = _SCREEN["busy_since"]
    return bool(since) and now - since >= SCREEN_AFTER_S


def _screen_forget() -> None:
    with _LOCK:
        _SCREEN["at"] = 0.0
        _SCREEN["busy_since"] = 0.0


def _never_started() -> bool:
    """Home's agent has not run yet: the first start is still due (nothing
    was ever started, ``first_start.due``) and it was not woken since."""
    with _LOCK:
        if _STATE["woke_at"]:
            return False
    try:
        from backend.web.core import first_start

        return first_start.due()
    except Exception:  # noqa: BLE001
        return False


def agent_state() -> dict:
    """``{"state", "line", "program", "enabled", "screen"}`` for Home's
    header and row. ``screen``: idle by its state but at a screen of its own
    (:func:`_at_screen`); the state reads ``asks`` and the line says so.
    Asleep before it ever ran, the line is :data:`FIRST_LINE`."""
    enabled = _enabled()
    screen = False
    if not enabled:
        state = "off"
    elif not _running():
        state = "asleep"
    else:
        act = _activity()
        with _LOCK:
            waking = time.time() - _STATE["woke_at"] < WAKE_WAIT_S and act in (
                "offline",
                "",
            )
        state = (
            "waking"
            if waking
            else {
                "working": "working",
                "clarify": "asks",
                "limit": "limit",
                "idle": "idle",
            }.get(act, "asleep" if act == "offline" else "idle")
        )
        if state == "idle":
            screen = _at_screen()
            if screen:
                state = "asks"
    if not screen and state != "idle":
        _screen_forget()
    return {
        "state": state,
        "line": (
            SCREEN_LINE
            if screen
            else FIRST_LINE if state == "asleep" and _never_started() else LINES[state]
        ),
        "program": _program(),
        "enabled": enabled,
        "screen": screen,
    }


def framed(entry: dict) -> str:
    """What Home's agent reads for one entry: the person's words, marked as
    theirs, and how to answer."""
    who = (entry.get("from") or {}).get("computer") or "this computer"
    here = entry.get("here")
    head = "[Home entry %s · from the person on %s%s]" % (
        entry["id"],
        who,
        (" · looking at %s" % here) if here else "",
    )
    asks = "\n".join(
        l.get("text") or "" for l in entry.get("legs") or [] if l.get("kind") == "home"
    ) or str(entry.get("text") or "")
    return (
        '%s\n%s\n\nAnswer with home_reply(entry="%s", text, rows?). To close, '
        "delete, merge or push, ask with confirm={act, targets, words}: the "
        "person's press does it." % (head, asks, entry["id"])
    )


def ask(
    entry: dict,
    set_state: Optional[Callable[[str, str, Optional[str]], None]] = None,
    background: bool = True,
) -> None:
    """Give an entry's question to Home's agent. Asleep: it is woken first
    (the reply says ``waking``). Either way the question is typed once the
    agent can take it (:func:`_wait_ready`: its input box drawn, by its
    provider's own sign; bounded).
    The typing runs on a thread unless ``background`` is False."""
    from backend.web.core import home as _home

    def say(state: str, text: Optional[str] = None) -> None:
        if set_state is not None:
            set_state(entry["id"], state, text)
        else:
            _home.set_reply_state(entry["id"], state, text)

    with _LOCK:
        _STATE["last_ask"] = time.time()
    if not _enabled():
        say("failed", "Home's agent is off. Turn it on in Settings › Agents.")
        return
    asleep = not _running()
    if asleep:
        with _LOCK:
            _STATE["woke_at"] = time.time()
        say("waking")

    def run() -> None:
        try:
            if asleep:
                err = _start()
                if err:
                    say("failed", "Home's agent did not start: %s" % err)
                    return
                # Its state reads idle before the CLI has drawn its prompt:
                # typed then, the question was lost (2026-12-29).
                gate = _wait_ready(time.time() + WAKE_WAIT_S)
            else:
                gate = _wait_ready(time.time() + READY_WAIT_AWAKE_S)
            if gate == "busy":
                say("failed", NOT_AT_PROMPT)
                return
            if _type(framed(entry)):
                say("answering")
            else:
                say("failed", "Home's agent could not be reached. Ask it again.")
        except Exception as err:  # noqa: BLE001 — a question never crashes Home
            say("failed", "Home's agent could not be asked: %s" % err)

    if background:
        threading.Thread(target=run, name="home-agent-ask", daemon=True).start()
    else:
        run()


def should_sleep(now: Optional[float] = None) -> bool:
    """Idle at least :data:`SLEEP_AFTER_S` since its last question and its
    last turn: time to sleep."""
    now = time.time() if now is None else now
    if not _running():
        return False
    if _activity() not in ("idle",):
        return False
    with _LOCK:
        last = max(_STATE["last_ask"], _STATE["woke_at"])
    try:
        from backend.web.core import agent_state as _ag

        since = float(_ag.state_since(_assistant().ASSIST_TITLE) or 0.0)
    except Exception:  # noqa: BLE001
        since = 0.0
    return now - max(last, since) >= SLEEP_AFTER_S


def sleep_if_idle(now: Optional[float] = None) -> bool:
    """One look of the sleeper → whether it put the agent to sleep."""
    if should_sleep(now):
        _end()
        return True
    return False


async def sleeper() -> None:
    """The loop the Assistant addon runs: sleep when idle long enough."""
    import asyncio

    while True:
        try:
            await asyncio.to_thread(sleep_if_idle)
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(SLEEP_LOOK_S)


__all__ = [
    "AGENT_HEADER",
    "Guard",
    "agent_state",
    "ask",
    "framed",
    "from_agent",
    "from_home_agent",
    "guarded_act",
    "sleep_if_idle",
]
