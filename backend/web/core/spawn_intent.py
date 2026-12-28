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
#: Starts a person asked for, whether they start at once or wait their turn:
#: a person's own, and the rest of New's lines (``list``). In the launch
#: gate's queue they go ahead of every automatic start, keeping their own
#: order, and the live-agent cap (which is for automatic starts) never holds
#: them (judge 7 daily 4).
ASKED_INTENTS = PERSON_INTENTS | frozenset({LIST})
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


def asked(intent: Optional[str]) -> bool:
    """Whether a person asked for this start (:data:`ASKED_INTENTS`), even
    one that waits its turn."""
    return str(intent or "") in ASKED_INTENTS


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


def receipt_begin(
    scope: str,
    request_id: str,
    now: Optional[float] = None,
    meta: Optional[dict] = None,
):
    """Claim ``request_id`` in ``scope`` (e.g. ``"spawn"``, ``"send:<to>"``)
    → ``None`` (yours: run it, then :func:`receipt_finish` or
    :func:`receipt_drop`), ``("done", status, body)`` (already ran: answer
    with that), or ``("running", 0, None)`` (a copy is running now).

    A create another device placed here (scope ``spawn``, an id from
    :func:`new_place_id`) is kept on disk, with ``meta`` (``title``, the
    calling ``device``, ``verified``), and may also answer
    ``("cancelled", 0, None)``: that device cancelled it, so it is refused."""
    now = _time.time() if now is None else float(now)
    if _place_scoped(scope, request_id):
        return _place_begin(request_id, now, meta)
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
    if _place_scoped(scope, request_id):
        _place_finish(request_id, status, body, now)
        return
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
    if _place_scoped(scope, request_id):
        _place_drop(request_id)
        return
    with _RECEIPTS_LOCK:
        _RECEIPTS.pop((str(scope), str(request_id)), None)


def receipt_get(scope: str, request_id: str) -> Optional[dict]:
    """``{"state", "status", "body", "at"}`` of a request, or None."""
    if _place_scoped(scope, request_id):
        return place_record(request_id)
    with _RECEIPTS_LOCK:
        rec = _RECEIPTS.get((str(scope), str(request_id)))
        return dict(rec) if rec else None


def _reset_receipts_for_tests() -> None:
    with _RECEIPTS_LOCK:
        _RECEIPTS.clear()


# --------------------------------------------------------------------------- #
# Placement requests: a create another device of yours forwarded here
# --------------------------------------------------------------------------- #
# A start that placement (core.placement_apply.place_held) sends to this
# device carries a ``request_id`` made on the sending device:
# ``place-<random>``. Its receipt is kept ON DISK here, not only in memory,
# so the sending device can ask about it after it lost the answer, after
# this server restarted, or days later when it was asleep: started (with
# the title), in progress, or never seen. And it can cancel it: a create
# with a cancelled id that arrives late is refused (:func:`receipt_begin`
# answers ``("cancelled", 0, None)``).
#
# Kept for :data:`PLACE_KEEP_S`; the sending device trusts "never seen" only
# for a request younger than that.
import os as _os
import uuid as _uuid

import contextvars as _contextvars

PLACE_PREFIX = "place-"
PLACE_KEEP_S = 30 * 86400.0
PLACE_MAX = 500
#: This server process. A "running" record left by another process (the
#: server restarted while the create ran) is not running any more.
_BOOT = _uuid.uuid4().hex
_PLACE_LOCK = _threading.Lock()
#: The placement request whose create runs in this task now (set by
#: :func:`receipt_begin` when it lets a create run): session_create notes the
#: title the session was really created under on it (:func:`place_made`).
_PLACE_NOW: "_contextvars.ContextVar[str]" = _contextvars.ContextVar(
    "placement_request_now", default=""
)


class StoreUnreadable(OSError):
    """A placement store that is there but can't be read now (no free file
    handle, a lost permission, a damaged file). It is not an empty store:
    nothing is written over it, and what it would answer is "not known".
    Its message is one plain sentence naming the file (:func:`store_trouble`)."""


#: When each store's trouble was last written to the decision log (once an
#: hour per file: the settle loop reads every 30 s).
_TROUBLE_LOGGED: dict = {}


