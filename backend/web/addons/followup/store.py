"""The follow-ups' ONE store: ``followups.json`` (``{"followups": [...]}``).

Where: ``$MINDFLOCK_FOLLOWUPS_FILE`` (tests), else
``<config dir>/followups.json`` — through ``home_guard``, so a test that forgot
to point it elsewhere fails loudly instead of writing the owner's real list.

Every read-modify-write runs under one process-wide lock (:data:`_LOCK`) and
lands with an atomic replace, so the routes, the MCP tools (over REST) and the
scheduler can all write at once without losing an update. What a change sets
off outside this file — the ``addon.followup.changed`` event, the
``followup.needs_you`` push, the To-do item — runs AFTER the lock is released
(:class:`_Tx` collects them as effects), so a slow subscriber never holds up
another writer.

The state machine (docs/followups.md "Lifecycle") lives here as plain
functions with ``now`` passed in: :func:`apply_verdict` is the verdict table,
:func:`next_slot` decides what comes after a check (queue, then ``every``,
within ``max_checks`` / ``until``). The tests drive them with a fixed clock.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from backend import compat
from backend.fsutil import atomic_write_text

from . import when as _when

# --------------------------------------------------------------------------- #
# Vocabulary and limits (docs/followups.md "Data model")
# --------------------------------------------------------------------------- #
STATUSES = ("watching", "checking", "needs_you", "closed")
MODES = ("agent", "you", "command")
PRIORITIES = ("high", "normal", "low")
CREATORS = ("you", "agent", "assistant")
OUTCOMES = ("worked", "didnt_work", "dropped")
#: What a check may report (REST / ``report_check``).
REPORTED_VERDICTS = ("worked", "didnt_work", "inconclusive", "not_yet")
#: What only the server records: a check that never reported, a reminder.
SERVER_VERDICTS = ("stalled", "due")
VERDICTS = REPORTED_VERDICTS + SERVER_VERDICTS
CHECK_BY = ("agent", "you", "command", "server")
VIA = ("origin", "new", "command")

#: The verdict in words — the To-do text, the push, the pane.
VERDICT_WORDS = {
    "worked": "it worked",
    "didnt_work": "it didn't work",
    "inconclusive": "couldn't tell",
    "not_yet": "too early to tell",
    "stalled": "the check never reported",
    "due": "time to check",
}
OUT_OF_CHECKS = "out of checks"
#: A stalled check whose summary starts with this never ran (no folder, no
#: session could start): its reason says so, not "never reported".
START_FAILED = "Couldn't start the check: "
COULDNT_START = "the check couldn't start"
NO_LATER_CHECK = "no later check scheduled"

MAX_TITLE = 200
MAX_QUESTION = 2000
MAX_SUCCESS = 2000
MAX_BASELINE = 4000
MAX_HOW = 8000
MAX_COMMAND = 4000
MAX_PATH = 1000
MAX_SHORT = 300  # session / branch
MAX_URL = 1000
MAX_LINKS = 20
MAX_TAGS = 20
MAX_TAG = 50
MAX_SUMMARY = 2000
MAX_EVIDENCE = 8000
MAX_NOTE = 2000
MAX_CHECKS_KEPT = 100
DEFAULT_TIMEOUT_MIN = 180
MIN_TIMEOUT_MIN = 5
MAX_TIMEOUT_MIN = 7 * 1440
DEFAULT_WHEN = "tomorrow"
#: "due within a day" in the counts.
DUE_SOON_S = 86400.0

#: The fields a create may set (``when`` / ``every`` / ``max_checks`` /
#: ``until`` become ``schedule``). PATCH takes the same minus ``created_by``.
CREATE_FIELDS = (
    "title",
    "question",
    "success",
    "baseline",
    "how",
    "mode",
    "prefer_origin",
    "command",
    "cwd",
    "session",
    "repo_path",
    "branch",
    "pr_url",
    "links",
    "tags",
    "priority",
    "created_by",
    "auto_close",
    "timeout_min",
)
_SCHEDULE_INPUTS = ("when", "every", "max_checks", "until")

#: The one lock around every read-modify-write of the file.
_LOCK = threading.RLock()

_FILE_NAME = "followups.json"


class StoreError(RuntimeError):
    """The file exists but cannot be read as a follow-up list. Writes refuse
    rather than replace it with an empty one; reads treat it as empty."""


class StateError(RuntimeError):
    """The follow-up is in the wrong state for this action (a 409)."""


# --------------------------------------------------------------------------- #
# Path + files
# --------------------------------------------------------------------------- #
def followups_path() -> Path:
    """``$MINDFLOCK_FOLLOWUPS_FILE``, else ``<config dir>/followups.json``."""
    from backend.config.config import GetConfigDir
    from backend.config.home_guard import guard

    env = os.environ.get("MINDFLOCK_FOLLOWUPS_FILE")
    return Path(guard(env or os.path.join(GetConfigDir(), _FILE_NAME), "follow-ups"))


#: The atomic writer (a module attribute so a test can make it fail).
_write_text = atomic_write_text


def _read(strict: bool) -> List[dict]:
    path = followups_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except OSError as err:
        if strict:
            raise StoreError("followups.json can't be read: %s" % err)
        return []
    if not raw.strip():
        return []
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        if strict:
            raise StoreError(
                "followups.json is not valid JSON — fix it (or empty it) and try again"
            )
        return []
    rows = data.get("followups") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        if strict:
            raise StoreError('followups.json has no "followups" list')
        return []
    return [norm(r) for r in rows if isinstance(r, dict) and r.get("id")]


def _dump(rows: List[dict]) -> None:
    path = followups_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_text(path, json.dumps({"followups": rows}, indent=2) + "\n")


def _num(value) -> Optional[float]:
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None  # NaN is no time


def norm(raw: dict) -> dict:
    """A stored row with every field present (an older or hand-edited row
    reads like a new one). Unknown fields are carried through."""
    out = dict(raw)
    for key in (
        "title",
        "question",
        "success",
        "baseline",
        "how",
        "command",
        "cwd",
        "session",
        "repo_path",
        "branch",
        "pr_url",
        "needs_you_reason",
        "outcome_note",
    ):
        out[key] = str(out.get(key) or "")
    out["mode"] = out.get("mode") if out.get("mode") in MODES else "agent"
    out["prefer_origin"] = out.get("prefer_origin") is not False
    out["priority"] = (
        out.get("priority") if out.get("priority") in PRIORITIES else "normal"
    )
    out["created_by"] = (
        out.get("created_by") if out.get("created_by") in CREATORS else "you"
    )
    # A ``worked`` verdict closes an agent / command check by default (the
    # person still sees it under closed, with the evidence); "Just remind
    # me" (mode you) never gets one. An explicit true / false is kept.
    if isinstance(out.get("auto_close"), bool):
        out["auto_close"] = out["auto_close"]
    else:
        out["auto_close"] = out["mode"] in ("agent", "command")
    out["timeout_min"] = int(_num(out.get("timeout_min")) or DEFAULT_TIMEOUT_MIN)
    for key in ("links", "tags"):
        val = out.get(key)
        out[key] = [str(v) for v in val] if isinstance(val, list) else []
    sched = out.get("schedule") if isinstance(out.get("schedule"), dict) else {}
    out["schedule"] = {
        "next_at": _num(sched.get("next_at")),
        "queue": sorted(
            t for t in (_num(v) for v in sched.get("queue") or []) if t is not None
        ),
        "every_min": int(_num(sched.get("every_min")) or 0) or None,
        "max_checks": int(_num(sched.get("max_checks")) or 0) or None,
        "until": _num(sched.get("until")),
    }
    out["status"] = out.get("status") if out.get("status") in STATUSES else "watching"
    out["checking"] = (
        out.get("checking") if isinstance(out.get("checking"), dict) else None
    )
    out["checks"] = [c for c in out.get("checks") or [] if isinstance(c, dict)]
    out["outcome"] = out.get("outcome") if out.get("outcome") in OUTCOMES else None
    for key in ("created_at", "updated_at"):
        out[key] = _num(out.get(key)) or 0.0
    out["closed_at"] = _num(out.get("closed_at"))
    return out


# --------------------------------------------------------------------------- #
# The transaction
# --------------------------------------------------------------------------- #
#: Set (by the routes) while a call comes from an agent or a script, not
#: the person's page. asyncio.to_thread copies it into the store's thread.
BY_AGENT: contextvars.ContextVar = contextvars.ContextVar(
    "followup_by_agent", default=False
)


class _Tx:
    """One read-modify-write: the list (read strictly) and what to do once
    the lock is released (``effects``: events, the To-do bridge)."""

    def __init__(self, now: float) -> None:
        self.now = now
        self.rows: List[dict] = _read(strict=True)
        self.dirty = False
        self.effects: List[Callable[[], None]] = []
        #: The change is the person's answer (their page), not an agent's
        #: call or a check: only then does leaving needs_you close the
        #: person's to-do (:func:`_transition_effects`).
        self.person = not BY_AGENT.get()

    def find(self, fid: str) -> Optional[dict]:
        return next((r for r in self.rows if r["id"] == fid), None)

    def changed(self, row: dict, reason: str) -> None:
        """``row`` changed: stamp it, and announce it after the write."""
        row["updated_at"] = self.now
        self.dirty = True
        data = {"reason": reason, "id": row["id"], "status": row["status"]}
        self.effects.append(lambda: _emit("addon.followup.changed", data))


@contextlib.contextmanager
def _file_lock():
    """An advisory lock on ``followups.json.lock`` beside the file. Two
    servers can share one ``~/.mindflock`` (an installed one and a dev one):
    the thread lock covers only this process, and a claim both made would
    start one check twice. Best effort — no lock file, no cross-process lock."""
    path = followups_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(str(path) + ".lock", "a+")
    except OSError:
        yield
        return
    try:
        try:
            compat.flock(fh, compat.LOCK_EX)
        except OSError:
            pass
        yield
    finally:
        try:
            compat.flock(fh, compat.LOCK_UN)
        except OSError:
            pass
        fh.close()


def _transact(fn: Callable[[_Tx], object], now: Optional[float] = None):
    """Run ``fn(tx)`` under the locks; write if it changed anything; run the
    effects after the locks are released."""
    with _LOCK, _file_lock():
        tx = _Tx(time.time() if now is None else now)
        result = fn(tx)
        if tx.dirty:
            _dump(tx.rows)
        effects = list(tx.effects)
    for effect in effects:
        try:
            effect()
        except Exception:  # noqa: BLE001 — side effects never fail a write
            pass
    return result


def _emit(event: str, data: dict, session: str = "") -> None:
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(event, session=session, data=data)
    except Exception:  # noqa: BLE001 — clients also poll
        pass


# --------------------------------------------------------------------------- #
# Validation (REST + MCP input)
# --------------------------------------------------------------------------- #
def _str(body: dict, key: str, limit: int) -> Optional[str]:
    """The stripped string at ``body[key]`` (None when absent)."""
    if key not in body or body[key] is None:
        return None
    val = body[key]
    if not isinstance(val, str):
        raise ValueError("%s must be a string" % key)
    val = val.strip()
    if len(val) > limit:
        raise ValueError("%s is too long (max %d characters)" % (key, limit))
    return val


def _bool(body: dict, key: str) -> Optional[bool]:
    if key not in body or body[key] is None:
        return None
    if not isinstance(body[key], bool):
        raise ValueError("%s must be true or false" % key)
    return body[key]


def _str_list(body: dict, key: str, most: int, each: int) -> Optional[List[str]]:
    if key not in body or body[key] is None:
        return None
    val = body[key]
    if not isinstance(val, list):
        raise ValueError("%s must be a list of strings" % key)
    if len(val) > most:
        raise ValueError("at most %d %s" % (most, key))
    out = []
    for v in val:
        if not isinstance(v, str):
            raise ValueError("%s must be a list of strings" % key)
        v = v.strip()
        if len(v) > each:
            raise ValueError("each of %s is at most %d characters" % (key, each))
        if v and v not in out:
            out.append(v)
    return out


def _choice(body: dict, key: str, allowed: Tuple[str, ...]) -> Optional[str]:
    val = _str(body, key, 40)
    if val is None:
        return None
    val = val.lower()
    if val not in allowed:
        raise ValueError("%s must be one of %s" % (key, ", ".join(allowed)))
    return val


def _int(body: dict, key: str, lo: int, hi: int) -> Optional[int]:
    if key not in body or body[key] in (None, ""):
        return None
    val = body[key]
    if isinstance(val, bool) or not isinstance(val, (int, float)) or val != int(val):
        raise ValueError("%s must be a whole number" % key)
    val = int(val)
    if not lo <= val <= hi:
        raise ValueError("%s must be between %d and %d" % (key, lo, hi))
    return val


_TEXT_LIMITS = (
    ("title", MAX_TITLE),
    ("question", MAX_QUESTION),
    ("success", MAX_SUCCESS),
    ("baseline", MAX_BASELINE),
    ("how", MAX_HOW),
    ("command", MAX_COMMAND),
    ("cwd", MAX_PATH),
    ("session", MAX_SHORT),
    ("repo_path", MAX_PATH),
    ("branch", MAX_SHORT),
    ("pr_url", MAX_URL),
)


def _clean_fields(body: dict, allowed: Tuple[str, ...]) -> dict:
    out: dict = {}
    for key, limit in _TEXT_LIMITS:
        if key in allowed:
            val = _str(body, key, limit)
            if val is not None:
                out[key] = val
    for key in ("title", "question"):
        if key in out and not out[key]:
            raise ValueError("%s can't be empty" % key)
    for key in ("prefer_origin", "auto_close"):
        if key in allowed:
            val = _bool(body, key)
            if val is not None:
                out[key] = val
    if "mode" in allowed:
        val = _choice(body, "mode", MODES)
        if val is not None:
            out["mode"] = val
    if "priority" in allowed:
        val = _choice(body, "priority", PRIORITIES)
        if val is not None:
            out["priority"] = val
    if "created_by" in allowed:
        val = _choice(body, "created_by", CREATORS)
        if val is not None:
            out["created_by"] = val
    if "links" in allowed:
        val = _str_list(body, "links", MAX_LINKS, MAX_URL)
        if val is not None:
            out["links"] = val
    if "tags" in allowed:
        val = _str_list(body, "tags", MAX_TAGS, MAX_TAG)
        if val is not None:
            out["tags"] = val
    if "timeout_min" in allowed:
        val = _int(body, "timeout_min", MIN_TIMEOUT_MIN, MAX_TIMEOUT_MIN)
        if val is not None:
            out["timeout_min"] = val
    return out


def _clean_schedule(body: dict, now: float, default_when: str = "") -> dict:
    """``when`` / ``every`` / ``max_checks`` / ``until`` → the schedule
    fields they set (``times`` = the parsed checkpoints). ``""`` / ``null``
    for every / max_checks / until clears that field."""
    out: dict = {}
    when = body.get("when")
    if when is None and default_when:
        when = default_when
    if when is not None:
        if not isinstance(when, str):
            raise ValueError("when must be text like 'tomorrow 9am'")
        out["times"] = _when.parse_when(when, now)
    if "every" in body:
        every = body.get("every")
        if every in (None, ""):
            out["every_min"] = None
        elif not isinstance(every, str):
            raise ValueError("every must be text like '6h'")
        else:
            out["every_min"] = _when.parse_every(every)
    if "max_checks" in body:
        out["max_checks"] = _int(body, "max_checks", 1, 1000)
    if "until" in body:
        until = body.get("until")
        if until in (None, ""):
            out["until"] = None
        elif not isinstance(until, str):
            raise ValueError("until must be text like 'next week'")
        else:
            out["until"] = _when.parse_when(until, now)[-1]
    return out


def clean_new(body, now: float) -> dict:
    """A create body, validated → ``{"fields": {...}, "schedule": {...}}``.
    Raises ``ValueError`` with the reason (a 400)."""
    if not isinstance(body, dict):
        raise ValueError("send the follow-up as a JSON object")
    fields = _clean_fields(body, CREATE_FIELDS)
    for key in ("title", "question"):
        if not fields.get(key):
            raise ValueError("%s is required" % key)
    mode = fields.get("mode", "agent")
    if mode == "command" and not fields.get("command"):
        raise ValueError("command mode needs a command")
    schedule = _clean_schedule(body, now, DEFAULT_WHEN)
    return {"fields": fields, "schedule": schedule}


def clean_patch(body, now: float) -> dict:
    """A PATCH body, validated → ``{"fields", "schedule"}`` (only what was
    sent; ``when`` present = replace the checkpoints)."""
    if not isinstance(body, dict):
        raise ValueError("send the changes as a JSON object")
    if "created_by" in body:
        raise ValueError("created_by can't be changed")
    allowed = tuple(f for f in CREATE_FIELDS if f != "created_by")
    return {
        "fields": _clean_fields(body, allowed),
        "schedule": _clean_schedule(body, now),
    }


def clean_check(body) -> dict:
    """A reported check → ``{verdict, summary, evidence, next_check, by,
    session}``. ``next_check`` stays text (parsed when recorded)."""
    if not isinstance(body, dict):
        raise ValueError("send the check as a JSON object")
    verdict = _choice(body, "verdict", REPORTED_VERDICTS)
    if not verdict:
        raise ValueError(
            "verdict is required: one of %s" % ", ".join(REPORTED_VERDICTS)
        )
    summary = _str(body, "summary", MAX_SUMMARY)
    if not summary:
        raise ValueError("summary is required")
    evidence = body.get("evidence")
    if evidence is None:
        evidence = ""
    elif not isinstance(evidence, str):
        raise ValueError("evidence must be a string")
    evidence = evidence.strip()[-MAX_EVIDENCE:]
    next_check = _str(body, "next_check", 200) or ""
    by = _choice(body, "by", ("agent", "you")) or "agent"
    session = _str(body, "session", MAX_SHORT) or ""
    return {
        "verdict": verdict,
        "summary": summary,
        "evidence": evidence,
        "next_check": next_check,
        "by": by,
        "session": session,
    }


# --------------------------------------------------------------------------- #
# The state machine (pure: rows in, rows changed, ``now`` given)
# --------------------------------------------------------------------------- #
def next_slot(row: dict, now: float) -> Tuple[Optional[float], str]:
    """What comes after a check: ``(time, "")`` — the queue's head (an
    overdue checkpoint collapses to ``now``: one catch-up check, not a burst),
    else ``now + every`` — or ``(None, reason)`` when nothing is left or
    ``max_checks`` / ``until`` ran out. Pops the used checkpoint(s)."""
    sched = row["schedule"]
    made = len(row["checks"])
    if sched.get("max_checks") and made >= sched["max_checks"]:
        return None, OUT_OF_CHECKS
    queue = sorted(sched.get("queue") or [])
    at: Optional[float] = None
    if queue:
        past = [t for t in queue if t <= now]
        if past:
            at = now
            queue = [t for t in queue if t > now]
        else:
            at = queue.pop(0)
    elif sched.get("every_min"):
        at = now + sched["every_min"] * 60.0
    if at is None:
        return None, NO_LATER_CHECK
    until = sched.get("until")
    if until is not None and at > until:
        return None, OUT_OF_CHECKS
    sched["queue"] = queue
    return at, ""


def _watch(row: dict, at: float) -> None:
    row["status"] = "watching"
    row["schedule"]["next_at"] = at
    row["needs_you_reason"] = ""
    row["checking"] = None


def _needs_you(row: dict, reason: str) -> None:
    row["status"] = "needs_you"
    row["schedule"]["next_at"] = None
    row["needs_you_reason"] = reason[:300]
    row["checking"] = None


def apply_verdict(row: dict, check: dict, now: float, next_times: List[float]) -> None:
    """The verdict table (docs/followups.md): append ``check`` to ``row`` and
    move it on. ``next_times`` is a ``not_yet``'s own ``next_check`` parsed
    (its first time is next; the rest join the queue)."""
    row["checks"].append(check)
    row["checks"] = row["checks"][-MAX_CHECKS_KEPT:]
    row["checking"] = None
    verdict = check["verdict"]
    words = VERDICT_WORDS[verdict]
    if verdict == "stalled" and str(check.get("summary") or "").startswith(
        START_FAILED
    ):
        words = COULDNT_START
    if verdict == "worked" and row["auto_close"]:
        row["status"] = "closed"
        row["outcome"] = "worked"
        row["outcome_note"] = check.get("summary", "")[:MAX_NOTE]
        row["closed_at"] = now
        row["schedule"]["next_at"] = None
        row["needs_you_reason"] = ""
        return
    if verdict in ("worked", "didnt_work", "stalled", "due"):
        _needs_you(row, words)
        return
    if verdict == "not_yet" and next_times:
        sched = row["schedule"]
        if sched.get("max_checks") and len(row["checks"]) >= sched["max_checks"]:
            _needs_you(row, OUT_OF_CHECKS)
            return
        if sched.get("until") is not None and next_times[0] > sched["until"]:
            _needs_you(row, OUT_OF_CHECKS)
            return
        sched["queue"] = sorted(set(sched.get("queue") or []) | set(next_times[1:]))
        check["next_at"] = next_times[0]
        _watch(row, next_times[0])
        return
    at, reason = next_slot(row, now)
    if at is None:
        _needs_you(
            row, reason if reason == OUT_OF_CHECKS else "%s — %s" % (words, reason)
        )
        return
    if verdict == "not_yet":
        check["next_at"] = at
    _watch(row, at)


def make_check(row: dict, verdict: str, summary: str, now: float, **extra) -> dict:
    """A ``checks[]`` entry: numbered, stamped, with the running check's
    ``via`` / ``session`` unless the reporter named its own."""
    running = row.get("checking") or {}
    entry = {
        "n": (row["checks"][-1].get("n", len(row["checks"])) if row["checks"] else 0)
        + 1,
        "at": now,
        "by": extra.get("by") or "agent",
        "via": extra.get("via") or running.get("via") or "",
        "session": extra.get("session") or running.get("session") or "",
        "verdict": verdict,
        "summary": summary,
        "evidence": extra.get("evidence") or "",
        "next_at": None,
    }
    return entry


def todo_entry(row: dict) -> dict:
    """The To-do item a needs_you follow-up keeps open (docs/followups.md
    "Events, push and To-do")."""
    last = row["checks"][-1] if row["checks"] else {}
    verdict = last.get("verdict") or "due"
    words = row.get("needs_you_reason") or VERDICT_WORDS.get(verdict, verdict)
    details = row["question"]
    if last.get("summary"):
        details += "\n\n" + last["summary"]
    return {
        "text": ("Follow-up: %s — %s" % (row["title"], words))[:1000],
        "details": details[:20000],
        "kind": "needs_you",
        "source": "agent" if last.get("by") == "agent" else "you",
        "session": (last.get("session") or row.get("session") or "")[:500],
        "key": todo_key(row["id"]),
    }


def todo_key(fid: str) -> str:
    return "followup:%s" % fid


def _detail(row: dict) -> str:
    """The push body: the title, the verdict in words, the summary."""
    last = row["checks"][-1] if row["checks"] else {}
    words = row.get("needs_you_reason") or VERDICT_WORDS.get(last.get("verdict"), "")
    out = "%s — %s" % (row["title"], words)
    if last.get("summary"):
        out += ": " + last["summary"]
    return out[:500]


def _transition_effects(tx: _Tx, before: str, row: dict) -> None:
    """The To-do bridge + ``followup.needs_you``, by status edge. Entering
    needs_you (or a fresh verdict while in it) opens/updates the item; any
    other status closes it."""
    after = row["status"]
    if after == "needs_you":
        entry = todo_entry(row)
        last = row["checks"][-1] if row["checks"] else {}
        data = {
            "id": row["id"],
            "title": row["title"],
            "verdict": last.get("verdict") or "",
            "detail": _detail(row),
        }
        tx.effects.append(lambda: _todo_upsert(entry))
        tx.effects.append(
            lambda: _emit("followup.needs_you", data, session=entry["session"])
        )
    elif before == "needs_you":
        key = todo_key(row["id"])
        if tx.person:
            tx.effects.append(lambda: _todo_close(key))
        else:
            # Not the person's answer (its own check, an agent's close):
            # the person's to-do stays, marked "the agent thinks this is
            # done" for them to confirm (day-two audit).
            tx.effects.append(lambda: _todo_mark(key))
    if after == "closed" and before != "closed" and closed_by_check(row):
        # A check said it worked and closed it on its own (auto_close): say
        # so, or the person never learns it happened. No push.
        last = row["checks"][-1]
        data = {
            "id": row["id"],
            "title": row["title"],
            "summary": str(last.get("summary") or ""),
            "detail": "Worked, so it closed: %s" % row["title"],
        }
        session = str(last.get("session") or "")
        tx.effects.append(
            lambda: _emit("followup.closed_worked", data, session=session)
        )


def closed_by_check(row: dict) -> bool:
    """``row`` was closed by its own check's ``worked`` verdict (auto_close),
    not by the person."""
    last = row["checks"][-1] if row.get("checks") else {}
    return (
        row.get("status") == "closed"
        and row.get("outcome") == "worked"
        and last.get("verdict") == "worked"
        and last.get("at") == row.get("closed_at")
    )


def _todo_upsert(entry: dict) -> None:
    from backend.web.addons.todo import store as _todo

    _todo.add_items([_todo.clean_new(entry)])


def _todo_mark(key: str) -> None:
    from backend.web.addons.todo import store as _todo

    _todo.mark_agent_done([key])


def _todo_close(key: str) -> None:
    from backend.web.addons.todo import store as _todo

    _todo.close_items([key])


# --------------------------------------------------------------------------- #
# Reads
# --------------------------------------------------------------------------- #
_TIER = {"high": 0, "normal": 1, "low": 2}
_STATUS_ORDER = {"needs_you": 0, "checking": 1, "watching": 2}


def ordered(rows: List[dict], closed: bool = False) -> List[dict]:
    """Open ones needs_you (high priority first, then oldest-waiting), then
    checking (oldest first), then watching (soonest next_at); ``closed`` adds
    the closed ones after, newest first."""

    def key(r: dict):
        rank = _STATUS_ORDER[r["status"]]
        if r["status"] == "watching":
            return (rank, r["schedule"]["next_at"] or float("inf"), 0)
        if r["status"] == "checking":
            return (rank, (r.get("checking") or {}).get("since") or 0, 0)
        return (rank, _TIER[r["priority"]], r["updated_at"])

    out = sorted((r for r in rows if r["status"] != "closed"), key=key)
    if closed:
        out += sorted(
            (r for r in rows if r["status"] == "closed"),
            key=lambda r: -(r.get("closed_at") or r["updated_at"]),
        )
    return out


def counts(rows: List[dict], now: float) -> Dict[str, int]:
    c = {s: 0 for s in STATUSES}
    for r in rows:
        c[r["status"]] += 1
    c["due_24h"] = sum(
        1
        for r in rows
        if r["status"] == "watching"
        and r["schedule"]["next_at"] is not None
        and r["schedule"]["next_at"] <= now + DUE_SOON_S
    )
    return c


def list_rows() -> List[dict]:
    with _LOCK:
        return _read(strict=False)


def snapshot(
    closed: bool = False, limit: int = 500, now: Optional[float] = None
) -> dict:
    now = time.time() if now is None else now
    rows = list_rows()
    return {"followups": ordered(rows, closed)[:limit], "counts": counts(rows, now)}


def get(fid: str) -> Optional[dict]:
    return next((r for r in list_rows() if r["id"] == fid), None)


def badge() -> dict:
    c = counts(list_rows(), time.time())
    n = c["needs_you"]
    if not n:
        title = "%d watching" % c["watching"] if c["watching"] else ""
        return {"count": 0, "title": title}
    title = "%d follow-up%s need%s you" % (
        n,
        "" if n == 1 else "s",
        "s" if n == 1 else "",
    )
    return {"count": n, "title": title}


# --------------------------------------------------------------------------- #
# Writes
# --------------------------------------------------------------------------- #
def _new_id(rows: List[dict]) -> str:
    taken = {r["id"] for r in rows}
    while True:
        fid = uuid.uuid4().hex[:8]
        if fid not in taken:
            return fid


def _set_schedule(row: dict, sched: dict) -> None:
    for key in ("every_min", "max_checks", "until"):
        if key in sched:
            row["schedule"][key] = sched[key]


def create(clean: dict, now: Optional[float] = None) -> dict:
    """Add a validated follow-up (:func:`clean_new`) → the stored row."""

    def fn(tx: _Tx):
        fields, sched = clean["fields"], clean["schedule"]
        times = sched["times"]
        row = norm({"id": _new_id(tx.rows), **fields})
        row["schedule"]["next_at"] = times[0]
        row["schedule"]["queue"] = times[1:]
        _set_schedule(row, sched)
        row["status"] = "watching"
        row["created_at"] = tx.now
        tx.rows.append(row)
        tx.changed(row, "added")
        return row

    return _transact(fn, now)


def _mutate(fid: str, fn: Callable[[_Tx, dict], str], now: Optional[float]):
    """Run ``fn(tx, row)`` → reason on one row; None when there is no such
    row. ``fn`` raises :class:`StateError` for a wrong state."""

    def body(tx: _Tx):
        row = tx.find(fid)
        if row is None:
            return None
        before = row["status"]
        reason = fn(tx, row)
        if reason:
            tx.changed(row, reason)
            if row["status"] != before or reason == "checked":
                _transition_effects(tx, before, row)
        return row

    return _transact(body, now)


def patch(fid: str, clean: dict, now: Optional[float] = None) -> Optional[dict]:
    """Apply a validated PATCH (:func:`clean_patch`). A new ``when`` replaces
    the checkpoints: a watching or needs_you follow-up watches again from the
    first one; a running check keeps running and the times wait in the queue;
    a closed one refuses (reopen it instead)."""

    def fn(tx: _Tx, row: dict) -> str:
        fields, sched = clean["fields"], clean["schedule"]
        if row["status"] == "closed" and "times" in sched:
            raise StateError("it's closed — reopen it to schedule a check")
        mode = fields.get("mode", row["mode"])
        command = fields.get("command", row["command"])
        if mode == "command" and not command:
            raise ValueError("command mode needs a command")
        row.update(fields)
        _set_schedule(row, sched)
        if "times" in sched:
            times = sched["times"]
            if row["status"] == "checking":
                row["schedule"]["queue"] = times
            else:
                row["schedule"]["queue"] = times[1:]
                _watch(row, times[0])
        return "updated"

    return _mutate(fid, fn, now)


def delete(fid: str, now: Optional[float] = None) -> bool:
    def fn(tx: _Tx):
        row = tx.find(fid)
        if row is None:
            return False
        tx.rows = [r for r in tx.rows if r is not row]
        tx.dirty = True
        data = {"reason": "removed", "id": fid, "status": row["status"]}
        tx.effects.append(lambda: _emit("addon.followup.changed", data))
        if row["status"] == "needs_you":
            key = todo_key(fid)
            tx.effects.append(
                (lambda: _todo_close(key)) if tx.person else (lambda: _todo_mark(key))
            )
        return True

    return _transact(fn, now)


def check_now(fid: str, now: Optional[float] = None) -> Optional[dict]:
    """Due now: the scheduler's next tick (which the route kicks) runs it."""

    def fn(tx: _Tx, row: dict) -> str:
        if row["status"] in ("closed", "checking"):
            raise StateError(
                "it's closed — reopen it first"
                if row["status"] == "closed"
                else "a check is already running"
            )
        _watch(row, tx.now)
        return "check_now"

    return _mutate(fid, fn, now)


