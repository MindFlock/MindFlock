"""Quiet sessions: an agent check that runs without a pane or a rail row.

When an agent checks a to-do (the To-do window's **Have an agent check**,
``addons/todo/check.py``) or a follow-up (``addons/followup/runner.py``) and
the work needs a NEW session ``check-<slug>``, that session is a real one — a
folder and an agent that can run commands — but it is not the person's work:
the To-do window's chat shows what it is doing and its report lands there.
So it is **quiet**: every ``/api/instances`` row carries ``quiet: true`` for
it, and the web UI leaves it out of the grid (every layout) and the sidebar's
session list — but not out of its instance store, so the To-do dialog's
Blocking group still lists a quiet session that asks a question.

* :func:`mark` — the creators mark what they start (``session_create`` takes
  ``quiet: "todo_check" | "followup_check"`` in the create payload and marks
  the claimed title; the creator then adds which to-dos / follow-up it is
  for).
* :func:`unquiet` — "Open as session" (``POST /api/instances/{title}/
  unquiet``): the mark goes, ``session.quiet_changed`` is emitted, and the
  session is an ordinary one from then on (it no longer closes itself).
* :func:`tick` — a quiet session closes itself once its job is over: a to-do
  check when every to-do it was started for has its report (the item's
  ``check`` names this session and is no longer ``working``), a follow-up
  check when the follow-up is no longer checking with it — and, either way,
  its agent is idle (no turn running, nothing asked, no background job, no
  dialog). The close is the ✕ close (:func:`session_end.end_session` with
  ``wipe=False``): agent stopped, worktree and branch kept, the session in
  Recently closed — never a delete.

Persisted as ``<config dir>/quiet_sessions.json``: ``{title: {"since",
"why", "todo_ids"?, "followup_id"?}}``, a :class:`title_store.SharedMap`
(atomic writes, re-read when another server on the config dir changed it).
Keyed by title: a rename moves the record (``core.rename_stores``), the
delete / close path drops it (``session_removal._forget_session_state``).
Web metadata, never the engine's Instance JSON.
"""

from __future__ import annotations

import asyncio
import os
import threading
import time
from typing import Dict, Iterable, List, Mapping, Optional

from backend import config, log
from backend.web.core import title_store

#: Who may make a session quiet. The create route 400s any other value.
KINDS = ("todo_check", "followup_check", "live_check")
#: The event a change of the mark emits (data: ``{"quiet": bool}``).
EVENT = "session.quiet_changed"

#: How often the close sweep looks.
TICK_SECONDS = 15.0
#: A finished job closes its session once it has been seen finished (and
#: idle) for this long: the agent's last words after its report get to land.
GRACE_S = 20.0
#: A to-do check whose item never got stamped with this session (the server
#: died between the create and ``store.start_check``) is treated as over
#: after this long — else the session would sit quiet forever.
UNSTAMPED_S = 600.0
#: At most this many closes a pass.
MAX_PER_PASS = 4
#: The singleton lease (``sleep.hold_lease``): one sweeper per config dir.
LEASE = "quiet-close"
LEASE_TTL_S = 3 * TICK_SECONDS

_LOCK = threading.RLock()


def _path() -> str:
    env = os.environ.get("MINDFLOCK_QUIET_SESSIONS_FILE", "")
    if env:
        from backend.config.home_guard import guard

        return guard(env, "quiet sessions")
    return os.path.join(config.GetConfigDir(), "quiet_sessions.json")


def _clean(d: dict) -> Dict[str, dict]:
    out: Dict[str, dict] = {}
    for k, v in (d or {}).items():
        if not isinstance(v, dict) or v.get("why") not in KINDS:
            continue
        try:
            since = float(v.get("since") or 0.0)
        except (TypeError, ValueError):
            since = 0.0
        rec: dict = {"since": since, "why": v["why"]}
        ids = v.get("todo_ids")
        if isinstance(ids, list):
            ids = [str(i) for i in ids if isinstance(i, str) and i]
            if ids:
                rec["todo_ids"] = ids
        fid = v.get("followup_id")
        if isinstance(fid, str) and fid:
            rec["followup_id"] = fid
        out[str(k)] = rec
    return out


