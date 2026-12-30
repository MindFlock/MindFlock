"""Reading an agent's output and answering its prompts — for other agents.

The control surface an orchestrator (the MindFlock MCP) drives a worker
session through, behind two routes:

* ``GET /api/instances/{title}/output`` — what the agent produced, in one of
  four views: ``last_reply`` (the provider's newest assistant message),
  ``transcript`` (the same text ``/history?pane=agent`` serves), ``screen``
  (the pane's VISIBLE screen only — what a dialog the agent is blocked on
  looks like) or ``say`` (the spoken line for a listener —
  :func:`backend.web.core.spoken.spoken_for`; never truncated, it is ≤ 320
  characters by construction). The text views are always tail-truncated: the
  caller is a model with a context budget, and the end of a conversation is
  the part that answers "what happened".
* ``POST /api/instances/{title}/answer`` — type into a dialog the agent is
  blocked on (permission prompt, usage-limit menu) with a strict key
  allow-list and literal text, never an implicit Enter. A ``dialog_id`` pins
  the answer to the dialog it was meant for; ``by: "user"`` marks a person's
  click (the UI's answer buttons) as human presence.
* ``GET /api/instances/{title}/dialog`` — that dialog as data (question,
  command, the dialog's own numbered options), parsed by the session's
  provider (:func:`current_dialog`), for the UI's answer buttons.

The validation and tmux plumbing live here; the routes in ``server.py`` own the
registry lookups and the activity gate. tmux calls go through
``core.proc.run_capped`` (read off that module so tests can patch it).
"""

from __future__ import annotations

import re
import subprocess
import threading
import time
from typing import Dict, List, Optional, Tuple

from backend.session.tmux.tmux import exact_pane_target
from backend.web.core import agent_sessions as _agent_sessions
from backend.web.core import input_hold as _input_hold
from backend.web.core import proc as _proc

#: The output views and their default/maximum sizes (characters). ``say`` is
#: the voice view (the MCP tool's own enum deliberately stays at the three
#: text views: an orchestrator reads replies, a phone listens to them).
OUTPUT_VIEWS = ("last_reply", "transcript", "screen", "say")
DEFAULT_MAX_CHARS = 6000
MAX_MAX_CHARS = 50000

#: Keys an answer may press, by tmux key name. Navigation, confirm/cancel and
#: the single-character choices a CLI dialog offers (y/n; aider's
#: (A)ll / (S)kip all / (D)on't ask again letters) — nothing that edits text
#: (no Backspace/C-u) or signals the process (no C-c/C-d/C-z).
ANSWER_KEYS = frozenset(
    ["Enter", "Escape", "Up", "Down", "Left", "Right", "Tab", "BTab", "Space"]
    + [str(n) for n in range(1, 10)]
    + ["y", "n", "a", "s", "d"]
)
MAX_ANSWER_TEXT = 2000
#: What ``/answer`` says when the prompt on screen is not the one the answer
#: was pinned to (409 ``dialog_changed``): a person reads it on a card, the
#: phone or the CLI, so it is a plain sentence. "prompt changed" stays in it:
#: older clients look for those words.
PROMPT_CHANGED_TEXT = (
    "The prompt changed before this answer arrived, so nothing was typed. "
    "Answer the one on screen now."
)
#: The same, when it is the same-looking prompt asked again (``asked_again``).
ASKED_AGAIN_TEXT = (
    "It asked the same thing again before this answer arrived, so nothing was "
    "typed: the prompt changed. Answer the new one."
)
MAX_ANSWER_KEYS = 20
#: Who pressed an answer: an agent (the MCP's ``answer_prompt``, the default)
#: or a person clicking a dialog button in the UI.
ANSWER_BY = ("agent", "user")
#: Ceiling on a ``dialog_id`` (they are 12 hex characters).
MAX_DIALOG_ID = 64
#: Activities in which an agent is waiting on a dialog an answer can address.
ANSWERABLE_ACTIVITIES = ("clarify", "limit")
#: Keys that SETTLE a dialog (pick, confirm, refuse) — as opposed to the
#: ones that only move its cursor or toggle a choice. (A digit in a
#: multi-select question toggles: see :data:`_TOGGLE_IDS`.)
SETTLING_KEYS = frozenset(
    ["Enter", "Escape", "y", "n"] + [str(n) for n in range(1, 10)]
)
#: How long a dialog id that was just answered stays answered: a second
#: settling answer pinned to the same id inside this window is refused. The
#: CLI may not have redrawn yet, so "the id is still on screen" is not news;
#: past the window it is (the same prompt asked again, or the key was lost).
#: The UI's answer strip releases its "answered" latch on the same clock.
ANSWERED_HOLD_S = 4.0

# C0 controls (incl. ESC, CR/LF, TAB), DEL and C1 controls: typed literally
# they would submit, escape or drive the terminal instead of filling a field.
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")

