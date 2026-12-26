"""PR watch: one short note to a session, between its turns, when its pull
request changes — CI finished, it conflicts with its base, it merged or
closed, a reviewer decided.

Off by default, per session: the session's own agent (MCP ``watch_pr``), the
person (the Watch switch on the pane's checks row) or a script
(``POST /api/instances/{title}/pr-watch``) turns it on, ``once`` (the first
change, then off; with a deadline) or ``standing`` (every change until
switched off).

**No poller of its own.** MindFlock already asks GitHub about every
session's PR: the stage probe looks the PR up (``server._pr_info``) and
reads the review verdict (``server._pr_review_state``), and emits
``session.pr_state_changed`` / ``session.pr_review_changed`` on a real
transition; the instances tick reads mergeability and the CI verdict
(``server._pr_merge_state``) for every session at the PR stage and publishes
it on the row (``events.sessions_snapshot()``, ``merge_state``). This module
subscribes to those two events and looks at the published rows every
:data:`TICK_S` — in-memory reads, no GitHub call — so a watched session
costs nothing the unwatched ones don't already. The one exception: a CI
failure note names the failing checks, read once per failed head through
:mod:`pr_checks`' cache.

The rows carry ``merge_state`` only at the ``pr`` stage (clean tree, pushed,
PR open): a CI result that lands while the agent has uncommitted edits is
noticed once the tree is clean again, which is also when the note could be
acted on.

**Between turns, never inside one.** A note goes on the session's prompt
queue (:mod:`prompt_queue`), whose drain sends it when the agent is idle and
no dialog is up. A queue its owner paused with prompts still in it (or one a
worker order holds) is never switched on by a note: the note is parked here
and sent when the queue runs again.

**Once per event.** Every note has a key — ``ci:<sha>:<verdict>``,
``conflict:<sha>``, ``pr:<n>:<state>``, ``review:<n>:<verdict>`` — and a key
already delivered is not delivered again (CI and conflict keys for good, the
others for :data:`REPEAT_WINDOW_S`, so a second approval later still
counts). Arming seeds the current CI and conflict state silently: the watch
reports what changes, and its answer says where things stand now.

Notes are MindFlock's own sentences; the only outside words in them (check
names) go through :func:`backend.untrusted_text.inline`.
"""

from __future__ import annotations

import asyncio
import os
import threading
import time
from typing import Any, Dict, List, Mapping, Optional, Tuple

from backend import untrusted_text

try:  # module level: the routes' annotations are resolved from these globals
    from fastapi import Request
except ImportError:  # pragma: no cover — stdlib-only callers
    Request = None  # type: ignore[assignment,misc]
from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.fsutil import atomic_write_json, read_json

__all__ = [
    "EVENTS",
    "MODES",
    "status",
    "set_watch",
    "row_events",
    "tick",
    "run_loop",
    "subscribe",
    "router",
]

#: What a watch can report.
EVENTS = ("ci", "conflict", "merged", "closed", "review")
MODES = ("off", "once", "standing")
#: A ``once`` watch without ``minutes`` ends (with a note) after this.
DEFAULT_ONCE_MINUTES = 120
MAX_MINUTES = 7 * 24 * 60
#: How often the published rows are looked at (memory reads only).
TICK_S = 10.0
#: A head commit must have been seen this long before its CI result counts
#: (longer than server._MERGE_STATE_TTL, the row's merge_state cache).
HEAD_SETTLE_S = 25.0
#: A repeat of the same PR / review transition inside this is a duplicate.
REPEAT_WINDOW_S = 600.0
_SEEN_MAX = 60
_NOTES_MAX = 10
_PARKED_MAX = 10
NOTE_PREFIX = "[MindFlock PR watch] "

_FileName = "pr_watch.json"
_LOCK = threading.RLock()
_UNSUB = None


def _now() -> float:
    return time.time()