_STORE = title_store.SharedMap(_path, _clean, "quiet sessions")
#: When the sweep first saw each quiet session's job over (in memory).
_DONE_AT: Dict[str, float] = {}


def _load() -> Dict[str, dict]:
    """The live records (under :data:`_LOCK`; ``core.rename_stores`` mutates
    the dict and calls :func:`_persist`)."""
    return _STORE.data()


def _persist() -> None:
    _STORE.persist()


def _info(fmt: str, *args) -> None:
    try:
        if log.InfoLog is not None:
            log.InfoLog.Printf(fmt, *args)
    except Exception:  # noqa: BLE001
        pass


def _emit(title: str, quiet: bool) -> None:
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(EVENT, session=title, data={"quiet": bool(quiet)})
    except Exception:  # noqa: BLE001 — a notice never fails the change
        pass


# --------------------------------------------------------------------------- #
# The mark
# --------------------------------------------------------------------------- #
def validate(value) -> Optional[str]:
    """Why a create payload's ``quiet`` is unacceptable, or ``None``.
    Absent / ``None`` / ``""`` / ``False`` = an ordinary session."""
    if value in (None, "", False):
        return None
    if not isinstance(value, str) or value not in KINDS:
        return "quiet must be one of %s (got %r)" % (", ".join(KINDS), value)
    return None


def mark(
    title: str,
    why: str,
    *,
    todo_ids: Optional[Iterable[str]] = None,
    followup_id: str = "",
    now: Optional[float] = None,
) -> bool:
    """Make ``title`` quiet (``why`` one of :data:`KINDS`), or add what it is
    for to its mark (``todo_ids`` merge, ``followup_id`` replaces; ``since``
    is kept). → whether it is quiet now. Emits nothing: a quiet session is
    marked as it is made, before any client could have drawn it."""
    title = str(title or "").strip()
    if not title or why not in KINDS:
        return False
    ids = [str(i) for i in (todo_ids or ()) if isinstance(i, str) and i]
    with _LOCK, _STORE.transaction() as recs:
        rec = dict(recs.get(title) or {})
        if rec.get("why") != why:
            rec = {"since": time.time() if now is None else float(now), "why": why}
        if ids:
            have = list(rec.get("todo_ids") or [])
            rec["todo_ids"] = have + [i for i in ids if i not in have]
        if followup_id:
            rec["followup_id"] = str(followup_id)
        recs[title] = rec
    return True


def info(title: str) -> Optional[dict]:
    """``title``'s mark (a copy), or None. Never raises."""
    try:
        with _LOCK:
            rec = _load().get(str(title or ""))
            return dict(rec) if rec else None
    except Exception:  # noqa: BLE001
        return None


def is_quiet(title: str) -> bool:
    """Whether ``title`` is quiet. Never raises — a row must never fail to
    build over a display flag."""
    return info(title) is not None


def all_quiet() -> Dict[str, dict]:
    with _LOCK:
        return {k: dict(v) for k, v in _load().items()}


def unquiet(title: str) -> bool:
    """ "Open as session": forget ``title``'s mark and emit
    :data:`EVENT` → whether it was quiet."""
    title = str(title or "")
    with _LOCK, _STORE.transaction() as recs:
        was = recs.pop(title, None) is not None
    _DONE_AT.pop(title, None)
    if was:
        _emit(title, False)
    return was


def drop(title: str) -> None:
    """Forget a closed / deleted session (missing is fine): titles are
    reused, and a namesake must not come back quiet."""
    title = str(title or "")
    _DONE_AT.pop(title, None)
    try:
        with _LOCK:
            if title not in _load():
                return
            with _STORE.transaction() as recs:
                recs.pop(title, None)
    except Exception:  # noqa: BLE001 — bookkeeping, never the removal
        pass


