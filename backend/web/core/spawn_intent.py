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

PERSON_INTENTS = frozenset({PERSON, COMMAND})
SYSTEM_INTENTS = frozenset({RESTORE, SCHEDULE, ROUTE, PIPELINE, AGENT, QUEUE})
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
