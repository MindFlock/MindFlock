"""Finished work's folders, the server side: the pass that tidies them, the
one offer for what was there before, and its "Clear it". The git half —
the check, the tidy, the way back — is :mod:`backend.web.core.finished_tidy`.

**The pass** (:func:`tidy_pass`, every :data:`finished_tidy.INTERVAL_S` from
:func:`run_loop`): ``cleanup.mode`` decides, like the leftovers pass.
``off`` does nothing. Otherwise every closed session closed since this
version first ran (:func:`since`) whose wait is over has its folder tidied
when :func:`finished_tidy.check` allows; a folder it keeps is looked at
again only after :data:`RECHECK_S`. Who uses what is the leftovers pass's
own :func:`worktree_gc_driver.build_usage` (sessions of every server,
routes, team runs, queued prompts and launches, live processes) with no
age line for closed sessions — the rule here is the wait instead.

**The backlog** — what was closed before :func:`since` — never goes by
itself, unless the person chose ``auto``. :func:`maybe_offer` says it ONCE,
quietly (``system.cleanup_available`` with ``kind: "finished"``: "139 GB of
finished work can go. Everything is saved in git."), with Clear it and the
list one click away (:func:`status`). :func:`clear_backlog` then tidies all
of it at once in a background thread, one progress line (:func:`status`
``clearing``) and no per-pass cap. :func:`not_now` puts the offer away.

Off under pytest and with ``MINDFLOCK_WORKTREE_GC=0``
(:func:`worktree_gc_driver.enabled`). Never raises.
"""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Dict, List, Optional

from backend.web.core import finished_tidy as ft
from backend.web.core import worktree_gc as gc
from backend.web.core import worktree_gc_driver as drv

#: A folder the pass kept is looked at again after this long.
RECHECK_S = 3600.0
#: The backlog's summary (sizes walk the folders) is reused this long.
BACKLOG_TTL_S = 10 * 60.0
#: The first pass, after boot (past the boot quiet window).
FIRST_DELAY_S = 3 * 60.0
#: The offer is made only for at least this much (or this many folders).
OFFER_BYTES = 1024**3
OFFER_COUNT = 5

_lock = threading.Lock()
_kept: Dict[str, float] = {}
_backlog: dict = {}
_clearing: dict = {}


def raw_mode() -> str:
    """``cleanup.mode`` as the person set it ("" = never chosen)."""
    try:
        from backend.config.settings import load_settings

        m = str(load_settings().cleanup.mode or "")
    except Exception:  # noqa: BLE001
        m = ""
    return m if m in ("auto", "ask", "off") else ""


def automatic() -> bool:
    """Whether the pass removes anything by itself: only when the person
    chose ``auto`` (Settings › Experimental, marked not yet proven). Blank
    (the default), ``ask`` and ``off`` remove nothing without a press."""
    return raw_mode() == "auto"


def since(now: Optional[float] = None) -> float:
    """When this version first ran here: work closed before it is the
    backlog. Set on the first call and kept."""
    st = drv._state()
    ts = float(st.get("tidy_since") or 0)
    if not ts:
        ts = time.time() if now is None else now
        st["tidy_since"] = ts
        drv._save_state(st)
    return ts


def _entries(srv) -> List[dict]:
    return [e for e in drv._closed_entries(srv) if isinstance(e, dict)]


def _usage(srv) -> gc.Usage:
    """Who uses what, for one pass. Its process list is read again whenever
    it is older than ``ft.PROCS_FRESH_S`` (:func:`ft.fresh`): one pass may
    run for minutes."""
    u = drv.build_usage(srv, after_days=0)
    u.refresh_procs = drv.procs_now
    u.procs_at = time.monotonic()
    return u


