"""Left over: the finished sub-sessions auto-close keeps, and the safe way to
clear each one.

The auto-close sweep (:mod:`core.auto_close`) closes a finished worker only
when nothing can be lost — and keeps it for good reasons: commits nobody
merged, uncommitted files, a background job still alive, a report followed
by more work. Those rules are right, but when a person stops for the day
they left a pile — on 2026-12-11, workers of a parent idle for hours held by
"unmerged commits", "uncommitted changes", "background jobs running", "given
more since its report", and ticket sessions asleep long after their PR
merged — with no single view of what is left and why, and only one-at-a-time
closing. This module is that view: the same verdicts
(:func:`auto_close.judge`), read as "what is left over, and what is safe".

**A leftover** is a sub-session (agent-spawned, under a parent or orphaned
by one — the sweep's own rule 1) that is **finished** and that auto-close
**keeps**:

* finished = it reported done/failed and has been quiet since for the
  auto-close grace window, or — no report, or given more since its report —
  it has been quiet (idle or asleep) for :data:`IDLE_THRESHOLD_S`;
* and its parent is not working: idle, asleep, or gone. A parent mid-turn
  may be about to merge or message it. When the parent itself asks (the MCP
  ``kill_session(mode="tidy")``: "my work is done"), that and the long
  threshold are waived — quiet is enough.

A session that is busy, asking, blocked on someone, queued, mailed, on a
route or a team run, kept open, a favourite, or about to close by itself
anyway is never listed.

**Kinds and their safe action** (:data:`KINDS`):

======================  ==========================  ======================
kind                    when                         action
======================  ==========================  ======================
``finished``            nothing to lose (no commits, ``close``
                        merged, PR merged/closed,
                        pushed/PR open)
``ticket_done``         an intake session whose PR  ``close``
                        merged or was closed
``unmerged``            commits in no base and on   ``close_keep_branch``
                        no remote
``pushed_orphan``       pushed, but its parent is    ``close_keep_branch``
                        gone (nobody carries the PR)
``dirty``               uncommitted changes          ``open`` (never closed
                                                     from here)
``job``                 a background job still       ``open``
                        alive (shown with its age)
======================  ==========================  ======================

``close`` and ``close_keep_branch`` both close the session the way the
person's own ✕ does (``session_end.end_session(wipe=False)``): the agent
stops, the worktree and branch stay on disk, Recently closed can reopen it.
``close_keep_branch`` is only ever closed when asked by name (a ticked row,
``keep_branch=true``): its commits exist nowhere but that branch.

:func:`close` re-judges every title at close time and refuses anything no
longer safe, saying why; nothing with uncommitted changes is ever closed.

**Claude Code's own leftovers.** Sessions an agent starts through the
MindFlock MCP (``spawn_session`` / ``spawn_ticket_session``) are ordinary
``Spawned`` sub-sessions: they are what this lists. Claude Code's in-process
subagents (the Agent tool) are not sessions; their worktrees
(``<repo>/.claude/worktrees/<n>``, from ``isolation: "worktree"`` /
EnterWorktree) are not either — the worktree inventory
(:mod:`core.worktree_gc`) lists them as not MindFlock's and never removes
them by itself. Background shells a Claude session left running are its
``background`` jobs: the ``job`` kind here.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Dict, Iterable, List, Mapping, Optional, Tuple

from backend.web.core import auto_close as ac

__all__ = [
    "IDLE_THRESHOLD_S",
    "KINDS",
    "SAFE_ACTIONS",
    "classify",
    "scan",
    "close",
]

#: Quiet this long (idle or asleep) with no fresh report, and a worker whose
#: parent is idle or gone is left over.
IDLE_THRESHOLD_S = 2 * 3600.0
#: ``GET /api/leftovers`` answers from a scan at most this old (it judges
#: every sub-session and asks git about the finished ones).
CACHE_S = 20.0

# Kinds.
K_FINISHED = "finished"
K_TICKET = "ticket_done"
K_UNMERGED = "unmerged"
K_PUSHED_ORPHAN = "pushed_orphan"
K_DIRTY = "dirty"
K_JOB = "job"
KINDS = (K_FINISHED, K_TICKET, K_UNMERGED, K_PUSHED_ORPHAN, K_DIRTY, K_JOB)

# Actions.
A_CLOSE = "close"
A_KEEP_BRANCH = "close_keep_branch"
A_OPEN = "open"
SAFE_ACTIONS = (A_CLOSE, A_KEEP_BRANCH)

_ACTION = {
    K_FINISHED: A_CLOSE,
    K_TICKET: A_CLOSE,
    K_UNMERGED: A_KEEP_BRANCH,
    K_PUSHED_ORPHAN: A_KEEP_BRANCH,
    K_DIRTY: A_OPEN,
    K_JOB: A_OPEN,
}

#: How a finished worker's work was accounted for, in plain words.
_HOW = {
    ac.W_NO_COMMITS: "it made no commits",
    ac.W_MERGED: "its commits are merged into its parent",
    ac.W_MERGED_HOME: "its commits are merged",
    ac.W_PR_MERGED: "its PR merged",
    ac.W_PR_CLOSED: "its PR was closed",
    ac.W_PUSHED: "its branch is pushed",
    ac.W_PR_OPEN: "its PR is open",
}

#: Judge reasons that are a leftover's own (the rest mean "still in play" or
#: "not a sub-session").
_HELD = frozenset(
    {
        ac.R_UNMERGED,
        ac.R_DIRTY,
        ac.R_BACKGROUND,
        ac.R_NEW_WORK,
        ac.R_NO_REPORT,
        ac.R_ORPHAN_PUSHED,
    }
)
#: Verdicts that mean "finished and accounted for; it closes by itself".
_SELF_CLOSING = frozenset({ac.R_GRACE, ac.R_PARENT_BUSY})

_LOCK = threading.Lock()
_CACHE: Dict[str, object] = {"at": 0.0, "items": None}


def _server():
    from backend.web import server

    return server


def _report(row: Mapping, orphan: Optional[Mapping]) -> Optional[Mapping]:
    rep = row.get("last_report")
    if not isinstance(rep, Mapping) and orphan:
        rep = orphan.get("report")
    return rep if isinstance(rep, Mapping) else None


def _quiet_since(row: Mapping, rep: Optional[Mapping]) -> float:
    """When it went quiet: asleep since, else its last turn's end; never
    before its report."""
    sleeping = row.get("sleeping")
    since = 0.0
    if isinstance(sleeping, Mapping):
        since = float(sleeping.get("since") or 0.0)
    if since <= 0:
        since = float(row.get("activity_since") or 0.0)
    rep_ts = float((rep or {}).get("ts") or 0.0)
    return max(since, rep_ts)


def _parent_state(srv, parent: str) -> str:
    """``"gone"`` | ``"busy"`` | ``"idle"`` for a worker's parent."""
    if not parent or parent not in srv.ENGINE.instances:
        return "gone"
    return "busy" if ac._parent_busy(srv, parent) else "idle"


