"""What became of a prompt MindFlock typed into an agent: sent, not sent, or
UNCONFIRMED — never a silent success.

Every automatic typer (the prompt-queue drain, the mailbox lane behind MCP
``send_message``, the usage-limit resume) and the UI's own send end in
:func:`backend.web.core.agent_sessions._send_to_agent`. Before it presses
Enter it now waits for EVIDENCE that the text landed in the agent's input
box — :func:`text_landed`, polled about every :data:`POLL_S` for at most
:data:`CAP_S` — and then presses Enter either way. The wait improves the
common case and can never hang a send. The three outcomes:

* ``sent`` — tmux took the keys and the text was seen in the box (or the
  send had no text to see: an Enter-only "over").
* ``not sent`` — the session is gone or tmux refused (the typer's own
  ``False``, as before: a queued item stays queued, a mailbox claim is
  released).
* ``unconfirmed`` — tmux took the keys but the text never showed: the screen
  could not be read, or the CLI draws its input in a way MindFlock cannot
  recognise. Enter was pressed anyway. It is NEVER retried automatically: a
  resend could run the prompt twice. It is recorded here
  (:func:`record`) and shown where the queue/sent state is shown, with one
  action, "check the session". It clears itself as soon as the agent is
  seen working after the send (:func:`row_fields`), or when a person sends
  from the UI.

The outcome travels back through a per-THREAD slot (:func:`note` /
:func:`take`) rather than a new return type: ``_send_to_agent`` keeps
returning a bool, so every caller and every test double that stands in for
it keeps working, and a caller that wants the third outcome asks
:func:`take` right after.

Also here: the fixed CONTINUATION prompts MindFlock types when it tells an
agent to carry on after a usage limit reopens or its process was restarted
(:data:`CONTINUE_AFTER_LIMIT`, :data:`CONTINUE_AFTER_RESTART`). Each is a
constant on purpose: safe to send twice (the agent checks whether its most
recent action completed and does not repeat it), the same text on every
attempt, and attributed in the text to MindFlock, not the person.

And :func:`ready_on_screen`: a provider's ``[launch] ready_pattern`` (the
POSIX ERE the provisioned seeder greps for) read in Python, so the plain
session's queue drain can wait for the same input box.

Stdlib only; no server import (the agent_sessions layer imports this).
"""

from __future__ import annotations

import re
import threading
import time
from typing import Callable, Dict, List, Optional

SENT = "sent"
NOT_SENT = "not_sent"
UNCONFIRMED = "unconfirmed"
OUTCOMES = (SENT, NOT_SENT, UNCONFIRMED)

#: How often the landed check re-reads the screen, and for how long at most
#: before it presses Enter anyway.
POLL_S = 0.1
CAP_S = 5.0

#: How long an unconfirmed send is shown before it is old news.
SHOW_FOR_S = 6 * 3600.0

#: The bracketed lead every machine-sent continuation opens with, in the
#: ``[MindFlock note …]`` form the transcripts and the task-headline reader
#: already know as MindFlock's own envelope.
CONTINUE_LEAD = (
    "[MindFlock note: sent automatically by MindFlock, not typed by the person]"
)

#: The usage-limit resume: the window reopened and the agent's turn had been
#: cut short by the limit. The text after the lead starts with "Your usage
#: limit has reset", the head the task-headline reader files as "Continue".
CONTINUE_AFTER_LIMIT = (
    CONTINUE_LEAD + " Your usage limit has reset. Check whether your most "
    "recent action completed before the limit stopped you; if it did, do not "
    "repeat it. Then carry on with the task."
)

#: The restart/crash resume: the agent process died mid-turn and MindFlock
#: relaunched it into the same conversation. Starts (after the lead) with
#: "Your previous run was cut off", the head the task-headline reader files
#: as "Continue". (The revive sweep, core/revive.py, still owns its own copy:
#: it should import this one.)
CONTINUE_AFTER_RESTART = (
    CONTINUE_LEAD + " Your previous run was cut off: the agent process "
    "stopped and MindFlock resumed this conversation. Check whether your most "
    "recent action (a command, a test run, a file edit) completed; if it did, "
    "do not repeat it. Then carry on with the task."
)