def store_trouble(path: str, err: Exception) -> str:
    """The sentence for a placement store that can't be read, written to the
    decision log (core.placement_log) at most once an hour per file."""
    damaged = isinstance(err, ValueError)
    sentence = (
        "MindFlock can't read %s (%s): starts sent between your devices wait "
        "until it can, and nothing is written over it. %s"
        % (
            path,
            "it is damaged" if damaged else str(err) or type(err).__name__,
            (
                "It is set aside by itself once nothing in it can matter any more "
                "(%d days after its last change), or move it away to start again."
                % int(PLACE_KEEP_S // 86400)
                if damaged
                else "Fix what keeps it from being read (a full disk, too many open "
                "files, its permissions)."
            ),
        )
    )
    now = _time.time()
    if now - _TROUBLE_LOGGED.get(path, 0.0) >= 3600:
        _TROUBLE_LOGGED[path] = now
        try:
            from backend.web.core import placement_log as _log

            _log.record("place.store", "", "", sentence)
        except Exception:  # noqa: BLE001
            pass
    return sentence


def load_store(path: str, keep_s: float) -> dict:
    """A placement store's JSON object. Missing = ``{}``. Unreadable raises
    :class:`StoreUnreadable` with :func:`store_trouble`'s sentence. A DAMAGED
    file (not valid JSON, or not an object) heals once its last change is
    older than ``keep_s``, the longest any record in it is kept: nothing in
    it can matter any more, so it is moved aside (``<file>.damaged-<time>``,
    kept) and the store starts empty. A file that merely can't be read is
    never set aside."""
    import json as _json

    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        return {}
    except OSError as err:
        raise StoreUnreadable(store_trouble(path, err)) from err
    try:
        data = _json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("not an object")
        return data
    except ValueError as err:
        try:
            old = _time.time() - _os.path.getmtime(path) > keep_s
        except OSError:
            old = False
        if old:
            try:
                aside = "%s.damaged-%d" % (path, int(_time.time()))
                _os.replace(path, aside)
                try:
                    from backend.web.core import placement_log as _log

                    _log.record(
                        "place.store",
                        "",
                        "",
                        "%s was damaged and older than anything in it is kept: "
                        "it is set aside as %s, and starts again empty" % (path, aside),
                    )
                except Exception:  # noqa: BLE001
                    pass
                return {}
            except OSError:
                pass
        raise StoreUnreadable(store_trouble(path, err)) from err


def new_place_id() -> str:
    return PLACE_PREFIX + _uuid.uuid4().hex


def is_place_id(request_id) -> bool:
    return (
        valid_request_id(request_id)
        and request_id.startswith(PLACE_PREFIX)
        and len(request_id) > len(PLACE_PREFIX)
    )


def place_path() -> str:
    env = _os.environ.get("MINDFLOCK_PLACEMENT_REQUESTS_FILE", "").strip()
    if env:
        return env
    from backend.config import config

    return _os.path.join(config.GetConfigDir(), "placement_requests.json")


def _place_load() -> dict:
    """The receipts. A missing file is no receipts; any other read error
    raises :class:`StoreUnreadable` (writing over it would forget every
    receipt, and a forgotten one reads as "never seen")."""
    data = load_store(place_path(), PLACE_KEEP_S)
    return {k: v for k, v in data.items() if is_place_id(k) and isinstance(v, dict)}


def _place_save(data: dict) -> None:
    """On the disk before it replaces the old one: a power cut must not
    leave a half-written file, which :func:`_place_load` refuses."""
    from backend.fsutil import atomic_write_json

    path = place_path()
    _os.makedirs(_os.path.dirname(path) or ".", exist_ok=True)
    atomic_write_json(path, data, indent=None)


def _place_prune(data: dict, now: float) -> None:
    for k in [
        k for k, v in data.items() if now - float(v.get("at") or 0) > PLACE_KEEP_S
    ]:
        del data[k]
    while len(data) > PLACE_MAX:
        del data[min(data, key=lambda k: float(data[k].get("at") or 0))]


def _place_scoped(scope: str, request_id) -> bool:
    return str(scope) == "spawn" and is_place_id(request_id)


def _place_begin(request_id: str, now: float, meta: Optional[dict]):
    with _PLACE_LOCK:
        data = _place_load()
        _place_prune(data, now)
        rec = data.get(request_id)
        if rec is not None:
            if rec.get("state") == "done" and _place_unsaved(rec):
                # Lost in a restart, and its agent may still run: the sender
                # settles it by asking (and cancelling), never by a repeat.
                return ("running", 0, None)
            if rec.get("state") == "done":
                return ("done", int(rec.get("status") or 202), rec.get("body"))
            if rec.get("state") == "cancelled":
                return ("cancelled", 0, None)
            if not _place_orphaned(rec, now):
                return ("running", 0, None)
            made = str(rec.get("made") or "")
            if made and _exists_here(made):
                # An earlier try made it before it failed: never a second.
                rec.update(
                    at=now,
                    state="done",
                    status=202,
                    body={"title": made},
                    title=made,
                    saved=True,
                )
                _place_save(data)
                return ("done", 202, {"title": made})
        m = meta or {}
        data[request_id] = {
            "at": now,
            "state": "running",
            "began": now,
            "boot": _BOOT,
            "title": str(m.get("title") or "")[:200],
            "device": str(m.get("device") or "")[:80],
            "verified": bool(m.get("verified")),
        }
        _place_save(data)
        _PLACE_NOW.set(request_id)
        return None


def place_now() -> str:
    """The placement request whose create runs in this task now, or ""."""
    return _PLACE_NOW.get()


def place_made(title: str) -> None:
    """The create of the placement request running in this task registered
    its session as ``title`` (session_create, right after the engine holds
    it). Only this title says the request made a session here: the name the
    request asked for may be an older session's, or be cleaned on the way
    ("feature/sc-1/x" → "feature-sc-1-x"). No request running: nothing.
    Never raises: the create goes on whatever happens here."""
    rid = _PLACE_NOW.get()
    if not rid or not title:
        return
    try:
        with _PLACE_LOCK:
            data = _place_load()
            rec = data.get(rid)
            if rec is not None and rec.get("state") == "running":
                rec["made"] = str(title)[:200]
                _place_save(data)
    except Exception:  # noqa: BLE001
        pass


#: The receipt file's stamp when no receipt in it waited for its session to
#: reach the disk: nothing to look up at the next save.
_ALL_SAVED: list = [None]


def place_saved(titles, rid: str = "", loaded: bool = False) -> None:
    """The sessions ``titles`` are on disk, or were removed by a person or
    ended (``rid``: the placed request running in this task, whose start
    failed and was told). From here a receipt says "started" whatever happens
    to its session. Until then a restart loses it, and the receipt must not
    vouch for it (:func:`_place_unsaved`). Called at every save of the
    sessions (Engine.save), and once with those a restart brought back
    (``loaded``): only that says anything of a receipt from before it, since
    a session made later under the same name is another one. Never raises."""
    try:
        path = place_path()
        with _PLACE_LOCK:
            if not _os.path.exists(path):
                return
            st = _os.stat(path)
            stamp = (path, st.st_mtime_ns, st.st_size, st.st_ino)
            if _ALL_SAVED[0] == stamp and not loaded:
                return
            data = _place_load()
            # (Cut as place_made cuts them.)
            names = {str(t)[:200] for t in titles or ()}
            hit = left = False
            for k, r in data.items():
                if not r.get("made") or r.get("saved") is True:
                    continue
                if r.get("boot") != _BOOT and not loaded:
                    continue
                if r["made"] in names or (rid and k == rid):
                    r["saved"] = hit = True
                elif r.get("saved") is False or r.get("state") == "running":
                    left = True
            if hit:
                _place_save(data)
            elif not left:
                _ALL_SAVED[0] = stamp
    except Exception:  # noqa: BLE001
        pass


def place_starting(rec: dict) -> bool:
    """An answered create whose session is not on disk (:func:`place_saved`):
    "in progress" as long as a session of its name is here (the caller asks).
    It ends when that is saved, fails or is closed; no clock ends it, since a
    slow first clone would then read as started and a restart still lose it.
    Not one waiting in the launch gate's queue (that queue is on disk)."""
    return rec.get("state") == "done" and rec.get("saved") is False


def _place_unsaved(rec: dict) -> bool:
    """A ``done`` record whose session was still starting when an earlier run
    of this server ended: it was answered, but never written to disk."""
    return (
        rec.get("state") == "done"
        and rec.get("saved") is False
        and rec.get("boot") != _BOOT
        and not _exists_here(str(rec.get("made") or ""))
    )


def place_note(**kw) -> None:
    """Keep ``kw`` (short strings) on the record of the placement request
    running in this task: the route a carried start armed here (``flight``,
    core.placement_apply.receive_carried), so cancelling the request
    cancels that route too. No request running: nothing. Never raises."""
    rid = _PLACE_NOW.get()
    if not rid or not kw:
        return
    try:
        with _PLACE_LOCK:
            data = _place_load()
            rec = data.get(rid)
            if rec is not None and rec.get("state") == "running":
                rec.update({str(k): str(v)[:200] for k, v in kw.items()})
                _place_save(data)
    except Exception:  # noqa: BLE001
        pass


def _place_finish(request_id: str, status: int, body, now: float) -> None:
    _PLACE_NOW.set("")
    if int(status) >= 500:
        # A server error proves nothing (the create may have made the
        # session before it failed): kept, answered by whether it exists.
        _place_drop(request_id)
        return
    with _PLACE_LOCK:
        data = _place_load()
        rec = data.get(request_id)
        if int(status) >= 400:
            # A refusal started nothing: forget it (a retry may run).
            if rec is not None and rec.get("state") == "running":
                del data[request_id]
                _place_save(data)
            return
        rec = dict(rec or {})
        rec.update(
            at=now,
            state="done",
            status=int(status),
            body=body,
            title=(
                str((body or {}).get("title") or rec.get("title") or "")[:200]
                if isinstance(body, dict)
                else rec.get("title", "")
            ),
        )
        if rec.get("made") and not (isinstance(body, dict) and body.get("queued")):
            rec.setdefault("saved", False)
        data[request_id] = rec
        _place_save(data)


def _place_drop(request_id: str) -> None:
    """The create raised, or its answer could not be kept. It may have made
    the session before that, so the record is not forgotten: it is marked
    as no longer running (``boot`` of no process), and is then answered by
    whether its session exists here (an orphan, :func:`place_record`)."""
    _PLACE_NOW.set("")
    with _PLACE_LOCK:
        data = _place_load()
        rec = data.get(request_id)
        if rec is not None and rec.get("state") == "running":
            rec["boot"] = "ended"
            _place_save(data)


def _place_orphaned(rec: dict, now: float) -> bool:
    """A ``running`` record nothing is creating any more: its process ended
    (a restart, an exception) or it has run past :data:`RECEIPT_STALE_S`."""
    return rec.get("state") == "running" and (
        rec.get("boot") != _BOOT or now - float(rec.get("at") or 0) >= RECEIPT_STALE_S
    )


def _exists_here(title: str) -> bool:
    try:
        from backend.web.core import placement_apply as _apply

        return bool(title) and _apply._local_exists(title)
    except Exception:  # noqa: BLE001
        return False


def place_record(request_id: str) -> Optional[dict]:
    """The record of a placement request here, or None (never seen). A
    ``running`` record nothing is creating any more (an earlier run of this
    server, a create that raised or answered 5xx, one past
    :data:`RECEIPT_STALE_S`), or an answered one whose session a restart lost
    before it was on disk, says ``orphaned: true``."""
    if not is_place_id(request_id):
        return None
    with _PLACE_LOCK:
        rec = _place_load().get(request_id)
    if rec is None:
        return None
    rec = dict(rec)
    rec["orphaned"] = _place_orphaned(rec, _time.time()) or _place_unsaved(rec)
    return rec


def place_cancel(
    request_id: str, *, device: str = "", verified: bool = False, now=None
) -> dict:
    """Cancel a placement request here (the sending device found nothing
    started). → the record after it: ``state`` ``cancelled`` (a create with
    this id is refused from now on), ``done`` (it had started: nothing is
    cancelled) or ``running`` (it is being created right now: ask again).
    An orphaned ``running`` record (its create died with an earlier run of
    this server) is cancelled: the caller checks first whether its session
    exists here (:func:`place_mark_done`)."""
    now = _time.time() if now is None else float(now)
    with _PLACE_LOCK:
        data = _place_load()
        _place_prune(data, now)
        rec = data.get(request_id)
        if rec is not None and rec.get("state") in ("done", "cancelled"):
            if not _place_unsaved(rec):
                return dict(rec)
        if rec is not None and rec.get("state") == "running":
            if not _place_orphaned(rec, now):
                return dict(rec)
        new = {
            "at": now,
            "state": "cancelled",
            "device": str(device or (rec or {}).get("device") or "")[:80],
            "verified": bool(verified or (rec or {}).get("verified")),
            "title": str((rec or {}).get("title") or "")[:200],
        }
        data[request_id] = new
        _place_save(data)
        return dict(new)


def place_mark_done(request_id: str, title: str, now=None) -> dict:
    """An orphaned record whose session does exist here: it started."""
    now = _time.time() if now is None else float(now)
    with _PLACE_LOCK:
        data = _place_load()
        rec = dict(data.get(request_id) or {})
        rec.update(
            at=now,
            state="done",
            status=202,
            body={"title": title},
            title=title,
            saved=True,
        )
        data[request_id] = rec
        _place_save(data)
        return dict(rec)


def place_rename(old: str, new: str) -> None:
    """A session here was renamed: the request that created it answers its
    new name (core.rename_stores)."""
    with _PLACE_LOCK:
        data = _place_load()
        hit = False
        for rec in data.values():
            for k in ("title", "made"):
                if rec.get(k) == old:
                    rec[k] = new
                    hit = True
            body = rec.get("body")
            if isinstance(body, dict) and body.get("title") == old:
                body["title"] = new
                hit = True
        if hit:
            _place_save(data)