def _commits(inst, srv, parent: str, orphan) -> int:
    """How many of its commits are not merged (at most 99), 0 unknown."""
    g = ac._git()
    try:
        wt = inst.GetWorktreePath() or ""
    except Exception:  # noqa: BLE001
        return 0
    base = ac._base_sha(inst) or ac._parent_ref(srv, parent, orphan, wt) or ""
    if not base or not wt:
        return 0
    got = g.commits_between(wt, base, "HEAD", limit=99)
    return len(got or [])


def _jobs(row: Mapping, now: float) -> List[dict]:
    out = []
    for j in row.get("background") or []:
        if not isinstance(j, Mapping):
            continue
        started = float(j.get("started") or 0.0)
        out.append(
            {
                "id": str(j.get("id") or ""),
                "command": str(j.get("command") or "").strip()[:200],
                "state": str(j.get("state") or ""),
                "reason": str(j.get("reason") or ""),
                "age_s": round(max(0.0, now - started), 1) if started else None,
            }
        )
    return out


def _reason(kind: str, item: Mapping, how: str = "") -> str:
    branch = item.get("branch") or "its branch"
    if kind == K_FINISHED:
        return "Finished, nothing to lose: %s." % _HOW.get(
            how, "its work is accounted for"
        )
    if kind == K_TICKET:
        return "Ticket session: %s." % _HOW.get(how, "its PR is merged or closed")
    if kind == K_UNMERGED:
        n = int(item.get("commits") or 0)
        what = (
            "%d commit%s" % (n, "" if n == 1 else "s") if n else "Commits"
        ) + " on %s not merged anywhere." % branch
        return (
            what + " Closing keeps the branch in git (%s); reopen it from "
            "Recently closed." % (item.get("repo") or "its repository")
        )
    if kind == K_PUSHED_ORPHAN:
        return (
            "Pushed (%s), but the session that started it is gone, so nobody "
            "carries its PR. Closing keeps the branch." % branch
        )
    if kind == K_DIRTY:
        return (
            "Uncommitted changes in its folder. Open it to commit or discard "
            "them; it is never closed from here."
        )
    if kind == K_JOB:
        jobs = item.get("jobs") or []
        if jobs:
            j = jobs[0]
            cmd = (j.get("command") or "").splitlines()[:1]
            more = " (+%d more)" % (len(jobs) - 1) if len(jobs) > 1 else ""
            return "A background job is still alive%s: %s%s" % (
                (" (%s)" % j["state"]) if j.get("state") else "",
                (cmd[0] if cmd else "a job")[:80],
                more,
            )
        return "A background job is still alive."
    return ""