def _named(srv) -> set:
    """Every folder a session, a closed entry or a creation record names:
    the stray sweep never removes or looks into one."""
    out = set()
    engine = getattr(srv, "ENGINE", None) if srv is not None else None
    for inst in list(getattr(engine, "instances", {}).values()):
        try:
            out.add(inst.GetWorktreePath() or "")
        except Exception:  # noqa: BLE001
            continue
    for d in drv._disk_instances():
        wt = d.get("worktree") if isinstance(d.get("worktree"), dict) else {}
        out.add(str(wt.get("worktree_path") or ""))
    for e in _entries(srv):
        out.add(ft.folder_of(e))
    try:
        from backend.session.git.created import load_records

        out.update(load_records())
    except Exception:  # noqa: BLE001
        pass
    return {p for p in out if p}


def _log(srv, msg: str) -> None:
    log = getattr(getattr(srv, "log", None), "InfoLog", None)
    if log is not None:
        try:
            log.Printf("%s", msg)
        except Exception:  # noqa: BLE001
            pass


def _settle(srv, entries: List[dict], finish: bool = True) -> dict:
    """A tidy that died between its mark and its removal (the first pass
    after a start finds each): finished or its mark taken back
    (``finished_tidy.settle``). Never raises."""
    if not any((ft.tidied(e) or {}).get("state") == "going" for e in entries):
        return {}
    try:
        return ft.settle(entries, _usage(srv) if finish else None, srv, finish=finish)
    except Exception:  # noqa: BLE001
        return {}


def tidy_pass(srv, now: Optional[float] = None) -> dict:
    """One pass (see the module docstring). Never raises."""
    try:
        mode = raw_mode()
        if mode != "auto":
            # Nothing goes without a press: a tidy that died before its
            # removal has its mark taken back, and no file is touched.
            _settle(srv, _entries(srv), finish=False)
            return {"mode": mode or "off"}
        now = time.time() if now is None else now
        start = since(now)
        entries = _entries(srv)
        if _settle(srv, entries):
            entries = _entries(srv)
        strays = _sweep_strays(srv, now)
        _prune_inbox(srv, now)
        with _lock:
            fresh = {p: t for p, t in _kept.items() if now - t < RECHECK_S}
            _kept.clear()
            _kept.update(fresh)
        todo = [e for e in entries if gc.norm(ft.folder_of(e)) not in fresh]
        if not ft.candidates(
            todo, now=now, since=start, include_backlog=mode == "auto"
        ):
            return {"mode": mode, "tidied": 0, "strays": strays}
        res = ft.pass_once(
            todo,
            _usage(srv),
            srv=srv,
            now=now,
            since=start,
            include_backlog=mode == "auto",
        )
        with _lock:
            for p in res["kept"]:
                _kept[gc.norm(p)] = now
                _kept_bytes[gc.norm(p)] = int(res["sizes"].get(p) or 0)
        say_why_kept(srv, res["kept"], [ft.folder_of(e) for e in entries])
        if res["tidied"] or res["slimmed"]:
            _log(
                srv,
                "tidied %d finished session folder(s) and the rebuildable "
                "folders of %d kept one(s), %s back"
                % (len(res["tidied"]), len(res["kept"]), gc._human_bytes(res["bytes"])),
            )
        return {
            "mode": mode,
            "tidied": len(res["tidied"]),
            "paths": res["tidied"],
            "kept": res["kept"],
            "bytes": res["bytes"],
            "strays": strays,
        }
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


#: The reason last logged for each kept folder (normalized path → why), and
#: its size as the pass left it (Tidy up shows both).
_why_said: Dict[str, str] = {}
_kept_bytes: Dict[str, int] = {}


def say_why_kept(srv, kept: Dict[str, str], known: List[str]) -> List[str]:
    """One log line per kept folder whenever its reason is new or changed
    ("keeps <folder>: <why>"); folders no longer listed are forgotten →
    the lines written (the API alone knew why a folder stayed)."""
    lines = []
    with _lock:
        for path, why in sorted((kept or {}).items()):
            key = gc.norm(path)
            if not why or _why_said.get(key) == why:
                continue
            _why_said[key] = why
            lines.append("keeps %s: %s" % (path, why))
        live = {gc.norm(p) for p in known if p} | {gc.norm(p) for p in kept or {}}
        for key in [k for k in _why_said if k not in live]:
            _why_said.pop(key, None)
            _kept_bytes.pop(key, None)
    for line in lines:
        _log(srv, line)
    return lines