# --------------------------------------------------------------------------- #
# Store
# --------------------------------------------------------------------------- #
def store_path() -> str:
    """``$MINDFLOCK_PR_WATCH_FILE`` (tests) or ``<config dir>/pr_watch.json``."""
    env = os.environ.get("MINDFLOCK_PR_WATCH_FILE")
    if env:
        return guard(env, "PR watch")
    return guard(os.path.join(GetConfigDir(), _FileName), "PR watch")


def _load() -> dict:
    return read_json(store_path(), {}, expect=dict)


def _save(data: dict) -> None:
    atomic_write_json(store_path(), data, prefix=".prw.")


def _events_of(raw: Any) -> List[str]:
    if not raw:
        return list(EVENTS)
    out = [e for e in EVENTS if e in {str(x).strip().lower() for x in raw}]
    return out or list(EVENTS)


def _entry(raw: Any) -> dict:
    e = raw if isinstance(raw, dict) else {}
    mode = str(e.get("mode") or "off")
    return {
        "mode": mode if mode in MODES else "off",
        "events": _events_of(e.get("events")),
        "since": float(e.get("since") or 0.0),
        "until": float(e.get("until") or 0.0),
        "by": str(e.get("by") or ""),
        "last": dict(e.get("last") or {}),
        "seen": {
            str(k): float(v)
            for k, v in (e.get("seen") or {}).items()
            if isinstance(v, (int, float))
        },
        "notes": [n for n in e.get("notes") or [] if isinstance(n, dict)][-_NOTES_MAX:],
        "parked": [p for p in e.get("parked") or [] if isinstance(p, dict)][
            -_PARKED_MAX:
        ],
    }


def status(title: str) -> dict:
    """``{mode, events, since, until, by, notes, parked}`` for ``title``
    (``mode: "off"`` when nothing watches it)."""
    with _LOCK:
        e = _entry(_load().get(title))
    return {
        "mode": e["mode"],
        "events": e["events"],
        "since": e["since"],
        "until": e["until"],
        "by": e["by"],
        "notes": e["notes"],
        "parked": len(e["parked"]),
    }


def _row(title: str) -> dict:
    try:
        from backend.web.core import events as _events

        for r in _events.sessions_snapshot():
            if isinstance(r, dict) and r.get("title") == title:
                return r
    except Exception:  # noqa: BLE001
        pass
    return {}


def set_watch(
    title: str,
    mode: str,
    events: Optional[List[str]] = None,
    minutes: Optional[int] = None,
    by: str = "",
    head: str = "",
) -> dict:
    """Arm (``once`` / ``standing``) or stop (``off``) the watch on
    ``title``. Raises ValueError on a bad mode or minutes. Arming seeds the
    current CI / conflict state from the session's published row so only a
    CHANGE is reported; ``head`` is that row's head commit when the caller
    knows it."""
    mode = str(mode or "").strip().lower()
    if mode not in MODES:
        raise ValueError("mode is one of %s" % ", ".join(MODES))
    if minutes is not None:
        try:
            minutes = int(minutes)
        except (TypeError, ValueError):
            raise ValueError("minutes is a whole number") from None
        if minutes < 1 or minutes > MAX_MINUTES:
            raise ValueError("minutes is between 1 and %d" % MAX_MINUTES)
    now = _now()
    with _LOCK:
        data = _load()
        if mode == "off":
            old = _entry(data.get(title))
            if title in data:
                # Keep what was delivered (the status shows it), drop the rest.
                data[title] = {"mode": "off", "notes": old["notes"]}
                _save(data)
            return status(title)
        e = _entry(data.get(title))
        e["mode"] = mode
        e["events"] = _events_of(events)
        e["since"] = now
        e["by"] = str(by or "")[:120]
        if minutes is None and mode == "once":
            minutes = DEFAULT_ONCE_MINUTES
        e["until"] = now + minutes * 60 if minutes else 0.0
        e["last"], _ = row_events({}, _row(title), head, now=now, seed=True)
        data[title] = e
        _save(data)
    return status(title)