def overlay(rows: List[dict]) -> None:
    """Set ``quiet`` on each of this device's rows, in place — the listing
    serves a cached snapshot, and an un-quiet must show on the next poll.
    Rows another device sent (``device`` set) keep theirs."""
    try:
        quiet = set(all_quiet())
    except Exception:  # noqa: BLE001
        return
    for r in rows:
        if isinstance(r, dict) and r.get("title") and not r.get("device"):
            r["quiet"] = str(r["title"]) in quiet


def todo_check_fields(item: Mapping) -> Optional[dict]:
    """The to-do ``item``'s ``check`` with ``quiet: true`` added while the
    session checking it is quiet; None when there is nothing to add (no
    check, or its session is not quiet)."""
    check = item.get("check") if isinstance(item, Mapping) else None
    if not isinstance(check, Mapping) or not check.get("session"):
        return None
    if not is_quiet(str(check["session"])):
        return None
    return dict(check, quiet=True)


def overlay_todos(items: Iterable) -> None:
    """:func:`todo_check_fields` applied to each to-do item, in place."""
    for it in items or ():
        if isinstance(it, dict):
            check = todo_check_fields(it)
            if check is not None:
                it["check"] = check


# --------------------------------------------------------------------------- #
# Is the job over?
# --------------------------------------------------------------------------- #
def _todo_items() -> Dict[str, dict]:
    from backend.web.addons.todo import store as _todo_store

    return {
        str(i.get("id")): i for i in _todo_store.list_items() if isinstance(i, dict)
    }


def _followup(fid: str) -> Optional[dict]:
    from backend.web.addons.followup import store as _fu_store

    return _fu_store.get(fid)


def _todo_done(title: str, rec: Mapping, items: Mapping, now: float) -> bool:
    """Every to-do the check was started for has its report: its ``check``
    names this session and is not ``working`` any more (or the to-do is
    gone, or another check took it over since)."""
    ids = list(rec.get("todo_ids") or [])
    if not ids:
        # Not told which: any item still being checked by it keeps it open.
        busy = [
            i
            for i in items.values()
            if isinstance(i.get("check"), dict)
            and i["check"].get("session") == title
            and i["check"].get("state") == "working"
        ]
        return not busy and now - float(rec.get("since") or 0) >= UNSTAMPED_S
    since = float(rec.get("since") or 0)
    for tid in ids:
        item = items.get(tid)
        if item is None:
            continue  # deleted: nothing left to report on
        check = item.get("check") if isinstance(item.get("check"), dict) else {}
        if check.get("session") == title:
            if check.get("state") == "working":
                return False
            continue
        try:
            at = float(check.get("at") or 0)
        except (TypeError, ValueError):
            at = 0.0
        if check and at > since:
            continue  # a newer check went elsewhere
        # Not stamped with this session yet (create → start_check).
        if now - since < UNSTAMPED_S:
            return False
    return True


def _followup_done(title: str, rec: Mapping, now: float) -> bool:
    """The follow-up runner recorded the check's result: the follow-up is no
    longer checking with this session (or it is gone)."""
    fid = str(rec.get("followup_id") or "")
    if not fid:
        return now - float(rec.get("since") or 0) >= UNSTAMPED_S
    row = _followup(fid)
    if row is None or row.get("status") != "checking":
        return True
    session = str((row.get("checking") or {}).get("session") or "")
    if session == title:
        return False
    if not session:
        # Claimed, the runner has not said where yet: ours, starting.
        return now - float(rec.get("since") or 0) >= UNSTAMPED_S
    return True  # checking again, in another session


def _live_check_done(title: str, rec: Mapping, now: float) -> bool:
    """A live check's checker (``core.work_open_driver``): over once no test
    plan is being checked by this session any more."""
    from backend.web.core import test_plans as _tp

    pid = _tp.find_by_run_session(title)
    if not pid:
        return now - float(rec.get("since") or 0) >= UNSTAMPED_S
    plan = _tp.get(pid) or {}
    return plan.get("state") != "running"