def classify(
    srv,
    inst,
    title: str,
    row: Optional[Mapping],
    now: float,
    grace_s: float,
    *,
    disk=None,
    store: Optional[Mapping] = None,
    parent_done: bool = False,
    threshold_s: float = IDLE_THRESHOLD_S,
) -> Optional[dict]:
    """The leftover ``title`` is, or None. ``parent_done``: its parent says
    its work is over (the MCP tidy) — quiet is enough, no long threshold
    and its parent may be mid-turn. Blocking (git): off the event loop."""
    row = row or {}
    store = store if store is not None else ac._load()
    created = ac._created(inst)
    verdict, why, _at = ac.judge(
        srv, inst, title, row, now, grace_s, disk=disk, store=store
    )
    orphan = store.get("orphans", {}).get(title)
    if orphan is not None and not ac._same(ac._num(orphan.get("created_at")), created):
        orphan = None
    stored = str(getattr(inst, "Parent", "") or "")
    parent = stored if stored != title else ""
    if not parent and orphan:
        parent = str(orphan.get("parent") or "")
    from backend.web.core import pending as _pending

    intake = bool(_pending.session_kind(title, str(getattr(inst, "Branch", "") or "")))
    how = ""
    if verdict == ac.CLOSE or (
        verdict == ac.WAIT and parent_done and why in _SELF_CLOSING
    ):
        # Finished and accounted for. The sweep closes it within a minute —
        # unless the sweep is off; the parent asking closes it now.
        if verdict == ac.CLOSE and ac.enabled() and not parent_done:
            return None
        if verdict == ac.CLOSE:
            how = why
        kind = K_TICKET if intake else K_FINISHED
    elif verdict in (ac.KEEP, ac.ORPHAN) and why in _HELD:
        kind = ""
        if why in (ac.R_NEW_WORK, ac.R_NO_REPORT):
            # The report rules held it before the rest was asked: ask now.
            quiet = ac.quiet_reason(srv, inst, title, row)
            if quiet == ac.R_BACKGROUND:
                kind = K_JOB
            elif quiet:
                return None
            elif intake:
                ok, how = ac.intake_finished(srv, inst, row)
                kind = (
                    K_TICKET
                    if ok
                    else {ac.R_DIRTY: K_DIRTY, ac.R_UNMERGED: K_UNMERGED}.get(how, "")
                )
                if not kind:
                    return None  # its PR is not merged or closed: still in play
            else:
                ok, how = ac.work_accounted(srv, inst, title, row, stored, orphan)
                if ok:
                    adrift = orphan is not None and stored not in srv.ENGINE.instances
                    kind = (
                        K_PUSHED_ORPHAN
                        if (how in ac._HANDED_OFF and adrift)
                        else K_FINISHED
                    )
                elif how == ac.R_DIRTY:
                    kind = K_DIRTY
                elif how == ac.R_UNMERGED:
                    kind = K_UNMERGED
                else:
                    return None  # can't be inspected: not ours to say
        else:
            kind = {
                ac.R_UNMERGED: K_UNMERGED,
                ac.R_DIRTY: K_DIRTY,
                ac.R_BACKGROUND: K_JOB,
                ac.R_ORPHAN_PUSHED: K_PUSHED_ORPHAN,
            }[why]
    else:
        return None
    if intake and kind == K_JOB:
        # A ticket session is over only when its PR is.
        if ac.intake_finished(srv, inst, row)[1] == ac.R_INTAKE:
            return None

    # --- finished, and its parent done with it ---------------------------- #
    rep = _report(row, orphan)
    reported = (
        rep is not None
        and str(rep.get("status") or "") in ("done", "failed")
        and why != ac.R_NEW_WORK
    )
    quiet_at = _quiet_since(row, rep)
    if quiet_at <= 0:
        return None  # never read idle: not "left over for ages"
    pstate = _parent_state(srv, parent)
    if not parent_done:
        if pstate == "busy":
            return None
        need = grace_s if (reported or (intake and kind == K_TICKET)) else threshold_s
        if now - quiet_at < need:
            return None

    try:
        wt = inst.GetWorktreePath() or ""
    except Exception:  # noqa: BLE001
        wt = ""
    g = ac._git()
    item = {
        "title": title,
        "parent": parent,
        "parent_gone": pstate == "gone",
        "kind": kind,
        "action": _ACTION[kind],
        "safe": _ACTION[kind] == A_CLOSE,
        "intake": intake,
        "branch": str(row.get("branch") or getattr(inst, "Branch", "") or ""),
        "folder": wt,
        "repo": (g.canonical_repo_root(wt) if wt and os.path.isdir(wt) else "") or "",
        "since": quiet_at,
        "age_s": round(max(0.0, now - quiet_at), 1),
        "asleep": bool(row.get("sleeping")),
        "report": (
            {
                "status": str(rep.get("status") or ""),
                "summary": str(rep.get("summary") or "")[:300],
            }
            if rep
            else None
        ),
        "held_by": why,
        "commits": 0,
        "jobs": [],
    }
    if kind == K_UNMERGED:
        item["commits"] = _commits(inst, srv, stored, orphan)
    if kind == K_JOB:
        item["jobs"] = _jobs(row, now)
    item["reason"] = _reason(kind, item, how)
    return item