# --------------------------------------------------------------------------- #
# What changed (pure)
# --------------------------------------------------------------------------- #
def _pr_label(number: Any) -> str:
    return "PR #%s" % number if number else "the pull request"


def row_events(
    last: Mapping[str, Any],
    row: Mapping[str, Any],
    head: str = "",
    now: Optional[float] = None,
    seed: bool = False,
) -> Tuple[dict, List[Tuple[str, str, dict]]]:
    """``(new_last, [(event, key, facts)])`` from one published row against
    what the watch saw last. Only the row's ``merge_state`` is read: CI
    (``checks`` ok/failed — a pending run is not a result) and conflicts
    (``state == "dirty"``). ``head`` (the PR's head commit) keys the CI
    result; without one the PR number stands in.

    A head first seen less than :data:`HEAD_SETTLE_S` ago reports nothing:
    the row's ``merge_state`` is cached for up to 20 s, so right after a
    push it can still carry the PREVIOUS head's verdict. ``seed`` (arming)
    records the current state without that wait and without events."""
    now = _now() if now is None else now
    new = dict(last or {})
    out: List[Tuple[str, str, dict]] = []
    ms = row.get("merge_state") if isinstance(row.get("merge_state"), Mapping) else None
    if not ms:
        return new, out
    number = ms.get("number")
    sha = (head or "")[:40] or "pr%s" % (number or "")
    if new.get("head") != sha:
        new["head"] = sha
        new["head_at"] = now
    if not seed and now - float(new.get("head_at") or 0.0) < HEAD_SETTLE_S:
        return new, out
    facts = {"number": number, "url": ms.get("url") or "", "head": head or ""}
    verdict = str(ms.get("checks") or "")
    if verdict in ("ok", "failed"):
        key = "ci:%s:%s" % (sha, verdict)
        if new.get("ci") != key:
            new["ci"] = key
            out.append(("ci", key, dict(facts, verdict=verdict)))
    if str(ms.get("state") or "") == "dirty":
        key = "conflict:%s" % sha
        if new.get("conflict") != key:
            new["conflict"] = key
            out.append(("conflict", key, facts))
    else:
        new["conflict"] = ""
    return new, out


def note_text(event: str, facts: Mapping[str, Any]) -> str:
    """The one-line note for an event (MindFlock's words; check names are
    cleaned to one line)."""
    pr = _pr_label(facts.get("number"))
    head = str(facts.get("head") or "")[:7]
    at = " on %s" % head if head else ""
    if event == "ci":
        if facts.get("verdict") == "ok":
            return NOTE_PREFIX + "%s: every check passed%s." % (pr, at)
        names = [untrusted_text.inline(n, 80) for n in facts.get("failing") or []]
        which = ": " + ", ".join(names[:5]) if names else ""
        if len(names) > 5:
            which += " and %d more" % (len(names) - 5)
        return NOTE_PREFIX + (
            "%s: CI failed%s%s. For each failing check and the end of its log: "
            'the MindFlock watch_pr tool, mode "status" (in a shell: '
            "mindflock agent watch_pr --mode status)." % (pr, at, which)
        )
    if event == "conflict":
        return NOTE_PREFIX + (
            "%s now conflicts with its base branch. Bring the base in, resolve "
            "the conflicts, and push." % pr
        )
    if event == "merged":
        return NOTE_PREFIX + "%s was merged." % pr
    if event == "closed":
        return NOTE_PREFIX + "%s was closed without merging." % pr
    if event == "review":
        if facts.get("verdict") == "approved":
            return NOTE_PREFIX + "%s was approved." % pr
        return NOTE_PREFIX + (
            "%s: a reviewer requested changes. Read the unresolved threads "
            "(the app's Resolve comments sends them to you), address them, "
            "and push." % pr
        )
    if event == "deadline":
        return NOTE_PREFIX + (
            "nothing changed on %s in %s; the watch has ended."
            % (pr, facts.get("span") or "the time asked")
        )
    return NOTE_PREFIX + "%s changed." % pr


