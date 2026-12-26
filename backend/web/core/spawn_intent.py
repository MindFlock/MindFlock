"""Who asked for a session start: a person, or the system.

Every agent launch already goes through one gate (:mod:`backend.web.core.
launch_gate`), which has two kinds of caller: ``"person"`` (never queued nor
capped, asked only while memory is in trouble NOW, and then with a Start
anyway — a warning, not a refusal) and ``"auto"`` (queued, spaced, capped).
This module names the INTENT behind each start, finer than those two kinds,
so a queued or refused launch can say who it was for, and so a path can
declare a person's start explicitly and be sure it is never the one held
back:

==================  =========  ====================================================
intent              who        examples
==================  =========  ====================================================
``person``          a person   New session, Start, Start all, Restart, Duplicate,
                               Resume, Wake, opening a sleeping session
``command``         a person   the ``mindflock`` CLI, an API call made by hand
``restore``         system     the revive sweep after a restart, the auto-revive
                               of a killed agent, a boot-time wake
``schedule``        system     a scheduled plan
``route``           system     a flight (route) step starting a session
``pipeline``        system     the ticket / PR ingestion pipeline
``agent``           system     an agent's ``spawn_session`` (MCP), a worker's turn
``queue``           system     a queued prompt relaunching or waking its agent
``list``            system     the tasks after the first of New's several lines,
                               waiting their turn (the first is ``person``)
==================  =========  ====================================================

Only system intents are queued or refused by the memory gate. A refused
automatic RESTORE is never dropped: the gate records it and holds the session
offline with its resume command (:mod:`backend.web.core.held`), so a person
sees it and decides.

Stdlib only (the ticket pipeline imports the gate in another process).
"""

from __future__ import annotations

from typing import Optional

PERSON = "person"
COMMAND = "command"
RESTORE = "restore"
SCHEDULE = "schedule"
ROUTE = "route"
PIPELINE = "pipeline"
AGENT = "agent"
QUEUE = "queue"
LIST = "list"

PERSON_INTENTS = frozenset({PERSON, COMMAND})
SYSTEM_INTENTS = frozenset({RESTORE, SCHEDULE, ROUTE, PIPELINE, AGENT, QUEUE, LIST})
INTENTS = PERSON_INTENTS | SYSTEM_INTENTS

#: How each intent is said on a row, a log line or a refusal record.
LABELS = {
    PERSON: "you",
    COMMAND: "your command",
    RESTORE: "automatic restore",
    SCHEDULE: "a schedule",
    ROUTE: "a route",
    PIPELINE: "the pipeline",
    AGENT: "an agent",
    QUEUE: "a queued prompt",
    LIST: "the rest of your list",
}

#: The launch gate's existing ``kind`` strings → their intent.
_BY_KIND = {
    "revive": RESTORE,
    "queued prompt": QUEUE,
    "ticket": PIPELINE,
    "spawn": AGENT,
    "worker turn": AGENT,
    "flight": ROUTE,
    "schedule": SCHEDULE,
    "new": LIST,
}

#: Words in a gate ``source`` that name the intent when the kind does not.
_BY_SOURCE = (
    ("schedul", SCHEDULE),
    ("route", ROUTE),
    ("flight", ROUTE),
    ("pipeline", PIPELINE),
    ("ticket", PIPELINE),
    ("startup", RESTORE),
    ("restart", RESTORE),
    ("boot", RESTORE),
    ("revive", RESTORE),
    ("prompt queue", QUEUE),
    ("message", QUEUE),
    ("worker", AGENT),
    ("agent", AGENT),
)


def is_person(intent: Optional[str]) -> bool:
    """Whether ``intent`` is a person's own start."""
    return str(intent or "") in PERSON_INTENTS


def gate_kind(intent: Optional[str]) -> str:
    """The launch gate's caller kind for ``intent``: ``"person"`` or
    ``"auto"``. An unknown or empty intent is automatic — the gate's
    conservative side, as before this module existed."""
    return "person" if is_person(intent) else "auto"


def of(kind: str = "", source: str = "", intent: Optional[str] = None) -> str:
    """The intent of a gate launch: ``intent`` when given and known, else
    read from the gate's ``kind`` and ``source`` strings, and, knowing
    nothing, the generic system start :data:`AGENT`. Never a person's intent
    unless one was given: only a caller can say a person asked."""
    if intent and str(intent) in INTENTS:
        return str(intent)
    k = str(kind or "").strip().lower()
    if k in _BY_KIND:
        return _BY_KIND[k]
    s = str(source or "").strip().lower()
    for word, val in _BY_SOURCE:
        if word in s:
            return val
    if k == "wake":
        return RESTORE if not s or "a message" not in s else QUEUE
    return AGENT


