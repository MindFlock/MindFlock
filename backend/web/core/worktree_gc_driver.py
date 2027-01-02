"""The worktree garbage collector's server side: who uses what, the cached
report behind Settings → Disk cleanup, the background pass, the setting and
its one-time notice. The git half — inventory, classifier, removal — is
:mod:`backend.web.core.worktree_gc`.

**Who uses what** (:func:`build_usage`) — an item is in use when any of
these names it, and then nothing removes it, not even on request:

* a session of THIS server (``ENGINE.instances``: running, ready, starting,
  paused — sleeping is a session too), or of ANY server sharing the state
  file (``state.json``, which the second server and the ticket pipeline
  write);
* a session closed within the age line, for the git half's own removal
  (which would take its Recently closed row with it). The list never
  shows that: a folder a closed entry names gets the tidy's judgement
  instead, the one Left over shows (:func:`judge_closed`,
  ``finished_tidy.may_put_away``), and it is put away through the tidy,
  so its row stays and Reopen brings it back;
* a route that is not finished (``flights.list_flights``), a team run task
  that is not finished (``team_runs.list_runs``), queued prompts
  (``prompt_queue``) or a queued launch (``launch_queue.json``) — by session
  title, and by repo + branch where they carry one.

* a live process of this user with its working directory, an open file, an
  argument or an environment path inside the folder (one read of ``/proc``,
  :class:`disk_ledger.Procs`).

Built from the files alone when ``srv`` is None (``mindflock clean`` with no
server running), so the CLI and the server can never disagree about what is
in use.

**Agents' leftovers** (:mod:`backend.web.core.disk_ledger`): each scan also
lists Claude Code's temp folders, preview sandboxes, throwaway clones in the
temp dir and GitNexus indexes whose checkout is gone, ties every item to the
session that left it, and keeps the ledger file; the pass collects the safe
ones with the worktrees and logs every removal with the space it gave back.

**The report** (:func:`report`) is computed off the event loop
(``srv._in_bg_pool`` / a thread) and cached; a GET returns the last one and
starts a fresh scan when it is older than :data:`STALE_AFTER_S` (or on
``refresh``). A scan first brings the base refs up to date (one throttled
fetch per repository, :func:`worktree_gc.refresh_bases`), publishes the
classified list with the sizes the size cache knows, then walks the rest
(:func:`worktree_gc.measure_sizes`).

**The pass** (:func:`run_loop`): :data:`FIRST_DELAY_S` after boot, then every
:data:`INTERVAL_S`. ``cleanup.mode`` decides: ``auto`` collects the safe set
(at most :data:`worktree_gc.MAX_PER_PASS` per pass); ``ask`` (the default)
scans and, the first time the safe set is worth reclaiming (≥
:data:`NOTICE_BYTES` or ≥ :data:`NOTICE_COUNT` items), emits ONE
``system.cleanup_available`` (the bell + phone rule ``cleanup_available``);
it says so again only after the person has collected something and a new
pile has built up. ``off`` does nothing. Off under pytest and with
``MINDFLOCK_WORKTREE_GC=0``. Never raises.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as _dt
import hashlib
import json
import os
import threading
import time
from typing import Dict, List, Optional, Tuple

from backend.web.core import disk_ledger as dl
from backend.web.core import worktree_gc as gc

#: The first pass, after boot (past the boot quiet window and the launches).
FIRST_DELAY_S = 15 * 60.0
#: Between passes.
INTERVAL_S = 6 * 3600.0
#: A cached report older than this is refreshed on the next GET.
STALE_AFTER_S = 10 * 60.0
#: "A meaningful amount to reclaim": either of these.
NOTICE_BYTES = 2 * 1024**3
NOTICE_COUNT = 10
#: PR lookups (network) per scan at most — the last rung, rarely needed.
MAX_PR_CHECKS = 15

#: Test seam: None = on except under pytest / MINDFLOCK_WORKTREE_GC=0.
ENABLED: Optional[bool] = None

STATE_FILE = "worktree_gc.json"

_STATUS = {0: "running", 1: "ready", 2: "starting", 3: "paused"}

_lock = threading.Lock()
_remove_lock = threading.Lock()
#: When the background pass runs next (0 = no loop running).
_next_pass_at = [0.0]
#: One /proc read serves the usages built within this many seconds.
PROCS_TTL_S = 5.0
_procs_cache: List = [0.0, None]


def procs_now() -> "dl.Procs":
    """The processes read now, never from the cache (the reading that lets
    a folder go, and the one more right before it goes); it fills the
    cache for the readers that may use a few seconds' old one."""
    p = dl.Procs.scan()
    with _lock:
        _procs_cache[:] = [time.monotonic(), p]
    return p


def _procs() -> "dl.Procs":
    now = time.monotonic()
    with _lock:
        at, cached = _procs_cache
        if cached is not None and now - at < PROCS_TTL_S:
            return cached
    p = dl.Procs.scan()
    with _lock:
        _procs_cache[:] = [now, p]
    return p


_report: dict = {}
_progress: dict = {}
_scanning = threading.Event()


def enabled() -> bool:
    if ENABLED is not None:
        return bool(ENABLED)
    if os.environ.get("MINDFLOCK_WORKTREE_GC", "1") == "0":
        return False
    from backend.web.core import restart as _restart

    return not _restart._under_pytest()


# ------------------------------------------------------------------ settings


def settings() -> dict:
    """``{"mode": "auto"|"ask"|"off", "after_days": n}`` (blank mode = off:
    nothing is removed without a press; no days = 14). Never raises."""
    mode, days = "", None
    try:
        # Local import, like every settings reader that runs in the server.
        from backend.config.settings import load_settings

        c = load_settings().cleanup
        mode, days = str(c.mode or ""), c.after_days
    except Exception:  # noqa: BLE001
        pass
    if mode not in ("auto", "ask", "off"):
        mode = "off"
    return {"mode": mode, "after_days": int(days or gc.DEFAULT_AFTER_DAYS)}


def set_settings(mode: Optional[str] = None, after_days: Optional[int] = None) -> dict:
    """Save ``cleanup.mode`` / ``cleanup.after_days``; raises ValueError on a
    bad value, ``SettingsUnreadable`` when settings.json can't be read."""
    from backend.config.settings import CLEANUP_MODES, update_settings

    patch: dict = {}
    if mode is not None:
        m = str(mode).strip().lower()
        if m not in CLEANUP_MODES:
            raise ValueError("mode must be one of auto, ask, off")
        patch["mode"] = m
    if after_days is not None:
        try:
            d = int(after_days)
        except (TypeError, ValueError):
            raise ValueError("after_days must be a whole number of days")
        if d < 1 or d > 3650:
            raise ValueError("after_days must be between 1 and 3650")
        patch["after_days"] = d
    if patch:
        update_settings(cleanup=patch)
    return settings()