# --------------------------------------------------------------------------- #
# Delivery
# --------------------------------------------------------------------------- #
def _queue_open(title: str) -> bool:
    """Whether a note may go on ``title``'s queue now: never into a queue a
    worker order holds, or one its owner paused with prompts still in it
    (enqueuing would switch it on and send THEIR prompts too)."""
    from backend.web.core import prompt_queue as _pq

    st = _pq.get_state(title)
    if st.get("held"):
        return False
    if not st.get("enabled") and st.get("items"):
        return False
    return True


def _server():
    """``backend.web.server``, imported lazily (tests swap this)."""
    from backend.web import server

    return server


def _wake(title: str) -> None:
    """Wake a sleeping session so its queue can drain (as a route step
    does); a boot-sleeper stays asleep and the note waits in its queue."""
    try:
        srv = _server()
        from backend.web.core import sleep as _sleep

        inst = srv.ENGINE.instances.get(title)
        if inst is not None:
            _sleep.ensure_awake(inst, title, "a PR watch note", srv, person=False)
    except Exception:  # noqa: BLE001 — waking is best effort; the drain retries
        pass


def _enqueue(title: str, text: str) -> None:
    from backend.web.core import events as _events
    from backend.web.core import prompt_queue as _pq

    _wake(title)
    # First in line: a CI result is about the work in hand.
    entry = _pq.enqueue(title, text, index=0)
    try:
        _events.BUS.emit(
            "session.queue_changed",
            session=title,
            data={
                "pending": len(entry["items"]),
                "enabled": entry["enabled"],
                "loop": entry["loop"],
            },
        )
    except Exception:  # noqa: BLE001
        pass


def _deliver_locked(data: dict, title: str, e: dict, key: str, text: str) -> None:
    """Deliver (or park) one note and record it; ``_LOCK`` is held."""
    now = _now()
    if _queue_open(title):
        try:
            _enqueue(title, text)
            e["notes"] = (e["notes"] + [{"at": now, "key": key, "text": text}])[
                -_NOTES_MAX:
            ]
        except ValueError:  # the queue is full: keep it for later
            e["parked"] = (e["parked"] + [{"at": now, "key": key, "text": text}])[
                -_PARKED_MAX:
            ]
    else:
        e["parked"] = (e["parked"] + [{"at": now, "key": key, "text": text}])[
            -_PARKED_MAX:
        ]
    if e["mode"] == "once":
        e["mode"] = "off"


def _duplicate(e: dict, key: str, now: float) -> bool:
    at = e["seen"].get(key)
    if at is None:
        return False
    if key.startswith(("ci:", "conflict:")):
        return True
    return now - at < REPEAT_WINDOW_S


def _remember(e: dict, key: str, now: float) -> None:
    e["seen"][key] = now
    if len(e["seen"]) > _SEEN_MAX:
        for k, _ in sorted(e["seen"].items(), key=lambda kv: kv[1])[
            : len(e["seen"]) - _SEEN_MAX
        ]:
            e["seen"].pop(k, None)


def fire(title: str, event: str, key: str, facts: Mapping[str, Any]) -> bool:
    """Deliver ``event`` to ``title`` if its watch wants it and it is new.
    Returns whether a note was delivered or parked."""
    now = _now()
    with _LOCK:
        data = _load()
        if title not in data:
            return False
        e = _entry(data.get(title))
        if e["mode"] == "off" or event not in e["events"]:
            return False
        if _duplicate(e, key, now):
            return False
        _remember(e, key, now)
        _deliver_locked(data, title, e, key, note_text(event, facts))
        data[title] = e
        _save(data)
        return True


def _flush_parked(title: str, data: dict, e: dict) -> bool:
    if not e["parked"] or not _queue_open(title):
        return False
    for p in list(e["parked"]):
        try:
            _enqueue(title, str(p.get("text") or ""))
        except ValueError:
            break
        e["parked"].remove(p)
        e["notes"] = (e["notes"] + [dict(p, at=_now())])[-_NOTES_MAX:]
    return True