def snooze(fid: str, times: List[float], now: Optional[float] = None) -> Optional[dict]:
    def fn(tx: _Tx, row: dict) -> str:
        if row["status"] in ("closed", "checking"):
            raise StateError(
                "it's closed — reopen it instead"
                if row["status"] == "closed"
                else "a check is running — wait for its verdict"
            )
        row["schedule"]["queue"] = list(times[1:])
        _watch(row, times[0])
        return "snoozed"

    return _mutate(fid, fn, now)


def close(
    fid: str, outcome: str, note: str, now: Optional[float] = None
) -> Optional[dict]:
    def fn(tx: _Tx, row: dict) -> str:
        if row["status"] == "closed":
            raise StateError("it's already closed")
        row["status"] = "closed"
        row["outcome"] = outcome
        row["outcome_note"] = note
        row["closed_at"] = tx.now
        row["schedule"]["next_at"] = None
        row["needs_you_reason"] = ""
        row["checking"] = None
        return "closed"

    return _mutate(fid, fn, now)


def reopen(fid: str, times: List[float], now: Optional[float] = None) -> Optional[dict]:
    def fn(tx: _Tx, row: dict) -> str:
        if row["status"] != "closed":
            raise StateError("it isn't closed")
        row["outcome"] = None
        row["outcome_note"] = ""
        row["closed_at"] = None
        row["schedule"]["queue"] = list(times[1:])
        _watch(row, times[0])
        return "reopened"

    return _mutate(fid, fn, now)