def label(intent: Optional[str]) -> str:
    """ "automatic restore", "you", … ("" for an unknown intent)."""
    return LABELS.get(str(intent or ""), "")


# --------------------------------------------------------------------------- #
# Request receipts: a retried spawn / send / ship never acts twice
# --------------------------------------------------------------------------- #
# A caller that may retry (an agent whose tool reply was lost, a CLI run that
# timed out) sends a ``request_id`` of its own choosing with the request. The
# first request with that id runs and its answer is kept as a RECEIPT; a later
# request with the same id (same scope) gets the receipt back, marked
# ``replayed``, and changes nothing. While the first is still running, a
# repeat is told so (``in_progress``) instead of starting a second copy.
#
# In memory, for :data:`RECEIPT_TTL_S`: a server restart forgets them (a
# retry after a restart acts again — the same as before receipts existed).
import threading as _threading
import time as _time

RECEIPT_TTL_S = 24 * 3600.0
RECEIPTS_MAX = 2000
#: How long a request may stay "in progress" before a repeat may run it again
#: (the first one died without an answer).
RECEIPT_STALE_S = 600.0
_REQUEST_ID_MAX = 128

_RECEIPTS_LOCK = _threading.Lock()
#: (scope, request_id) -> {"at", "state": "running"|"done", "status", "body"}
_RECEIPTS: dict = {}


def valid_request_id(request_id) -> bool:
    return (
        isinstance(request_id, str)
        and 0 < len(request_id) <= _REQUEST_ID_MAX
        and request_id.strip() == request_id
        and all(ch.isprintable() for ch in request_id)
    )


def _prune_receipts(now: float) -> None:
    for k in [k for k, v in _RECEIPTS.items() if now - v["at"] > RECEIPT_TTL_S]:
        del _RECEIPTS[k]
    while len(_RECEIPTS) > RECEIPTS_MAX:
        del _RECEIPTS[min(_RECEIPTS, key=lambda k: _RECEIPTS[k]["at"])]


def receipt_begin(scope: str, request_id: str, now: Optional[float] = None):
    """Claim ``request_id`` in ``scope`` (e.g. ``"spawn"``, ``"send:<to>"``)
    → ``None`` (yours: run it, then :func:`receipt_finish` or
    :func:`receipt_drop`), ``("done", status, body)`` (already ran: answer
    with that), or ``("running", 0, None)`` (a copy is running now)."""
    now = _time.time() if now is None else float(now)
    key = (str(scope), str(request_id))
    with _RECEIPTS_LOCK:
        _prune_receipts(now)
        rec = _RECEIPTS.get(key)
        if rec is not None:
            if rec["state"] == "done":
                return ("done", rec["status"], rec["body"])
            if now - rec["at"] < RECEIPT_STALE_S:
                return ("running", 0, None)
        _RECEIPTS[key] = {"at": now, "state": "running", "status": 0, "body": None}
        return None


def receipt_finish(
    scope: str, request_id: str, status: int, body, now: Optional[float] = None
) -> None:
    """Keep the answer of a claimed request. A failure (status >= 400) is
    dropped instead: it changed nothing, so a retry runs it again."""
    now = _time.time() if now is None else float(now)
    key = (str(scope), str(request_id))
    with _RECEIPTS_LOCK:
        if int(status) >= 400:
            _RECEIPTS.pop(key, None)
            return
        _RECEIPTS[key] = {
            "at": now,
            "state": "done",
            "status": int(status),
            "body": body,
        }


def receipt_drop(scope: str, request_id: str) -> None:
    with _RECEIPTS_LOCK:
        _RECEIPTS.pop((str(scope), str(request_id)), None)


def receipt_get(scope: str, request_id: str) -> Optional[dict]:
    """``{"state", "status", "body", "at"}`` of a request, or None."""
    with _RECEIPTS_LOCK:
        rec = _RECEIPTS.get((str(scope), str(request_id)))
        return dict(rec) if rec else None


def _reset_receipts_for_tests() -> None:
    with _RECEIPTS_LOCK:
        _RECEIPTS.clear()