def _world(srv):
    from backend.web.core import engine as _engine
    from backend.web.core import events as _events

    rows = [r for r in _events.sessions_snapshot() if isinstance(r, dict)]
    by_title = {r.get("title"): r for r in rows if not r.get("device")}
    with srv.ENGINE.lock:
        items = list(srv.ENGINE.instances.items())
    return _engine.disk_view(), by_title, items


def scan(
    srv=None,
    now: Optional[float] = None,
    *,
    titles: Optional[Iterable[str]] = None,
    parent_done: bool = False,
    fresh: bool = False,
) -> List[dict]:
    """Every leftover now, oldest first (``titles`` limits the look). The
    full list is cached :data:`CACHE_S` unless ``fresh``. Never raises."""
    if srv is None:
        srv = _server()
    whole = titles is None and not parent_done
    if whole and not fresh:
        with _LOCK:
            at, cached = _CACHE["at"], _CACHE["items"]
        if cached is not None and time.monotonic() - float(at) < CACHE_S:
            return [dict(i) for i in cached]  # type: ignore[union-attr]
    if now is None:
        now = time.time()
    out: List[dict] = []
    try:
        disk, by_title, items = _world(srv)
        store = ac._load()
        grace_s = ac.grace_seconds()
        want = set(titles) if titles is not None else None
        for title, inst in items:
            if want is not None and title not in want:
                continue
            row = by_title.get(title)
            if row is None:
                continue
            try:
                item = classify(
                    srv,
                    inst,
                    title,
                    row,
                    now,
                    grace_s,
                    disk=disk,
                    store=store,
                    parent_done=parent_done,
                )
            except Exception:  # noqa: BLE001 — one bad session can't stop the scan
                continue
            if item is not None:
                out.append(item)
    except Exception as err:  # noqa: BLE001
        ac._info("leftovers: scan failed (%s)", err)
        return out
    out.sort(key=lambda i: (i["parent"], i["since"]))
    if whole:
        with _LOCK:
            _CACHE["at"], _CACHE["items"] = time.monotonic(), [dict(i) for i in out]
    return out