# ------------------------------------------------------------- who uses what


def _iso(value) -> float:
    if not value:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return _dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _read_json(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _disk_instances() -> List[dict]:
    """state.json's sessions (every server's), as dicts. [] on any trouble."""
    try:
        from backend import config

        raw = config.LoadState().GetInstances()
        if isinstance(raw, (bytes, bytearray)):
            raw = bytes(raw).decode("utf-8")
        items = json.loads(raw) if raw else []
        return [x for x in items if isinstance(x, dict)]
    except Exception:  # noqa: BLE001
        return []


def _sleeping() -> set:
    try:
        from backend.web.core import sleep as _sleep

        return set(_sleep._load().keys())
    except Exception:  # noqa: BLE001
        return set()


def _closed_entries(srv) -> List[dict]:
    try:
        if srv is not None and hasattr(srv, "_load_recently_closed"):
            return list(srv._load_recently_closed())
        from backend.web.core.recently_closed import _load_recently_closed

        return list(_load_recently_closed())
    except Exception:  # noqa: BLE001
        return []


def _clone_roots() -> List[str]:
    try:
        from backend.web.core.workspaces import _workspace_roots

        wt = gc.norm(gc.worktrees_root())
        return [r for r in _workspace_roots() if gc.norm(r) != wt]
    except Exception:  # noqa: BLE001
        return []


def build_usage(
    srv=None, *, after_days: Optional[float] = None, now: Optional[float] = None
) -> gc.Usage:
    """Everything that keeps an item (see the module docstring). ``srv`` =
    the server module (its live engine and PR lookup), None = files only."""
    now = time.time() if now is None else now
    days = float(after_days if after_days is not None else settings()["after_days"])
    u = gc.Usage(clone_roots=_clone_roots())
    title_path: Dict[str, str] = {}
    sleeping = _sleeping()

    def note(
        title: str,
        path: str,
        repo: str,
        branch: str,
        base: str,
        existing: bool,
        why: str,
        ts: float,
    ) -> None:
        if not path:
            return
        title_path.setdefault(title, path)
        u.live_titles.add(title)
        u.folders.setdefault(title, gc.norm(path))
        u.use(path, why)
        u.touched(path, ts)
        if repo:
            u.repos.add(gc.norm(repo))
        u.branch_info.setdefault(
            gc.norm(path),
            {
                "title": title,
                "branch": branch,
                "base": base,
                "existing_branch": existing,
            },
        )

    if srv is not None:
        engine = getattr(srv, "ENGINE", None)
        for title, inst in list(getattr(engine, "instances", {}).items()):
            try:
                path = inst.GetWorktreePath() or ""
            except Exception:  # noqa: BLE001
                path = ""
            try:
                wt = inst.GetGitWorktree()
                repo = wt.GetRepoPath() or ""
                branch = wt.GetBranchName() or ""
                existing = bool(wt.IsExistingBranch())
            except Exception:  # noqa: BLE001
                repo, branch, existing = "", getattr(inst, "Branch", "") or "", False
            status = (
                "sleeping"
                if title in sleeping
                else _STATUS.get(int(getattr(inst, "Status", 0) or 0), "open")
            )
            upd = getattr(inst, "UpdatedAt", None)
            ts = upd.timestamp() if hasattr(upd, "timestamp") else 0.0
            note(
                title,
                path,
                repo,
                branch,
                getattr(inst, "base_branch", "") or "",
                existing,
                "session '%s' (%s)" % (title, status),
                ts,
            )
    for d in _disk_instances():
        title = str(d.get("title") or "")
        wt = d.get("worktree") if isinstance(d.get("worktree"), dict) else {}
        path = str(wt.get("worktree_path") or "") or (
            str(d.get("path") or "") if d.get("in_place") else ""
        )
        status = (
            "sleeping"
            if title in sleeping
            else _STATUS.get(int(d.get("status") or 0), "open")
        )
        note(
            title,
            path,
            str(wt.get("repo_path") or ""),
            str(wt.get("branch_name") or d.get("branch") or ""),
            str(d.get("base_branch") or ""),
            bool(wt.get("is_existing_branch")),
            "session '%s' (%s)" % (title, status),
            _iso(d.get("updated_at")),
        )

    for e in _closed_entries(srv):
        folder = str(e.get("folder") or "")
        if not folder or e.get("wiped"):
            continue
        data = e.get("data") if isinstance(e.get("data"), dict) else {}
        wt = data.get("worktree") if isinstance(data.get("worktree"), dict) else {}
        closed = _iso(e.get("closed_at"))
        title = str(e.get("title") or "")
        u.touched(folder, closed)
        repo = str(wt.get("repo_path") or e.get("repo") or "")
        if repo:
            u.repos.add(gc.norm(repo))
        u.branch_info.setdefault(
            gc.norm(folder),
            {
                "title": title,
                "branch": str(wt.get("branch_name") or e.get("branch") or ""),
                "base": str(data.get("base_branch") or ""),
                "existing_branch": bool(wt.get("is_existing_branch")),
            },
        )
        title_path.setdefault(title, folder)
        u.folders.setdefault(title, gc.norm(folder))
        if closed and now - closed < days * gc.DAY:
            u.use(
                folder,
                "session '%s' closed %s; it can still be reopened"
                % (title, gc._ago(now - closed)),
            )

    refs = []  # (why, title, repo_root, branch)
    try:
        from backend.web.core import flights as _flights

        for f in _flights.list_flights(include_finished=False):
            why = "route '%s' (%s)" % (
                f.get("plan_name") or f.get("id"),
                f.get("state"),
            )
            refs.append(
                (
                    why,
                    f.get("session") or "",
                    f.get("repo_root") or "",
                    f.get("branch") or "",
                )
            )
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import team_runs as _runs

        for run in _runs.list_runs(include_finished=False):
            for t in run.get("tasks") or []:
                if t.get("state") in _runs.TERMINAL:
                    continue
                why = "team run '%s' (%s)" % (
                    run.get("name") or run.get("id"),
                    t.get("state"),
                )
                refs.append(
                    (
                        why,
                        t.get("title") or "",
                        t.get("repo_root") or "",
                        t.get("branch") or "",
                    )
                )
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import prompt_queue as _pq

        for title in _pq.all_titles():
            refs.append(("queued prompts for '%s'" % title, title, "", ""))
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import launch_gate as _lg

        q = _read_json(_lg.queue_path())
        items = q.get("items") if isinstance(q, dict) else q
        for it in items or []:
            if isinstance(it, dict) and it.get("title"):
                refs.append(
                    ("a queued launch of '%s'" % it["title"], it["title"], "", "")
                )
    except Exception:  # noqa: BLE001
        pass
    for why, title, repo_root, branch in refs:
        if title and title in title_path:
            u.use(title_path[title], why)
        if repo_root and branch and os.path.isdir(repo_root):
            from backend import gitutil

            held = gitutil.worktree_for_branch(
                repo_root, branch, timeout=gc.GIT_TIMEOUT
            )
            if held:
                u.use(held, why)

    if srv is not None and hasattr(srv, "_pr_info"):
        budget = [MAX_PR_CHECKS]

        def pr_merged(item: dict) -> bool:
            if budget[0] <= 0:
                return False
            budget[0] -= 1
            info = srv._pr_info(item["path"], item["branch"])
            if (
                not isinstance(info, dict)
                or str(info.get("state") or "").upper() != "MERGED"
            ):
                return False
            head = str(info.get("head") or info.get("headRefOid") or "")
            # Merged at THIS head, or it is not proof: a commit made after the
            # PR merged is work the PR never carried.
            return bool(head) and head == item.get("head")

        u.pr_merged = pr_merged
    try:
        procs = _procs()
    except Exception:  # noqa: BLE001 — unread: blind, so nothing reads as idle
        procs = dl.Procs()
        procs.blind = True
    u.proc_index = procs
    u.procs = procs.using
    # Whatever lets a folder go reads the processes again, now.
    u.refresh_procs = procs_now
    u.procs_at = time.monotonic()
    try:
        u.agent_made = dl.agent_made()
    except Exception:  # noqa: BLE001
        pass
    return u


# --------------------------------------------------------------- the report


def _state_path() -> str:
    return os.path.join(gc.config_dir(), STATE_FILE)


def _state() -> dict:
    d = _read_json(_state_path())
    return d if isinstance(d, dict) else {}


def _save_state(d: dict) -> None:
    try:
        from backend import fsutil

        fsutil.atomic_write_json(_state_path(), d, indent=None, newline=False)
    except OSError:
        pass


# ------------------------------------------------------------- dismissals
#
# "Ignore this one" in the cleanup list: the person has seen an item and
# doesn't want it offered (or collected) again. The dismissal is keyed by a
# FINGERPRINT of what the item holds — HEAD, branch, uncommitted and
# unpushed counts, stash, merged-ness, its at-risk gitignored files, and
# why it is kept — so it lasts exactly until the item changes, then the item
# comes back on its own. Age and size are left out: the item getting older
# is not the item changing. Kept in the driver's state file.

#: Kept-reasons that don't change what an item IS (left out of the print).
_FP_SKIP = {gc.B_RECENT, gc.B_DISMISSED}
#: Dismissals remembered at most (the oldest drop off).
MAX_DISMISSED = 500


def fingerprint(item: dict) -> str:
    """What must change for a dismissed item to come back (see above)."""
    risk = item.get("at_risk") or {}
    facts = {
        "path": gc.norm(item.get("path") or ""),
        "kind": item.get("kind") or "",
        "head": item.get("head") or "",
        "branch": item.get("branch") or "",
        "tracked": item.get("tracked_changes") or 0,
        "untracked": item.get("untracked_files") or 0,
        "unsaved": item.get("unsaved_commits") or 0,
        "stashes": item.get("stashes") or 0,
        "merged": item.get("merged") or "",
        "locked": bool(item.get("locked")),
        "at_risk": [risk.get("count") or 0, list(risk.get("files") or [])],
        "blockers": sorted(
            b for b in (item.get("blockers") or []) if b not in _FP_SKIP
        ),
    }
    raw = json.dumps(facts, sort_keys=True).encode("utf-8", "replace")
    return hashlib.sha256(raw).hexdigest()[:24]


def dismissals() -> Dict[str, dict]:
    d = _state().get("dismissed")
    return d if isinstance(d, dict) else {}


def apply_dismissals(items: List[dict]) -> None:
    """Mark the items the person said to ignore and that haven't changed
    since: ``dismissed: true``, never safe (so never collected), kept with
    :data:`worktree_gc.B_DISMISSED`. A changed one loses its mark (and
    its stored dismissal on the next :func:`dismiss` write)."""
    marks = dismissals()
    if not marks:
        return
    for it in items:
        mark = marks.get(it.get("id") or "")
        if not isinstance(mark, dict):
            continue
        if mark.get("fp") != fingerprint(it):
            it["dismissed"] = False
            continue
        it["dismissed"] = True
        it["dismissed_at"] = mark.get("at")
        if gc.B_DISMISSED not in (it.get("blockers") or []):
            it.setdefault("kept", []).append("you said to ignore it until it changes")
            it.setdefault("blockers", []).append(gc.B_DISMISSED)
        it["safe"] = False
        it["safe_reason"] = ""


def dismiss(item_id: str, *, undo: bool = False) -> dict:
    """The person's "ignore this one" (``undo``: show it again) for the item
    ``item_id`` of the last report. ``{"ok", "item"?}``; ``missing`` when
    the id isn't in it."""
    item = _find_item(item_id)
    if item is None:
        return {
            "ok": False,
            "missing": True,
            "error": "Not in the current list; refresh it.",
        }
    st = _state()
    marks = st.get("dismissed") if isinstance(st.get("dismissed"), dict) else {}
    # Forget marks whose item is gone from the report or changed since.
    with _lock:
        current = {i.get("id"): i for i in (_report.get("items") or [])}
    marks = {
        k: v
        for k, v in marks.items()
        if k in current
        and isinstance(v, dict)
        and v.get("fp") == fingerprint(current[k])
    }
    if undo:
        marks.pop(item_id, None)
    else:
        marks[item_id] = {
            "fp": fingerprint(item),
            "at": time.time(),
            "path": item.get("path"),
        }
        while len(marks) > MAX_DISMISSED:
            marks.pop(min(marks, key=lambda k: float(marks[k].get("at") or 0)))
    st["dismissed"] = marks
    _save_state(st)
    with _lock:
        for it in _report.get("items") or []:
            if it.get("id") == item_id:
                if undo:
                    it["dismissed"] = False
                else:
                    apply_dismissals([it])
                break
        if isinstance(_report.get("items"), list):
            _report["summary"] = gc.summarize(_report["items"])
    return {"ok": True, "dismissed": not undo}


#: The last scan's folders inside items (node_modules…), for rebuilding
#: the ledger view after a removal without walking again.
_last_inside: List[dict] = []


def _ledger_view(items, inside=None) -> dict:
    if inside is None:
        gone_ok = {i.get("path") for i in items}
        inside = [f for f in _last_inside if f.get("parent") in gone_ok]
    else:
        _last_inside[:] = list(inside)
    try:
        out = dl.breakdown(items, inside)
        out["log"] = dl.recent_log()
        out["freed_total"] = dl.freed_total()
    except Exception as exc:  # noqa: BLE001 — the list never fails on it
        out = {"error": str(exc)}
    out["next_pass_at"] = _next_pass_at[0] or None
    return out


def _own_numbers(items, summary, cfg, now) -> dict:
    """Settings → Disk cleanup's one line: what MindFlock uses now and what
    it frees by itself, and by when (core.made_by_us.honest). Never raises."""
    try:
        from backend.web.core import finished_tidy_driver as ftd
        from backend.web.core import made_by_us

        return made_by_us.honest(
            items,
            summary,
            mode=str((cfg or {}).get("mode") or "off"),
            entries=_closed_entries(None),
            next_pass_at=_next_pass_at[0] or None,
            since=ftd.since(),
            now=now,
        )
    except Exception:  # noqa: BLE001
        return {}


def _make_report(items, bases, now, cfg, *, sizing: bool, inside=None) -> dict:
    summary = gc.summarize(items)
    return {
        "items": items,
        "ledger": _ledger_view(items, inside),
        # Every file once, however many checkouts hard-link it (uv's and
        # pnpm's caches): from what the size walks recorded, never a sum.
        "summary": summary,
        "own": _own_numbers(items, summary, cfg, now),
        "bases": sorted(bases.values(), key=lambda b: b.get("repo") or ""),
        "sizing": sizing,
        "scanned_at": now,
        "settings": cfg,
        "worktrees_root": gc.worktrees_root(),
        "kept_dir": gc.kept_root(),
        "last_collect": _state().get("last_collect"),
    }


def _publish(rep: dict) -> None:
    with _lock:
        _report.clear()
        _report.update(rep)


def scan(
    srv=None,
    *,
    measure: bool = True,
    fetch: bool = True,
    now: Optional[float] = None,
    measure_only=None,
    on_listed=None,
    progress=None,
) -> dict:
    """A fresh report (blocking: git, then sizes). Cached for :func:`report`.

    In two steps, so nobody waits on sizes to see the list: the items are
    classified first (after bringing the base refs up to date, unless
    ``fetch`` is off) and published at once with the sizes the cache knows
    (``sizing`` true, ``on_listed(report)`` called); then the folders the
    cache doesn't know are walked (``measure``; ``measure_only(item)`` may
    skip some) and the final report replaces it. ``progress(phase, done,
    total)`` and the report's ``progress`` follow it: ``fetch``, ``check``,
    ``size``."""
    now = time.time() if now is None else now
    cfg = settings()
    _scanning.set()

    def tell(phase: str, done: int, total: int) -> None:
        with _lock:
            _progress.update(phase=phase, done=done, total=total)
        if progress is not None:
            try:
                progress(phase, done, total)
            except Exception:  # noqa: BLE001
                pass

    try:
        usage = build_usage(srv, after_days=cfg["after_days"], now=now)
        items, bases = gc.classify_all(
            usage, after_days=cfg["after_days"], now=now, fetch=fetch, progress=tell
        )
        items = items + _ledger_items(usage, items, cfg, now)
        judge_closed(srv, items, now=now)
        apply_dismissals(items)
        _attribute(items, usage, now)
        left = gc.measure_sizes(items, now=now, walk=False, keep_only_these=True)
        sizing = bool(measure and left)
        rep = _make_report(list(items), bases, now, cfg, sizing=sizing)
        _publish(rep)
        if on_listed is not None:
            on_listed(rep)
        if sizing:
            gc.measure_sizes(
                items,
                now=now,
                only=measure_only,
                progress=lambda d, t: tell("size", d, t),
            )
        final = list(items)
        gc.sort_items(final)
        inside: List[dict] = []
        try:
            inside = dl.find_inside(final)
            dl.measure_inside(inside, now=now, walk=measure)
        except Exception:  # noqa: BLE001 — the breakdown is extra
            inside = []
        _attribute(final, usage, now)
        rep = _make_report(final, bases, now, cfg, sizing=False, inside=inside)
        _publish(rep)
        return rep
    finally:
        with _lock:
            _progress.clear()
        _scanning.clear()


def _ledger_items(
    usage: gc.Usage, items: List[dict], cfg: dict, now: float
) -> List[dict]:
    """The agents' leftovers outside the worktree inventory, classified
    (:mod:`disk_ledger`). [] on any trouble: the worktree list still comes."""
    try:
        known = {i["path"] for i in items}
        recs = [r for r in dl.discover() if r["path"] not in known]
        procs = getattr(usage, "proc_index", None) or dl.Procs()
        return dl.classify_all(
            recs,
            usage,
            procs,
            after_days=cfg["after_days"],
            now=now,
            other_paths=known,
        )
    except Exception:  # noqa: BLE001
        return []


def _attribute(items: List[dict], usage: gc.Usage, now: float) -> None:
    """Tie every item to a session and keep the ledger file (never raises)."""
    try:
        dl.update(
            items, usage, getattr(usage, "proc_index", None) or dl.Procs(), now=now
        )
    except Exception:  # noqa: BLE001
        pass


def _scan_in_background(srv, **kw) -> None:
    if _scanning.is_set():
        return
    _scanning.set()  # claimed before the thread starts, so two GETs start one

    def run():
        try:
            scan(srv, **kw)
        except Exception as exc:  # noqa: BLE001
            with _lock:
                _report["error"] = str(exc)
        finally:
            _scanning.clear()

    threading.Thread(target=run, name="worktree-gc-scan", daemon=True).start()


def report(
    srv=None, *, refresh: bool = False, fetch: bool = True, measure: bool = True
) -> dict:
    """The last report (``items`` may be absent before the first scan), with
    ``scanning`` true while a fresh one is being made (and ``progress``:
    its phase, done, total). Starts one when the last is older than
    :data:`STALE_AFTER_S` or ``refresh`` (``fetch`` / ``measure`` off: no
    base fetch / cached sizes only). Never blocks."""
    with _lock:
        rep = dict(_report)
        prog = dict(_progress)
    age = time.time() - float(rep.get("scanned_at") or 0)
    if refresh or not rep or age > STALE_AFTER_S:
        _scan_in_background(srv, fetch=fetch, measure=measure)
    rep["scanning"] = _scanning.is_set()
    if rep["scanning"] and prog:
        rep["progress"] = prog
    rep["settings"] = settings()
    rep.setdefault("items", None)
    return rep


# ---------------------------------------------------------------- removing


def _after_remove(srv):
    """What else a removed folder leaves: its Claude trust entry, an editor
    window on it, and recently-closed rows that would offer a Reopen that can
    only fail."""

    def after(item: dict) -> None:
        path = item["path"]
        try:
            from backend.providers.claude import remove_trust_entry

            remove_trust_entry(path)
        except Exception:  # noqa: BLE001
            pass
        try:
            from backend.web.core.cursor_windows import _close_cursor_window

            _close_cursor_window(path)
        except Exception:  # noqa: BLE001
            pass
        try:
            # Its GitNexus registry entry points at nothing now.
            dl.prune_registry([path])
        except Exception:  # noqa: BLE001
            pass
        try:
            from backend.web.core import recently_closed as rc

            def _drop(entries: list):
                keep = [
                    e
                    for e in entries
                    if gc.norm(str(e.get("folder") or "")) != gc.norm(path)
                ]
                return keep if len(keep) != len(entries) else None

            rc.update(_drop, srv)
        except Exception:  # noqa: BLE001
            pass

    return after


def _tidy() -> int:
    """Remove the empty branch-slug folders removals leave under the root
    (``rmdir`` only, through ``core.removals``)."""
    try:
        from backend.web.core.workspaces import _prune_empty_worktree_dirs

        return _prune_empty_worktree_dirs()
    except Exception:  # noqa: BLE001
        return 0


def _refresh_one(item: dict, usage: gc.Usage, after_days: float) -> dict:
    """``item`` classified again from scratch (its git record re-read), for
    the moment right before a removal. Raises LookupError when it is gone."""
    if item.get("kind") in dl.LEDGER_KINDS:
        return dl.refresh_one(item, usage, after_days)
    path = item["path"]
    rec = None
    if item.get("kind") == gc.KIND_WORKTREE and item.get("repo"):
        from backend import gitutil

        for i, wt in enumerate(
            gitutil.worktree_list(item["repo"], timeout=gc.GIT_TIMEOUT) or ()
        ):
            if i and gc.norm(str(wt.get("path") or "")) == path:
                branch = str(wt.get("branch") or "")
                rec = gc._record(
                    path,
                    gc.KIND_WORKTREE,
                    item["repo"],
                    branch=(
                        branch[len("refs/heads/") :]
                        if branch.startswith("refs/heads/")
                        else branch
                    ),
                    head=str(wt.get("head") or ""),
                    detached=bool(wt.get("detached")),
                    locked=bool(wt.get("locked")),
                    prunable=bool(wt.get("prunable")) or not os.path.isdir(path),
                )
                break
        if rec is None:
            raise LookupError("git no longer lists it")
    else:
        rec = gc._record(
            path, item.get("kind") or gc.KIND_ORPHAN, item.get("repo") or ""
        )
    fresh = gc.classify(rec, usage, after_days=after_days, measure=False)
    for k in ("size_bytes", "free_bytes"):
        if fresh.get(k) is None:
            fresh[k] = item.get(k)
    return fresh


def _collect_ledger(srv, items: List[dict], cfg: dict, limit: int) -> dict:
    """Remove the safe agents' leftovers (each re-checked right before).
    ``{"removed", "skipped", "freed_bytes"}``."""
    removed: List[dict] = []
    skipped: List[dict] = []
    freed = 0
    for it in items:
        if len(removed) >= limit:
            break
        if not it.get("safe") or it.get("kind") not in dl.LEDGER_KINDS:
            continue
        try:
            fresh = dl.refresh_one(
                it, build_usage(srv, after_days=cfg["after_days"]), cfg["after_days"]
            )
            apply_dismissals([fresh])
        except Exception as exc:  # noqa: BLE001
            skipped.append(
                {"path": it["path"], "reason": "couldn't re-check: %s" % exc}
            )
            continue
        if not fresh.get("safe"):
            skipped.append(
                {
                    "path": it["path"],
                    "reason": "; ".join(fresh.get("kept") or []) or "no longer safe",
                }
            )
            continue
        err = dl.remove(fresh)
        if err:
            skipped.append({"path": it["path"], "reason": err})
            continue
        size = next(
            (
                v
                for v in (
                    fresh.get("free_bytes"),
                    it.get("free_bytes"),
                    it.get("size_bytes"),
                )
                if v is not None
            ),
            None,
        )
        removed.append(
            {
                "path": fresh["path"],
                "kind": fresh.get("kind"),
                "category": it.get("category") or fresh.get("kind"),
                "session": it.get("session") or "",
                "branch": "",
                "merged": "",
                "freed_bytes": size,
                "saved_ignored": "",
            }
        )
        freed += int(size or 0)
    return {"removed": removed, "skipped": skipped, "freed_bytes": freed}


@contextlib.contextmanager
def _asked(by: str, via: str):
    """Who asked, for the words of each folder put away meanwhile
    (``worktree_gc.HOLD_KIND``): the background pass, ``mindflock clean``
    (``via="cli"``) or Disk cleanup's buttons."""
    kind = "auto" if by == "auto" else ("clean_cli" if via == "cli" else "cleared")
    token = gc.HOLD_KIND.set(kind)
    try:
        yield
    finally:
        gc.HOLD_KIND.reset(token)


def collect_now(
    srv=None,
    *,
    limit: Optional[int] = None,
    log=None,
    by: str = "person",
    via: str = "app",
) -> dict:
    """Scan, then remove every safe item (each re-checked right before):
    worktrees and clones (:func:`worktree_gc.collect`), then the agents'
    leftovers (:mod:`disk_ledger`), then stale GitNexus registry entries.
    Every removal goes into the ledger's log (``by``: ``auto`` for the
    background pass, ``person`` for the button). Blocking. Returns
    :func:`worktree_gc.collect`'s result plus ``tidied`` and
    ``registry_pruned``. ``via``: ``cli`` for ``mindflock clean``."""
    with _remove_lock, _asked(by, via):
        cfg = settings()
        rep = scan(srv)
        usage = build_usage(srv, after_days=cfg["after_days"])
        cap = limit if limit is not None else 10**6
        by_path = {i["path"]: i for i in rep["items"]}

        def _recheck(it: dict) -> dict:
            fresh = _refresh_one(
                it, build_usage(srv, after_days=cfg["after_days"]), cfg["after_days"]
            )
            apply_dismissals([fresh])  # an ignored item is never collected
            return fresh

        items = [i for i in rep["items"] if i.get("kind") not in dl.LEDGER_KINDS]
        # A closed session's folder is put away by the tidy, never removed
        # here: its Recently closed row stays and Reopen brings it back. The
        # background pass leaves them to the tidy's own pass.
        closed = [i for i in items if i.get("closed")]
        items = [i for i in items if not i.get("closed")]
        offered: List[dict] = []
        if by == "auto":
            items, offered = _auto_only(srv, items)
        res = gc.collect(
            items,
            _recheck,
            usage=usage,
            limit=cap,
            after_remove=_after_remove(srv),
        )
        res["skipped"] += offered
        if by != "auto":
            _put_away_closed(
                srv,
                [i for i in closed if i.get("safe")],
                res,
                cap - len(res["removed"]),
            )
        for r in res["removed"]:
            src = by_path.get(r["path"]) or {}
            r.setdefault("category", src.get("category") or r.get("kind") or "")
            r.setdefault("session", src.get("session") or "")
        more = _collect_ledger(
            srv, rep["items"], cfg, max(0, cap - len(res["removed"]))
        )
        res["removed"] += more["removed"]
        res["skipped"] += more["skipped"]
        res["freed_bytes"] += more["freed_bytes"]
        try:
            res["registry_pruned"] = dl.prune_registry(
                [r["path"] for r in res["removed"]]
            )
        except Exception:  # noqa: BLE001
            res["registry_pruned"] = 0
        dl.log_removed(res["removed"], by)
        res["tidied"] = _tidy() if res["removed"] else 0
        st = _state()
        st["last_collect"] = {
            "at": time.time(),
            "removed": len(res["removed"]),
            "freed_bytes": res["freed_bytes"],
        }
        if res["removed"]:
            st["notified"] = False  # a new pile may be told about again
        _save_state(st)
        if log is not None and res["removed"]:
            log(
                "disk cleanup: removed %d (%s), deleted %d merged branches"
                % (
                    len(res["removed"]),
                    _human(res["freed_bytes"]),
                    len(res["branches_deleted"]),
                )
            )
        _drop_from_report([r["path"] for r in res["removed"]])
        return res


# ------------------------------------------------- closed sessions' folders
#
# A folder a Recently closed entry names has ONE judgement, the tidy's
# (finished_tidy.may_put_away): Left over's Folders list shows it, and so
# does this list, so the two never disagree about one folder. It is put
# away through the tidy too (its row stays, and Reopen brings it back),
# never removed here.


def _closed_codes() -> List[Tuple[str, str, str]]:
    """The tidy's reasons (``finished_tidy.K_*``) → this list's closed codes
    and states, as ``(prefix, code, state)``: a reason with details matches
    on its words before the first ``%``."""
    from backend.web.core import finished_tidy as ft

    table = (
        (ft.K_IN_USE, gc.B_IN_USE, gc.IN_USE),
        (ft.K_NOT_OURS, gc.B_NOT_OURS, gc.NOT_OURS),
        (ft.K_LOCKED, gc.B_LOCKED, gc.HOLDS_WORK),
        (ft.K_UNCOMMITTED, gc.B_UNCOMMITTED, gc.HOLDS_WORK),
        (ft.K_UNTRACKED, gc.B_UNTRACKED, gc.HOLDS_WORK),
        (ft.K_STATUS, gc.B_STATUS_UNREADABLE, gc.UNKNOWN),
        (ft.K_DETACHED, gc.B_UNPUSHED, gc.HOLDS_WORK),
        (ft.K_LOOSE, gc.B_UNPUSHED, gc.HOLDS_WORK),
        (ft.K_NESTED, gc.B_NESTED, gc.HOLDS_WORK),
        (ft.K_IGNORED, gc.B_IGNORED_FILES, gc.HOLDS_WORK),
        (ft.K_IGNORED_BIG, gc.B_IGNORED_FILES, gc.HOLDS_WORK),
        (ft.K_IGNORED_UNREAD, gc.B_IGNORED_FILES, gc.HOLDS_WORK),
        (ft.K_IGNORED_MOVED, gc.B_IGNORED_FILES, gc.HOLDS_WORK),
        (ft.K_MISSING, gc.B_MISSING, gc.MISSING),
    )
    return [(text.split("%", 1)[0], code, state) for text, code, state in table]


def _closed_by_folder(srv) -> Dict[str, dict]:
    """Each folder a Recently closed entry names (not deleted, not put away
    yet) → its most recent entry."""
    from backend.web.core import finished_tidy as ft

    out: Dict[str, dict] = {}
    for e in _closed_entries(srv):
        if not isinstance(e, dict) or e.get("wiped") or ft.tidied(e):
            continue
        f = ft.folder_of(e)
        if not f:
            continue
        key = gc.norm(f)
        if key not in out or ft.closed_ts(e) > ft.closed_ts(out[key]):
            out[key] = e
    return out


def closed_verdict(item: dict, entry: dict, verdict: dict) -> None:
    """Write the tidy's judgement (``verdict``: finished_tidy.may_put_away)
    onto the list's ``item``, in its own fields and closed codes."""
    from backend.web.core import finished_tidy_driver as ftd

    item["closed"] = {
        "id": str(entry.get("id") or ""),
        "title": str(entry.get("title") or ""),
    }
    if verdict.get("ok"):
        item.update(
            in_use="",
            kept=[],
            blockers=[],
            safe=True,
            state=gc.SAFE,
            safe_reason=ftd.safe_line(verdict),
            reasons=[gc.R_CLEAN],
        )
        return
    why = str(verdict.get("why") or "it stays")
    if verdict.get("wait"):
        code, state = gc.B_RECENT, gc.RECENT
    else:
        code, state = next(
            ((c, st) for pre, c, st in _closed_codes() if why.startswith(pre)),
            (gc.B_UNKNOWN, gc.UNKNOWN),
        )
    item.update(
        in_use=why if code == gc.B_IN_USE else "",
        kept=[why],
        blockers=[code],
        safe=False,
        state=state,
        safe_reason="",
        reasons=[],
    )


def judge_closed(srv, items: List[dict], *, now: Optional[float] = None) -> None:
    """Give every worktree or clone a Recently closed entry names the tidy's
    one judgement (:func:`closed_verdict`). Never raises: an item it can't
    judge keeps this list's own."""
    try:
        named = _closed_by_folder(srv)
        todo = [
            it
            for it in items
            if it.get("kind") in (gc.KIND_WORKTREE, gc.KIND_CLONE)
            and gc.norm(str(it.get("path") or "")) in named
        ]
        if not todo:
            return
        from backend.web.core import finished_tidy as ft
        from backend.web.core import finished_tidy_driver as ftd

        usage = ftd._usage(srv)
        for it in todo:
            e = named[gc.norm(str(it["path"]))]
            closed_verdict(it, e, ft.may_put_away(e, usage, now=now))
    except Exception:  # noqa: BLE001
        pass


def _put_away_closed(srv, items: List[dict], res: dict, cap: int) -> None:
    """Clean up's closed folders: each through the tidy's own door
    (finished_tidy_driver.remove_ready, judged again now), added to
    ``res`` as collect reports them."""
    if cap <= 0 or not items:
        return
    from backend.web.core import finished_tidy_driver as ftd

    by_id = {str(i["closed"]["id"]): i for i in items[:cap]}
    out = ftd.remove_ready(srv, list(by_id))
    for r in out.get("removed") or []:
        it = by_id.get(str(r.get("id") or "")) or {}
        res["removed"].append(
            {
                "path": it.get("path") or "",
                "kind": it.get("kind"),
                "branch": it.get("branch") or "",
                "merged": it.get("merged") or "",
                "freed_bytes": int(r.get("bytes") or 0),
                "saved_ignored": "",
                "category": it.get("category") or it.get("kind") or "",
                "session": it.get("session") or r.get("title") or "",
            }
        )
        res["freed_bytes"] += int(r.get("bytes") or 0)
    for i, why in (out.get("kept") or {}).items():
        it = by_id.get(str(i)) or {}
        res["skipped"].append({"path": it.get("path") or "", "reason": why})


def _put_away_one(srv, item: dict, via: str) -> dict:
    """A person's Remove of a closed session's folder: the person's Put away
    (kept_work.put_away: the folder moves whole to Left over, its work as
    it is; its row stays and Reopen brings it back)."""
    from backend.web.core import kept_work as kw

    with _remove_lock, _asked("person", via):
        r = kw.put_away(str(item["closed"]["id"]), srv)
        if r.get("ok"):
            dl.log_removed(
                [
                    {
                        "path": item["path"],
                        "kind": item.get("kind"),
                        "category": item.get("category") or "",
                        "session": item.get("session") or "",
                        "freed_bytes": int(r.get("bytes") or 0),
                    }
                ],
                "person",
            )
            _drop_from_report([item["path"]])
            st = _state()
            st["notified"] = False
            _save_state(st)
        out = {"ok": bool(r.get("ok")), "held": bool(r.get("ok"))}
        if not r.get("ok"):
            out["error"] = r.get("error") or "It was kept."
        out["item"] = {
            k: item.get(k)
            for k in ("id", "path", "name", "kind", "branch", "kept", "safe", "state")
        }
        return out


#: Why the background pass leaves a session's folder that no closed entry
#: names: the list offers it, a person decides.
K_OFFER_ONLY = (
    "no closed session names this folder (a session that crashed, or a folder "
    "renamed by hand): it is offered in the list, never removed by itself"
)


def _closed_folders(srv) -> set:
    out = set()
    for e in _closed_entries(srv):
        if not isinstance(e, dict):
            continue
        data = e.get("data") if isinstance(e.get("data"), dict) else {}
        wt = data.get("worktree") if isinstance(data.get("worktree"), dict) else {}
        for p in (e.get("folder"), wt.get("worktree_path")):
            if p:
                out.add(gc.norm(str(p)))
    return out


def _auto_only(srv, items: List[dict]) -> Tuple[List[dict], List[dict]]:
    """``(what the background pass may remove, what it only offers)``: a
    session's worktree or clone goes by itself only when a Recently closed
    entry names its folder. One a crashed session left with no entry, or a
    folder renamed by hand, is listed (Disk cleanup offers it) and never
    removed automatically. An agent's own worktree keeps its rules."""
    named = _closed_folders(srv)
    keep: List[dict] = []
    offered: List[dict] = []
    for it in items:
        if (
            it.get("safe")
            and it.get("kind") in (gc.KIND_WORKTREE, gc.KIND_CLONE)
            and not it.get("agent")
            and gc.norm(str(it.get("path") or "")) not in named
        ):
            offered.append({"path": it["path"], "reason": K_OFFER_ONLY})
            continue
        keep.append(it)
    return keep, offered


def _find_item(item_id: str) -> Optional[dict]:
    with _lock:
        items = list(_report.get("items") or [])
    return next((i for i in items if i.get("id") == item_id), None)


def inspect_item(srv, item_id: str) -> dict:
    """A look inside the item ``item_id`` of the last report — a folder
    whose files can't be checked (:func:`worktree_gc.inspect_unchecked`),
    classified again first. Reads only; on request, never in a scan.
    ``{"ok": True, "item", "facts"}``, or ``{"ok": False, "missing"?,
    "error"}``."""
    item = _find_item(item_id)
    if item is None:
        return {
            "ok": False,
            "missing": True,
            "error": "Not in the current list; refresh it.",
        }
    cfg = settings()
    usage = build_usage(srv, after_days=cfg["after_days"])
    try:
        fresh = _refresh_one(item, usage, cfg["after_days"])
    except LookupError as exc:
        return {"ok": False, "missing": True, "error": "It is gone (%s)." % exc}
    if not os.path.isdir(fresh["path"]):
        _drop_from_report([fresh["path"]])
        return {"ok": False, "missing": True, "error": "Its folder is already gone."}
    if fresh.get("kind") != gc.KIND_ORPHAN:
        return {
            "ok": False,
            "error": "Its files can be checked; its reasons in the list say what it holds.",
        }
    facts = gc.inspect_unchecked(fresh, usage=usage)
    return {
        "ok": True,
        "item": {
            k: fresh.get(k)
            for k in ("id", "path", "name", "kind", "state", "kept", "unchecked_why")
        },
        "facts": facts,
    }


def remove_item(
    srv,
    item_id: str,
    *,
    confirm: bool,
    even_unchecked: bool = False,
    via: str = "app",
) -> dict:
    """Remove the item ``item_id`` of the last report on a person's request
    (see :func:`worktree_gc.remove_one`; ``even_unchecked``: delete a
    folder whose files can't be checked, for good). 404-ish ``{"ok":
    False, "missing": True}`` when the id isn't in the last report."""
    item = _find_item(item_id)
    if item is None:
        return {
            "ok": False,
            "missing": True,
            "error": "Not in the current list; refresh it.",
        }
    if item.get("closed"):
        return _put_away_one(srv, item, via)
    with _remove_lock, _asked("person", via):
        cfg = settings()
        usage = build_usage(srv, after_days=cfg["after_days"])
        try:
            fresh = _refresh_one(item, usage, cfg["after_days"])
        except LookupError as exc:
            _drop_from_report([item["path"]])
            return {
                "ok": False,
                "missing": True,
                "error": "It is already gone (%s)." % exc,
            }
        if fresh.get("kind") in dl.LEDGER_KINDS:
            res = _remove_ledger_item(fresh, confirm=confirm)
        else:
            res = gc.remove_one(
                fresh,
                confirmed=confirm,
                even_unchecked=even_unchecked,
                usage=usage,
                after_remove=_after_remove(srv),
            )
        if res.get("ok"):
            dl.log_removed(
                [
                    {
                        "path": fresh["path"],
                        "kind": fresh.get("kind"),
                        "category": item.get("category") or "",
                        "session": item.get("session") or "",
                        "freed_bytes": (
                            fresh.get("free_bytes")
                            if fresh.get("free_bytes") is not None
                            else item.get("free_bytes")
                        ),
                    }
                ],
                "person",
            )
            _tidy()
            _drop_from_report([fresh["path"]])
            st = _state()
            st["notified"] = False
            _save_state(st)
        res["item"] = {
            k: fresh.get(k)
            for k in ("id", "path", "name", "kind", "branch", "kept", "safe", "state")
        }
        return res


#: What may keep an agents' leftover that a person can still overrule: it is
#: recent, or they ignored it. Anything else (in use, work in a checkout
#: inside it, couldn't check) is never deleted, not even on request.
_LEDGER_OVERRULABLE = {gc.B_RECENT, gc.B_DISMISSED}


def _remove_ledger_item(fresh: dict, *, confirm: bool) -> dict:
    if fresh.get("in_use"):
        return {"ok": False, "error": "It is in use: %s." % fresh["in_use"]}
    hard = [
        k
        for k, b in zip(fresh.get("kept") or [], fresh.get("blockers") or [])
        if b not in _LEDGER_OVERRULABLE
    ]
    if hard:
        return {
            "ok": False,
            "error": "It holds work, so it is never deleted: %s. Move the work out first."
            % "; ".join(hard),
        }
    if not fresh.get("safe") and not confirm:
        return {
            "ok": False,
            "needs_confirm": True,
            "error": "It was changed recently: %s."
            % "; ".join(fresh.get("kept") or []),
        }
    err = dl.remove(fresh)
    if err:
        return {"ok": False, "error": err}
    return {"ok": True, "branch_deleted": ""}


def _drop_from_report(paths) -> None:
    gone = {gc.norm(p) for p in paths}
    if not gone:
        return
    with _lock:
        items = _report.get("items")
        if isinstance(items, list):
            _report["items"] = [
                i for i in items if gc.norm(i.get("path") or "") not in gone
            ]
            # The headline again from what the size walks recorded, without
            # what went: still every file once (never a per-item sum).
            _report["summary"] = gc.summarize(_report["items"])
            # The breakdown without them, and the log with them.
            _report["ledger"] = _ledger_view(_report["items"])


def _human(n) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024
    return "%d B" % n


def notice_text(count: int, nbytes: int) -> str:
    return (
        "%d leftover%s (%s) can go safely to Left over: worktrees merged or "
        "pushed and agents' temp folders, nothing uncommitted, unused for a "
        "while. Nothing is deleted: the space comes back when you move them to "
        "the Trash and empty it. Settings → Disk cleanup."
        % (count, "" if count == 1 else "s", _human(nbytes))
    )


def maybe_notify(srv, rep: dict) -> bool:
    """``ask`` mode: emit ONE ``system.cleanup_available`` the first time the
    safe set is worth reclaiming; again only after a collection and a new
    pile. Returns whether it emitted."""
    s = rep.get("summary") or {}
    count, nbytes = int(s.get("safe_count") or 0), int(s.get("safe_bytes") or 0)
    if count == 0 or (nbytes < NOTICE_BYTES and count < NOTICE_COUNT):
        return False
    st = _state()
    if st.get("notified"):
        return False
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(
            "system.cleanup_available",
            new=str(count),
            data={
                "count": count,
                "bytes": nbytes,
                "detail": notice_text(count, nbytes),
            },
        )
    except Exception:  # noqa: BLE001
        return False
    st["notified"] = True
    st["notified_at"] = time.time()
    _save_state(st)
    return True


def general_live_paths(
    srv, after_days: float, now: Optional[float] = None
) -> List[str]:
    """Every folder a General folder must be kept for: each session of THIS
    server (any status — paused, sleeping and still-starting ones included),
    each session in ``state.json`` (every server's), and each session closed
    within ``after_days`` (Recently closed can reopen it). Path and worktree
    path both, so a folder is kept whichever one names it."""
    now = time.time() if now is None else now
    paths: List[str] = []
    if srv is not None:
        try:
            insts = list(srv.ENGINE.instances.values())
        except Exception:  # noqa: BLE001
            insts = []
        for inst in insts:
            paths.append(str(getattr(inst, "Path", "") or ""))
            try:
                paths.append(str(inst.GetWorktreePath() or ""))
            except Exception:  # noqa: BLE001
                pass
    for d in _disk_instances():
        wt = d.get("worktree") if isinstance(d.get("worktree"), dict) else {}
        paths.append(str(d.get("path") or ""))
        paths.append(str(wt.get("worktree_path") or ""))
    for e in _closed_entries(srv):
        if not isinstance(e, dict):
            continue
        closed = _iso(e.get("closed_at"))
        if closed and now - closed > after_days * 86400.0:
            continue
        data = e.get("data") if isinstance(e.get("data"), dict) else {}
        paths.append(str(e.get("folder") or ""))
        paths.append(str(data.get("path") or ""))
    return [p for p in paths if p]


def sweep_general(srv, after_days: float, *, dry_run: bool = False) -> List[str]:
    """Remove the EMPTY General session folders
    (``~/.mindflock/general/<session>``) no live or recently closed session
    uses and nobody touched for ``after_days``: ``rmdir`` only, through
    ``core.removals``. A General folder with anything in it is the person's:
    no git can say what it holds, so it is never removed by itself. Never
    raises; [] on any trouble."""
    try:
        from backend.session import general as _general

        return _general.SweepGeneralFolders(
            general_live_paths(srv, after_days),
            grace_seconds=after_days * 86400.0,
            dry_run=dry_run,
        )
    except Exception:  # noqa: BLE001
        return []


def pass_once(srv) -> dict:
    """One background pass per :func:`settings`. Never raises. ``auto`` also
    sweeps the General folders no session uses any more (:func:`sweep_general`);
    ``ask`` leaves them — whatever the agent saved there is the person's."""
    try:
        cfg = settings()
        if cfg["mode"] == "off":
            return {"mode": "off"}
        log = getattr(getattr(srv, "log", None), "InfoLog", None)
        printf = (lambda m: log.Printf("%s", m)) if log is not None else None
        if cfg["mode"] == "auto":
            res = collect_now(srv, limit=gc.MAX_PER_PASS, log=printf, by="auto")
            general = sweep_general(srv, float(cfg["after_days"]))
            if general and printf is not None:
                printf("removed %d unused General folder(s)" % len(general))
            return {
                "mode": "auto",
                "removed": len(res["removed"]),
                "general_removed": len(general),
            }
        rep = scan(srv)
        return {"mode": "ask", "notified": maybe_notify(srv, rep)}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


async def run_loop(srv, first_delay: float = FIRST_DELAY_S) -> None:
    """:func:`pass_once` after ``first_delay`` and then every
    :data:`INTERVAL_S`, on the ticks' own pool (``srv._in_bg_pool``)."""
    dl.subscribe(srv)
    _next_pass_at[0] = time.time() + first_delay
    await asyncio.sleep(first_delay)
    while True:
        try:
            await srv._in_bg_pool(pass_once, srv)
        except Exception:  # noqa: BLE001 — the pass must never die
            pass
        _next_pass_at[0] = time.time() + INTERVAL_S
        await asyncio.sleep(INTERVAL_S)