#: The fault resume: the agent's turn ended on an error outside its task (a
#: file its CLI could not read while a drive was not answering) and the
#: cause is gone (core.turn_guard). Starts (after the lead) with "Your last
#: turn was cut off".
CONTINUE_AFTER_FAULT = (
    CONTINUE_LEAD + " Your last turn was cut off by a problem on this "
    "computer, not by your task: a file the agent program needs could not be "
    "read. It can be read again now. Check whether your most recent action "
    "(a command, a test run, a file edit) completed; if it did, do not repeat "
    "it. Then carry on with the task."
)

CONTINUATIONS = (CONTINUE_AFTER_LIMIT, CONTINUE_AFTER_RESTART, CONTINUE_AFTER_FAULT)


# --------------------------------------------------------------------------- #
# The per-thread outcome slot
# --------------------------------------------------------------------------- #
_SLOT = threading.local()


def note(outcome: str) -> None:
    """Record the outcome of the send this thread just made."""
    _SLOT.value = outcome if outcome in OUTCOMES else UNCONFIRMED


def reset() -> None:
    """Forget any outcome this thread left unread (call before a send)."""
    _SLOT.value = None


def take(default: str = SENT) -> str:
    """The outcome of this thread's last send, cleared on read. ``default``
    when the send went through something that does not report one (a test
    double standing in for the typer)."""
    val = getattr(_SLOT, "value", None)
    _SLOT.value = None
    return val or default


# --------------------------------------------------------------------------- #
# Did the text land?
# --------------------------------------------------------------------------- #
_WS = re.compile(r"\s+")
#: Characters a TUI draws around its input box (borders, prompt glyphs): a
#: wrapped line of the box can carry them in the middle of the text.
_FRAME = re.compile(r"[│┃|╭╮╰╯─━┌┐└┘❯›>]")


_PASTED = re.compile(r"\[Pasted (?:text|Content)\b[^\]]*\]", re.I)


def _squash(text: str) -> str:
    return _FRAME.sub("", _WS.sub("", text or ""))


def fragment(text: str, size: int = 16) -> str:
    """The piece of ``text`` the landed check looks for: its LAST ``size``
    visible characters (whitespace and box-frame characters dropped, so a
    wrap in the input box cannot split it). The end, because a TUI that
    scrolls a long input keeps its tail in view."""
    return _squash(text)[-size:]


def text_landed(
    screen: Optional[str],
    text: str,
    before: Optional[str] = "",
    holds: Optional[bool] = None,
) -> bool:
    """Whether ``screen`` shows ``text`` freshly typed into the input.

    ``holds`` is the provider's own reading of its input box
    (``BaseProvider.input_holds``): True is proof. Otherwise the fragment
    (:func:`fragment`) must appear on the screen MORE times than it did on
    ``before`` (the screen captured just before typing): a prompt already
    visible from an earlier turn proves nothing. Pure."""
    if holds is True:
        return True
    if not screen:
        return False
    # A long paste the CLI collapsed to a placeholder ("[Pasted text #1 +40
    # lines]" in Claude, "[Pasted Content 1234 chars]" in Codex) that was not
    # there before is the paste arriving.
    now_p, before_p = _PASTED.findall(screen), _PASTED.findall(before or "")
    if len(now_p) > len(before_p) or set(now_p) - set(before_p):
        return True
    frag = fragment(text)
    if not frag:
        return False
    return _squash(screen).count(frag) > _squash(before or "").count(frag)