def job_over(title: str, rec: Mapping, now: float, items=None) -> bool:
    """Whether the quiet session ``title``'s job is over. Never raises
    (unknown is "not over")."""
    try:
        if rec.get("why") == "todo_check":
            return _todo_done(
                title, rec, _todo_items() if items is None else items, now
            )
        if rec.get("why") == "followup_check":
            return _followup_done(title, rec, now)
        if rec.get("why") == "live_check":
            return _live_check_done(title, rec, now)
    except Exception:  # noqa: BLE001
        return False
    return False


# --------------------------------------------------------------------------- #
# The close sweep
# --------------------------------------------------------------------------- #
def _server():
    from backend.web import server

    return server


def _idle(srv, inst, title: str, row: Optional[Mapping]) -> bool:
    """Its agent is idle (or gone): no turn running, nothing asked, no
    background job, no dialog — read live right before the close."""
    if row is not None:
        if row.get("activity") not in ("idle", "offline", None):
            return False
        if row.get("asking"):
            return False
        queue = row.get("queue") or {}
        if isinstance(queue, Mapping) and int(queue.get("pending") or 0) > 0:
            return False
    from backend.web.core import auto_close as _auto_close

    return _auto_close._live_check(srv, inst, title, dict(row or {})) is None


def _close(srv, title: str) -> bool:
    from backend.web.core import session_end as _session_end

    try:
        _session_end.end_session(srv.ENGINE, title, wipe=False)
    except Exception as err:  # noqa: BLE001
        _info("quiet session %s: close failed (%s)", title, err)
        return False
    _info(
        "quiet session %s: its check is over — closed (reopen it from "
        "Recently closed)",
        title,
    )
    return True


def tick(srv=None, now: Optional[float] = None) -> List[str]:
    """One pass → the titles closed. Blocking (tmux, the stores) — off the
    loop. Never raises."""
    if srv is None:
        srv = _server()
    now = time.time() if now is None else now
    closed: List[str] = []
    try:
        quiet = all_quiet()
        for gone in [t for t in _DONE_AT if t not in quiet]:
            _DONE_AT.pop(gone, None)
        if not quiet:
            return closed
        with srv.ENGINE.lock:
            live = {t: i for t, i in srv.ENGINE.instances.items() if t in quiet}
        if not live:
            return closed
        items = None
        if any(r.get("why") == "todo_check" for t, r in quiet.items() if t in live):
            items = _todo_items()
        rows: Dict[str, dict] = {}
        try:
            from backend.web.core import events as _events

            rows = {
                r.get("title"): r
                for r in _events.sessions_snapshot()
                if isinstance(r, dict) and not r.get("device")
            }
        except Exception:  # noqa: BLE001
            rows = {}
        for title, inst in live.items():
            if len(closed) >= MAX_PER_PASS:
                break
            rec = quiet[title]
            if not job_over(title, rec, now, items):
                _DONE_AT.pop(title, None)
                continue
            first = _DONE_AT.setdefault(title, now)
            if now - first < GRACE_S:
                continue
            if not _idle(srv, inst, title, rows.get(title)):
                continue
            # Un-quieted meanwhile ("Open as session"): it is the person's now.
            if not is_quiet(title):
                continue
            if _close(srv, title):
                closed.append(title)
                _DONE_AT.pop(title, None)
    except Exception as err:  # noqa: BLE001 — the sweep must never die
        _info("quiet sessions: pass failed (%s)", err)
    return closed


async def run_loop(srv=None) -> None:
    """Drive :func:`tick` forever (started by the server lifespan), in one
    server per config dir (``sleep.hold_lease``), after the boot quiet
    window."""
    if srv is None:
        srv = _server()
    try:
        left = srv._BOOT_QUIET_SECONDS - (time.monotonic() - srv._BOOT_MONO)
    except Exception:  # noqa: BLE001
        left = 0.0
    if left > 0:
        await asyncio.sleep(left + 1.0)
    from backend.web.core import sleep as _sleep

    try:
        while True:
            try:
                if _sleep.hold_lease(LEASE, LEASE_TTL_S):
                    runner = getattr(srv, "_in_bg_pool", None)
                    await (
                        runner(tick, srv) if runner else asyncio.to_thread(tick, srv)
                    )
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(TICK_SECONDS)
    finally:
        _sleep.release_lease(LEASE)