# --------------------------------------------------------------------------- #
# Driving it: the bus (PR state, reviews) and the published rows (CI, conflicts)
# --------------------------------------------------------------------------- #
def _on_event(env: dict) -> None:
    try:
        ev = str(env.get("event") or "")
        title = str(env.get("session") or "")
        if not title:
            return
        if ev == "session.deleted":
            with _LOCK:
                data = _load()
                if data.pop(title, None) is not None:
                    _save(data)
            return
        data_ = env.get("data") if isinstance(env.get("data"), dict) else {}
        url = str(data_.get("url") or "")
        number = _number_of(url)
        if ev == "session.pr_state_changed":
            new = str(env.get("new") or "").upper()
            if new in ("MERGED", "CLOSED"):
                kind = "merged" if new == "MERGED" else "closed"
                fire(title, kind, "pr:%s:%s" % (number or url, new), {"number": number})
        elif ev == "session.pr_review_changed":
            new = str(env.get("new") or "")
            if new in ("approved", "changes_requested"):
                fire(
                    title,
                    "review",
                    "review:%s:%s" % (number or url, new),
                    {"number": number, "verdict": new},
                )
    except Exception:  # noqa: BLE001 — a subscriber never breaks an emit
        pass


def _number_of(url: str) -> Optional[int]:
    import re

    m = re.search(r"/pull/(\d+)", url or "")
    return int(m.group(1)) if m else None


def subscribe() -> None:
    """Tap the bus (idempotent); the lifespan calls it before the loop."""
    global _UNSUB
    if _UNSUB is None:
        from backend.web.core import events as _events

        _UNSUB = _events.BUS.subscribe(_on_event)


def _head_of(title: str) -> str:
    try:
        srv = _server()

        inst = srv.ENGINE.instances.get(title)
        wt = inst.GetWorktreePath() if inst is not None else ""
        return str(srv._git_head_sha(wt) or "") if wt else ""
    except Exception:  # noqa: BLE001
        return ""


def _failing_names(title: str, head: str) -> List[str]:
    """The failing checks' names for a CI-failed note (one cached read)."""
    try:
        srv = _server()
        from backend.web.core import pr_checks as _pc

        inst = srv.ENGINE.instances.get(title)
        wt = inst.GetWorktreePath() if inst is not None else ""
        if not wt or not head:
            return []
        doc = asyncio.run(_pc.read_checks(wt, head))
        return [
            r["name"] for r in doc.get("checks") or [] if r.get("state") == "failed"
        ]
    except Exception:  # noqa: BLE001 — the note goes out without names
        return []


def _live_titles() -> Optional[set]:
    try:
        srv = _server()

        return set(srv.ENGINE.instances)
    except Exception:  # noqa: BLE001
        return None


def tick(now: Optional[float] = None, rows: Optional[List[dict]] = None) -> int:
    """One pass over the watched sessions (blocking; the loop runs it in a
    worker thread): deadlines, CI / conflict changes from the published
    rows, parked notes. Returns how many notes went out or were parked."""
    now = _now() if now is None else now
    if rows is None:
        try:
            from backend.web.core import events as _events

            rows = _events.sessions_snapshot()
        except Exception:  # noqa: BLE001
            rows = []
    by_title = {str(r.get("title")): r for r in rows if isinstance(r, dict)}
    live = _live_titles()
    sent = 0
    with _LOCK:
        data = _load()
        watched = [
            t
            for t, raw in data.items()
            if _entry(raw)["mode"] != "off" or _entry(raw)["parked"]
        ]
    for title in watched:
        if live is not None and title not in live:
            with _LOCK:
                data = _load()
                if data.pop(title, None) is not None:
                    _save(data)
            continue
        row = by_title.get(title) or {}
        ms = (
            row.get("merge_state")
            if isinstance(row.get("merge_state"), Mapping)
            else None
        )
        head = _head_of(title) if ms else ""
        with _LOCK:
            data = _load()
            e = _entry(data.get(title))
            changed = _flush_parked(title, data, e)
            if e["mode"] != "off" and e["until"] and now >= e["until"]:
                span = _span(e["until"] - e["since"])
                number = (ms or {}).get("number")
                _deliver_locked(
                    data,
                    title,
                    e,
                    "deadline:%d" % int(e["until"]),
                    note_text("deadline", {"number": number, "span": span}),
                )
                e["mode"] = "off"
                data[title] = e
                _save(data)
                sent += 1
                continue
            if e["mode"] == "off":
                if changed:
                    data[title] = e
                    _save(data)
                continue
            new_last, found = row_events(e["last"], row, head, now=now)
            if new_last != e["last"]:
                e["last"] = new_last
                changed = True
            data[title] = e
            if changed:
                _save(data)
        for event, key, facts in found:
            if event == "ci" and facts.get("verdict") == "failed":
                facts = dict(facts, failing=_failing_names(title, head))
            if fire(title, event, key, facts):
                sent += 1
    return sent