# Pause after literal text before the first key, so the TUI does not read the
# text+key burst as one paste (same reason _send_to_agent pauses before
# Enter); and between keys, so a dialog sees discrete presses.
_TEXT_KEY_GAP_S = 0.15
_KEY_GAP_S = 0.08
_TMUX_TIMEOUT = 10


def _server():
    """The ``backend.web.server`` module, imported lazily (circular import)."""
    from backend.web import server

    return server


def parse_max_chars(raw) -> Tuple[int, Optional[str]]:
    """``(max_chars, error)`` from a query value: default when absent, clamped
    to :data:`MAX_MAX_CHARS`, an error for a non-integer or non-positive one."""
    if raw is None or raw == "":
        return DEFAULT_MAX_CHARS, None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return 0, "max_chars must be an integer"
    if value <= 0:
        return 0, "max_chars must be positive"
    return min(value, MAX_MAX_CHARS), None


def tail(text: str, max_chars: int) -> Tuple[str, bool]:
    """``(text, truncated)`` keeping the LAST ``max_chars`` characters."""
    text = text or ""
    if len(text) <= max_chars:
        return text, False
    return text[-max_chars:], True


def capture_screen(
    name: str, colors: bool = False, back: int = 0
) -> Tuple[Optional[str], Optional[str]]:
    """The visible screen of tmux session ``name`` → ``(text, error)``.

    ``capture-pane -p -J`` with no ``-S``: the current screen only (not the
    scrollback), wrapped lines joined. Trailing blank rows are dropped.
    ``colors`` adds ``-e`` (the colour escapes): what a dialog parser needs
    to see a selection drawn by colour alone (opencode's buttons).
    ``back`` > 0 also takes that many scrollback rows above the screen.
    """
    flags = ["-p", "-e", "-J"] if colors else ["-p", "-J"]
    if back > 0:
        flags += ["-S", "-%d" % back]
    out = _proc.run_capped(
        ["tmux", "capture-pane", *flags, "-t", exact_pane_target(name)],
        capture_output=True,
        text=True,
        timeout=_TMUX_TIMEOUT,
    )
    if out.returncode != 0:
        return None, (out.stderr or "").strip() or "capture failed"
    return (out.stdout or "").rstrip("\n") + "\n", None