def wait_landed(
    capture: Callable[[], Optional[str]],
    text: str,
    before: Optional[str],
    holds: Optional[Callable[[str], Optional[bool]]] = None,
    *,
    poll: float = POLL_S,
    cap: float = CAP_S,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> bool:
    """Poll ``capture()`` until :func:`text_landed` says yes (True) or ``cap``
    seconds (or ``cap / poll`` reads, whichever comes first) pass (False).
    ``holds(screen)`` is the provider's input-box reader, if it has one.
    Never raises: a capture or reader that fails is no evidence."""
    deadline = clock() + cap
    for _ in range(max(1, int(round(cap / poll)) if poll > 0 else 1)):
        try:
            screen = capture()
        except Exception:  # noqa: BLE001 — no screen, no evidence
            screen = None
        if screen:
            held = None
            if holds is not None:
                try:
                    held = holds(screen)
                except Exception:  # noqa: BLE001
                    held = None
            if text_landed(screen, text, before, held):
                return True
        if clock() >= deadline:
            break
        sleep(poll)
    return False


# --------------------------------------------------------------------------- #
# The provider's ready pattern, read in Python
# --------------------------------------------------------------------------- #
#: POSIX bracket classes (``grep -E``) as Python character-class bodies.
_POSIX_CLASSES = {
    "alnum": "a-zA-Z0-9",
    "alpha": "a-zA-Z",
    "digit": "0-9",
    "xdigit": "0-9A-Fa-f",
    "upper": "A-Z",
    "lower": "a-z",
    "space": r"\s",
    "blank": r" \t",
    "punct": r"!-/:-@\[-`{-~",
    "graph": r"!-~",
    "print": r" -~",
    "cntrl": r"\x00-\x1f\x7f",
}
_CLASS_RE = re.compile(r"\[:([a-z]+):\]")
_COMPILED: Dict[str, Optional["re.Pattern[str]"]] = {}


def ere_to_python(pattern: str) -> str:
    """A ``grep -E`` pattern as a Python regex: its POSIX classes
    (``[[:alnum:]_-]``) spelled out. Everything else in the validated
    ``ready_pattern`` subset reads the same in both."""
    return _CLASS_RE.sub(lambda m: _POSIX_CLASSES.get(m.group(1), m.group(0)), pattern)


def _compiled(pattern: str) -> Optional["re.Pattern[str]"]:
    if pattern not in _COMPILED:
        try:
            _COMPILED[pattern] = re.compile(ere_to_python(pattern), re.M)
        except re.error:
            _COMPILED[pattern] = None
    return _COMPILED[pattern]


def ready_on_screen(pattern: str, screen: Optional[str]) -> Optional[bool]:
    """Whether ``screen`` shows the CLI's input box by its ``ready_pattern``
    (matched per line, like the seeder's ``grep -E``): True / False, or None
    when there is no pattern (or it does not compile) or no screen — "can't
    tell", which never holds anything."""
    if not pattern or not screen:
        return None
    rx = _compiled(pattern)
    if rx is None:
        return None
    lines = [ln.rstrip() for ln in screen.splitlines()]
    return any(rx.search(ln) for ln in lines)


def ready_pattern_of(provider) -> str:
    """The provider's ``[launch] ready_pattern`` ("" for none, or a provider
    that cannot say). Never raises."""
    try:
        spec = provider.launcher_spec()
    except Exception:  # noqa: BLE001
        return ""
    return str(getattr(spec, "ready_pattern", "") or "")


def takes_prompt(provider, name: str) -> Optional[bool]:
    """THE answer to "can this CLI take a prompt now?", from its provider's
    own signs on a fresh capture of pane ``name``: True (its input box is
    drawn and empty, or holds only its own placeholder), False (not drawn
    yet: still starting, a menu, a sign-in; or a person's unsent words sit
    in it), None (no sign can tell, or no screen: holds nothing).

    Two signs, each for what it can see: a declared ``[launch]
    ready_pattern`` says the box is DRAWN (aider); the provider's box reader
    (``input_draft``, read by colour) tells an empty box from a draft, and
    alone decides for a CLI that declares no pattern (claude, goose: no box
    found is a box not drawn yet). The queue's wake and its ready gate ask
    this.

    Only this run's part of the screen counts: a relaunch first prints the
    last run's output, its empty box included, above a divider
    (``scrollback_store.this_run``); a divider with nothing under it is a
    CLI still starting (False). Never raises."""
    from backend.providers import dialogs
    from backend.web.core import agent_io
    from backend.web.core import scrollback_store

    def _plain(text: str) -> str:
        return "\n".join(dialogs.strip_ansi(ln) for ln in text.split("\n"))

    try:
        pattern = ready_pattern_of(provider)
        try:
            reads = bool(provider.reads_input_box())
        except Exception:  # noqa: BLE001 - a provider that can't say reads none
            reads = False
        if pattern:
            screen, err = agent_io.capture_screen(name)
            if err is None:
                screen, cut = scrollback_store.this_run(screen or "")
                if cut and not screen.strip():
                    return False  # only the last run's output: starting
            drawn = None if err is not None else ready_on_screen(pattern, screen)
            if drawn is not True or not reads:
                return drawn
        elif not reads:
            return None
        try:
            ansi, err = agent_io.capture_screen(name, colors=True)
        except Exception:  # noqa: BLE001
            ansi, err = None, "capture failed"
        if err is not None or not ansi:
            return True if pattern else None  # drawn, by the pattern
        ansi, cut = scrollback_store.this_run(ansi)
        if cut and not _plain(ansi).strip():
            return False  # only the last run's output: starting
        draft = provider.input_draft(ansi)
        if draft is None:
            if pattern:  # the pattern saw a box the reader can't place
                return True
            return False if _plain(ansi).strip() else None
        return not draft
    except Exception:  # noqa: BLE001
        return None


# --------------------------------------------------------------------------- #
# The record of unconfirmed sends (in memory: a restart forgets them, and
# then there is nothing left to claim either way)
# --------------------------------------------------------------------------- #
_LOCK = threading.Lock()
#: title -> {"outcome", "via", "at", "text"} — the newest UNCONFIRMED send.
_UNCONFIRMED: Dict[str, dict] = {}
_MAX_TEXT = 200


def record(
    title: str, outcome: str, via: str, text: str = "", now: Optional[float] = None
) -> None:
    """Remember ``title``'s send. Only an unconfirmed one is kept; a sent one
    from the same session clears it (newer evidence that typing works)."""
    if not title:
        return
    now = time.time() if now is None else float(now)
    with _LOCK:
        if outcome == UNCONFIRMED:
            _UNCONFIRMED[title] = {
                "outcome": UNCONFIRMED,
                "via": str(via or ""),
                "at": now,
                "text": str(text or "")[:_MAX_TEXT],
            }
        elif outcome == SENT:
            _UNCONFIRMED.pop(title, None)


def clear(title: str) -> bool:
    """Forget ``title``'s unconfirmed send (a person checked, or sent again by
    hand). True when there was one."""
    with _LOCK:
        return _UNCONFIRMED.pop(str(title or ""), None) is not None


def unconfirmed(
    title: str,
    now: Optional[float] = None,
    worked_at: Optional[float] = None,
) -> Optional[dict]:
    """``title``'s unconfirmed send still worth showing, else None: not older
    than :data:`SHOW_FOR_S`, and the agent has not been seen working since
    it (``worked_at``, the activity layer's ``last_worked_at``) — a turn
    after the send is the evidence it landed, and the record is dropped."""
    now = time.time() if now is None else float(now)
    with _LOCK:
        rec = _UNCONFIRMED.get(str(title or ""))
        if rec is None:
            return None
        if now - rec["at"] > SHOW_FOR_S or (
            worked_at is not None and float(worked_at) > rec["at"]
        ):
            _UNCONFIRMED.pop(str(title), None)
            return None
        return dict(rec)


def row_fields(title: str, now: Optional[float] = None) -> dict:
    """``{"unconfirmed": {...}}`` for the queue summary while ``title`` has an
    unconfirmed send to show, else ``{}``. Reads the activity layer's
    ``last_worked_at`` (a dict read). Never raises."""
    try:
        from backend.web.core import agent_state as _agent_state

        worked = _agent_state.last_worked_at(title)
    except Exception:  # noqa: BLE001
        worked = None
    try:
        rec = unconfirmed(title, now=now, worked_at=worked)
    except Exception:  # noqa: BLE001
        rec = None
    return {"unconfirmed": rec} if rec else {}


def titles() -> List[str]:
    with _LOCK:
        return list(_UNCONFIRMED)


def rename(old: str, new: str) -> None:
    with _LOCK:
        if old in _UNCONFIRMED:
            _UNCONFIRMED[new] = _UNCONFIRMED.pop(old)


def _reset_for_tests() -> None:
    with _LOCK:
        _UNCONFIRMED.clear()
    reset()