def record_check(fid: str, check: dict, now: Optional[float] = None) -> Optional[dict]:
    """Record a reported check (:func:`clean_check`) and apply the verdict
    table. A closed follow-up refuses (409); a ``not_yet`` whose
    ``next_check`` doesn't parse is a ``ValueError`` (400)."""

    def fn(tx: _Tx, row: dict) -> str:
        if row["status"] == "closed":
            raise StateError("it's closed — reopen it to record a check")
        next_times: List[float] = []
        if check["verdict"] == "not_yet" and check.get("next_check"):
            next_times = _when.parse_when(check["next_check"], tx.now)
        entry = make_check(
            row,
            check["verdict"],
            check["summary"],
            tx.now,
            by=check.get("by"),
            session=check.get("session"),
            evidence=check.get("evidence"),
        )
        apply_verdict(row, entry, tx.now, next_times)
        tx.person = False  # a check's report, never the person's answer
        return "checked"

    return _mutate(fid, fn, now)


def record_server_verdict(
    fid: str,
    verdict: str,
    summary: str,
    now: Optional[float] = None,
    *,
    by: str = "server",
    evidence: str = "",
    via: str = "",
    session: str = "",
    only_if_checking: bool = False,
) -> Optional[dict]:
    """The scheduler's own verdicts — ``stalled``, ``due``, a command's
    ``worked`` / ``didnt_work``. ``only_if_checking``: skip (return the row
    unchanged) unless a check is still running — a late timeout must not
    overwrite the report that just landed."""

    def fn(tx: _Tx, row: dict) -> str:
        if row["status"] == "closed":
            return ""
        if only_if_checking and row["status"] != "checking":
            return ""
        entry = make_check(
            row,
            verdict,
            summary,
            tx.now,
            by=by,
            via=via,
            session=session,
            evidence=evidence,
        )
        apply_verdict(row, entry, tx.now, [])
        tx.person = False  # the scheduler's own verdict
        return "checked"

    return _mutate(fid, fn, now)