def capture_scrollback(name: str) -> Tuple[Optional[str], Optional[str]]:
    """The whole scrollback of tmux session ``name`` (``-S -``), the same
    capture ``/history`` falls back to when there is no transcript."""
    out = _proc.run_capped(
        ["tmux", "capture-pane", "-p", "-J", "-t", exact_pane_target(name), "-S", "-"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if out.returncode != 0:
        return None, (out.stderr or "").strip() or "capture failed"
    return (out.stdout or "").rstrip("\n") + "\n", None


def clean_answer_text(text: str) -> str:
    """Strip every control character so the text can only fill a field."""
    return _CONTROL_CHARS.sub("", text or "")


def parse_answer(payload) -> Tuple[str, List[str], Optional[str]]:
    """Validate an ``/answer`` body → ``(text, keys, error)``.

    ``text`` (optional str, ≤ :data:`MAX_ANSWER_TEXT` chars, control
    characters stripped) is typed literally; ``keys`` (optional list of
    :data:`ANSWER_KEYS` names, ≤ :data:`MAX_ANSWER_KEYS`) are pressed after it,
    in order. At least one of them must carry something.
    """
    payload = payload if isinstance(payload, dict) else {}
    raw_text = payload.get("text", "")
    if raw_text is None:
        raw_text = ""
    if not isinstance(raw_text, str):
        return "", [], "text must be a string"
    if len(raw_text) > MAX_ANSWER_TEXT:
        return "", [], "text is too long (max %d characters)" % MAX_ANSWER_TEXT
    text = clean_answer_text(raw_text)
    raw_keys = payload.get("keys", [])
    if raw_keys is None:
        raw_keys = []
    if not isinstance(raw_keys, list):
        return "", [], "keys must be a list"
    if len(raw_keys) > MAX_ANSWER_KEYS:
        return "", [], "too many keys (max %d)" % MAX_ANSWER_KEYS
    keys: List[str] = []
    for k in raw_keys:
        if not isinstance(k, str) or k not in ANSWER_KEYS:
            return (
                "",
                [],
                "key not allowed: %r (allowed: %s)"
                % (k, ", ".join(sorted(ANSWER_KEYS))),
            )
        keys.append(k)
    if not text and not keys:
        return "", [], "nothing to send: give text and/or keys"
    return text, keys, None


def parse_answer_meta(payload) -> Tuple[Optional[str], str, Optional[str]]:
    """``/answer``'s optional guard fields → ``(dialog_id, by, error)``.

    ``dialog_id`` (a string from ``GET /dialog``) is None when absent; ``by``
    is ``"agent"`` unless the body says ``"user"``."""
    payload = payload if isinstance(payload, dict) else {}
    dialog = payload.get("dialog_id")
    if dialog is not None:
        if not isinstance(dialog, str) or not dialog.strip():
            return None, "", "dialog_id must be a non-empty string"
        if len(dialog) > MAX_DIALOG_ID:
            return None, "", "dialog_id is too long"
        dialog = dialog.strip()
    by = payload.get("by")
    if by is None:
        by = "agent"
    if by not in ANSWER_BY:
        return None, "", "by must be one of: %s" % ", ".join(ANSWER_BY)
    return dialog, by, None


# --------------------------------------------------------------------------- #
# One answer at a time, once per dialog                                        #
# --------------------------------------------------------------------------- #
_ANSWER_LOCKS: Dict[str, threading.Lock] = {}
_ANSWER_LOCKS_GUARD = threading.Lock()
#: title -> (dialog id, monotonic time) of the last settling answer.
_ANSWERED: Dict[str, Tuple[str, float]] = {}
_ANSWERED_MAX = 1024
#: Ids of dialogs whose digits TOGGLE rather than answer (a multi-select
#: question, ``/dialog``'s ``multi: true``), as seen by :func:`current_dialog`.
#: Ticking a box keeps the dialog — and its id — on screen, so a second tick
#: pinned to that id is no double answer.
_TOGGLE_IDS: Dict[str, bool] = {}


def answer_lock(title: str) -> threading.Lock:
    """The per-session lock ``/answer`` holds from its screen read through
    its keys: two clicks on the same prompt (the rail strip and the bell, a
    double click, a person and an orchestrator) must not both pass the
    dialog check before either has typed."""
    with _ANSWER_LOCKS_GUARD:
        lock = _ANSWER_LOCKS.get(title)
        if lock is None:
            lock = _ANSWER_LOCKS[title] = threading.Lock()
        return lock


def settles(keys: List[str]) -> bool:
    """Whether pressing ``keys`` answers a dialog (vs. only navigating it)."""
    return any(k in SETTLING_KEYS for k in keys)


def step_goes_on(body, keys: List[str], text: str = "") -> bool:
    """Whether pressing ``keys`` on the question-tool prompt ``body`` (as
    :func:`current_dialog` read it) answers one STEP and leaves the question
    up: a choice on a tab with another after it (the next question, or the
    review), or a box ticked in a multi-select. Escape, "Chat about this",
    the review's Submit / Cancel and a pick on the last tab end it. Never
    raises; anything unknown is no step (the old ``session.answered``)."""
    try:
        if not isinstance(body, dict) or body.get("kind") != "select":
            return False
        if body.get("review") or "Escape" in keys:
            return False
        steps = body.get("steps") or []
        step = body.get("step") if isinstance(body.get("step"), int) else 0
        opts = {str(o.get("key")): o for o in body.get("options") or []}
        picked = next((opts[k] for k in keys if k in opts), None)
        if picked is None and "Enter" in keys and not text:
            picked = opts.get(str(body.get("cursor") or ""))
        if picked is not None and picked.get("kind") in ("chat", "yes", "no"):
            return False
        if body.get("multi") and "Enter" not in keys and picked is not None:
            return True  # a tick: the boxes stay up until Next / Submit
        return step < len(steps) - 1 and (picked is not None or bool(text))
    except Exception:  # noqa: BLE001 — unknown reads as "it ended"
        return False


#: An X10 mouse report: ``ESC [ M`` then three RAW bytes (button, column,
#: row, each +32) — those bytes can be digits, so it goes before the rest.
_X10_MOUSE = re.compile(rb"\x1b\[M[\x00-\xff]{0,3}", re.S)
#: Every other escape sequence a terminal sends that is NOT a key that
#: settles a dialog: CSI (arrows, Home/PgUp, focus in/out ``ESC [ I`` /
#: ``ESC [ O``, SGR mouse ``ESC [ < b;x;y M``, bracketed-paste brackets), SS3
#: (application-mode arrows ``ESC O A``), OSC / DCS replies, and a meta chord
#: (Alt+key, ``ESC`` + one printable byte).
_ESC_SEQ = re.compile(
    rb"\x1b(?:\[[0-?]*[ -/]*[@-~]|O[ -~]|\][^\x07\x1b]*(?:\x07|\x1b\\)?"
    rb"|P[^\x1b]*(?:\x1b\\)?|[ -~])",
    re.S,
)
#: What is left after the sequences are gone that answers a dialog: Enter
#: (CR / LF), a digit choice, y / n, or a bare Escape (cancel).
_SETTLING_BYTES = re.compile(rb"[\r\n1-9yYnN\x1b]")


def settling_input(data) -> bool:
    """Whether raw terminal input ``data`` (bytes or str, as the pane's
    websocket or ``/send`` carries it) holds a key that would SETTLE a
    dialog — Enter, a digit, y/n, a bare Escape — as opposed to only
    scrolling, clicking, focusing or moving its cursor: the mouse wheel
    (tmux mouse mode makes xterm.js send wheel reports), clicks, focus
    in/out and arrow navigation are stripped before looking. Never raises."""
    try:
        if isinstance(data, str):
            data = data.encode("utf-8", "replace")
        if not data:
            return False
        rest = _ESC_SEQ.sub(b"", _X10_MOUSE.sub(b"", bytes(data)))
        return _SETTLING_BYTES.search(rest) is not None
    except Exception:  # noqa: BLE001 — unreadable input settles nothing
        return False


def pane_keys(data) -> List[str]:
    """The keys raw terminal input ``data`` presses, named as ``/answer``
    names them: ``Enter``, ``Escape``, a digit, ``y`` / ``n``. Scrolling,
    clicks, focus and arrows are stripped first (as :func:`settling_input`);
    any other byte is typing, not a key. Never raises."""
    try:
        if isinstance(data, str):
            data = data.encode("utf-8", "replace")
        rest = _ESC_SEQ.sub(b"", _X10_MOUSE.sub(b"", bytes(data or b"")))
    except Exception:  # noqa: BLE001 — unreadable input presses nothing
        return []
    out: List[str] = []
    for ch in rest.decode("latin-1"):
        if ch in "\r\n":
            out.append("Enter")
        elif ch == "\x1b":
            out.append("Escape")
        elif ch in "123456789yYnN":
            out.append(ch)
    return out


def note_dialog_seen(title: str, dialog_id: Optional[str]) -> None:
    """A read of ``title``'s screen found ``dialog_id`` up: once a DIFFERENT
    dialog has been seen, the one answered before it is history, and an
    identical prompt asked again is answerable at once."""
    if not dialog_id:
        return
    last = _ANSWERED.get(title)
    if last is not None and last[0] != dialog_id:
        _ANSWERED.pop(title, None)


def answered_recently(title: str, dialog_id: str) -> bool:
    """Whether ``dialog_id`` got a settling answer less than
    :data:`ANSWERED_HOLD_S` ago (and no other dialog was seen since)."""
    last = _ANSWERED.get(title)
    return (
        last is not None
        and last[0] == dialog_id
        and time.monotonic() - last[1] < ANSWERED_HOLD_S
    )


def note_answered(title: str, dialog_id: str) -> None:
    if dialog_id in _TOGGLE_IDS:
        return  # a tick, not an answer: the next tick is welcome
    if len(_ANSWERED) >= _ANSWERED_MAX:
        _ANSWERED.clear()
    _ANSWERED[title] = (dialog_id, time.monotonic())
    note_ask_answered(title)


# --------------------------------------------------------------------------- #
# Which ask is this: a sequence number per session                             #
# --------------------------------------------------------------------------- #
# A dialog id is a digest of what the prompt looks like, so the same command
# asked twice in a row is the same id. ``seq`` counts the asks themselves:
# it goes up when another prompt comes up, and when a prompt that was
# answered is still (or again) on screen after its answer had time to land.
# ``/dialog`` and the row's ``asking`` carry it, a card is keyed on it, and
# ``/answer`` refuses a ``seq`` that is not the current one: a click on the
# card of ask N never answers an identical ask N+1.
_ASKS_LOCK = threading.Lock()
#: title -> {"seq", "shape", "answered"}: the ask last seen on its screen.
_ASKS: Dict[str, dict] = {}
#: How much of an option's label two reads of one prompt must share: a
#: narrower pane cuts a long label, a redraw can leave a stray character.
_SHAPE_LABEL_CHARS = 24


def _squash_all(text) -> str:
    return "".join(str(text or "").split())


def _ask_shape(body: dict) -> tuple:
    """What tells one prompt from another whatever width drew it: its kind,
    its command and question without whitespace, its step, and each
    option's key with the start of its label. An unparsed prompt has only
    its id."""
    opts = body.get("options") or []
    if not body.get("parsed") or not opts:
        return ("id", str(body.get("id") or ""))
    return (
        str(body.get("kind") or "dialog"),
        _squash_all(body.get("command")),
        _squash_all(body.get("question")),
        body.get("step") if isinstance(body.get("step"), int) else 0,
        tuple(
            (
                str(o.get("key") or ""),
                _squash_all(str(o.get("label") or "").split("…")[0])[
                    :_SHAPE_LABEL_CHARS
                ],
            )
            for o in opts
        ),
    )


def _same_shape(a: tuple, b: tuple) -> bool:
    """Two reads of ONE prompt? Kind, command, question and step equal, the
    same option keys, and (but for a select, whose typed-into row changes
    its label while the question stays) labels that agree on their start."""
    if a == b:
        return True
    if not a or not b or a[0] == "id" or b[0] == "id" or a[:4] != b[:4]:
        return False
    if len(a[4]) != len(b[4]):
        return False
    for (ka, la), (kb, lb) in zip(a[4], b[4]):
        if ka != kb:
            return False
        if a[0] == "select":
            continue
        if not (la and lb and (la.startswith(lb) or lb.startswith(la))):
            return False
    return True


def ask_seq(title: str, body: Optional[dict]) -> Optional[int]:
    """The sequence number of the ask ``body`` (a ``/dialog`` body read off
    ``title``'s screen just now) is, counting it as a NEW ask when it is
    another prompt than the last one seen, or the same prompt still on
    screen :data:`ANSWERED_HOLD_S` after it was answered (asked again, or
    the key was lost: either way it waits on the person again). A redraw of
    the same prompt (another width, another id) keeps its number, and so
    does a read that could not parse the screen after one that could. Starts at
    the clock, so numbers never repeat across a server restart. None when
    there is nothing to number. Never raises."""
    try:
        if not isinstance(body, dict) or not body.get("id"):
            return None
        shape = _ask_shape(body)
        now = time.monotonic()
        with _ASKS_LOCK:
            rec = _ASKS.get(title)
            if rec is None:
                if len(_ASKS) >= _ANSWERED_MAX:
                    _ASKS.clear()
                rec = _ASKS[title] = {
                    "seq": int(time.time()),
                    "shape": shape,
                    "answered": 0.0,
                }
            elif shape[0] == "id" and rec["shape"][0] != "id":
                # A read that could not PARSE the screen, after one that
                # could: no new ask. The row's read (the probe's capture,
                # wrapped lines not joined) fails on a prompt the pane's
                # width wraps while ``/dialog``'s read of the same screen
                # parses it; the two alternating took the number up every
                # few seconds, and every card and answer keyed on it went
                # stale ("the prompt changed"). ``/answer`` still compares
                # the dialog id, so a click never lands on another prompt.
                pass
            elif not _same_shape(rec["shape"], shape):
                rec.update(seq=rec["seq"] + 1, shape=shape, answered=0.0)
            elif rec["answered"] and now - rec["answered"] >= ANSWERED_HOLD_S:
                rec.update(seq=rec["seq"] + 1, shape=shape, answered=0.0)
            return rec["seq"]
    except Exception:  # noqa: BLE001 — a number is a nicety, never a failure
        return None


def note_ask_answered(title: str) -> None:
    """``title``'s current ask got a settling answer (``/answer``, a key
    typed into its terminal): the same prompt seen once the hold has passed
    is the next ask."""
    with _ASKS_LOCK:
        rec = _ASKS.get(title)
        if rec is not None and not rec["answered"]:
            rec["answered"] = time.monotonic()


#: How long the mark of an answered ask (:func:`mark_ask_answered`) can hide
#: its card while the row still shows that very prompt. The row catches up
#: when the agent's next hook fires or the screen is read again, a moment
#: after the answer or a few seconds when a tool runs; a new prompt shows at
#: once whatever the mark says.
ASK_MARK_S = 30.0
#: title -> (dialog id or None, ask number or None, monotonic time).
_ASK_MARKS: Dict[str, Tuple[Optional[str], Optional[int], float]] = {}


def mark_ask_answered(title: str, dialog_id=None, seq=None) -> None:
    """The answer path's own mark: ``title``'s ask (``dialog_id`` / ``seq``,
    either None when the answer named none: the ask up now) is answered.
    :func:`ask_is_answered` then keeps its card off the list until the row
    shows another prompt, instead of until the row is read again."""
    if seq is None:
        with _ASKS_LOCK:
            rec = _ASKS.get(title)
            seq = rec["seq"] if rec is not None else None
    if len(_ASK_MARKS) >= _ANSWERED_MAX:
        _ASK_MARKS.clear()
    _ASK_MARKS[title] = (dialog_id, seq, time.monotonic())


def ask_is_answered(title: str, asking) -> bool:
    """Whether the ask a row shows (its ``asking``: ``dialog_id``, ``seq``)
    is the one :func:`mark_ask_answered` marked, under :data:`ASK_MARK_S`
    ago. Another dialog id or another ask number is a new prompt: the mark
    is dropped. Never raises."""
    try:
        mark = _ASK_MARKS.get(title)
        if mark is None:
            return False
        did, seq, at = mark
        asking = asking if isinstance(asking, dict) else {}
        shown_id, shown_seq = asking.get("dialog_id"), asking.get("seq")
        if (
            time.monotonic() - at > ASK_MARK_S
            or (did is not None and shown_id not in (None, did))
            or (seq is not None and shown_seq not in (None, seq))
        ):
            _ASK_MARKS.pop(title, None)
            return False
        return True
    except Exception:  # noqa: BLE001 — unknown reads as "still asking"
        return False


def answered_off(rows):
    """``rows`` with an ask the answer path marked answered
    (:func:`mark_ask_answered`) read as the agent working on: Needs you and
    Waiting leave it out with the answer, not when the row is next read
    (the agent's next hook, or its screen read again: up to seconds later).
    A row showing another prompt is left as it is. Copies; never raises."""
    if not _ASK_MARKS:
        return rows
    out = []
    for row in rows:
        try:
            if (
                str(row.get("activity") or "") == "clarify"
                and isinstance(row.get("asking"), dict)
                and ask_is_answered(str(row.get("title") or ""), row["asking"])
            ):
                row = dict(row, activity="working", asking=None)
        except Exception:  # noqa: BLE001
            pass
        out.append(row)
    return out


def parse_answer_seq(payload) -> Tuple[Optional[int], Optional[str]]:
    """``/answer``'s optional ``seq`` (the ask's number, from ``/dialog`` or
    the row's ``asking``) → ``(seq, error)``."""
    payload = payload if isinstance(payload, dict) else {}
    seq = payload.get("seq")
    if seq is None:
        return None, None
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 0:
        return None, "seq must be a non-negative integer"
    return seq, None


#: Scrollback rows :func:`current_dialog` reads above the screen when the
#: dialog's top has scrolled off it.
DIALOG_BACK_ROWS = 40


_FIRST_OPTION = re.compile(r"^\s*(?:[❯›>]\s*)?1[.)]\s", re.M)


def _options_on_screen(screen: str) -> bool:
    """A numbered first option is on the visible screen: only then is a
    dialog whose top scrolled away worth reading from the scrollback."""
    from backend.providers import dialogs

    return bool(_FIRST_OPTION.search(dialogs.strip_ansi(screen or "")))


_NUMBERED_ROW = re.compile(r"^\s*(?:[❯›>]\s*)?(\d{1,2})[.)]\s+(\S.*)$", re.M)


def _numbered_rows(screen: str) -> Dict[int, str]:
    """The numbered rows on the visible screen, ``{number: text}``."""
    from backend.providers import dialogs

    return {
        int(n): " ".join(text.split())
        for n, text in _NUMBERED_ROW.findall(dialogs.strip_ansi(screen or ""))
    }


def _tail_visible(parsed: dict, screen: str) -> bool:
    """The first options scrolled off a very short pane (a tile ten rows
    high) and the rest are on it: each option from the lowest number on the
    screen down is there under its own number, so the scrollback parse is
    the dialog now showing, never an older answered one above it."""
    rows = _numbered_rows(screen)
    opts = parsed.get("options") or []
    if not rows or not opts:
        return False
    low = min(rows)
    seen = 0
    for o in opts:
        key = str(o.get("key") or "")
        if not key.isdigit():
            return False
        if int(key) < low:
            continue
        label = " ".join(str(o.get("label") or "").split())[:12]
        if not label or not rows.get(int(key), "").startswith(label):
            return False
        # Every question ends in these two: they tell no two apart.
        if not label.startswith(("Type somethi", "Chat about t")):
            seen += 1
    return seen > 0


def _labels_visible(parsed: dict, screen: str) -> bool:
    """Every option the scrollback parse found is on the visible screen, so
    it is the dialog now showing, never an older answered one above it."""
    from backend.providers import dialogs

    flat = " ".join(dialogs.strip_ansi(screen or "").split())
    opts = parsed.get("options") or []
    return bool(opts) and all(
        " ".join(str(o.get("label") or "").split())[:12] in flat for o in opts
    )


def _parse_dialog(program: str, screen: str) -> Optional[dict]:
    from backend import providers

    try:
        parsed = providers.resolve(program or "").parse_dialog(screen)
    except Exception:  # noqa: BLE001 — a parser bug reads as "unparsed"
        return None
    return parsed if isinstance(parsed, dict) else None


def current_dialog(name: str, program: str) -> Tuple[Optional[dict], Optional[str]]:
    """The dialog on tmux session ``name``'s visible screen as the ``/dialog``
    body (see :func:`backend.providers.dialogs.describe`) → ``(body, error)``.

    The session's provider parses it (:meth:`parse_dialog`); a provider with
    no parser, or one that raises, gives the unparsed body. The capture keeps
    the colour escapes (the parsers strip them): an option list whose
    selection is drawn by colour alone needs them for its ``keys``. ``error``
    is the capture's failure (the pane is gone or tmux refused)."""
    from backend import providers
    from backend.providers import dialogs

    screen, err = capture_screen(name, colors=True)
    if err is not None:
        return None, err
    parsed = _parse_dialog(program, screen)
    if parsed is None and _numbered_rows(screen):
        # A short pane (a grid tile, a phone) can scroll the dialog's top
        # rule and heading off the screen while its options, or the last of
        # them, are still on it: read again with a few rows of scrollback
        # above.
        more, err2 = capture_screen(name, colors=True, back=DIALOG_BACK_ROWS)
        if err2 is None and more:
            again = _parse_dialog(program, more)
            if again is not None and (
                _labels_visible(again, screen)
                if _options_on_screen(screen)
                else _tail_visible(again, screen)
            ):
                parsed, screen = again, more
    # A plan waiting for a go carries the plan (core.plan_card).
    from backend.web.core import plan_card as _plan_card

    if (
        parsed is None
        and _options_on_screen(screen)
        and _plan_card.options_look_planned(screen)
    ):
        # A plan longer than the screen took the prompt's heading with it:
        # read as deep as a plan goes.
        deep, err3 = capture_screen(name, colors=True, back=_plan_card.BACK_ROWS)
        if err3 is None and deep:
            again = _parse_dialog(program, deep)
            if again is not None and _labels_visible(again, screen):
                parsed, screen = again, deep
    body = dialogs.describe(parsed, screen)

    body = _plan_card.enrich(
        body,
        screen,
        name,
        more=lambda: capture_screen(name, back=_plan_card.BACK_ROWS)[0],
    )
    if body.get("multi"):
        if len(_TOGGLE_IDS) >= _ANSWERED_MAX:
            _TOGGLE_IDS.clear()
        _TOGGLE_IDS[body["id"]] = True
    return body, None


#: Ceilings on one voice dictation batch (``/send {"voice": true, "submit":
#: false, "erase": n}``): the characters taken back and the characters typed.
#: A batch is what the desktop's recognizer changed in ~30 ms — a phrase's
#: guess corrected — so these are generous.
MAX_DICTATION_ERASE = 2000
MAX_DICTATION_TEXT = 2000


def parse_dictation(text: str, erase) -> Tuple[int, Optional[str]]:
    """``(erase, error)`` for a voice dictation batch: ``erase`` a whole
    number of characters to take back (0 to :data:`MAX_DICTATION_ERASE`;
    a bool is not a number), ``text`` one line of words — no control
    character (a newline would submit, an Escape interrupt) and at most
    :data:`MAX_DICTATION_TEXT` characters — and not both empty."""
    if isinstance(erase, bool) or not isinstance(erase, int):
        return 0, "erase must be a whole number of characters"
    if erase < 0 or erase > MAX_DICTATION_ERASE:
        return 0, "erase must be 0 to %d" % MAX_DICTATION_ERASE
    if len(text) > MAX_DICTATION_TEXT:
        return 0, "dictation text is limited to %d characters" % MAX_DICTATION_TEXT
    if _CONTROL_CHARS.search(text):
        return 0, "dictation text can't hold control characters"
    if not erase and not text:
        return 0, "empty message"
    return erase, None


def dictation_argv(name: str, erase: int, text: str) -> List[str]:
    """ONE tmux invocation that takes back ``erase`` characters (the BSpace
    key, ×``erase``) and then types ``text`` literally — a correction lands
    whole, with no other typer between its halves.

    tmux reads an argument that ENDS in ``;`` as a command separator (even a
    lone ``send-keys -l -- "fix it;"`` loses the ``;``), so trailing
    semicolons go as their hex key (``-H 3b``) after the literal text."""
    argv: List[str] = ["tmux"]

    def cmd(*args: str) -> None:
        if len(argv) > 1:
            argv.append(";")
        argv.extend(["send-keys", "-t", exact_pane_target(name), *args])

    if erase:
        cmd(*(["BSpace"] * erase))
    body = text.rstrip(";")
    if body:
        cmd("-l", "--", body)
    if len(text) > len(body):
        cmd("-H", *(["3b"] * (len(text) - len(body))))
    return argv


def send_dictation(name: str, erase: int, text: str) -> bool:
    """Take back ``erase`` characters, then type ``text`` (no Enter) into the
    agent tmux session ``name`` in one tmux call (:func:`dictation_argv`),
    under the session's typing lock. False when tmux errored (the session is
    gone). The caller (the server's voice gate) has checked for a dialog."""
    if not name:
        return False
    if _input_hold.reason(name):  # moving between devices: nothing typed
        return False
    if not erase and not text:
        return True
    with _agent_sessions._typing_lock(name):
        done = _proc.run_capped(
            dictation_argv(name, erase, text),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=_TMUX_TIMEOUT,
        )
    return done.returncode == 0


def send_answer(name: str, text: str, keys: List[str]) -> bool:
    """Type ``text`` literally (no Enter), then press each key in order.

    False when the tmux session is gone or any send errored (keys after a
    failure are not sent — a half-driven dialog should stop, not guess).
    """
    if not name:
        return False
    if _input_hold.reason(name):  # moving between devices: nothing typed
        return False
    exists = (
        _proc.run_capped(
            ["tmux", "has-session", "-t=" + name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=_TMUX_TIMEOUT,
        ).returncode
        == 0
    )
    if not exists:
        return False
    # ``--``: an answer that starts with '-' is text, never a tmux flag (it
    # used to be parsed as one — rejected, or silently dropped while the keys
    # still went out). The lock keeps another typer out of the text-to-keys gap.
    with _agent_sessions._typing_lock(name):
        if text:
            typed = _proc.run_capped(
                _agent_sessions.literal_keys_argv(name, text),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=_TMUX_TIMEOUT,
            )
            if typed.returncode != 0:
                return False
            if keys:
                time.sleep(_TEXT_KEY_GAP_S)
        for i, key in enumerate(keys):
            if i:
                time.sleep(_KEY_GAP_S)
            pressed = _proc.run_capped(
                ["tmux", "send-keys", "-t", exact_pane_target(name), key],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=_TMUX_TIMEOUT,
            )
            if pressed.returncode != 0:
                return False
    return True


# --------------------------------------------------------------------------- #
# Honest end states: "stopped by you" and "can't confirm it finished"
# --------------------------------------------------------------------------- #
# A turn that ends is not always a turn that FINISHED. Two endings the row's
# one state (frontend lib/sessionState.ts) tells apart from plain Idle:
#
# * **Stopped by you** — a person pressed Escape or Ctrl+C in the agent's
#   pane while it was working, and the turn ended right after. Neutral: not an
#   error, not "done". Recorded here from the pane's own input
#   (:func:`note_stop_key`, called by ``server._note_pane_input`` for every
#   keystroke a terminal sends); in memory, like the viewers it comes from.
# * **Can't confirm it finished** — the session reads idle, but not from the
#   CLI's own turn-end report: a CLI that reports its turns (hooks) left no
#   fresh report and the reading is the screen's guess, or the last probe of
#   the session could not be made and the reading is a carried-over one.
#   Shown as unconfirmed, never as done. Derived from the activity layer's
#   existing record (``agent_state.reading_is_authoritative`` /
#   ``last_probe`` / ``last_worked_at``): no new probe.

#: A lone Escape or Ctrl+C (a key, not the start of an escape sequence).
_STOP_INPUT = re.compile(rb"^[\x1b\x03]+$")
#: How soon after the stop key the turn must end to count as stopped by it,
#: and how much earlier the idle reading may be stamped (the reading lags).
STOP_WINDOW_S = 30.0
STOP_SKEW_S = 5.0
_STOPPED: Dict[str, float] = {}
_STOPPED_LOCK = threading.Lock()


def is_stop_input(data) -> bool:
    """Whether raw terminal input is a bare Escape / Ctrl+C. Never raises."""
    try:
        if isinstance(data, str):
            data = data.encode("utf-8", "replace")
        return bool(data) and _STOP_INPUT.match(bytes(data)) is not None
    except Exception:  # noqa: BLE001
        return False


def note_stop_key(
    title: str, data, activity: Optional[str], now: Optional[float] = None
) -> bool:
    """Record that a person pressed a stop key in ``title``'s pane while its
    agent read ``activity`` == ``"working"``. True when recorded. Never
    raises — a stamp must never cost a keystroke."""
    try:
        if activity != "working" or not is_stop_input(data):
            return False
        with _STOPPED_LOCK:
            _STOPPED[str(title)] = time.time() if now is None else float(now)
        return True
    except Exception:  # noqa: BLE001
        return False


def stopped_at(title: str) -> Optional[float]:
    with _STOPPED_LOCK:
        return _STOPPED.get(str(title or ""))


def forget_stop(title: str) -> None:
    with _STOPPED_LOCK:
        _STOPPED.pop(str(title or ""), None)


def stopped_by_you(title: str, activity: str, activity_since: float) -> Optional[float]:
    """The epoch of the stop key that ended ``title``'s current idle turn, or
    None: the agent reads idle, and that reading began within
    :data:`STOP_WINDOW_S` after the key (or a moment before it: the reading
    lags the screen). A later turn moves ``activity_since`` on, so an old
    stop never sticks to a new idle."""
    at = stopped_at(title)
    if at is None or activity != "idle" or not activity_since:
        return None
    if at - STOP_SKEW_S <= float(activity_since) <= at + STOP_WINDOW_S:
        return at
    return None


def end_unconfirmed(title: str, program: str, activity: str) -> Optional[str]:
    """Why ``title``'s idle reading can't confirm its turn finished, or None.

    Only for a session that has worked (a turn to finish) and reads idle:

    * ``"probe"`` — the last probe of its tmux session could not be made, so
      the idle is a carried-over reading, not an observation;
    * ``"no_report"`` — its CLI reports its turns (hooks), yet this idle did
      not come from such a report (or the exit marker, or a settled screen):
      the report is missing or old, and the idle is the screen's guess.

    A CLI that never reports its turns is not flagged: every idle of it is a
    screen reading, and calling all of them unconfirmed would say nothing.
    Never raises."""
    try:
        if activity != "idle":
            return None
        from backend.web.core import agent_state as _agent_state

        if _agent_state.last_worked_at(title) is None:
            return None
        if _agent_state.last_probe(title) == _agent_sessions.PROBE_UNKNOWN:
            return "probe"
        if _agent_state.reading_is_authoritative(title, "idle"):
            return None
        from backend import providers

        provider = providers.resolve(program or "")
        if not provider.reports_activity():
            return None
        return "no_report"
    except Exception:  # noqa: BLE001 — a row never fails over this
        return None


def end_state_fields(
    title: str, program: str, activity: str, activity_since: float
) -> dict:
    """The instance row's two end-state fields: ``stopped_by_you`` (epoch of
    the stop key, or None) and ``end_unconfirmed`` (``"probe"`` /
    ``"no_report"`` or None). A stop outranks the unconfirmed reading: the
    person knows why it ended. Dict reads only. Never raises."""
    try:
        stop = stopped_by_you(title, activity, activity_since)
    except Exception:  # noqa: BLE001
        stop = None
    return {
        "stopped_by_you": stop,
        "end_unconfirmed": None if stop else end_unconfirmed(title, program, activity),
    }