#: Strays are swept at most this often (they pile up slowly).
STRAYS_EVERY_S = 3600.0
_strays_at = [0.0]


_inbox_at = [0.0]


def _prune_inbox(srv, now: float) -> List[str]:
    """The inbox's own clean-up on this timer too, not only at the next
    receive (``core.inbox.prune``: past ``transfers.keep_days``, no live
    session in it, and holding exactly what arrived), under the inbox's
    lock. At most every :data:`STRAYS_EVERY_S`. → the folders removed."""
    if now - _inbox_at[0] < STRAYS_EVERY_S:
        return []
    _inbox_at[0] = now
    try:
        from backend.web.core import inbox
        from backend.web.core import send_files

        in_use = getattr(srv, "_inbox_in_use", None)
        if not callable(in_use):
            return []  # can't tell which a session works in: nothing goes
        with inbox._LOCK:
            gone = inbox.prune(send_files.limits()["keep_days"], in_use, now=now)
        if gone:
            _log(
                srv,
                "inbox: removed %d old transfer(s) that held only what arrived"
                % len(gone),
            )
        return gone
    except Exception:  # noqa: BLE001
        return []


def _sweep_strays(srv, now: float) -> dict:
    if now - _strays_at[0] < STRAYS_EVERY_S:
        return {}
    _strays_at[0] = now
    try:
        usage = gc.Usage()
        try:
            usage.procs = drv._procs().using
        except Exception:  # noqa: BLE001
            pass
        roots = [gc.worktrees_root()] + list(drv._clone_roots())
        res = ft.sweep_strays(roots, (), usage, now, keep=_named(srv))
        if any(res.values()):
            _log(
                srv,
                "cleared %d failed clone(s), %d empty folder(s)"
                % (len(res["clone_tmp"]), len(res["empty"])),
            )
        return res
    except Exception:  # noqa: BLE001
        return {}


def backlog(srv, *, refresh: bool = False, now: Optional[float] = None) -> dict:
    """What was closed before :func:`since` and could go now →
    ``{"count", "bytes", "items": [{"id", "title", "path", "bytes"}],
    "kept": [{"title", "path", "why"}], "at"}``."""
    now = time.time() if now is None else now
    with _lock:
        if _backlog and not refresh and now - _backlog.get("at", 0) < BACKLOG_TTL_S:
            return dict(_backlog)
    start = since(now)
    entries = [
        e
        for e in ft.candidates(_entries(srv), now=now, include_backlog=True)
        if ft.backlog(e, start)
    ]
    usage = _usage(srv)
    items, kept, total = [], [], 0
    for e in entries:
        r = ft.check(e, usage)
        if not r["ok"]:
            kept.append({"title": e.get("title"), "path": r["path"], "why": r["why"]})
            continue
        size = ft._freed(r["path"])
        total += size
        items.append(
            {
                "id": e.get("id"),
                "title": e.get("title"),
                "path": r["path"],
                "bytes": size,
            }
        )
    out = {"count": len(items), "bytes": total, "items": items, "kept": kept, "at": now}
    with _lock:
        _backlog.clear()
        _backlog.update(out)
    return dict(out)


# ------------------------------------------------------------ the list
#
# What the Left over list shows of closed sessions' folders, judged without
# removing anything, and the person's Remove (one row, or "Remove all that
# are safe"): nothing here acts by itself.

#: The list's judgement, as last made: {"items", "bytes", "count", "at"}.
_ready: dict = {}
_judging: Dict[str, bool] = {"running": False}


def safe_line(r: dict) -> str:
    """Why a closed folder can go, in one line (``r``: finished_tidy.check)."""
    where = ("on its branch %s" % r["branch"]) if r.get("branch") else "in git"
    return (
        "Nothing to lose: every commit is %s and nothing is uncommitted. "
        "Reopen brings the folder back." % where
    )


