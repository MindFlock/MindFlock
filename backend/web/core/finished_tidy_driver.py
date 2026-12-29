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
    u.refresh_procs = drv._procs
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


def tidy_pass(srv, now: Optional[float] = None) -> dict:
    """One pass (see the module docstring). Never raises."""
    try:
        mode = raw_mode()
        if mode == "off":
            return {"mode": "off"}
        now = time.time() if now is None else now
        start = since(now)
        entries = _entries(srv)
        strays = _sweep_strays(srv, now)
        with _lock:
            fresh = {p: t for p, t in _kept.items() if now - t < RECHECK_S}
            _kept.clear()
            _kept.update(fresh)
        todo = [e for e in entries if gc.norm(ft.folder_of(e)) not in fresh]
        if not ft.candidates(
            todo, now=now, since=start, include_backlog=mode == "auto"
        ):
            return {"mode": mode or "ask", "tidied": 0, "strays": strays}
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
        if res["tidied"]:
            _log(
                srv,
                "tidied %d finished session folder(s), %s back"
                % (len(res["tidied"]), gc._human_bytes(res["bytes"])),
            )
        return {
            "mode": mode or "ask",
            "tidied": len(res["tidied"]),
            "paths": res["tidied"],
            "kept": res["kept"],
            "bytes": res["bytes"],
            "strays": strays,
        }
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


#: Strays are swept at most this often (they pile up slowly).
STRAYS_EVERY_S = 3600.0
_strays_at = [0.0]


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
        repos = set()
        for e in _entries(srv):
            r = ft.repo_of(e)
            if r:
                repos.add(r)
        for d in drv._disk_instances():
            wt = d.get("worktree") if isinstance(d.get("worktree"), dict) else {}
            if wt.get("repo_path"):
                repos.add(str(wt["repo_path"]))
        roots = [gc.worktrees_root()] + list(drv._clone_roots())
        res = ft.sweep_strays(roots, repos, usage, now, keep=_named(srv))
        if any(res.values()):
            _log(
                srv,
                "cleared %d failed clone(s), %d empty folder(s), %d stale "
                "worktree list(s)"
                % (len(res["clone_tmp"]), len(res["empty"]), len(res["pruned"])),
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


def offer_text(count: int, nbytes: int) -> str:
    return "%s of finished work can go. Everything is saved in git." % (
        gc._human_bytes(nbytes) if nbytes else "%d folders" % count
    )


def maybe_offer(srv) -> bool:
    """Say ONCE that the backlog can go (never when the person chose auto
    or off, never twice). Returns whether it said so."""
    if raw_mode() in ("auto", "off"):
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
        "mode": raw_mode() or "ask",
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