def _span(seconds: float) -> str:
    m = int(max(0, seconds) // 60)
    if m < 60:
        return "%d min" % m
    h, m = divmod(m, 60)
    return "%dh" % h + (" %02dm" % m if m else "")


async def run_loop() -> None:
    """Drive :func:`tick` forever (started by the lifespan)."""
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception:  # noqa: BLE001 — the loop must never die
            pass
        await asyncio.sleep(TICK_S)


# --------------------------------------------------------------------------- #
# Routes (server.py includes this router; see docs/web-api.md)
# --------------------------------------------------------------------------- #
def _now_facts(title: str) -> dict:
    """Where the PR stands now, from the published row: what an arming
    caller is told, since arming reports only changes."""
    row = _row(title)
    ms = row.get("merge_state") if isinstance(row.get("merge_state"), Mapping) else {}
    return {
        "stage": str(row.get("stage") or ""),
        "pr_url": row.get("pr_url") or (ms or {}).get("url") or "",
        "checks": (ms or {}).get("checks") if ms else None,
        "merge_state": (ms or {}).get("state") if ms else None,
    }


def _build_router():
    from fastapi import APIRouter
    from fastapi.responses import JSONResponse

    r = APIRouter()

    def _refused(title: str):
        if "::" in title:
            return JSONResponse(
                {"error": "that session's PR watch is on its own computer"},
                status_code=409,
            )
        srv = _server()

        if title not in srv.ENGINE.instances:
            return JSONResponse({"error": "no such session"}, status_code=404)
        return None

    @r.get("/api/instances/{title}/pr-watch")
    async def get_pr_watch(title: str):
        """The session's PR watch and where its PR stands now."""
        refused = _refused(title)
        if refused is not None:
            return refused
        out = await asyncio.to_thread(status, title)
        return JSONResponse(dict(out, now=_now_facts(title)))

    @r.post("/api/instances/{title}/pr-watch")
    async def post_pr_watch(title: str, request: Request):
        """``{mode: once|standing|off, events?, minutes?, by?}`` → the watch."""
        refused = _refused(title)
        if refused is not None:
            return refused
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        body = body if isinstance(body, dict) else {}
        events = body.get("events")
        if events is not None and not isinstance(events, list):
            return JSONResponse({"error": "events is a list"}, status_code=400)
        bad = [e for e in events or [] if str(e).strip().lower() not in EVENTS]
        if bad:
            return JSONResponse(
                {"error": "events are among %s" % ", ".join(EVENTS)}, status_code=400
            )
        head = await asyncio.to_thread(_head_of, title)
        try:
            out = await asyncio.to_thread(
                set_watch,
                title,
                str(body.get("mode") or ""),
                events,
                body.get("minutes"),
                str(body.get("by") or ""),
                head,
            )
        except ValueError as err:
            return JSONResponse({"error": str(err)}, status_code=400)
        return JSONResponse(dict(out, now=_now_facts(title)))

    return r


try:
    router = _build_router()
except Exception:  # noqa: BLE001 — fastapi absent (stdlib-only callers)
    router = None