def judge(srv, now: Optional[float] = None) -> dict:
    """Every closed folder whose wait is over (closed before this version
    or after), each judged by :func:`finished_tidy.check` and measured →
    ``{"items": [{"id", "title", "path", "branch", "bytes", "why"}],
    "bytes", "count", "at"}``. Each kept folder's reason is recorded for
    Tidy up's own rows (``_why_said``: core.kept_work). Read-only."""
    now = time.time() if now is None else now
    usage = _usage(srv)
    items, kept, total = [], {}, 0
    for e in ft.candidates(_entries(srv), now=now, include_backlog=True):
        r = ft.may_put_away(e, usage, now=now)
        if not r["ok"]:
            kept[r["path"]] = r["why"]
            continue
        size = ft._freed(r["path"])
        total += size
        items.append(
            {
                "id": str(e.get("id") or ""),
                "title": str(e.get("title") or ""),
                "path": r["path"],
                "branch": r.get("branch") or "",
                "bytes": size,
                "why": safe_line(r),
            }
        )
    with _lock:
        for p, why in kept.items():
            if why:
                _why_said[gc.norm(p)] = why
        for it in items:
            _why_said.pop(gc.norm(it["path"]), None)
            _kept_bytes.pop(gc.norm(it["path"]), None)
    items.sort(key=lambda i: -int(i["bytes"] or 0))
    return {"items": items, "bytes": total, "count": len(items), "at": now}


def _judge_in_background(srv) -> None:
    try:
        out = judge(srv)
        with _lock:
            _ready.clear()
            _ready.update(out)
    except Exception:  # noqa: BLE001 — looked at again on the next ask
        pass
    finally:
        with _lock:
            _judging["running"] = False


def ready(srv, *, refresh: bool = False, now: Optional[float] = None) -> dict:
    """The list's closed folders that can go (:func:`judge`), as last
    judged; a judgement older than :data:`BACKLOG_TTL_S` (or ``refresh``)
    is made again in the background, so asking never waits on it →
    ``{..., "judging": bool}`` (``items`` absent until the first one is in)."""
    now = time.time() if now is None else now
    with _lock:
        out = dict(_ready)
        stale = refresh or not out or now - float(out.get("at") or 0) >= BACKLOG_TTL_S
        start = stale and not _judging["running"]
        if start:
            _judging["running"] = True
        running = _judging["running"]
    if start:
        threading.Thread(
            target=_judge_in_background,
            args=(srv,),
            name="leftovers-judge",
            daemon=True,
        ).start()
    out["judging"] = running
    return out


def remove_ready(srv, ids: List[str]) -> dict:
    """The person pressed Remove (a row, or "Remove all that are safe"):
    each named closed session's folder goes through the door that loses
    nothing (:func:`finished_tidy.tidy`, judged again now: ``may_go``, then
    ``removals.away``, which reads again who uses it) → ``{"removed":
    [{"id", "title", "bytes"}], "kept": {id: why}, "bytes"}``. One no longer
    safe stays, with why."""
    by_id = {str(e.get("id") or ""): e for e in _entries(srv)}
    usage = _usage(srv)
    removed, kept, total = [], {}, 0
    for i in [str(x) for x in ids if str(x)]:
        e = by_id.get(i)
        if e is None:
            kept[i] = "it isn't in Recently closed any more"
            continue
        r = ft.tidy(e, usage, srv, kind="removed")
        if r.get("ok"):
            n = int(r.get("bytes") or 0)
            total += n
            removed.append({"id": i, "title": str(e.get("title") or ""), "bytes": n})
        else:
            kept[i] = r.get("why") or "it stays"
    with _lock:
        gone = {r["id"] for r in removed}
        if _ready.get("items") is not None:
            _ready["items"] = [it for it in _ready["items"] if it["id"] not in gone]
            _ready["bytes"] = sum(int(it["bytes"] or 0) for it in _ready["items"])
            _ready["count"] = len(_ready["items"])
    if removed:
        _log(
            srv,
            "you removed %d closed session folder(s), %s back"
            % (len(removed), gc._human_bytes(total)),
        )
    return {"removed": removed, "kept": kept, "bytes": total}


# ------------------------------------------------------------- held folders