def claim_due(now: Optional[float] = None) -> List[dict]:
    """Flip every watching follow-up whose ``next_at`` has come to checking
    (``checking.via`` "" until the runner says how) → copies of the claimed
    rows. Done under the lock, so two ticks never fire one check twice."""

    def fn(tx: _Tx):
        claimed = []
        for row in tx.rows:
            at = row["schedule"]["next_at"]
            if row["status"] == "watching" and at is not None and at <= tx.now:
                row["status"] = "checking"
                row["schedule"]["next_at"] = None
                row["checking"] = {"since": tx.now, "via": "", "session": ""}
                tx.changed(row, "checking")
                claimed.append(json.loads(json.dumps(row)))
        return claimed

    return _transact(fn, now)


def set_checking(fid: str, via: str, session: str, now: Optional[float] = None):
    """The runner started the check: say how (``origin`` / ``new`` /
    ``command``) and where. No-op unless it is still checking."""

    def fn(tx: _Tx, row: dict) -> str:
        if row["status"] != "checking":
            return ""
        running = dict(row.get("checking") or {})
        running.update({"via": via, "session": session})
        running.setdefault("since", tx.now)
        row["checking"] = running
        data = {"id": row["id"], "title": row["title"], "via": via, "session": session}
        tx.effects.append(lambda: _emit("followup.checking", data, session=session))
        return "checking"

    return _mutate(fid, fn, now)


def stalled_ids(now: Optional[float] = None) -> List[Tuple[str, int]]:
    """``(id, timeout_min)`` of the checks running past their timeout."""
    now = time.time() if now is None else now
    out = []
    for row in list_rows():
        running = row.get("checking") or {}
        if row["status"] != "checking":
            continue
        since = _num(running.get("since")) or 0.0
        if now - since > row["timeout_min"] * 60.0:
            out.append((row["id"], row["timeout_min"]))
    return out
