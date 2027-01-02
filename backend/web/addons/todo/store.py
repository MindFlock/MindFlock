"""The to-do list's ONE store: ``todos.json`` + ``todos-history.json``.

Both files live in the Assistant's directory (``~/.mindflock-assistant/``,
moved by ``MINDFLOCK_ASSISTANT_DIR``). ``todos.json`` predates this package:
the Assistant's own ``claude`` edits it by hand, so every reader here
tolerates a hand-written row (``{"id", "text", "done"}`` and nothing else),
and every writer keeps the fields it was not told about — a field this module
does not know is carried through verbatim, never wiped.

Every read-modify-write runs under one process-wide lock (:data:`_LOCK`)
and a file lock (``todos.json.lock``: two servers sharing the Assistant
folder), and lands with an atomic replace, so the REST routes, the MCP tools
(over REST), the Assistant's compat routes, the reminder loop, the wait
watcher and the auto sources can all write at once without losing an
update. Every change that a person could see
emits ``addon.todo.changed`` on the shared bus (after the lock is released).

Order: the array order is the display order, kept in three tiers — ``high``,
normal, ``low`` — by a stable sort of the OPEN items into the open items' own
slots (a done item keeps its place). "Prioritize" moves an item to the end of
its new tier; "reorder" is the manual order within a tier.

History: a deleted item moves to ``todos-history.json`` (newest first, capped
at :data:`HISTORY_CAP`) with ``outcome: "removed"``. A done item stays in the
list (the Assistant reads it there) and is also SHOWN in history; once it has
been done for :data:`ARCHIVE_AFTER_S` it moves into the history file for good.
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from backend import compat as _compat
from backend.fsutil import atomic_write_text

#: Tier words. Absent (or ``"normal"`` on the wire) is the middle tier.
PRIORITIES = ("high", "low")
#: What an item asks of the person. Absent (``"task"`` on the wire) = a plain task.
KINDS = ("manual_test", "needs_you")
#: Who added it. Absent = ``"you"``.
SOURCES = ("you", "agent", "assistant", "verify", "flight", "run")
#: The sources the server USED to add on its own (copies of a Verify step, a
#: route's Wait-for-me stop, a team-run escalation). Nothing adds them any
#: more — the To-do dialog's Blocking group shows those asks live — and
#: ``auto.py``'s pass closes any still open (docs/vision/todo.md "Dedupe").
AUTO_SOURCES = ("verify", "flight", "run")
#: The key prefix of a follow-up's needs-you item (``followup/store.py``
#: ``todo_key``). The follow-up's own card shows it in the To-do window, so
#: the mirror never counts (badge, counts): one thing, counted once.
FOLLOWUP_KEY_PREFIX = "followup:"
#: Reminder fields the server owns (see :func:`remind_at`).
REMINDER_FIELDS = ("snoozed_until", "dismissed_at", "notified_at")
#: Fields a writer may set from outside (POST / PATCH / the MCP tools).
TEXT_FIELDS = ("details", "session", "key", "link")

MAX_TEXT = 1000
MAX_DETAILS = 20000
MAX_SHORT = 500  # session / key / link / pr_url
#: An agent's to-do can name the branch and PR it is about, and the steps
#: that check it (add_todo steps / branch / pr_url; docs/vision/todo.md).
MAX_BRANCH = 250
MAX_STEPS = 30
MAX_STEP_TEXT = 1000
MAX_BATCH = 50
HISTORY_CAP = 2000
#: A done item older than this leaves todos.json for the history file.
ARCHIVE_AFTER_S = 7 * 86400.0
OUTCOMES = ("done", "removed")

#: The to-do's chat (``thread``): the person's questions about it and the
#: answers of the agent that added it (``ask.py``; docs/web-ui.md "Ask about
#: a to-do"). Who said it: ``you`` (the person) or ``agent``.
THREAD_ROLES = ("you", "agent")
#: One message of the thread, and how many a to-do keeps (the oldest go).
MAX_MESSAGE = 4000
MAX_THREAD = 60
#: What an answer may rewrite of the to-do it answers (``amended``).
AMEND_FIELDS = ("text", "details")
#: A thread message's optional ``kind``: ``check`` = part of an agent check
#: (the person's "Have an agent check" and the agent's report).
MSG_KINDS = ("check",)

#: An agent check (``check.py``; docs/web-ui.md "Have an agent check"): the
#: person handed the to-do to an agent, which does or verifies it and reports
#: with ``update_todo(answer=…)``. ``check`` on the item: ``{session, state,
#: at, how, reported_at?}``. ``working`` while the agent is on it; its report
#: makes it ``done`` (it checked the to-do off) or ``needs_you`` (the person
#: still has to act); ``stopped`` = its session went away before it reported
#: (or it never started: ``error`` says why). ``starting``: claimed under the
#: store lock by the one caller about to start it (:func:`claim_checks`), so
#: a racing click / tick / approval sees it busy; replaced by ``working`` on
#: the start, put back on a failed one (:func:`release_checks`).
CHECK_STATES = ("working", "done", "needs_you", "stopped", "starting")
#: A ``starting`` claim older than this was left by a crash: it is free again.
STARTING_TTL_S = 300.0
#: How the check reached its agent: ``sent`` to the session that added the
#: to-do, or a ``new`` session started for it.
CHECK_HOW = ("sent", "new")

#: A reminder's local time, as the UI and the assistant write it.
DUE_FMT = "%Y-%m-%dT%H:%M"

#: A to-do that waits on an event and checks itself (``waits.py``; docs/
#: web-ui.md "Waits"): ``wait`` on the item is ``{on, pr_url?, at?,
#: delay_min?, state, since, met_at?, seen?, error?}``. ``on``: the PR merged,
#: the merged PR is live (``delay_min`` after the merge; absent = Verify's
#: deploy delay), or a local time. ``waiting`` until the watcher sees it
#: happen (``met``: an agent check starts, or the person is asked to approve
#: the one action first); ``cancelled`` when the person ticks the item done,
#: deletes it, or cancels the wait.
WAIT_ON = ("pr_merged", "live", "time")
WAIT_STATES = ("waiting", "met", "cancelled")
#: The ``on`` values that read a PR (and so need its URL).
WAIT_ON_PR = ("pr_merged", "live")
MAX_DELAY_MIN = 7 * 24 * 60
MAX_SEEN = 300
#: ``approval`` on the item: ``{what, approved_at?, declined_at?, note?}`` —
#: the one outward action (in plain words) the check would take, which the
#: person approves once before any agent starts (``note``: their why, when
#: they turned it down as not needed).
MAX_APPROVAL = 300

_KNOWN = frozenset(
    (
        "id",
        "text",
        "done",
        "priority",
        "kind",
        "source",
        "created_at",
        "done_at",
        "due",
        "thread",
        "check",
        "wait",
        "approval",
    )
    + TEXT_FIELDS
    + REMINDER_FIELDS
)
#: Stamped (``true``) on an item the SERVER closed because the thing it waited
#: on moved on (a follow-up left needs_you, an old auto copy was retired);
#: dropped when the item is reopened. Everything else that closes an item — a
#: tick, a delete — is a person's.
AUTO_CLOSED = "auto_closed"

#: Only on history entries; stripped when one is restored to the list.
_HISTORY_ONLY = ("closed_at", "outcome")

#: The one lock around every read-modify-write of either file.
_LOCK = threading.RLock()


class StoreError(RuntimeError):
    """A file exists but cannot be read as a list. Mutations refuse rather
    than write a fresh list over what is there (the Assistant may have left
    it half-edited); reads treat it as empty."""


# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #
def todos_path() -> Path:
    """``todos.json``. Resolved through the Assistant module at CALL time:
    it owns the directory (``ASSIST_DIR`` / ``ASSIST_TODOS``), and the tests
    of both addons point it at a tmp dir by patching it there — a copy taken
    at import would quietly keep writing to the real home directory."""
    from backend.web.addons import assistant as _assistant

    return Path(_assistant.ASSIST_TODOS)


def history_path() -> Path:
    """``todos-history.json``, next to ``todos.json``."""
    return todos_path().with_name("todos-history.json")


#: The atomic writer (a module attribute so a test can make it fail).
_write_text = atomic_write_text


# --------------------------------------------------------------------------- #
# Reminders (moved here from the Assistant; it re-exports these names)
# --------------------------------------------------------------------------- #
def norm_due(value) -> str:
    """A todo's ``due`` → ``"YYYY-MM-DDTHH:MM"`` in LOCAL time, or ``""``.

    Accepts that exact form, a full ISO 8601 stamp (seconds, ``Z`` or an
    offset — converted to local time), or epoch seconds; anything else is no
    reminder at all rather than a guess."""
    if value in (None, ""):
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return _dt.datetime.fromtimestamp(float(value)).strftime(DUE_FMT)
        except (OverflowError, OSError, ValueError):
            return ""
    text = str(value).strip()
    if not text:
        return ""
    try:
        stamp = _dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if stamp.tzinfo is not None:
        stamp = stamp.astimezone().replace(tzinfo=None)
    return stamp.strftime(DUE_FMT)


def due_epoch(item: dict) -> float:
    """The epoch seconds of ``item["due"]`` (local time), or 0."""
    due = str(item.get("due") or "")
    if not due:
        return 0.0
    try:
        return _dt.datetime.strptime(due, DUE_FMT).timestamp()
    except ValueError:
        return 0.0


def num(value) -> float:
    """A positive float, or 0."""
    try:
        out = float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return out if out > 0 else 0.0


def remind_at(item: dict) -> float:
    """When ``item`` should next pop up: its due time, or a later snooze; 0
    when it has no reminder, is done, or was dismissed for this due time."""
    if item.get("done"):
        return 0.0
    due = due_epoch(item)
    if not due:
        return 0.0
    if num(item.get("dismissed_at")) >= due:
        return 0.0
    return max(due, num(item.get("snoozed_until")))


def due_now(items: list, now: Optional[float] = None) -> list:
    """The todos whose reminder time has come (at it or any time after),
    oldest first — what the reminder dialog shows."""
    t = time.time() if now is None else now
    hits = [(remind_at(i), i) for i in items]
    return [i for at, i in sorted(hits, key=lambda x: x[0]) if at and at <= t]


# --------------------------------------------------------------------------- #
# Normalising
# --------------------------------------------------------------------------- #
def _opt_str(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def norm_item(raw: dict, index: int) -> dict:
    """One stored row → its canonical shape.

    ``{id, text, done}`` always; every optional field only when set (so a
    plain hand-written row reads back exactly as it was written); the
    reminder fields only alongside a ``due``; ``done_at`` only on a done
    item; and every field this module does not know, verbatim."""
    out: dict = {
        "id": str(raw.get("id") or "").strip() or "t%d" % index,
        "text": str(raw.get("text", "")),
        "done": bool(raw.get("done", False)),
    }
    details = raw.get("details")
    if isinstance(details, str) and details.strip():
        out["details"] = details
    priority = _opt_str(raw.get("priority")).lower()
    if priority in PRIORITIES:
        out["priority"] = priority
    kind = _opt_str(raw.get("kind")).lower()
    if kind in KINDS:
        out["kind"] = kind
    for key in ("session", "key", "link"):
        val = _opt_str(raw.get(key))
        if val:
            out[key] = val
    source = _opt_str(raw.get("source")).lower()
    if source in SOURCES:
        out["source"] = source
    created = num(raw.get("created_at"))
    if created:
        out["created_at"] = created
    done_at = num(raw.get("done_at"))
    if out["done"] and done_at:
        out["done_at"] = done_at
    due = norm_due(raw.get("due"))
    if due:
        out["due"] = due
        for key in REMINDER_FIELDS:
            val = num(raw.get(key))
            if val:
                out[key] = val
    thread = norm_thread(raw.get("thread"))
    if thread:
        out["thread"] = thread
    check = norm_check(raw.get("check"))
    if check:
        out["check"] = check
    steps = norm_steps(raw.get("steps"))
    if steps:
        out["steps"] = steps
    wait = norm_wait(raw.get("wait"))
    if wait:
        out["wait"] = wait
    approval = norm_approval(raw.get("approval"))
    if approval:
        out["approval"] = approval
    for key, val in raw.items():
        if key not in _KNOWN and key not in out and key != "steps":
            out[key] = val
    return out


def norm_steps(raw) -> List[dict]:
    """A stored ``steps`` list → ``[{text, expect, done}]``: a bare string is
    a step, a step without ``done`` (written before steps could be checked
    off) reads as not done, one with no text is dropped."""
    if not isinstance(raw, list):
        return []
    out: List[dict] = []
    for step in raw:
        if isinstance(step, str):
            step = {"text": step}
        if not isinstance(step, dict):
            continue
        text = step.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        expect = step.get("expect")
        row = dict(step)
        row["text"] = text
        row["expect"] = expect if isinstance(expect, str) else ""
        row["done"] = step.get("done") is True
        out.append(row)
    return out


def norm_thread(raw) -> List[dict]:
    """A stored ``thread`` → its canonical messages, oldest first: ``{role,
    text, at}`` plus ``from`` (the answering session) and ``amended`` (what
    an answer rewrote) when set. A malformed message is dropped, never the
    whole thread; only the newest :data:`MAX_THREAD` are kept."""
    if not isinstance(raw, list):
        return []
    out: List[dict] = []
    for msg in raw:
        if not isinstance(msg, dict):
            continue
        role = _opt_str(msg.get("role")).lower()
        text = msg.get("text")
        if role not in THREAD_ROLES or not isinstance(text, str) or not text.strip():
            continue
        row: dict = {"role": role, "text": text[:MAX_MESSAGE], "at": num(msg.get("at"))}
        sender = _opt_str(msg.get("from"))
        if sender:
            row["from"] = sender[:MAX_SHORT]
        amended = msg.get("amended")
        if isinstance(amended, list):
            fields = [f for f in AMEND_FIELDS if f in amended]
            if fields:
                row["amended"] = fields
        kind = _opt_str(msg.get("kind")).lower()
        if kind in MSG_KINDS:
            row["kind"] = kind
        out.append(row)
    return out[-MAX_THREAD:]


def norm_check(raw) -> dict:
    """A stored ``check`` → ``{session, state, at, how?, reported_at?,
    error?}``, or ``{}`` when it is malformed (an unknown state; no session,
    except on a ``stopped`` check that never started — the watcher's start
    failed — whose ``error`` says why)."""
    if not isinstance(raw, dict):
        return {}
    session = _opt_str(raw.get("session"))[:MAX_SHORT]
    state = _opt_str(raw.get("state")).lower()
    error = _opt_str(raw.get("error"))[:MAX_SEEN]
    if state not in CHECK_STATES or not (
        session or state == "starting" or (state == "stopped" and error)
    ):
        return {}
    out: dict = {"session": session, "state": state, "at": num(raw.get("at"))}
    claim = _opt_str(raw.get("claim"))[:32]
    if state in ("starting", "stopped") and claim:
        out["claim"] = claim  # whose start this is (claim_checks)
        if state == "stopped" and isinstance(raw.get("was_kind"), str):
            out["was_kind"] = raw["was_kind"] if raw["was_kind"] in KINDS else ""
    how = _opt_str(raw.get("how")).lower()
    if how in CHECK_HOW:
        out["how"] = how
    reported = num(raw.get("reported_at"))
    if reported:
        out["reported_at"] = reported
    if error:
        out["error"] = error
    return out


def norm_wait(raw) -> dict:
    """A stored ``wait`` → its canonical shape (see :data:`WAIT_ON`), or
    ``{}`` when it is malformed (an unknown ``on`` or state, a PR wait with
    no URL, a time wait with no time)."""
    if not isinstance(raw, dict):
        return {}
    on = _opt_str(raw.get("on")).lower()
    state = _opt_str(raw.get("state")).lower() or "waiting"
    if on not in WAIT_ON or state not in WAIT_STATES:
        return {}
    out: dict = {"on": on, "state": state, "since": num(raw.get("since"))}
    pr_url = _opt_str(raw.get("pr_url"))[:MAX_SHORT]
    if pr_url:
        out["pr_url"] = pr_url
    at = norm_due(raw.get("at")) if raw.get("at") else ""
    if at:
        out["at"] = at
    if (on in WAIT_ON_PR and not pr_url) or (on == "time" and not at):
        return {}
    delay = raw.get("delay_min")
    if on == "live" and isinstance(delay, (int, float)) and not isinstance(delay, bool):
        out["delay_min"] = max(0, min(int(delay), MAX_DELAY_MIN))
    for key in ("met_at", "error_since", "flagged_at"):
        val = num(raw.get(key))
        if val:
            out[key] = val
    for key in ("seen", "error"):
        val = _opt_str(raw.get(key))[:MAX_SEEN]
        if val:
            out[key] = val
    return out


def norm_approval(raw) -> dict:
    """A stored ``approval`` → ``{what, approved_at?, declined_at?, note?}``,
    or ``{}`` without a ``what``."""
    if not isinstance(raw, dict):
        return {}
    what = _opt_str(raw.get("what"))[:MAX_APPROVAL]
    if not what:
        return {}
    out: dict = {"what": what}
    for key in ("approved_at", "declined_at"):
        val = num(raw.get(key))
        if val:
            out[key] = val
    note = _opt_str(raw.get("note"))[:MAX_MESSAGE]
    if note and out.get("declined_at"):
        out["note"] = note
    return out


def waiting(item: dict) -> bool:
    """``item`` is open and its wait is still waiting."""
    wait = item.get("wait") if isinstance(item, dict) else None
    return (
        not item.get("done")
        and isinstance(wait, dict)
        and wait.get("state") == "waiting"
    )


#: Check states that hand the to-do back to the person.
CHECK_NEEDS_PERSON = ("needs_you", "stopped")


def stale_start(check, now: Optional[float] = None) -> bool:
    """``check`` is a ``starting`` claim older than :data:`STARTING_TTL_S`
    (by its ``at``): its start never finished — a crash, a restart. It is
    not busy, not handled, and the watcher marks it (:func:`mark_orphans`)."""
    if not isinstance(check, dict) or check.get("state") != "starting":
        return False
    t = time.time() if now is None else now
    return t - num(check.get("at")) > STARTING_TTL_S


def check_running(item: dict, now: Optional[float] = None) -> bool:
    """An agent check of ``item`` is starting (a live claim) or working."""
    check = item.get("check") if isinstance(item, dict) else None
    if not isinstance(check, dict):
        return False
    return check.get("state") == "working" or (
        check.get("state") == "starting" and not stale_start(check, now)
    )


def handled(item: dict, now: Optional[float] = None) -> bool:
    """MindFlock is handling ``item`` for the person, so it does not count as
    needs-you: its wait is waiting and no problem with it has been handed to
    the person (``flagged_at``: a PR closed unmerged, a lookup failing for
    30 minutes), or the wait was met and its agent check is starting or
    working. A check that needs the person (``needs_you``, ``stopped``) —
    or a ``starting`` claim gone stale (:func:`stale_start`) — makes the
    to-do theirs again, whatever its wait says."""
    if not isinstance(item, dict) or item.get("done"):
        return False
    wait = item.get("wait")
    if not isinstance(wait, dict):
        return False
    check = item.get("check") if isinstance(item.get("check"), dict) else {}
    if check.get("state") in CHECK_NEEDS_PERSON or stale_start(check, now):
        return False
    if wait.get("state") == "waiting":
        return not wait.get("flagged_at")
    return wait.get("state") == "met" and check.get("state") in ("starting", "working")


def waits_on_person(item: dict, now: Optional[float] = None) -> str:
    """Why ``item`` is stopped until the person acts, or ``""``.

    ``"approval"``: its wait happened and its one action still asks for the
    person's Approve (neither approved nor declined). ``"trouble"``: its
    wait or its agent check went wrong and came back to the person — a wait
    the server flagged (a PR closed unmerged, a lookup failing), a check
    that stopped, reported it needs the person, or never started. Never
    while an agent is on it, and never for a plain to-do of the person's
    own: nothing is stopped on those. This is what Needs you counts of Your
    list (core.outbox's ``todo`` rows); extensions/todo/waits.js
    ``wantsApproval`` / ``inTrouble`` say the same in the list itself."""
    if not isinstance(item, dict) or item.get("done") or is_followup_mirror(item):
        return ""
    wait = item.get("wait")
    if not isinstance(wait, dict) or check_running(item, now):
        return ""
    check = item.get("check") if isinstance(item.get("check"), dict) else {}
    approval = item.get("approval") if isinstance(item.get("approval"), dict) else {}
    asks = bool(approval.get("what")) and not approval.get("approved_at")
    declined = asks and bool(approval.get("declined_at"))
    if declined:
        return ""  # "I'll do it myself": their own to-do now
    if wait.get("state") == "met" and asks:
        return "approval"
    if stale_start(check, now):
        return "trouble"
    if wait.get("state") == "waiting":
        return "trouble" if wait.get("flagged_at") else ""
    if wait.get("state") == "met" and check.get("state") in CHECK_NEEDS_PERSON:
        return "trouble"
    return ""


def for_person(now: Optional[float] = None) -> List[dict]:
    """The to-dos that wait on the person (:func:`waits_on_person`), each
    ``{"id", "text", "why", "what", "since"}`` — never raises (an unreadable
    list reads as none)."""
    out: List[dict] = []
    try:
        items = list_items()
    except Exception:  # noqa: BLE001
        return out
    for item in items:
        why = waits_on_person(item, now)
        if not why:
            continue
        wait = item.get("wait") if isinstance(item.get("wait"), dict) else {}
        approval = (
            item.get("approval") if isinstance(item.get("approval"), dict) else {}
        )
        out.append(
            {
                "id": str(item.get("id") or ""),
                "text": str(item.get("text") or ""),
                "why": why,
                "what": str(approval.get("what") or "") if why == "approval" else "",
                "since": num(wait.get("met_at"))
                or num(wait.get("flagged_at"))
                or num(item.get("created_at")),
            }
        )
    return out


def checking(item: dict) -> str:
    """The session an agent check of ``item`` is in flight with, else ``""``."""
    check = item.get("check") if isinstance(item, dict) else None
    if isinstance(check, dict) and check.get("state") == "working":
        return str(check.get("session") or "")
    return ""


def waiting_question(item: dict) -> str:
    """The person's newest question when nobody has answered it yet, else
    ``""`` (the thread's last message is theirs)."""
    thread = item.get("thread") if isinstance(item, dict) else None
    if not isinstance(thread, list) or not thread:
        return ""
    last = thread[-1]
    if not isinstance(last, dict) or last.get("role") != "you":
        return ""
    return str(last.get("text") or "")


def _norm_list(data) -> List[dict]:
    """A parsed array → canonical rows, non-dicts skipped, ids made unique
    (a hand edit can duplicate one; every by-id operation needs one row)."""
    out: List[dict] = []
    seen: set = set()
    for i, raw in enumerate(data):
        if not isinstance(raw, dict):
            continue
        row = norm_item(raw, i)
        while row["id"] in seen:
            row["id"] += "_"
        seen.add(row["id"])
        out.append(row)
    return out


def norm_history(raw: dict, index: int) -> dict:
    """One history entry: the item, plus ``closed_at`` and ``outcome``."""
    row = norm_item(raw, index)
    row["closed_at"] = num(raw.get("closed_at"))
    outcome = _opt_str(raw.get("outcome")).lower()
    row["outcome"] = outcome if outcome in OUTCOMES else "removed"
    return row


def compat(item: dict) -> dict:
    """The row as the Assistant's ``/api/assistant/todos`` routes have always
    returned it: no server bookkeeping stamps (``created_at`` / ``done_at``)."""
    return {k: v for k, v in item.items() if k not in ("created_at", "done_at")}


def _tier(item: dict) -> int:
    p = item.get("priority")
    return 0 if p == "high" else 2 if p == "low" else 1


def tier_sorted(items: List[dict]) -> List[dict]:
    """A stable sort of the OPEN items by tier, into the open items' own
    slots; a done item keeps its place."""
    slots = [i for i, it in enumerate(items) if not it.get("done")]
    ordered = sorted((items[i] for i in slots), key=_tier)
    out = list(items)
    for slot, item in zip(slots, ordered):
        out[slot] = item
    return out


def is_followup_mirror(item: dict) -> bool:
    """A follow-up's needs-you item (see :data:`FOLLOWUP_KEY_PREFIX`)."""
    return str(item.get("key") or "").startswith(FOLLOWUP_KEY_PREFIX)


def counts(items: List[dict]) -> Dict[str, int]:
    """``{"open", "needs_you", "high", "waiting"}`` over the OPEN items, a
    follow-up's mirror left out (its follow-up is the thing; see
    :func:`badge`). An item MindFlock is handling (:func:`handled`: waiting
    on an event, or its agent check running) is never ``needs_you``;
    ``waiting`` counts every such handled item, so ``open - waiting`` is
    what is left for the person to look at."""
    open_items = [i for i in items if not i.get("done") and not is_followup_mirror(i)]
    return {
        "open": len(open_items),
        "needs_you": sum(
            1 for i in open_items if i.get("kind") in KINDS and not handled(i)
        ),
        "high": sum(1 for i in open_items if i.get("priority") == "high"),
        "waiting": sum(1 for i in open_items if handled(i)),
    }


# --------------------------------------------------------------------------- #
# Files
# --------------------------------------------------------------------------- #
def _read_array(path: Path, strict: bool, what: str) -> list:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except OSError as err:
        if strict:
            raise StoreError("%s can't be read: %s" % (what, err))
        return []
    if not raw.strip():
        return []
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        if strict:
            raise StoreError(
                "%s is not valid JSON — fix it (or empty it) and try again" % what
            )
        return []
    if not isinstance(data, list):
        if strict:
            raise StoreError("%s is not a JSON array" % what)
        return []
    return data


def _read_items(strict: bool = False) -> List[dict]:
    return _norm_list(_read_array(todos_path(), strict, "todos.json"))


def _read_history(strict: bool = False) -> List[dict]:
    data = _read_array(history_path(), strict, "todos-history.json")
    return [norm_history(d, i) for i, d in enumerate(data) if isinstance(d, dict)]


def _dump(path: Path, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_text(path, json.dumps(rows, indent=2) + "\n")


def _hist_entry(item: dict, outcome: str, closed_at: float) -> dict:
    out = dict(item)
    out["closed_at"] = closed_at
    out["outcome"] = outcome
    return out


def _new_id(taken: set) -> str:
    while True:
        tid = uuid.uuid4().hex[:8]
        if tid not in taken:
            return tid


# --------------------------------------------------------------------------- #
# The transaction
# --------------------------------------------------------------------------- #
class _Tx:
    """One read-modify-write: the list (read strictly), the history (read on
    first touch), and what changed. ``reason`` set = a change worth an
    ``addon.todo.changed``; ``dirty`` alone = write without announcing."""

    def __init__(self, now: float) -> None:
        self.now = now
        self.items: List[dict] = _read_items(strict=True)
        self._history: Optional[List[dict]] = None
        self.history_dirty = False
        self.dirty = False
        self.reason = ""
        self.id = ""

    @property
    def history(self) -> List[dict]:
        if self._history is None:
            self._history = _read_history(strict=True)
        return self._history

    def changed(self, reason: str, tid: str = "") -> None:
        self.dirty = True
        if not self.reason:
            self.reason, self.id = reason, tid

    def to_history(self, item: dict, outcome: str, closed_at: float) -> None:
        self.history.insert(0, _hist_entry(item, outcome, closed_at))
        self.history_dirty = True

    def find(self, tid: str) -> Optional[dict]:
        return next((i for i in self.items if i["id"] == tid), None)

    def taken_ids(self) -> set:
        ids = {i["id"] for i in self.items}
        if self._history is not None:
            ids |= {h["id"] for h in self._history}
        return ids

    def move_to_end(self, item: dict) -> None:
        """To the end of the array, so the tier sort puts it last in its tier."""
        self.items = [i for i in self.items if i is not item] + [item]


def _finish(tx: _Tx) -> None:
    """Stamps, archive, tier order — what every write leaves behind."""
    now = tx.now
    for item in tx.items:
        if not num(item.get("created_at")):
            item["created_at"] = now  # first sight of a hand-written row
        if item.get("done"):
            if not num(item.get("done_at")):
                item["done_at"] = now  # the Assistant ticked it by hand
            _cancel_wait(item)  # ticked done, by whoever: nothing to wait for
        else:
            item.pop("done_at", None)
            item.pop(AUTO_CLOSED, None)  # reopened: no longer the server's close
    old = [
        i
        for i in tx.items
        if i.get("done") and now - num(i.get("done_at")) > ARCHIVE_AFTER_S
    ]
    if old:
        gone = {id(i) for i in old}
        tx.items = [i for i in tx.items if id(i) not in gone]
        for item in old:
            tx.to_history(item, "done", num(item.get("done_at")))
        if not tx.reason:
            tx.reason, tx.id = "archived", old[0]["id"]
        tx.dirty = True
    tx.items = tier_sorted(tx.items)
    if tx.history_dirty:
        hist = sorted(tx.history, key=lambda h: -num(h.get("closed_at")))
        tx._history = hist[:HISTORY_CAP]


def _emit_changed(reason: str, tid: str, c: Dict[str, int]) -> None:
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(
            "addon.todo.changed",
            data={
                "reason": reason,
                "id": tid,
                "open": c["open"],
                "needs_you": c["needs_you"],
            },
        )
    except Exception:  # noqa: BLE001 — clients also poll; never fail a write
        pass


@contextlib.contextmanager
def _file_lock():
    """An advisory lock on ``todos.json.lock`` beside the list. Two servers
    can share one list (an installed one and a dev one): the thread lock
    covers only this process, and a wait both flipped to met would start its
    check twice. The follow-up store's lock, the same way; best effort — no
    lock file, no cross-process lock."""
    path = todos_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(str(path) + ".lock", "a+")
    except OSError:
        yield
        return
    try:
        try:
            _compat.flock(fh, _compat.LOCK_EX)
        except OSError:
            pass
        yield
    finally:
        try:
            _compat.flock(fh, _compat.LOCK_UN)
        except OSError:
            pass
        fh.close()


def _transact(fn: Callable[[_Tx], object], announce: bool = True):
    """Run ``fn(tx)`` under the locks (this process's and the file's); write
    what it changed; emit after."""
    with _LOCK, _file_lock():
        tx = _Tx(time.time())
        result = fn(tx)
        if not (tx.dirty or tx.history_dirty):
            return result
        _finish(tx)
        if tx.history_dirty:
            _dump(history_path(), tx.history)
        _dump(todos_path(), tx.items)
        reason, tid, c = tx.reason, tx.id, counts(tx.items)
    if reason and announce:
        _emit_changed(reason, tid, c)
    return result


# --------------------------------------------------------------------------- #
# Validation (the REST + MCP input)
# --------------------------------------------------------------------------- #
def _check_str(body: dict, key: str, limit: int) -> Optional[str]:
    """The stripped string at ``body[key]``, ``None`` when absent."""
    if key not in body or body[key] is None:
        return None
    val = body[key]
    if not isinstance(val, str):
        raise ValueError("%s must be a string" % key)
    val = val.strip()
    if len(val) > limit:
        raise ValueError("%s is too long (max %d characters)" % (key, limit))
    return val


def _clean_fields(body: dict, allowed: Tuple[str, ...]) -> dict:
    """The fields of ``body`` in ``allowed``, validated → their stored form
    (``""`` = clear the field). Raises ``ValueError`` with the reason."""
    out: dict = {}
    if "text" in allowed:
        text = _check_str(body, "text", MAX_TEXT)
        if text is not None:
            if not text:
                raise ValueError("text can't be empty")
            out["text"] = text
    if "details" in allowed:
        val = body.get("details")
        if val is not None:
            if not isinstance(val, str):
                raise ValueError("details must be a string")
            if len(val) > MAX_DETAILS:
                raise ValueError(
                    "details is too long (max %d characters)" % MAX_DETAILS
                )
            out["details"] = val.strip("\n")
    for key in ("session", "key", "link"):
        if key in allowed:
            val = _check_str(body, key, MAX_SHORT)
            if val is not None:
                out[key] = val
    if "priority" in allowed:
        val = _check_str(body, "priority", 20)
        if val is not None:
            val = val.lower()
            if val not in PRIORITIES + ("", "normal"):
                raise ValueError("priority must be high, normal or low")
            out["priority"] = "" if val == "normal" else val
    if "kind" in allowed:
        val = _check_str(body, "kind", 20)
        if val is not None:
            val = val.lower()
            if val not in KINDS + ("", "task"):
                raise ValueError("kind must be task, manual_test or needs_you")
            out["kind"] = "" if val == "task" else val
    if "source" in allowed:
        val = _check_str(body, "source", 20)
        if val is not None:
            val = val.lower()
            if val not in SOURCES + ("",):
                raise ValueError("source must be one of %s" % ", ".join(SOURCES))
            out["source"] = val
    if "due" in allowed and "due" in body and body["due"] is not None:
        raw = body["due"]
        due = norm_due(raw)
        if raw not in ("",) and not due:
            raise ValueError("due must be a local time like 2026-11-10T09:00")
        out["due"] = due
    if "branch" in allowed:
        val = _check_str(body, "branch", MAX_BRANCH)
        if val is not None:
            out["branch"] = val
    if "pr_url" in allowed:
        val = _check_str(body, "pr_url", MAX_SHORT)
        if val is not None:
            out["pr_url"] = val
    if "wait" in allowed and "wait" in body and body["wait"] is not None:
        out["wait"] = clean_wait(body["wait"])
    if "approval" in allowed and "approval" in body and body["approval"] is not None:
        out["approval"] = clean_approval(body["approval"])
    if "steps" in allowed and body.get("steps") is not None:
        out["steps"] = clean_steps(body["steps"])
    if "step" in allowed and body.get("step") is not None:
        if "steps" in out:
            raise ValueError("send steps (the whole list) or step (one), not both")
        out["step"] = clean_step_toggle(body["step"])
    if "done" in allowed and "done" in body:
        if not isinstance(body["done"], bool):
            raise ValueError("done must be true or false")
        out["done"] = body["done"]
    return out


NEW_FIELDS = (
    "text",
    "details",
    "priority",
    "kind",
    "session",
    "source",
    "key",
    "link",
    "due",
    "steps",
    "branch",
    "pr_url",
    "wait",
    "approval",
)
PATCH_FIELDS = (
    "text",
    "details",
    "priority",
    "done",
    "due",
    "kind",
    "session",
    "link",
    "steps",
    "step",
    "branch",
    "pr_url",
)
#: Set only by ``POST /api/todo/items/<id>/wait`` (and when an item is
#: added): a PATCH carrying one is refused, so a wait cannot be re-armed and
#: an approval cannot be stripped or rewritten behind the person's back.
WAIT_ONLY_FIELDS = ("wait", "approval")
#: What a GitHub pull request link looks like (a wait reads the PR by it).
PR_URL_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/[^/\s?#]+/[^/\s?#]+/pulls?/\d+(?:[/?#].*)?$",
    re.I,
)
PR_URL_HINT = (
    "a GitHub pull request link like https://github.com/<owner>/<repo>/pull/<number>"
)


def check_pr_url(url: str) -> str:
    """``url`` when it is a GitHub PR link, else ``ValueError`` saying what
    one looks like (an issue, a commit, another host can never be read as a
    merge)."""
    url = (url or "").strip()
    if not PR_URL_RE.match(url):
        raise ValueError(
            "a wait on a merge or a deploy needs %s, not %r" % (PR_URL_HINT, url[:200])
        )
    return url


def clean_wait(raw) -> object:
    """A wait to set, validated → ``{on, pr_url?, at?, delay_min?}`` (the
    store arms it: :func:`_arm_wait`), or ``""`` to drop the wait. A PR wait
    without a ``pr_url`` is checked against the item's own ``pr_url`` when it
    is armed. Raises ``ValueError``."""
    if raw in ("", {}):
        return ""
    if not isinstance(raw, dict):
        raise ValueError("wait must be {on, pr_url?, at?, delay_min?}")
    on = raw.get("on")
    if not isinstance(on, str) or on.strip().lower() not in WAIT_ON:
        raise ValueError("wait.on must be pr_merged, live or time")
    on = on.strip().lower()
    out: dict = {"on": on}
    pr_url = _check_str(raw, "pr_url", MAX_SHORT)
    if pr_url:
        if on not in WAIT_ON_PR:
            raise ValueError("wait.pr_url goes with on: pr_merged or live only")
        out["pr_url"] = check_pr_url(pr_url)
    if on == "time":
        at = raw.get("at")
        due = norm_due(at) if isinstance(at, (str, int, float)) else ""
        if not due:
            raise ValueError(
                "a wait on a time needs at: a local time like 2026-11-10T09:00"
            )
        out["at"] = due
    elif raw.get("at") not in (None, ""):
        raise ValueError("wait.at goes with on: time only")
    delay = raw.get("delay_min")
    if delay is not None:
        if on != "live":
            raise ValueError("wait.delay_min goes with on: live only")
        if isinstance(delay, bool) or not isinstance(delay, int):
            raise ValueError("wait.delay_min must be whole minutes")
        if delay < 0 or delay > MAX_DELAY_MIN:
            raise ValueError("wait.delay_min must be 0 to %d" % MAX_DELAY_MIN)
        out["delay_min"] = delay
    return out


def clean_approval(raw) -> object:
    """``{what}`` (the one action, in plain words) → ``{"what"}``, or ``""``
    to drop the approval. Raises ``ValueError``."""
    if raw in ("", {}):
        return ""
    if isinstance(raw, str):
        raw = {"what": raw}
    if not isinstance(raw, dict):
        raise ValueError("approval must be {what}")
    what = raw.get("what")
    if not isinstance(what, str):
        raise ValueError("approval.what must say the one action, in plain words")
    what = " ".join(what.split())  # one line: what the person reads is what runs
    if not what:
        raise ValueError("approval.what must say the one action, in plain words")
    if len(what) > MAX_APPROVAL:
        raise ValueError(
            "approval.what is too long (max %d characters): name the one action"
            % MAX_APPROVAL
        )
    return {"what": what}


class StepConflict(ValueError):
    """A one-step toggle (``{"step": …}``) that no longer matches the
    to-do's steps: the list changed under it (the route's 409)."""


def clean_step_toggle(raw) -> dict:
    """A PATCH's ``step``: ``{index, text, done}`` — check off (or clear)
    ONE step without resending the list. ``text`` is the step's text as the
    client saw it; the write is refused (:class:`StepConflict`) when the
    step at ``index`` no longer has it. Raises ``ValueError``."""
    if not isinstance(raw, dict):
        raise ValueError("step must be {index, text, done}")
    index = raw.get("index")
    if isinstance(index, bool) or not isinstance(index, int) or index < 0:
        raise ValueError("step.index must be a step's position (0, 1, …)")
    if index >= MAX_STEPS:
        raise ValueError("step.index is past the last step")
    text = raw.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("step.text must be the step's text (to match it)")
    if not isinstance(raw.get("done"), bool):
        raise ValueError("step.done must be true or false")
    return {"index": index, "text": text.strip(), "done": raw["done"]}


def clean_steps(raw) -> object:
    """A to-do's check-it-yourself steps → ``[{text, expect, done}]``
    (``""`` clears them; ``done`` false unless given true). A step may be a
    bare string. Raises ``ValueError``."""
    if raw in ("", []):
        return ""
    if not isinstance(raw, list):
        raise ValueError("steps must be a list of {text, expect}")
    if len(raw) > MAX_STEPS:
        raise ValueError("at most %d steps" % MAX_STEPS)
    out = []
    for step in raw:
        if isinstance(step, str):
            step = {"text": step}
        if not isinstance(step, dict):
            raise ValueError("each step must be {text, expect} or a string")
        text = step.get("text")
        expect = step.get("expect", "")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("each step needs its text")
        if not isinstance(expect, str):
            raise ValueError("a step's expect must be a string")
        if len(text) > MAX_STEP_TEXT or len(expect) > MAX_STEP_TEXT:
            raise ValueError("a step is too long (max %d characters)" % MAX_STEP_TEXT)
        done = step.get("done", False)
        if not isinstance(done, bool):
            raise ValueError("a step's done must be true or false")
        out.append({"text": text.strip(), "expect": expect.strip(), "done": done})
    return out


def clean_new(body) -> dict:
    """One item to add, validated (``text`` required; an ``approval`` only
    with a ``wait``: it gates what runs when the wait is met)."""
    if not isinstance(body, dict):
        raise ValueError("each item must be an object")
    out = _clean_fields(body, NEW_FIELDS)
    if not out.get("text"):
        raise ValueError("text is required")
    if out.get("approval") and not out.get("wait"):
        raise ValueError("approval goes with a wait: the action runs once it happened")
    for key in WAIT_ONLY_FIELDS:
        if out.get(key) == "":
            out.pop(key)  # nothing to drop on a new item
    return out


def clean_patch(body) -> dict:
    if not isinstance(body, dict):
        raise ValueError("the body must be an object")
    for key in WAIT_ONLY_FIELDS:
        if key in body:
            raise ValueError(
                "%s can't be changed with PATCH: send it to "
                "POST /api/todo/items/<id>/wait" % key
            )
    return _clean_fields(body, PATCH_FIELDS)


def clean_message(value, what: str = "the question") -> str:
    """One thread message, validated → its stored text (surrounding blank
    lines trimmed). Raises ``ValueError`` with the reason."""
    if not isinstance(value, str):
        raise ValueError("%s must be a string" % what)
    text = value.strip()
    if not text:
        raise ValueError("%s can't be empty" % what)
    if len(text) > MAX_MESSAGE:
        raise ValueError("%s is too long (max %d characters)" % (what, MAX_MESSAGE))
    return text


def clean_answer(body) -> Optional[Tuple[str, str]]:
    """A PATCH body's ``answer`` (+ ``from``, the answering session) →
    ``(text, sender)``, or None when the body carries no answer."""
    if not isinstance(body, dict) or body.get("answer") is None:
        return None
    text = clean_message(body["answer"], "answer")
    sender = _check_str(body, "from", MAX_SHORT) or ""
    return text, sender


def _apply(tx: _Tx, item: dict, changes: dict) -> str:
    """Apply validated ``changes`` to ``item`` in place → the change's reason
    (``done`` / ``reopened`` / ``updated``), or ``""`` when nothing changed.

    ``wait`` / ``approval`` are never applied here (only ``POST …/wait`` and
    a new item set them). A change to what the person is asked to approve
    (``text``, ``details``, ``steps``) while an approval is pending adds a
    thread line saying so, and changes the approval's ``token``."""
    reason = ""
    before = {k: item.get(k) for k in APPROVAL_FIELDS}
    for key, val in changes.items():
        if key in WAIT_ONLY_FIELDS:
            continue
        if key == "done":
            if bool(val) != bool(item.get("done")):
                item.pop(AGENT_DONE, None)  # the person's answer settles it
                item["done"] = bool(val)
                if val:
                    item["done_at"] = tx.now
                    reason = "done"
                else:
                    item.pop("done_at", None)
                    reason = "reopened"
                    tx.move_to_end(item)
            continue
        if key == "due":
            if val != item.get("due", ""):
                # A new time is a new reminder: no snooze, not dismissed,
                # not yet announced.
                for r in REMINDER_FIELDS:
                    item.pop(r, None)
                reason = reason or "updated"
        elif key == "priority" and val != item.get("priority", ""):
            tx.move_to_end(item)  # a new tier: the END of it
        if val in ("", None):
            if key in item:
                item.pop(key, None)
                reason = reason or "updated"
        elif item.get(key) != val:
            item[key] = val
            reason = reason or "updated"
    moved = [k for k in APPROVAL_FIELDS if item.get(k) != before[k]]
    if moved and approval_pending(item):
        _changed_while_pending(item, moved, tx.now)
    elif moved and item.get("wait") and not item.get("approval"):
        # New words on a to-do with a wait: asked about as if armed now.
        _gate(item)
        if item.get("approval"):
            _agent_line(
                item,
                "Its words changed to an action outside the checkout: it now "
                "needs your approval (%s)." % item["approval"]["what"],
                tx.now,
            )
    return reason


# --------------------------------------------------------------------------- #
# Reads
# --------------------------------------------------------------------------- #
def list_items() -> List[dict]:
    """Every item in todos.json, in display order (a missing or malformed
    file reads as empty)."""
    with _LOCK:
        return tier_sorted(_read_items())


def snapshot() -> dict:
    items = list_items()
    return {"todos": items, "counts": counts(items)}


def history(limit: int = 200, q: str = "") -> List[dict]:
    """History, newest first: the done items still in the list plus the
    history file, optionally filtered by ``q`` (text, details, session)."""
    with _LOCK:
        items = _read_items()
        hist = _read_history()
    rows = [
        _hist_entry(i, "done", num(i.get("done_at")) or num(i.get("created_at")))
        for i in items
        if i.get("done")
    ] + hist
    needle = (q or "").strip().casefold()
    if needle:
        rows = [
            r
            for r in rows
            if needle
            in " ".join(
                str(r.get(k) or "") for k in ("text", "details", "session")
            ).casefold()
        ]
    rows.sort(key=lambda r: -num(r.get("closed_at")))
    return rows[: max(1, min(int(limit), HISTORY_CAP))]


def _ready_count() -> int:
    """Open check cards ("Ready to check", ``review.py``); 0 when that module
    is missing or cannot read its cards — the badge never fails on it."""
    try:
        from backend.web.addons.todo import review  # noqa: PLC0415 — optional

        return max(0, int(review.open_count()))
    except Exception:  # noqa: BLE001
        return 0


def badge() -> dict:
    """What the sidebar bar and the top bar show.

    ``count`` / ``title`` as always (``count`` = the open to-dos; 0 = no
    badge), plus ``needs_you`` (open to-dos of kind needs_you / manual_test
    that MindFlock is not handling: :func:`handled`), ``open`` (= ``count``),
    ``ready`` (open check cards) and ``waiting`` (to-dos waiting on an event).
    A follow-up's mirror item counts nowhere (:func:`counts`)."""
    c = counts(list_items())
    ready = _ready_count()
    out = {
        "count": c["open"],
        "needs_you": c["needs_you"],
        "open": c["open"],
        "ready": ready,
        "waiting": c["waiting"],
    }
    if not c["open"] and not ready:
        return dict(out, title="Nothing to do")
    parts = []
    if c["needs_you"]:
        # These are TO-DOS a session marked for you, not "need you": that
        # phrase is the sessions-and-routes count (frontend lib/needsYou), and
        # the two numbers differ.
        parts.append(
            "%d %s marked for you"
            % (c["needs_you"], "to-do" if c["needs_you"] == 1 else "to-dos")
        )
    if c["open"]:
        parts.append("%d open" % c["open"])
    if c["waiting"]:
        parts.append("%d handled for you" % c["waiting"])
    if ready:
        parts.append("%d ready to check" % ready)
    return dict(out, title=" · ".join(parts))


# --------------------------------------------------------------------------- #
# Writes
# --------------------------------------------------------------------------- #
def add_items(entries: List[dict]) -> Tuple[List[dict], List[dict]]:
    """Add validated items (:func:`clean_new`) → ``(added, updated)``. An
    OPEN item with the same non-empty ``key`` is updated in place instead."""

    def fn(tx: _Tx):
        added: List[dict] = []
        updated: List[dict] = []
        for entry in entries:
            key = entry.get("key") or ""
            hit = None
            if key:
                hit = next(
                    (i for i in tx.items if not i.get("done") and i.get("key") == key),
                    None,
                )
            if hit is not None:
                changes = {k: v for k, v in entry.items() if k != "key"}
                reason = _apply(tx, hit, changes)
                if hit.pop(AGENT_DONE, None):
                    # Asked again (a follow-up back in needs_you): the
                    # agent's "I think it's done" no longer holds.
                    reason = reason or "updated"
                # A wait sent again (the same agent re-adding its to-do) never
                # re-arms one already there: only POST …/wait does.
                if (
                    entry.get("wait")
                    and not hit.get("wait")
                    and not check_running(hit, tx.now)
                ):
                    _set_wait(hit, entry["wait"], entry.get("approval"), tx.now)
                    reason = reason or "updated"
                if reason:
                    tx.changed("updated", hit["id"])
                if hit not in updated:
                    updated.append(hit)
                continue
            item = {"id": _new_id(tx.taken_ids()), "text": entry["text"], "done": False}
            for k, v in entry.items():
                if k not in ("text",) + WAIT_ONLY_FIELDS and v not in ("", None):
                    item[k] = v
            if entry.get("wait"):
                _set_wait(item, entry["wait"], entry.get("approval"), tx.now)
            item["created_at"] = tx.now
            tx.items.append(item)
            added.append(item)
        if added:
            tx.reason, tx.id = "added", added[0]["id"]
            tx.dirty = True
        return added, updated

    return _transact(fn)


#: An agent's "I think this is done" on a to-do only the person can tick
#: off (``kind: needs_you``): ``{"at", "from"}``. The item stays open until
#: the person confirms (checks it off) or reopens it; any person's
#: done/undone clears it (day-two audit).
AGENT_DONE = "agent_done"


def _mark_agent_done(item: dict, who: str, now: float) -> bool:
    """Set :data:`AGENT_DONE` on an open item → whether it changed."""
    if item.get("done") or item.get(AGENT_DONE):
        return False
    item[AGENT_DONE] = {"at": now, "from": str(who or "")[:200]}
    return True


def mark_agent_done(keys: List[str], who: str = "") -> List[dict]:
    """Mark the OPEN items carrying one of ``keys`` "the agent thinks this
    is done" → the marked items. A follow-up leaving needs_you for a reason
    that was not the person's answer (its own check, an agent's close) marks
    its mirror this way instead of closing it."""
    wanted = set(k for k in keys if k)

    def fn(tx: _Tx):
        marked = [
            i
            for i in tx.items
            if i.get("key") in wanted and _mark_agent_done(i, who, tx.now)
        ]
        if marked:
            tx.changed("updated", marked[0]["id"])
        return marked

    if not wanted:
        return []
    return _transact(fn)


def patch_item(
    tid: str,
    changes: dict,
    answer: Optional[Tuple[str, str]] = None,
    agent: Optional[str] = None,
) -> Optional[dict]:
    """Apply validated changes (:func:`clean_patch`) → the item, or None.

    ``agent`` (the session's name, or "" when unknown): the change comes
    from an agent, not the person's page. An agent cannot check off a
    ``needs_you`` to-do: its ``done: true`` becomes :data:`AGENT_DONE`
    ("the agent thinks this is done"), which the person confirms.

    ``answer`` (:func:`clean_answer`): an agent's reply to the person's
    question, added to the thread in the same write as the changes — the
    message records which of ``text`` / ``details`` it rewrote (``amended``),
    and the change's reason is ``answered``.

    An agent check in flight (:func:`checking`) ends with the answer — its
    report (``kind: "check"``; the reason is ``checked``): ``state`` becomes
    ``done`` when the same write checked the to-do off, else ``needs_you``.
    The to-do checked off without an answer ends it as ``done`` too."""

    toggle = changes.get("step")
    changes = {k: v for k, v in changes.items() if k != "step"}

    def fn(tx: _Tx):
        item = tx.find(tid)
        if item is None:
            return None
        before = {k: item.get(k) for k in AMEND_FIELDS}
        step_reason = _toggle_step(item, toggle) if toggle else ""
        mine = changes
        marked = False
        if (
            agent is not None
            and changes.get("done") is True
            and item.get("kind") == "needs_you"
        ):
            mine = {k: v for k, v in changes.items() if k != "done"}
            marked = _mark_agent_done(item, agent, tx.now)
        reason = _apply(tx, item, mine) or step_reason or ("updated" if marked else "")
        in_flight = bool(checking(item))
        if answer is not None:
            msg = {"role": "agent", "text": answer[0], "at": tx.now}
            if answer[1]:
                msg["from"] = answer[1]
            amended = [k for k in AMEND_FIELDS if item.get(k) != before[k]]
            if amended:
                msg["amended"] = amended
            if in_flight:
                msg["kind"] = "check"
            _append(item, msg)
            reason = "answered"
        if in_flight and (answer is not None or item.get("done")):
            # The check's report (or the to-do got checked off meanwhile):
            # done when the to-do is, else it needs the person.
            check = dict(item["check"])
            check["state"] = "done" if item.get("done") else "needs_you"
            check["reported_at"] = tx.now
            item["check"] = check
            reason = "checked" if answer is not None else reason
        if reason:
            tx.changed(reason, tid)
        return item

    return _transact(fn)


def _toggle_step(item: dict, toggle: dict) -> str:
    """Check off (or clear) the step :func:`clean_step_toggle` names →
    ``"updated"``, or ``""`` when it already was. Raises
    :class:`StepConflict` when that step is not there any more."""
    steps = norm_steps(item.get("steps"))
    i = toggle["index"]
    if i >= len(steps) or steps[i]["text"].strip() != toggle["text"]:
        raise StepConflict(
            "the to-do's steps changed; reload it and check the step again"
        )
    if steps[i]["done"] == toggle["done"]:
        return ""
    steps[i] = dict(steps[i], done=toggle["done"])
    item["steps"] = steps
    return "updated"


def _append(item: dict, msg: dict) -> None:
    thread = norm_thread(item.get("thread"))
    thread.append(msg)
    item["thread"] = thread[-MAX_THREAD:]


def add_question(tid: str, text: str, session: str = "") -> Optional[dict]:
    """The person asks about to-do ``tid`` (``text`` from
    :func:`clean_message`) → the item, or None. ``session`` set = the
    question went to a reopened session under that (new) title: the item
    follows it, so the answer's owner check and the chip both point there."""

    def fn(tx: _Tx):
        item = tx.find(tid)
        if item is None:
            return None
        if session and item.get("session") != session:
            item["session"] = session
        _append(item, {"role": "you", "text": text, "at": tx.now})
        tx.changed("asked", tid)
        return item

    return _transact(fn)


def start_check(
    tids: List[str],
    session: str,
    how: str,
    line: str,
    claims: Optional[Dict[str, dict]] = None,
) -> List[dict]:
    """An agent check of each of ``tids`` went to ``session`` (``how``:
    ``sent`` / ``new``) → the items stamped (unknown ids skipped). Each gets
    ``check: {session, state: "working", at, how}`` and the person's ask on
    its thread (``line``, ``kind: "check"``), so the report reads as its
    reply. ``claims`` (:func:`claim_checks`'s): an item is stamped only
    while ITS claim is still there, or ADOPTED when that claim went stale
    and was marked stopped meanwhile (:func:`mark_orphans`: the start only
    took long) — then its kind comes back and a line says "It started
    late". A newer claim, a done or a deleted item is never overwritten:
    the caller closes a session nothing took (``check.check``)."""

    def fn(tx: _Tx):
        out = []
        for tid in tids:
            item = tx.find(tid)
            if item is None:
                continue
            late = False
            if claims is not None and not _holds(item, claims.get(tid)):
                if not _marked_stale(item, claims.get(tid)):
                    continue
                late = True  # its claim went stale and was marked: adopt it
            item["check"] = {
                "session": session,
                "state": "working",
                "at": tx.now,
                "how": how,
            }
            _append(item, {"role": "you", "text": line, "at": tx.now, "kind": "check"})
            if late:
                was = str((claims[tid].get("stopped") or {}).get("was_kind") or "")
                if was:
                    item["kind"] = was
                else:
                    item.pop("kind", None)
                _agent_line(
                    item,
                    "It started late: %s is checking it after all." % session,
                    tx.now,
                )
            tx.changed("checking", tid)
            out.append(item)
        return out

    return _transact(fn)


def stop_checks(session: str) -> List[str]:
    """``session`` went away: every check still in flight with it is
    ``stopped`` (the row stops saying an agent is on it) → their ids."""
    if not session:
        return []

    def fn(tx: _Tx):
        out = []
        for item in tx.items:
            if checking(item) != session:
                continue
            check = dict(item["check"])
            check["state"] = "stopped"
            check["reported_at"] = tx.now
            item["check"] = check
            tx.changed("check_stopped", item["id"])
            out.append(item["id"])
        return out

    return _transact(fn)


def update_item(tid: str, mutate: Callable[[dict], None]) -> Optional[dict]:
    """Read-modify-write one item with an arbitrary ``mutate(item)`` (the
    reminder routes) → the re-normalised item, or None."""

    def fn(tx: _Tx):
        item = tx.find(tid)
        if item is None:
            return None
        was_done = bool(item.get("done"))
        mutate(item)
        clean = norm_item(item, 0)
        item.clear()
        item.update(clean)
        if bool(item.get("done")) != was_done:
            if item.get("done"):
                item["done_at"] = tx.now
                tx.changed("done", tid)
            else:
                item.pop("done_at", None)
                tx.changed("reopened", tid)
        else:
            tx.changed("updated", tid)
        return item

    return _transact(fn)


def delete_item(tid: str) -> bool:
    """Move an item to history (outcome ``removed``)."""

    def fn(tx: _Tx):
        item = tx.find(tid)
        if item is None:
            return False
        tx.items = [i for i in tx.items if i is not item]
        _cancel_wait(item)
        tx.to_history(item, "removed", tx.now)
        tx.changed("removed", tid)
        return True

    return _transact(fn)


def set_order(ids: List[str]) -> List[dict]:
    """The manual order of the OPEN items: the named ones first, in that
    order (unknown ids ignored), then the others in their relative order.
    Tiers still win (the tier sort runs after)."""

    def fn(tx: _Tx):
        open_items = [i for i in tx.items if not i.get("done")]
        by_id = {i["id"]: i for i in open_items}
        named: List[dict] = []
        for x in ids:
            if isinstance(x, str) and x in by_id and by_id[x] not in named:
                named.append(by_id[x])
        rest = [i for i in open_items if i not in named]
        slots = [k for k, i in enumerate(tx.items) if not i.get("done")]
        out = list(tx.items)
        for slot, item in zip(slots, named + rest):
            out[slot] = item
        if [i["id"] for i in out] != [i["id"] for i in tx.items]:
            tx.items = out
            tx.changed("order", "")
        return None

    _transact(fn)
    return list_items()


def restore(tid: str) -> Optional[dict]:
    """Back into the list, open, at the end of its tier → the item, or None.
    Works on a history entry and on a done item still in the list."""

    def fn(tx: _Tx):
        item = tx.find(tid)
        if item is not None:
            if item.get("done"):
                item["done"] = False
                item.pop("done_at", None)
                tx.move_to_end(item)
                tx.changed("restored", tid)
            return item
        hit = next((h for h in tx.history if h["id"] == tid), None)
        if hit is None:
            return None
        tx._history = [h for h in tx.history if h is not hit]
        tx.history_dirty = True
        row = {k: v for k, v in hit.items() if k not in _HISTORY_ONLY}
        row["done"] = False
        row.pop("done_at", None)
        if row["id"] in {i["id"] for i in tx.items}:
            row["id"] = _new_id(tx.taken_ids())
        tx.items.append(row)
        tx.changed("restored", row["id"])
        return row

    return _transact(fn)


def forget(tid: str) -> bool:
    """Drop one history entry for good — the history file's, or a done item
    still in the list (removed without being re-added to history)."""

    def fn(tx: _Tx):
        hist = tx.history
        if any(h["id"] == tid for h in hist):
            tx._history = [h for h in hist if h["id"] != tid]
            tx.history_dirty = True
            tx.changed("removed", tid)
            return True
        item = tx.find(tid)
        if item is not None and item.get("done"):
            tx.items = [i for i in tx.items if i is not item]
            tx.changed("removed", tid)
            return True
        return False

    return _transact(fn)


def replace_all(rows: List[Tuple[str, dict]]) -> List[dict]:
    """The Assistant's ``PUT /api/assistant/todos``: the client's whole list,
    as ``[(id, sent_fields)]``. For an id the store knows, every field the
    client did NOT send is kept (details, priority, kind, session, source,
    key, link, created_at, the reminder fields…); a changed ``due`` is a new
    reminder. ``wait`` and ``approval`` are never taken from the client: the
    stored ones are kept. An item the client left out moves to history
    (``removed``)."""

    def fn(tx: _Tx):
        before = {i["id"]: i for i in tx.items}
        clean: List[dict] = []
        for index, (tid, sent) in enumerate(rows):
            old = before.get(tid) or {}
            merged = dict(old)
            merged.update(sent)
            merged["id"] = tid
            # A wait and its approval are the server's: whatever the client
            # sent, the stored ones stay (only POST …/wait sets them;
            # approved_at / declined_at only the approve / decline routes).
            for key in WAIT_ONLY_FIELDS:
                if key in old:
                    merged[key] = old[key]
                else:
                    merged.pop(key, None)
            row = norm_item(merged, index)
            if row.get("due") != old.get("due"):
                for r in REMINDER_FIELDS:
                    row.pop(r, None)
            if old and row["done"] != bool(old.get("done")):
                if row["done"]:
                    row["done_at"] = tx.now
                else:
                    row.pop("done_at", None)
            clean.append(row)
        kept = {r["id"] for r in clean}
        for old in tx.items:
            if old["id"] not in kept:
                tx.to_history(old, "removed", tx.now)
        tx.items = clean
        tx.changed("updated", "")
        return None

    _transact(fn)
    return list_items()


def close_items(keys: List[str]) -> List[dict]:
    """Mark the OPEN items carrying one of ``keys`` done → the closed items.
    A follow-up leaving needs_you closes its mirror this way: one change, one
    event. Each is stamped :data:`AUTO_CLOSED` (the server's close, not the
    person's)."""
    wanted = set(k for k in keys if k)

    def fn(tx: _Tx):
        closed = []
        for item in tx.items:
            if not item.get("done") and item.get("key") in wanted:
                item["done"] = True
                item["done_at"] = tx.now
                item[AUTO_CLOSED] = True
                closed.append(item)
        if closed:
            tx.changed("done", closed[0]["id"])
        return closed

    if not wanted:
        return []
    return _transact(fn)


def close_sources(sources) -> List[dict]:
    """Mark every OPEN item whose ``source`` is one of ``sources`` done →
    the closed items, stamped :data:`AUTO_CLOSED` (``auto.py`` retiring the
    old auto copies). One change, one event; none open = no write."""
    wanted = set(sources or ())

    def fn(tx: _Tx):
        closed = []
        for item in tx.items:
            if not item.get("done") and item.get("source") in wanted:
                item["done"] = True
                item["done_at"] = tx.now
                item[AUTO_CLOSED] = True
                closed.append(item)
        if closed:
            tx.changed("done", closed[0]["id"])
        return closed

    if not wanted:
        return []
    with _LOCK:
        if not any(
            not i.get("done") and i.get("source") in wanted for i in _read_items()
        ):
            return []
    return _transact(fn)


def archive_now() -> int:
    """Move done items older than :data:`ARCHIVE_AFTER_S` to history (startup
    and the slow pass) → how many moved."""

    def fn(tx: _Tx):
        old = [
            i
            for i in tx.items
            if i.get("done")
            and num(i.get("done_at"))
            and tx.now - num(i.get("done_at")) > ARCHIVE_AFTER_S
        ]
        if old:
            tx.dirty = True  # _finish does the move and names the reason
        return len(old)

    return _transact(fn)


def announce_due(now: Optional[float] = None) -> list:
    """Mark and announce the todos that came due since they were last
    announced → the announced rows. ``notified_at`` lives ON the todo, in the
    shared file, so two servers reading one todo list (the installed one and a
    dev one) push a reminder once, not twice. Bookkeeping only: no
    ``addon.todo.changed`` (nothing a person sees moved)."""
    t = time.time() if now is None else now

    def fn(tx: _Tx):
        fresh = []
        for item in tx.items:
            at = remind_at(item)
            if at and at <= t and num(item.get("notified_at")) < at:
                item["notified_at"] = t
                fresh.append(dict(item))
        if fresh:
            tx.dirty = True
        return fresh

    try:
        fresh = _transact(fn, announce=False)
    except StoreError:
        return []
    if not fresh:
        return []
    try:
        from backend.web.core import events as _events

        for item in fresh:
            _events.BUS.emit(
                "todo.due",
                session="",
                data={
                    "id": item["id"],
                    "text": item["text"],
                    "due": item.get("due", ""),
                    "detail": item["text"],
                },
            )
    except Exception as err:  # noqa: BLE001 — the dialog still finds it by polling
        from backend import log

        if log.ErrorLog is not None:
            log.ErrorLog.Printf("todo reminders: announce failed: %v", err)
    return [compat(i) for i in fresh]


# --------------------------------------------------------------------------- #
# Waits (``waits.py`` is the watcher; these are its writes and the routes')
# --------------------------------------------------------------------------- #
class WaitConflict(RuntimeError):
    """The wait or approval is in the wrong state for this action (a 409)."""


def _cancel_wait(item: dict) -> None:
    wait = item.get("wait")
    if isinstance(wait, dict) and wait.get("state") == "waiting":
        item["wait"] = dict(wait, state="cancelled")


def _arm_wait(item: dict, spec: dict, now: float) -> None:
    """Set ``item``'s wait from :func:`clean_wait`'s ``spec``: ``waiting``
    from ``now``, a PR wait falling back to the item's own ``pr_url``. A new
    wait asks a set approval afresh. Raises ``ValueError`` when a PR wait
    has no GitHub PR link to read."""
    on = spec["on"]
    wait: dict = {"on": on, "state": "waiting", "since": now}
    if on in WAIT_ON_PR:
        pr_url = spec.get("pr_url") or _opt_str(item.get("pr_url"))
        if not pr_url:
            raise ValueError(
                "a wait on %s needs the PR: send pr_url (%s)"
                % ("a merge" if on == "pr_merged" else "a deploy", PR_URL_HINT)
            )
        wait["pr_url"] = check_pr_url(pr_url)
    if on == "time":
        wait["at"] = spec["at"]
    if on == "live" and spec.get("delay_min") is not None:
        wait["delay_min"] = int(spec["delay_min"])
    item["wait"] = wait
    approval = item.get("approval")
    if isinstance(approval, dict):
        item["approval"] = {"what": approval.get("what", "")}


#: What the person is asked to approve, besides ``approval.what``: a change
#: to any of these while an approval is pending is said on the thread and
#: changes the approval's ``token``.
APPROVAL_FIELDS = ("text", "details", "steps")


def approval_pending(item: dict) -> bool:
    """``item`` has an approval nobody has answered yet."""
    approval = item.get("approval") if isinstance(item, dict) else None
    return (
        isinstance(approval, dict)
        and bool(approval.get("what"))
        and not approval.get("approved_at")
        and not approval.get("declined_at")
    )


def approval_token(item: dict) -> str:
    """A short hash of what the person approves: the to-do's text, details
    and steps and ``approval.what``. ``GET /api/todo`` returns it as
    ``approval.token``; ``POST …/approve`` must send it back as ``seen``, so
    an approval only ever covers what the person read."""
    import hashlib

    steps = [
        [str(s.get("text") or ""), str(s.get("expect") or "")]
        for s in norm_steps(item.get("steps"))
    ]
    approval = item.get("approval") if isinstance(item.get("approval"), dict) else {}
    blob = json.dumps(
        [
            str(item.get("text") or ""),
            str(item.get("details") or ""),
            steps,
            str(approval.get("what") or ""),
        ],
        ensure_ascii=False,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def with_token(item: dict) -> dict:
    """``item`` (in place) with ``approval.token`` when it has an approval —
    a computed field for the client, never stored (:func:`norm_approval`
    drops it)."""
    approval = item.get("approval") if isinstance(item, dict) else None
    if isinstance(approval, dict) and approval.get("what"):
        item["approval"] = dict(approval, token=approval_token(item))
    return item


def _changed_while_pending(item: dict, fields: List[str], now: float) -> None:
    words = {
        "text": "its text",
        "details": "its details",
        "steps": "its steps",
        "approval": "the action to approve",
    }
    _agent_line(
        item,
        "Changed while it waits for your approval: %s. Read it again before you "
        "approve." % ", ".join(words.get(f, f) for f in fields),
        now,
    )


def _gate(item: dict) -> None:
    """A to-do armed without an approval gets one — ``{what: its action}``,
    the "after/once/when …" clause taken out — unless its action is a
    checking action (``suggest.approval_what``: an allowlist of confirm,
    check, verify, look at … or a question, with no outward verb in a later
    clause). Whether the person is asked is not the filing agent's
    choice."""
    if item.get("approval") or not item.get("wait"):
        return
    from .suggest import approval_what

    what = approval_what(str(item.get("text") or ""))
    if what:
        item["approval"] = {"what": what[:MAX_APPROVAL]}


def _set_wait(item: dict, spec: dict, approval, now: float) -> None:
    """Arm ``item``'s wait and set its approval (``approval``:
    :func:`clean_approval`'s output; ``""`` drops it, None keeps the one set,
    asked afresh), then :func:`_gate`. A pending approval whose action
    changed says so on the thread."""
    old = item.get("approval") if isinstance(item.get("approval"), dict) else {}
    was_pending = approval_pending(item)
    _arm_wait(item, spec, now)
    if approval == "":
        item.pop("approval", None)
    elif approval:
        item["approval"] = {"what": approval["what"]}
    _gate(item)
    new = item.get("approval") if isinstance(item.get("approval"), dict) else {}
    if was_pending and new.get("what") != old.get("what"):
        _changed_while_pending(item, ["approval"], now)


def _agent_line(item: dict, text: str, now: float) -> None:
    """A line from MindFlock itself on ``item``'s thread (part of its check)."""
    _append(item, {"role": "agent", "text": text, "at": now, "kind": "check"})


def set_wait(tid: str, spec, approval=None) -> Optional[dict]:
    """Set (or replace) ``tid``'s wait → the item, or None — the ONE way to
    re-arm a wait or change an approval. ``spec``: :func:`clean_wait`'s
    output, ``""`` = drop the wait (and its approval). ``approval``:
    :func:`clean_approval`'s output (``""`` drops it — unless the to-do's
    action is not a checking action: :func:`_gate`; None keeps the one set,
    asked afresh). Raises ``ValueError`` (a PR wait with no PR link) and
    :class:`WaitConflict` (the item is done, or an agent check of it is
    starting or working)."""

    def fn(tx: _Tx):
        item = tx.find(tid)
        if item is None:
            return None
        if item.get("done"):
            raise WaitConflict("this to-do is done: reopen it to wait on something")
        if check_running(item, tx.now):
            raise WaitConflict(
                "an agent check of this to-do is running: set the wait after "
                "it reports"
            )
        if spec == "":
            item.pop("wait", None)
            item.pop("approval", None)
        else:
            _set_wait(item, spec, approval, tx.now)
        tx.changed("wait", tid)
        return item

    return _transact(fn)


def cancel_wait(tid: str) -> Optional[dict]:
    """The person cancelled ``tid``'s wait → the item, or None. A wait that
    already happened (or was cancelled) is left as it is."""

    def fn(tx: _Tx):
        item = tx.find(tid)
        if item is None:
            return None
        if waiting(item):
            _cancel_wait(item)
            tx.changed("wait", tid)
        return item

    return _transact(fn)


def wait_met(
    tid: str, since: float, seen: str, now: float
) -> Optional[Tuple[dict, str]]:
    """The watcher saw ``tid``'s wait (armed at ``since``) happen: flip it to
    ``met`` FIRST, under the locks and on disk, so no later tick, second
    server or restart acts on it again → ``(item, next)`` or None when it
    was not still waiting (done, deleted, re-armed, cancelled, met).

    ``next``: ``check`` (start the agent check: no approval, or one already
    approved), ``ask`` (an approval is wanted: the item becomes needs-you
    with a "Ready: … Approve to …" line; no session starts) or ``declined``
    (the person already said no: the item is theirs, nothing starts) or
    ``running`` (a check of it is already starting or working: an early
    approval in flight — nothing more to do)."""

    def fn(tx: _Tx):
        item = tx.find(tid)
        if item is None or not waiting(item):
            return None
        wait = item["wait"]
        if num(wait.get("since")) != since:
            return None
        wait = dict(wait, state="met", met_at=now, seen=seen[:MAX_SEEN])
        for key in ("error", "error_since", "flagged_at"):
            wait.pop(key, None)
        item["wait"] = wait
        _gate(item)  # an item written without one is asked about too
        approval = (
            item.get("approval") if isinstance(item.get("approval"), dict) else {}
        )
        nxt = "check"
        check = item.get("check") if isinstance(item.get("check"), dict) else {}
        if check_running(item, tx.now):  # the store's clock: see claim_checks
            nxt = "running"  # an approval's start is in flight: nothing more
        elif approval and approval.get("declined_at"):
            nxt = "declined"
            _agent_line(item, "Ready: %s. It's yours to do." % seen, tx.now)
            item["kind"] = "needs_you"
        elif approval and not approval.get("approved_at"):
            nxt = "ask"
            item["kind"] = "needs_you"
            _agent_line(
                item,
                "Ready: %s. Approve to have an agent %s." % (seen, approval["what"]),
                tx.now,
            )
        tx.changed("wait_met", tid)
        return dict(item), nxt

    return _transact(fn)


#: The error a PR closed without merging leaves on its wait (never polled
#: again: re-arm it with ``POST …/wait``).
CLOSED_UNMERGED = "closed without merging"
#: A lookup failing this long is handed to the person (once).
LOOKUP_GIVE_UP_S = 30 * 60.0


def lookup_result(tid: str, since: float, error: str, now: float) -> Optional[dict]:
    """What the watcher's read of ``tid``'s PR said, when it was not met →
    the item when it changed, else None.

    * ``""``: readable and not merged yet — a recorded error is cleared (and
      a to-do handed back for it is MindFlock's again).
    * :data:`CLOSED_UNMERGED`: the wait stays ``waiting`` with that error,
      ``flagged_at`` set, and the item is the person's with a line saying
      why — once; the watcher stops reading that PR.
    * any other error: recorded with ``error_since``; once it has lasted
      :data:`LOOKUP_GIVE_UP_S` the item is the person's with the reason
      (``flagged_at``), once; the watcher then reads it every 30 minutes."""

    def fn(tx: _Tx):
        item = tx.find(tid)
        if item is None or not waiting(item):
            return None
        wait = item["wait"]
        if num(wait.get("since")) != since:
            return None
        before = dict(wait)
        wait = dict(wait)
        if not error:
            for key in ("error", "error_since", "flagged_at"):
                wait.pop(key, None)
        else:
            if wait.get("error") != error:
                wait["error"] = error[:MAX_SEEN]
            wait.setdefault("error_since", now)
            give_up = error == CLOSED_UNMERGED or (
                now - num(wait.get("error_since")) >= LOOKUP_GIVE_UP_S
            )
            if give_up and not wait.get("flagged_at"):
                wait["flagged_at"] = now
                item["kind"] = "needs_you"
                if error == CLOSED_UNMERGED:
                    line = "Still waiting: the PR was %s. It needs you." % error
                else:
                    line = (
                        "Still waiting, but MindFlock couldn't read the PR for "
                        "30 minutes (%s). It needs you: fix the link with Wait "
                        "for it, or check it yourself." % error
                    )
                _agent_line(item, line, tx.now)
        if wait == before:
            return None
        item["wait"] = wait
        if wait.get("flagged_at") and not before.get("flagged_at"):
            tx.changed("wait_error", tid)
        elif before.get("flagged_at") and not wait.get("flagged_at"):
            tx.changed("wait", tid)
        else:
            tx.dirty = True  # bookkeeping: the row shows it on its next fetch
        return dict(item)

    return _transact(fn)


def check_failed(tid: str, reason: str) -> Optional[dict]:
    """A check the watcher (or an approval) started could not start: the
    item says why (``check.state`` ``stopped``, a thread line) and becomes
    the person's. No retry."""

    def fn(tx: _Tx):
        item = tx.find(tid)
        if item is None:
            return None
        item["check"] = {
            "session": "",
            "state": "stopped",
            "at": tx.now,
            "reported_at": tx.now,
            "error": reason[:MAX_SEEN] or "it could not start",
        }
        item["kind"] = "needs_you"
        _agent_line(
            item, "Couldn't start the check: %s. It needs you." % reason, tx.now
        )
        tx.changed("check_stopped", tid)
        return dict(item)

    return _transact(fn)


# --------------------------------------------------------------------------- #
# Claims: one start per to-do, whoever races (a click, a tick, an approval)
# --------------------------------------------------------------------------- #
def _claim_free(item: dict, live: set, now: float) -> bool:
    check = item.get("check") if isinstance(item.get("check"), dict) else {}
    state = check.get("state")
    if state == "starting":
        return stale_start(check, now)  # a crash's leftover is free again
    if state == "working":
        return str(check.get("session") or "") not in live
    return True


def _marked_stale(item: dict, claim: Optional[dict]) -> bool:
    """``item``'s check is ``claim``'s, marked stopped by :func:`mark_orphans`
    because it went stale — a start that took longer than
    :data:`STARTING_TTL_S` (a suspended laptop, a hung create). Remembers the
    stopped record on ``claim`` so the adoption can restore the kind."""
    check = item.get("check") if isinstance(item.get("check"), dict) else {}
    ok = (
        not item.get("done")
        and isinstance(claim, dict)
        and bool(claim.get("claim"))
        and check.get("state") == "stopped"
        and check.get("error") == STALE_START_ERROR
        and check.get("claim") == claim.get("claim")
    )
    if ok:
        claim["stopped"] = dict(check)
    return ok


def _holds(item: dict, claim: Optional[dict]) -> bool:
    """``item``'s check is still the ``starting`` claim ``claim`` made."""
    check = item.get("check") if isinstance(item.get("check"), dict) else {}
    return (
        isinstance(claim, dict)
        and check.get("state") == "starting"
        and bool(claim.get("claim"))
        and check.get("claim") == claim.get("claim")
    )


def approval_unanswered(item: dict) -> bool:
    """``item`` has an approval that is not approved (asked, or declined):
    no agent check may start for it except through ``/approve``."""
    approval = item.get("approval") if isinstance(item, dict) else None
    return (
        isinstance(approval, dict)
        and bool(approval.get("what"))
        and not approval.get("approved_at")
    )


#: Why :func:`claim_checks` refused an item (its ``refused`` out-dict).
NEEDS_APPROVAL = "needs_approval"
BUSY = "busy"


def claim_checks(
    tids: List[str],
    live,
    approved: Optional[Dict[str, str]] = None,
    refused: Optional[Dict[str, str]] = None,
) -> Dict[str, dict]:
    """Claim the agent check of each of ``tids`` under the locks, BEFORE
    anything starts → ``{id: {"prev": the check it had, "claim": id}}`` for
    the ones claimed (``check: {state: "starting", claim}``). Refused (left
    out, the reason in ``refused``): done or unknown; already being started
    or checked by a session in ``live`` (titles) — ``busy``; an approval
    not approved — ``needs_approval``, unless ``approved`` maps the id to
    its current :func:`approval_token` (``POST …/approve``: the one way to
    a session for such a to-do).

    A claim is stamped and judged by the store's own clock (``tx.now``),
    never by a caller's: one clock for every claim, so a caller judging
    waits by another one (``waits.tick(now)``) can't see a fresh claim as
    stale and take it over.

    ``live``: the live session titles — best a callable, read HERE, under
    the locks: a list made before the claim waited for them can miss a
    session another start created meanwhile and has just stamped
    ``working`` on the item, and would take it over (two sessions)."""
    approved = approved or {}

    def fn(tx: _Tx):
        t = tx.now
        names = set((live() if callable(live) else live) or ())
        out: Dict[str, dict] = {}
        for tid in tids:
            item = tx.find(tid)
            if item is None or item.get("done"):
                continue
            if item.get("wait") and not item.get("approval"):
                _gate(item)  # whatever its words became, asked about first
                tx.dirty = tx.dirty or bool(item.get("approval"))
            if approval_unanswered(item) and approved.get(tid) != approval_token(item):
                if refused is not None:
                    refused[tid] = NEEDS_APPROVAL
                continue
            if not _claim_free(item, names, t):
                if refused is not None:
                    refused[tid] = BUSY
                continue
            prev = item.get("check") if isinstance(item.get("check"), dict) else {}
            cid = uuid.uuid4().hex[:12]
            out[tid] = {"prev": dict(prev), "claim": cid}
            item["check"] = {"session": "", "state": "starting", "at": t, "claim": cid}
            tx.dirty = True  # bookkeeping until the start says where it went
        return out

    return _transact(fn, announce=False)


def release_checks(claims: Dict[str, dict]) -> None:
    """A claimed start did not happen: put back the check each item had
    (only where ITS claim is still there)."""

    def fn(tx: _Tx):
        for tid, claim in claims.items():
            item = tx.find(tid)
            if item is None or not _holds(item, claim):
                continue
            prev = claim.get("prev") or {}
            if prev:
                item["check"] = prev
            else:
                item.pop("check", None)
            tx.dirty = True
        return None

    if claims:
        _transact(fn, announce=False)


#: What an orphaned met wait says (see :func:`mark_orphans`).
ORPHAN_ERROR = "the check didn't start (the server restarted)"


#: What a ``starting`` claim nobody finished says (see :func:`mark_orphans`).
STALE_START_ERROR = "the check didn't start (nothing reported back within 5 minutes)"


def orphaned(
    item: dict, now: float, min_age_s: float, claim_now: Optional[float] = None
) -> bool:
    """``item`` should have an agent check and has none, and never will on
    its own:

    * a ``starting`` claim older than :data:`STARTING_TTL_S` (whatever its
      wait or approval): the start never finished — a crash, a restart, a
      start that hung;
    * a wait met more than ``min_age_s`` ago that should have started a
      check (no approval, or one already approved) with no check at all —
      the server went down between :func:`wait_met` and the claim.

    Never a wait waiting on the person's approval or one they declined
    (unless a claim of it went stale), never an item with a real check
    (working, reported or stopped).

    ``now`` (the watcher's clock, the one ``wait.met_at`` was stamped by)
    ages the met wait; a claim is aged by the store's clock (``claim_now``,
    default the real time), the one it was stamped by."""
    if not isinstance(item, dict) or item.get("done"):
        return False
    check = item.get("check") if isinstance(item.get("check"), dict) else {}
    if check.get("state") == "starting":
        return stale_start(check, claim_now)
    if check:
        return False  # working, reported or stopped: someone has it
    wait = item.get("wait")
    if not isinstance(wait, dict) or wait.get("state") != "met":
        return False
    if approval_unanswered(item):
        return False  # asking the person, or they declined: no check is due
    met_at = num(wait.get("met_at"))
    return bool(met_at) and now - met_at > min_age_s


def mark_orphans(now: float, min_age_s: float) -> List[dict]:
    """Every :func:`orphaned` item is marked the way a failed start is
    (``check.state`` ``stopped`` with :data:`ORPHAN_ERROR` — or
    :data:`STALE_START_ERROR` for a claim that went stale —, a thread line,
    ``kind: needs_you``) — never started: a late start could double one that
    did begin → the items. The check it now has makes this happen once; a
    start that finishes after this never overwrites it (its claim is gone:
    :func:`start_check`)."""

    def fn(tx: _Tx):
        out = []
        for item in tx.items:
            if not orphaned(item, now, min_age_s, tx.now):
                continue
            old = item.get("check") if isinstance(item.get("check"), dict) else {}
            stale = old.get("state") == "starting"
            wait = item.get("wait") if isinstance(item.get("wait"), dict) else {}
            error = STALE_START_ERROR if stale else ORPHAN_ERROR
            item["check"] = {
                "session": "",
                "state": "stopped",
                "at": tx.now,
                "reported_at": tx.now,
                "error": error,
            }
            if stale and old.get("claim"):
                # A start that only took long can still come back: it is
                # adopted then (start_check), never left running unowned.
                item["check"]["claim"] = old["claim"]
                item["check"]["was_kind"] = str(item.get("kind") or "")
            item["kind"] = "needs_you"
            if wait.get("state") == "met":
                line = (
                    "Ready: %s, but %s. It needs you: check it yourself or have "
                    "an agent check it." % (wait.get("seen") or "it happened", error)
                )
            else:
                line = "Couldn't start the check: %s. It needs you." % error
            _agent_line(item, line, tx.now)
            tx.changed("check_stopped", item["id"])
            out.append(dict(item))
        return out

    return _transact(fn)


class ApprovalChanged(WaitConflict):
    """What the person approved is not what is stored now (a 409 carrying
    the current ``what`` and ``token``)."""

    def __init__(self, message: str, what: str, token: str) -> None:
        super().__init__(message)
        self.what = what
        self.token = token


def approve_check(tid: str, what, seen, early: bool = False) -> Optional[dict]:
    """The person's approval of ``tid``'s one action, checked → the item,
    or None. Nothing is stamped here: :func:`mark_approved` does that once
    the check really started, so a busy or failed start can be approved
    again. ``what`` must be the stored ``approval.what`` and ``seen`` its
    :func:`approval_token` (:class:`ApprovalChanged` otherwise). Raises
    :class:`WaitConflict`: nothing to approve, already approved, the item
    is done, or its wait is not met (waiting, cancelled — a declined one
    too) unless ``early``. Nothing is written: :func:`mark_approved` marks
    the wait met ("approved early") and stamps the approval only once the
    check started. The item returned carries ``approval.token``."""

    def fn(tx: _Tx):
        item = tx.find(tid)
        if item is None:
            return None
        approval = (
            item.get("approval") if isinstance(item.get("approval"), dict) else {}
        )
        if not approval:
            raise WaitConflict("this to-do has no action waiting for approval")
        if item.get("done"):
            raise WaitConflict("this to-do is done")
        if approval.get("approved_at"):
            raise WaitConflict("already approved")
        token = approval_token(item)
        given = " ".join(what.split()) if isinstance(what, str) else ""
        if given != approval["what"]:
            raise ApprovalChanged(
                "this changed since you looked: the action is now “%s”"
                % approval["what"],
                approval["what"],
                token,
            )
        if seen != token:
            raise ApprovalChanged(
                "this to-do changed since you looked: read it again, then approve",
                approval["what"],
                token,
            )
        wait = item.get("wait") if isinstance(item.get("wait"), dict) else {}
        if wait and wait.get("state") != "met" and not early:
            raise WaitConflict(
                "what it waits for hasn't happened yet: send now: true to "
                "approve it anyway"
            )
        # Nothing changes here: the wait is marked met and the approval
        # stamped by mark_approved, once the check started.
        return dict(item, approval=dict(approval, token=token))

    return _transact(fn)


def mark_approved(
    tid: str, token: str, session: str, early: bool = False, declined_at: float = 0.0
) -> Optional[Tuple[dict, bool]]:
    """The approved check started in ``session``: stamp
    ``approval.approved_at`` → ``(item, True)``; a wait not met yet (an
    ``early`` approval) is marked met "approved early" in the same write,
    so the watcher never acts on it again. Stamped ONLY when what was
    approved is still what is stored — the approval's :func:`approval_token`
    is still ``token``, it was not declined since (``declined_at``: what
    ``/approve`` saw; a person may approve what they declined before), its
    wait is met (or ``early``)
    and the item's check is that session's — else nothing is approved and a
    thread line says so → ``(item, False)``. None: no such item."""

    def fn(tx: _Tx):
        item = tx.find(tid)
        if item is None:
            return None
        approval = (
            item.get("approval") if isinstance(item.get("approval"), dict) else {}
        )
        wait = item.get("wait") if isinstance(item.get("wait"), dict) else {}
        check = item.get("check") if isinstance(item.get("check"), dict) else {}
        same = (
            bool(approval.get("what"))
            and not approval.get("approved_at")
            and num(approval.get("declined_at")) == num(declined_at)
            and approval_token(item) == token
            and (not wait or wait.get("state") == "met" or early)
            and check.get("state") == "working"
            and check.get("session") == session
        )
        if not same:
            _agent_line(
                item,
                "The approval didn't apply: this to-do changed while its check "
                "was starting. %s checks only what you approved; anything new "
                "needs your approval again." % (session or "The check"),
                tx.now,
            )
            tx.changed("updated", tid)
            return dict(item), False
        if wait and wait.get("state") != "met":
            item["wait"] = dict(wait, state="met", met_at=tx.now, seen="approved early")
            for key in ("error", "error_since", "flagged_at"):
                item["wait"].pop(key, None)
        item["approval"] = {"what": approval["what"], "approved_at": tx.now}
        tx.changed("approved", tid)
        return dict(item), True

    return _transact(fn)


def decline(tid: str, note: str = "", close: bool = False) -> Optional[dict]:
    """The person declined ``tid``'s one action → the item, or None: it
    stays open as theirs (a waiting wait is cancelled: nothing would run
    when it happens) — "I'll do it myself". ``close`` is "Not needed": the
    to-do is checked off too, and ``note`` (their why) is kept on the
    approval. Raises :class:`WaitConflict` when there is nothing to decline
    (no approval, or already approved)."""
    note = str(note or "").strip()[:MAX_MESSAGE]

    def fn(tx: _Tx):
        item = tx.find(tid)
        if item is None:
            return None
        approval = (
            item.get("approval") if isinstance(item.get("approval"), dict) else {}
        )
        if not approval:
            raise WaitConflict("this to-do has no action waiting for approval")
        if approval.get("approved_at"):
            raise WaitConflict("already approved")
        item["approval"] = {"what": approval["what"], "declined_at": tx.now}
        if note:
            item["approval"]["note"] = note
        _cancel_wait(item)
        if close and not item.get("done"):
            item["done"] = True
            item["done_at"] = tx.now
        tx.changed("done" if close else "declined", tid)
        return dict(item)

    return _transact(fn)


def stop_stale_checks(max_s: float) -> List[dict]:
    """Every check still ``working`` ``max_s`` after it started: ``stopped``,
    a "the check never reported" line, and the item is the person's →
    the items (mirrors a follow-up's ``timeout_min``). Judged by the store's
    clock, the one ``check.at`` was stamped by (see :func:`claim_checks`)."""

    def fn(tx: _Tx):
        out = []
        for item in tx.items:
            check = item.get("check")
            if not checking(item) or item.get("done"):
                continue
            at = num(check.get("at"))
            if not at or tx.now - at <= max_s:
                continue
            item["check"] = dict(check, state="stopped", reported_at=tx.now)
            item["kind"] = "needs_you"
            _agent_line(
                item,
                "The check never reported (no answer within %d minutes). It needs you."
                % int(max_s // 60),
                tx.now,
            )
            tx.changed("check_stopped", item["id"])
            out.append(dict(item))
        return out

    return _transact(fn)