def held(srv=None) -> dict:
    """The list's Put away group: every folder in the holding folder
    (``core/holding.py``) → ``{items, count, bytes}``. With ``srv`` each
    item says ``reopen``: the Recently closed row that still names its
    folder (``{"id", "title"}``, else None), whose Reopen a Move to Trash
    takes the folder from."""
    from backend.web.core import holding

    out = holding.summary()
    if srv is None:
        return out
    entries = _entries(srv)
    out = dict(out)
    out["items"] = [
        (
            dict(it, reopen=_row_for(entries, str(it.get("path") or "")))
            if isinstance(it, dict)
            else it
        )
        for it in out.get("items") or []
    ]
    return out


def _row_for(entries: List[dict], path: str) -> Optional[dict]:
    """The newest Recently closed row naming ``path`` → ``{"id", "title"}``
    (what Reopen needs), or None."""
    key = gc.norm(path)
    rows = [e for e in entries if key and gc.norm(ft.folder_of(e)) == key]
    if not rows:
        return None
    e = max(rows, key=ft.closed_ts)
    return {"id": str(e.get("id") or ""), "title": str(e.get("title") or "")}


def put_back(srv, ids: List[str]) -> dict:
    """The person's Put back: each held folder moves back to its own path
    (one rename, git told, HEAD back on its branch when it can be) and its
    closed session's entry says it is back → ``{"back": [{id, path,
    shown, note, title, start, reopen}], "kept": {id: why}}``: ``shown`` is
    the path as every surface says it (``~``), ``start`` that its session
    was deleted, ``reopen`` the Recently closed row that still names the
    folder (``{"id", "title"}``, the newest; None when there is none). The
    one next step after a deleted session's folder: Reopen when its row is
    there (its agent resumes), else Start a session here."""
    from backend.web.core import holding

    back, kept = [], {}
    entries = _entries(srv)
    for hid in [str(x) for x in ids if str(x)]:
        rec = holding.read(hid)
        with ft._lock:
            try:
                path, note = holding.put_back(hid)
            except ValueError as exc:
                kept[hid] = str(exc)
                continue
            ft._restored[gc.norm(path)] = time.time()
            ft._mark_all(path, None, srv, back=True)
        back.append(
            {
                "id": hid,
                "path": path,
                "shown": holding.shown(path),
                "note": note,
                "title": str((rec or {}).get("title") or ""),
                "start": (rec or {}).get("kind") == "deleted",
                "reopen": _row_for(entries, path),
            }
        )
    if back:
        _log(srv, "you put back %d folder(s) from the holding folder" % len(back))
    return {"back": back, "kept": kept}


def empty(srv, ids: List[str], seen: Optional[Dict[str, int]] = None) -> dict:
    """The person's Move to Trash of held folders (``holding.empty``: each
    goes whole into the system's Trash) → ``{"emptied": [{id, bytes}],
    "kept": {id: why}, "bytes"}``. A closed session whose folder went keeps
    its entry: Reopen then makes the folder again from its branch."""
    from backend.web.core import holding

    recs = {i: holding.read(i) for i in ids}
    res = holding.empty_many(ids, seen)
    with ft._lock:
        for item in res["emptied"]:
            rec = recs.get(item["id"]) or {}
            path = str(rec.get("path") or "")
            if not path:
                continue
            for e in _entries(srv):
                m = ft.tidied(e) or {}
                if (
                    gc.norm(ft.folder_of(e)) == gc.norm(path)
                    and m.get("held") == item["id"]
                ):
                    ft._mark_all(path, dict(m, state="gone", held="", ref=""), srv)
                    break
    if res["emptied"]:
        _log(
            srv,
            "you emptied %d held folder(s), %s back"
            % (len(res["emptied"]), gc._human_bytes(res["bytes"])),
        )
    return res


def offer_text(count: int, nbytes: int) -> str:
    return "%s of finished work can go. Everything is saved in git." % (
        gc._human_bytes(nbytes) if nbytes else "%d folders" % count
    )