def forget_cache() -> None:
    with _LOCK:
        _CACHE["at"], _CACHE["items"] = 0.0, None


def descendants(instances: Mapping, title: str) -> List[str]:
    """Every live session under ``title`` (children, their children, …)."""
    out: List[str] = []
    seen = {title}
    todo = [title]
    while todo:
        cur = todo.pop()
        for t, inst in list(instances.items()):
            if t in seen:
                continue
            if str(getattr(inst, "Parent", "") or "") == cur:
                seen.add(t)
                out.append(t)
                todo.append(t)
    return sorted(out)


def _end(srv, title: str) -> Tuple[Optional[str], str]:
    """Close ``title`` the way the person's ✕ does → ``(Recently closed
    entry id or "", "")`` or ``(None, error)``."""
    from backend.web.core import session_end as _session_end

    try:
        _session_end.end_session(srv.ENGINE, title, wipe=False, pressed=True)
    except Exception as err:  # noqa: BLE001
        return None, str(err) or err.__class__.__name__
    try:
        for e in srv._load_recently_closed():
            if isinstance(e, dict) and e.get("title") == title:
                return str(e.get("id") or ""), ""
    except Exception:  # noqa: BLE001
        pass
    return "", ""


def close(
    titles: Optional[Iterable[str]] = None,
    *,
    srv=None,
    parent: str = "",
    keep_branch: bool = False,
    now: Optional[float] = None,
    by: str = "you",
) -> dict:
    """Close leftovers, re-judged now.

    ``titles``: exactly these (the Tidy window: a ticked row is consent, so
    a ``close_keep_branch`` one closes too). ``parent``: every leftover
    under that session (the MCP tidy: its parent's work is done), the
    ``close_keep_branch`` ones only with ``keep_branch``. A title that is no
    longer left over, or whose action is ``open``, is refused with the
    reason. Blocking. → ``{"closed": [{title, id, kind}], "refused": {title:
    why}, "left": [items not closed]}``."""
    if srv is None:
        srv = _server()
    if now is None:
        now = time.time()
    closed: List[dict] = []
    refused: Dict[str, str] = {}
    left: List[dict] = []
    if parent:
        want = descendants(srv.ENGINE.instances, parent)
        items = scan(srv, now, titles=want, parent_done=True, fresh=True)
        found = {i["title"]: i for i in items}
        asked = [i["title"] for i in items]
    else:
        asked = [str(t) for t in (titles or []) if t]
        items = scan(srv, now, titles=asked, fresh=True)
        found = {i["title"]: i for i in items}
    for title in asked:
        item = found.get(title)
        inst = srv.ENGINE.instances.get(title)
        if inst is None:
            refused[title] = "not open any more"
            continue
        if item is None:
            refused[title] = (
                "no longer left over (it is working, asked something, or was given more)"
            )
            continue
        if item["action"] not in SAFE_ACTIONS:
            if not parent:
                refused[title] = item["reason"]
            left.append(item)
            continue
        if item["action"] == A_KEEP_BRANCH and parent and not keep_branch:
            left.append(item)
            continue
        row = {"sleeping": item["asleep"]}
        stale = ac._live_check(srv, inst, title, row)
        if stale:
            refused[title] = "not closed: %s" % stale
            continue
        eid, err = _end(srv, title)
        if eid is None:
            refused[title] = "close failed: %s" % err
            continue
        ac._info(
            "leftovers: closed %s (%s; by %s; reopen it from Recently closed)",
            title,
            item["kind"],
            by,
        )
        closed.append({"title": title, "id": eid, "kind": item["kind"]})
    forget_cache()
    if closed and by != "you":
        # An agent tidied: the person sees one toast per parent, with Undo.
        groups: Dict[str, List[Tuple[str, str]]] = {}
        for c in closed:
            p = str(found.get(c["title"], {}).get("parent") or parent)
            groups.setdefault(p, []).append((c["title"], c["id"]))
        for p, done in groups.items():
            ac.announce(p, done)
    return {"closed": closed, "refused": refused, "left": left}