def maybe_offer(srv) -> bool:
    """Say ONCE that the backlog can go: only when the person chose
    ``ask`` (never with auto, off or the default, never twice). Returns
    whether it said so."""
    if raw_mode() != "ask":
        return False
    st = drv._state()
    if st.get("tidy_offer"):
        return False
    b = backlog(srv)
    if not b["count"] or (b["bytes"] < OFFER_BYTES and b["count"] < OFFER_COUNT):
        return False
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(
            "system.cleanup_available",
            new=str(b["count"]),
            data={
                "kind": "finished",
                "count": b["count"],
                "bytes": b["bytes"],
                "detail": offer_text(b["count"], b["bytes"]),
            },
        )
    except Exception:  # noqa: BLE001
        return False
    st["tidy_offer"] = "shown"
    st["tidy_offer_at"] = time.time()
    drv._save_state(st)
    return True


def not_now() -> dict:
    st = drv._state()
    st["tidy_offer"] = "not_now"
    drv._save_state(st)
    return {"ok": True}


def clear_backlog(srv) -> dict:
    """Clear it: tidy the whole backlog in a background thread → ``{"ok",
    "started"}`` (``started`` False when a clear is already running)."""
    with _lock:
        if _clearing.get("running"):
            return {"ok": True, "started": False}
        _clearing.clear()
        _clearing.update(
            {"running": True, "done": 0, "total": 0, "bytes": 0, "tidied": 0}
        )
    st = drv._state()
    st["tidy_offer"] = "cleared"
    drv._save_state(st)
    threading.Thread(
        target=_clear, args=(srv,), name="finished-tidy-clear", daemon=True
    ).start()
    return {"ok": True, "started": True}


def _clear(srv) -> None:
    def progress(done: int, total: int, nbytes: int) -> None:
        with _lock:
            _clearing.update({"done": done, "total": total, "bytes": nbytes})

    try:
        res = ft.pass_once(
            _entries(srv),
            _usage(srv),
            srv=srv,
            include_backlog=True,
            limit=0,
            progress=progress,
            kind="cleared",
        )
        with _lock:
            _clearing.update(
                {
                    "tidied": len(res["tidied"]),
                    "kept": len(res["kept"]),
                    "bytes": res["bytes"],
                }
            )
        _log(
            srv,
            "cleared %d finished session folder(s), %s back"
            % (len(res["tidied"]), gc._human_bytes(res["bytes"])),
        )
    except Exception as exc:  # noqa: BLE001
        with _lock:
            _clearing["error"] = str(exc)
    finally:
        with _lock:
            _clearing["running"] = False
            _backlog.clear()


def status(srv, *, refresh: bool = False) -> dict:
    """``{"offer", "mode", "backlog", "clearing", "line"}`` for the card and
    its list; ``line`` is the one progress line while clearing."""
    with _lock:
        c = dict(_clearing)
    line = ""
    if c.get("running"):
        line = "Clearing finished work: %d of %d, %s back" % (
            c.get("done", 0),
            c.get("total", 0),
            gc._human_bytes(c.get("bytes", 0)),
        )
    elif c:
        line = "Cleared %d folder%s, %s back" % (
            c.get("tidied", 0),
            "" if c.get("tidied", 0) == 1 else "s",
            gc._human_bytes(c.get("bytes", 0)),
        )
    return {
        "offer": str(drv._state().get("tidy_offer") or ""),
        "mode": raw_mode() or "off",  # never chosen is Off in 1.0
        "backlog": {} if c.get("running") else backlog(srv, refresh=refresh),
        "clearing": c,
        "line": line,
    }


async def run_loop(srv, first_delay: float = FIRST_DELAY_S) -> None:
    """:func:`tidy_pass` (and the one offer) every
    :data:`finished_tidy.INTERVAL_S` on the ticks' pool."""
    await asyncio.sleep(first_delay)
    while True:
        try:
            await srv._in_bg_pool(tidy_pass, srv)
            await srv._in_bg_pool(maybe_offer, srv)
        except Exception:  # noqa: BLE001 — the pass must never die
            pass
        await asyncio.sleep(ft.INTERVAL_S)
