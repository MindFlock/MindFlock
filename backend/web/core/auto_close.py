"""Finished sub-sessions close themselves.

An orchestrator agent spawns workers (MCP ``spawn_session``, team runs, Flock
mode); each worker sends ``report_result`` and its parent is told to clean it
up after merging. Agents often skip that, so finished workers sat idle in the
rail for hours, looking like live work. This sweep CLOSES them — agent
stopped, worktree and branch kept, the session in Recently closed like a
manual ✕ (never deleted) — and the parent's Thread keeps the worker's summary
(:mod:`backend.web.core.finished_children`), so nothing leaves the parent's
view.

A session is closed when ALL of these hold (:func:`judge`):

1. **It is a sub-session.** Spawned by an agent (``Instance.Spawned``) and
   still under a live parent, or orphaned by one (below). Never a session the
   person started (an adopted one — ``set_parent`` — is theirs too), an
   in-place or peer-shared
   session, a feature's hidden helper (a Verify run), a member of a running
   team run, a session on a running route or the branch of a parent's running
   route, a worker with open workers of its own, nor a remote row (only this
   server's ENGINE is swept).
2. **It is finished.** Its newest ``report_result`` says done or failed —
   blocked means it waits on someone, so it stays — and nothing was sent to it
   since (a message, a queued prompt, a person typing); its agent is idle or
   gone (asleep counts), with no question or dialog up, no prompt queued, no
   mail waiting, no background job, no wakeup armed inside its CLI (a
   ``/loop`` / ``/steward`` tick or a cron job — they read idle with no
   process alive, so its transcript is asked: ``providers.claude_timers``),
   not shipping by itself. A worker that
   never reported (it stopped short of ``report_result``, or its parent
   finished its work for it) counts as finished once it has commits of its
   own and all of them are merged (rule 3's merged or PR-merged): the merge
   is the parent saying it is done. It never closes on "no commits" alone,
   nor on "pushed" / "its PR is open" alone: a push or a PR is the worker's
   own act, often mid-task (push, open the PR, then watch CI), and without a
   report its parent has no summary to carry the PR from.
3. **Its work is accounted for.** A clean worktree, and its branch has no
   commits beyond its fork point, or every commit is reachable from its
   parent's HEAD (the reachability ``kill_session(mode="delete")`` checks) or
   from the HEAD of its own repository's main checkout (a parent sitting in
   another repository merges there), or its PR merged / was closed (a
   ``separate=true`` worker), or its work is **handed off**: its PR is open
   at exactly its HEAD (``W_PR_OPEN``), or its HEAD is pushed — contained in
   its upstream / ``origin/<branch>`` as the LOCAL remote-tracking ref says
   (``git push`` writes that ref; the sweep never fetches), unless the stage
   probe's cached ``ls-remote`` says the branch is not on origin or names a
   tip without it (``W_PUSHED``). The parent carries a handed-off PR from
   there — CI, review comments, merge — so a worker no longer idles in the
   rail for the days its PR waits on review. Local commits not pushed are
   unfinished business, not clutter: it stays open ("unmerged commits"),
   and so does a dirty tree. When its parent is gone it is an **orphan**:
   kept, and its row says "parent closed — review or close"
   (``auto_close.orphan_of``) — a handed-off orphan too: its PR waits on
   someone and nobody is left to carry it (``R_ORPHAN_PUSHED``).
   An **intake session** (a ticket / PR / issue session an agent started,
   ``pending.session_kind``) is finished only by its own PR: merged or
   closed, its tree clean and no commit past the PR's head
   (:func:`intake_finished`); a report or a merge into its parent does not
   end it. Its PR open, or no PR yet: kept (``R_INTAKE``). Earlier releases
   kept every intake session for good, so ticket sessions sat asleep for
   hours after their PR merged.
4. **The grace window passed** (``general.auto_close_grace_minutes``, 10 by
   default) since it finished — its report, or its last turn ending, whichever
   is later — so the parent can still ``read_output`` / ``get_diff``. A merge
   inside the window closes it when the window ends; a merge after it closes
   it on the next pass. A worker with nothing to merge, or a handed-off one,
   also waits while its parent is mid-turn (it may be about to send it, read
   it or ``ship_session`` it). And nobody is looking: no terminal attached to it in
   any connected UI (an open pane is one), no outside tmux client, nobody
   typed into it within the window.

A person's "Keep open" (the session's ⋯ menu, ``set_keep_open``) and
``general.auto_close_children: false`` turn it off for one session / all.

Each close is logged with its reason; one pass's closes are announced as ONE
``system.subsessions_closed`` event per parent (the app's toast with Undo,
which reopens them and marks them Keep open — :func:`undo`). The sweep waits
out the server's boot quiet window before its first pass and runs at most
:data:`MAX_PER_PASS` closes a pass, so a restart never floods anything.

**Two servers, one config dir.** The sweep runs in one of them
(``sleep.hold_lease``), and judges "gone" by disk state
(``engine.disk_view``): a session must be live in state.json to be closed,
and a parent is gone only when it is tombstoned there — never because it is
missing from THIS server's ENGINE (the other server may have just made it).

**A handed-off worker's PR is still announced.** Its live row was what
sent ``session.pr_state_changed`` (the "PR merged or closed" toast and
push). A worker closed as ``W_PUSHED`` / ``W_PR_OPEN`` is remembered
(``pr_watch``) and :func:`watch_prs` asks its PR — through the same cached
``_pr_info`` — at most every :data:`PR_WATCH_EVERY_S`, a bounded number a
pass, and announces a real move with the same event naming the closed
session (``data.closed``/``data.parent`` added). It stops once the PR
merged or closed, after :data:`PR_WATCH_MAX_S`, or while the title is live
again (its row speaks for it).

Persisted at ``<config dir>/auto_close.json`` (or ``$MINDFLOCK_AUTO_CLOSE_FILE``):
``{"keep_open": {title: {"created_at"}}, "orphans": {title: {"parent",
"parent_branch", "parent_folder", "created_at", "report", "at"}},
"pr_watch": {title: {"branch", "folder", "repo", "url", "state", "parent",
"created_at", "closed_at", "checked_at"}}}``. Entries carry the session's
creation time, so a reused title inherits nothing.
"""

from __future__ import annotations

import asyncio
import copy
import os
import threading
import time
from typing import Dict, Iterable, List, Mapping, Optional, Tuple

from backend import log, session
from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.fsutil import atomic_write_json, read_json
from backend.session import tmux
from backend.web.core import title_store

__all__ = [
    "DEFAULT_GRACE_MINUTES",
    "ROUTE_WORKER_GRACE_S",
    "EVENT",
    "LEASE",
    "enabled",
    "grace_seconds",
    "store_path",
    "keep_open",
    "set_keep_open",
    "orphan_of",
    "note_parent_gone",
    "forget",
    "rename",
    "row_field",
    "judge",
    "work_accounted",
    "intake_finished",
    "quiet_reason",
    "tick",
    "watch_prs",
    "announce_pr",
    "run_loop",
    "undo",
]

#: ``general.auto_close_grace_minutes`` when unset.
DEFAULT_GRACE_MINUTES = 10
#: The grace of a finished, commitless worker whose parent is on a route
#: (never longer than the setting).
ROUTE_WORKER_GRACE_S = 120.0
#: How often the sweep looks.
TICK_SECONDS = 60.0
#: At most this many closes per pass (each one stops an agent and saves the
#: engine; the next pass is a minute away).
MAX_PER_PASS = 6
#: The singleton lease (``sleep.hold_lease``) and how long it lasts unrenewed.
LEASE = "auto-close"
LEASE_TTL_S = 3 * TICK_SECONDS
#: The one event a pass emits per parent.
EVENT = "system.subsessions_closed"
#: A closed handed-off worker's PR is asked about at most this often
#: (``_pr_info``'s cache is 60 s; a PR waiting on review moves slowly) ...
PR_WATCH_EVERY_S = 300.0
#: ... at most this many a pass ...
PR_WATCH_PER_PASS = 10
#: ... and for at most this long after the close.
PR_WATCH_MAX_S = 14 * 86400.0
#: Two creation times within this many seconds are the same session.
_SAME_S = 1.0

_FileName = "auto_close.json"

# Verdicts.
CLOSE = "close"
WAIT = "wait"  # finished and accounted for: closes once the window passes
KEEP = "keep"
ORPHAN = "orphan"  # parent gone and work not accounted for: kept, flagged

# Reasons (stable strings: the log, the row's note and the tests name them).
R_NOT_SUB = "not a sub-session"
R_PARENT_ELSEWHERE = "its parent is not on this server"
#: An intake (ticket / PR / issue) session whose PR is not merged or closed:
#: its work is the person's ticket, so only its PR ends it.
R_INTAKE = "an intake session, its PR not merged or closed"
R_IN_PLACE = "in place"
R_PEER = "peer-shared"
R_HIDDEN = "a feature's helper session"
R_KEEP_OPEN = "kept open"
R_FAVORITE = "a favorite"
R_TEAM = "in a team run"
R_ROUTE = "on a running route"
R_STATUS = "not running"
R_WORKSPACE = "workspace missing"
R_GONE = "not live on disk"
R_NO_REPORT = "has not reported"
R_BLOCKED = "blocked: waiting on someone"
R_NEW_WORK = "given more since its report"
R_BUSY = "not idle"
R_ASKING = "asking something"
R_BACKGROUND = "background jobs running"
#: A ``/loop`` wakeup or a cron job armed inside the CLI: it will wake itself
#: (a worker watching its own PR between ticks) though it reads idle.
R_TIMER = "a wakeup is scheduled"
R_QUEUE = "prompts queued"
R_MAIL = "messages waiting"
R_AUTOPILOT = "shipping by itself"
R_WORKERS = "its own workers are open"
R_DIRTY = "uncommitted changes"
R_UNMERGED = "unmerged commits"
R_UNKNOWN_GIT = "its work can't be inspected"
R_GRACE = "in its grace window"
R_TYPED = "typed in recently"
R_VIEWED = "open in a terminal"
R_DIALOG = "dialog on screen"
#: A worker with nothing to merge stays while its parent is mid-turn: the
#: parent may be about to use it (send it, read its folder) — the case where
#: a no-commit worker closed under a parent that was sending from it.
R_PARENT_BUSY = "its parent is still working"

# Why a close was allowed (the log line).
W_NO_COMMITS = "no commits of its own"
W_MERGED = "merged into its parent"
W_MERGED_HOME = "merged into its repository's checked-out branch"
W_PR_MERGED = "its PR merged"
W_PR_CLOSED = "its PR was closed"
#: Handed to its parent: the branch is on the remote (or its PR is open at
#: this very commit). The parent carries it from here — CI, review, merge.
W_PUSHED = "pushed"
W_PR_OPEN = "its PR is open"
#: Pushed or PR'd, but its parent is gone: nobody carries the PR, so the row
#: stays (flagged "parent closed — review or close") instead of closing.
R_ORPHAN_PUSHED = "pushed, but its parent is gone"
#: The verdicts that hand the work to the parent rather than finish it.
_HANDED_OFF = (W_PUSHED, W_PR_OPEN)

_LOCK = threading.RLock()
#: How long a store transaction waits for the process lock before giving up.
_TXN_WAIT_S = 10.0
_CACHE_LOCK = threading.Lock()
#: The sweep's last verdict per title: ``{"verdict", "why", "closes_at"}``
#: (in memory, this server only — the row's ``closes_at``).
_VERDICTS: Dict[str, dict] = {}


def _server():
    """The ``backend.web.server`` module, imported lazily (circular import)."""
    from backend.web import server

    return server


def _info(fmt: str, *args) -> None:
    logger = log.InfoLog or log.ErrorLog
    if logger is not None:
        try:
            logger.Printf(fmt, *args)
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------- #
# settings
# --------------------------------------------------------------------------- #
def enabled() -> bool:
    """``general.auto_close_children`` (unset = on). Never raises. A LOCAL
    import, read per call (the store caches by mtime)."""
    try:
        from backend.config import settings as _settings

        val = _settings.load_settings().general.auto_close_children
    except Exception:  # noqa: BLE001 — an unreadable store keeps the default
        return True
    return val is not False


def grace_seconds() -> float:
    """``general.auto_close_grace_minutes`` in seconds (unset =
    :data:`DEFAULT_GRACE_MINUTES`, at least one minute). Never raises."""
    try:
        from backend.config import settings as _settings

        val = _settings.load_settings().general.auto_close_grace_minutes
    except Exception:  # noqa: BLE001
        val = None
    minutes = DEFAULT_GRACE_MINUTES if val is None else max(1, int(val))
    return minutes * 60.0


# --------------------------------------------------------------------------- #
# the store
# --------------------------------------------------------------------------- #
def store_path() -> str:
    """``$MINDFLOCK_AUTO_CLOSE_FILE`` (tests point it at a tmp file), else
    ``<config dir>/auto_close.json``. Refused under pytest when it resolves
    into the real home (``backend.config.home_guard``)."""
    env = os.environ.get("MINDFLOCK_AUTO_CLOSE_FILE")
    if env:
        return guard(env, "auto-close")
    return guard(os.path.join(GetConfigDir(), _FileName), "auto-close")


#: ``(path, mtime_ns, size)`` of the last read and what it parsed to: every
#: row build asks the store, and it rarely changes.
_CACHE: Dict[str, object] = {"sig": None, "data": None}


def _signature(p: str):
    try:
        st = os.stat(p)
    except OSError:
        return (p, None, None)
    return (p, st.st_mtime_ns, st.st_size, st.st_ino)


def _load() -> Dict[str, Dict[str, dict]]:
    """The store (a private copy). Cached by the file's signature."""
    p = store_path()
    sig = _signature(p)
    with _CACHE_LOCK:
        if _CACHE["sig"] == sig and _CACHE["data"] is not None:
            return copy.deepcopy(_CACHE["data"])  # type: ignore[arg-type]
    data = _read(p)
    with _CACHE_LOCK:
        _CACHE["sig"], _CACHE["data"] = sig, copy.deepcopy(data)
    return data


def _read(p: str) -> Dict[str, Dict[str, dict]]:
    data = read_json(p, {}, expect=dict) or {}
    out: Dict[str, Dict[str, dict]] = {}
    for key in ("keep_open", "orphans", "pr_watch"):
        part = data.get(key)
        out[key] = (
            {
                k: v
                for k, v in part.items()
                if isinstance(k, str) and isinstance(v, dict)
            }
            if isinstance(part, dict)
            else {}
        )
    return out


def _save(data: Mapping) -> None:
    atomic_write_json(
        store_path(), dict(data), indent=None, newline=False, ensure_ascii=True
    )
    # Two saves in one clock tick can share a signature: read it afresh.
    with _CACHE_LOCK:
        _CACHE["sig"], _CACHE["data"] = None, None


class _Txn:
    """Read-modify-write the store under the process lock AND the file lock
    (the other server on this config dir writes it too)."""

    def __enter__(self) -> Dict[str, Dict[str, dict]]:
        # Anything that raises in here never reaches __exit__, so it must let
        # go of what it took itself: a leaked RLock is held by its thread for
        # good, and the next removal on another thread blocks forever on it.
        # Bounded: a removal path calls this, and bookkeeping must never be
        # what hangs a close — a stuck holder costs one record, not the route.
        if not _LOCK.acquire(timeout=_TXN_WAIT_S):
            raise TimeoutError("auto-close store busy")
        self._flock = None
        try:
            p = store_path()
            os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
            self._flock = title_store.file_lock(p)
            self._flock.__enter__()
            self.data = _read(p)  # fresh under the lock, never the cache
            self._before = repr(self.data)
        except BaseException:
            try:
                if self._flock is not None:
                    self._flock.__exit__(None, None, None)
            finally:
                _LOCK.release()
            raise
        return self.data

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if exc_type is None and repr(self.data) != self._before:
                _save(self.data)
        finally:
            try:
                self._flock.__exit__(None, None, None)
            finally:
                _LOCK.release()


def _num(value) -> Optional[float]:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _same(a: Optional[float], b: Optional[float]) -> bool:
    """Same session by creation time; an unknown time matches anything."""
    if a is None or b is None:
        return True
    return abs(float(a) - float(b)) < _SAME_S


def _created(inst) -> Optional[float]:
    at = getattr(inst, "CreatedAt", None)
    try:
        return float(at.timestamp()) if at is not None else None
    except Exception:  # noqa: BLE001
        return None


def _entry(part: str, title: str, created: Optional[float]) -> Optional[dict]:
    try:
        rec = _load()[part].get(title)
    except Exception:  # noqa: BLE001 — an unreadable store says nothing
        return None
    if rec is None or not _same(_num(rec.get("created_at")), created):
        return None
    return rec


def keep_open(title: str, created: Optional[float] = None) -> bool:
    """Whether a person asked to keep ``title`` open (the ⋯ menu's Keep open)."""
    return _entry("keep_open", title, created) is not None


def set_keep_open(title: str, keep: bool, created: Optional[float] = None) -> bool:
    """Turn ``title``'s Keep open on or off → the new state. Never raises
    past a store write failure (which propagates: the route reports it)."""
    with _Txn() as data:
        if keep:
            data["keep_open"][title] = {"created_at": created}
        else:
            data["keep_open"].pop(title, None)
    with _LOCK:
        _VERDICTS.pop(title, None)
    return bool(keep)


def orphan_of(title: str, created: Optional[float] = None) -> str:
    """The parent ``title`` was spawned by when that parent is gone, else ""."""
    rec = _entry("orphans", title, created)
    return str(rec.get("parent") or "") if rec else ""


def note_parent_gone(instances: Mapping, parent: str, parent_inst=None) -> List[str]:
    """Record that ``parent`` is leaving while its agent-spawned children stay
    — called by every removal path BEFORE the children's links move
    (``session_end.reparent_children``, ``session_removal._orphan_children``)
    and before the parent's mailbox is dropped, so each child's report to it
    is kept. ``parent_inst`` (when the caller still has it) gives the
    parent's branch and folder, the ref its merge is judged against later.
    → the titles recorded. Never raises."""
    try:
        from backend.web.core import mailbox as _mailbox
        from backend.web.core import thread as _thread

        kids = [
            (t, i)
            for t, i in list(instances.items())
            if t != parent
            and (getattr(i, "Parent", "") or "") == parent
            and bool(getattr(i, "Spawned", False))
        ]
        if not kids or not parent:
            return []
        branch = str(getattr(parent_inst, "Branch", "") or "") if parent_inst else ""
        folder = ""
        if parent_inst is not None:
            try:
                folder = parent_inst.GetWorktreePath() or parent_inst.Path or ""
            except Exception:  # noqa: BLE001
                folder = getattr(parent_inst, "Path", "") or ""
        now = time.time()
        recorded = []
        with _Txn() as data:
            for title, inst in kids:
                created = _created(inst)
                try:
                    rep = _thread.report_json(
                        _mailbox.last_result(parent, title, since=created)
                    )
                except Exception:  # noqa: BLE001
                    rep = None
                data["orphans"][title] = {
                    "parent": parent,
                    "parent_branch": branch,
                    "parent_folder": str(folder or ""),
                    "created_at": created,
                    "report": (
                        {"status": rep["status"], "ts": rep["ts"]} if rep else None
                    ),
                    "at": now,
                }
                recorded.append(title)
        return recorded
    except Exception as err:  # noqa: BLE001 — bookkeeping, never the removal
        _info("auto-close: noting %s's children failed (%s)", parent, err)
        return []


def forget(title: str) -> None:
    """Drop ``title``'s records (it left the registry). Never raises."""
    try:
        with _Txn() as data:
            data["keep_open"].pop(title, None)
            data["orphans"].pop(title, None)
    except Exception:  # noqa: BLE001
        pass
    with _LOCK:
        _VERDICTS.pop(title, None)


def rename(old: str, new: str) -> None:
    """Move ``old``'s records to ``new`` (core.rename_stores)."""
    with _Txn() as data:
        for part in ("keep_open", "orphans"):
            if old in data[part]:
                data[part][new] = data[part].pop(old)
    with _LOCK:
        if old in _VERDICTS:
            _VERDICTS[new] = _VERDICTS.pop(old)


def _prune(live: Iterable[str], tombstoned: Mapping[str, float]) -> None:
    """Drop records of titles tombstoned on disk and not live anywhere — by
    disk state, never by "not in my ENGINE" (two servers, one config dir)."""
    live = set(live)
    try:
        with _Txn() as data:
            for part in ("keep_open", "orphans"):
                for t in [t for t in data[part] if t in tombstoned and t not in live]:
                    data[part].pop(t, None)
    except Exception:  # noqa: BLE001
        pass


def _favorite(title: str) -> bool:
    """Starred by the person (core.favorites): theirs on purpose, never
    closed by the sweep. Unknown reads as not."""
    try:
        from backend.web.core import favorites as _favorites

        return _favorites.is_favorite(title)
    except Exception:  # noqa: BLE001
        return False


def _remote_started(inst) -> bool:
    """An agent on another device started it (core.remote_origin)."""
    try:
        from backend.web.core import remote_origin as _remote_origin

        rec = _remote_origin.record(inst.Title, inst)
    except Exception:  # noqa: BLE001
        return False
    return bool(rec and rec.get("by") == "agent")


def row_field(inst) -> Optional[dict]:
    """The row's ``auto_close`` field, or None for a session the sweep never
    closes (not agent-spawned). ``{"keep_open": bool, "orphan_of": str,
    "closes_at": epoch | None, "why": str}`` — ``orphan_of`` names the gone
    parent of a worker that now has none ("parent closed — review or
    close"), ``closes_at`` when a finished worker will close (this server's
    sweep's last pass), ``why`` that pass's reason it stays. Dict reads only."""
    try:
        title = inst.Title
        created = _created(inst)
        if not getattr(inst, "Spawned", False) and not _remote_started(inst):
            return None  # orphan records are only ever kept for spawned ones
        orphan = orphan_of(title, created)
        srv = _server()
        parent = getattr(inst, "Parent", "") or ""
        if parent and parent != title and parent in srv.ENGINE.instances:
            orphan = ""  # moved under a live session again: not adrift
        with _LOCK:
            v = dict(_VERDICTS.get(title) or {})
        return {
            "keep_open": keep_open(title, created),
            "orphan_of": orphan,
            "closes_at": v.get("closes_at") if v.get("verdict") == WAIT else None,
            "why": str(v.get("why") or ""),
        }
    except Exception:  # noqa: BLE001 — enrichment only
        return None


# --------------------------------------------------------------------------- #
# the rules
# --------------------------------------------------------------------------- #
def _git():
    from backend.mcp import gitlocal

    return gitlocal


def _base_sha(inst) -> str:
    try:
        return str(inst.GetGitWorktree().GetBaseCommitSHA() or "")
    except Exception:  # noqa: BLE001
        return ""


def _parent_ref(srv, parent: str, orphan: Optional[dict], wt: str) -> Optional[str]:
    """The commit a worker's merge is judged against: its live parent's HEAD
    (what ``kill_session`` delete compares with), else — its parent gone —
    that parent's kept folder's HEAD, else its branch tip in the worker's
    repository. None when none resolves."""
    g = _git()
    pinst = srv.ENGINE.instances.get(parent) if parent else None
    if pinst is not None:
        try:
            folder = pinst.GetWorktreePath() if pinst.Started() else pinst.Path
        except Exception:  # noqa: BLE001
            folder = getattr(pinst, "Path", "") or ""
        sha = g.head_sha(folder) if folder and os.path.isdir(folder) else None
        if sha:
            return sha
    if orphan:
        folder = str(orphan.get("parent_folder") or "")
        sha = g.head_sha(folder) if folder and os.path.isdir(folder) else None
        if sha:
            return sha
        branch = str(orphan.get("parent_branch") or "")
        if branch and not branch.startswith("-"):
            out = g.git(wt, "rev-parse", "--verify", "--quiet", "refs/heads/" + branch)
            if out:
                return out
    return None


def _home_ref(wt: str) -> Optional[str]:
    """HEAD of the main checkout of the worker's repository, or None when the
    worktree IS that checkout or it can't be read. A parent whose own folder
    is another repository (an orchestrator in one checkout driving workers
    in a second repo) merges its workers there, so its HEAD never holds them."""
    g = _git()
    root = g.canonical_repo_root(wt)
    if not root or os.path.normcase(os.path.realpath(root)) == os.path.normcase(
        os.path.realpath(wt)
    ):
        return None
    return g.head_sha(root) if os.path.isdir(root) else None


def _remote_knows(wt: str, branch: str) -> Tuple[bool, Optional[str]]:
    """What the row's last ``git ls-remote`` said about ``branch`` on origin
    → ``(asked, sha or None)``. Read from ``git_ops``'s cache only — the
    stage probe asks for every live clean session with commits, so the
    answer is there and at most ~45 s old; the sweep never goes to the
    network itself. ``(False, None)`` when it never asked."""
    try:
        from backend.web.core import git_ops as _git_ops

        hit = _git_ops._ORIGIN_SHA_CACHE.get((wt, branch))
    except Exception:  # noqa: BLE001
        hit = None
    if not hit:
        return False, None
    return True, (str(hit[1]) if hit[1] else None)


def _pushed(wt: str, branch: str, head: str) -> bool:
    """Whether every commit of ``head`` is on the remote, judged from LOCAL
    refs: its upstream (``@{u}``) or ``origin/<branch>`` contains it. A
    ``git push`` rewrites that remote-tracking ref itself, so no fetch is
    needed. Conservative both ways: a ref that is missing, or behind
    ``head`` (committed after the push), is "not pushed"; and when the stage
    probe's ``ls-remote`` says the branch is not on origin, or names a tip
    that does not contain ``head``, the local ref is stale and loses."""
    g = _git()
    live = g.git(wt, "symbolic-ref", "--short", "-q", "HEAD") or branch
    refs: List[str] = []
    up = g.git(wt, "rev-parse", "--symbolic-full-name", "--verify", "--quiet", "@{u}")
    if up and up.startswith("refs/remotes/"):
        refs.append(up)
    if live and not live.startswith("-"):
        own = "refs/remotes/origin/" + live
        if own not in refs:
            refs.append(own)
    for ref in refs:
        if live and ref == "refs/remotes/origin/" + live:
            asked, sha = _remote_knows(wt, live)
            if asked:
                # The remote's own word beats the local ref.
                if sha and g.commits_between(wt, sha, head, limit=1) == []:
                    return True
                continue
        tip = g.git(wt, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
        if tip and g.commits_between(wt, tip, head, limit=1) == []:
            return True
    return False


def work_accounted(
    srv, inst, title: str, row: Mapping, parent: str, orphan: Optional[dict]
) -> Tuple[Optional[bool], str]:
    """Whether the worker's work is accounted for → ``(True, how)``,
    ``(False, why not)`` or ``(None, why unknown)`` (kept, like False).
    ``how`` is :data:`W_PUSHED` / :data:`W_PR_OPEN` when the work is handed
    to the parent rather than landed. Shells out to git (local refs only;
    the PR answer is ``_pr_info``'s 60 s cache the row already filled):
    called only for a worker that passed every cheap rule."""
    g = _git()
    try:
        wt = inst.GetWorktreePath() or ""
    except Exception:  # noqa: BLE001
        wt = ""
    if not wt or not os.path.isdir(wt):
        return None, R_WORKSPACE
    dirty = g.is_dirty(wt)
    if dirty is None:
        return None, R_UNKNOWN_GIT
    if dirty:
        return False, R_DIRTY
    base = _base_sha(inst)
    if base and g.commits_between(wt, base, "HEAD", limit=1) == []:
        return True, W_NO_COMMITS
    ref = _parent_ref(srv, parent, orphan, wt)
    if ref and g.commits_between(wt, ref, "HEAD", limit=1) == []:
        return True, W_MERGED
    home = _home_ref(wt)
    if home and home != ref and g.commits_between(wt, home, "HEAD", limit=1) == []:
        return True, W_MERGED_HOME
    if row.get("pr_merged"):
        return True, W_PR_MERGED
    branch = str(row.get("branch") or getattr(inst, "Branch", "") or "")
    try:
        info = srv._pr_info(wt, branch) if branch else None
    except Exception:  # noqa: BLE001
        info = None
    state = str((info or {}).get("state") or "").upper()
    head = g.head_sha(wt) or ""
    if state == "MERGED" and (not info.get("head") or info.get("head") == head):
        return True, W_PR_MERGED
    if state == "CLOSED":
        return True, W_PR_CLOSED
    # Handed off: its PR is open at exactly this commit, or the commit is on
    # the remote. The parent carries it from here (CI, review, merge).
    if state == "OPEN" and head and info.get("head") == head:
        return True, W_PR_OPEN
    if head and _pushed(wt, branch, head):
        return True, W_PUSHED
    if base or ref or home:
        return False, R_UNMERGED
    return None, R_UNKNOWN_GIT


def intake_finished(srv, inst, row: Mapping) -> Tuple[Optional[bool], str]:
    """Whether an intake (ticket / PR / issue) session's work is over →
    ``(True, W_PR_MERGED | W_PR_CLOSED)``, or ``(False | None, why not)``.
    Its PR — asked through the row's cached ``_pr_info`` — must be merged or
    closed (else :data:`R_INTAKE`), its tree clean (:data:`R_DIRTY`), and
    no commit of its branch may be past the PR's head (:data:`R_UNMERGED`:
    work done after the merge is the person's). Never raises."""
    g = _git()
    try:
        wt = inst.GetWorktreePath() or ""
    except Exception:  # noqa: BLE001
        wt = ""
    branch = str(row.get("branch") or getattr(inst, "Branch", "") or "")
    try:
        info = srv._pr_info(wt, branch) if branch else None
    except Exception:  # noqa: BLE001
        info = None
    state = str((info or {}).get("state") or "").upper()
    if state not in ("MERGED", "CLOSED"):
        if row.get("pr_merged"):
            state = "MERGED"  # the row saw it merged at exactly this head
        else:
            return False, R_INTAKE
    if not wt or not os.path.isdir(wt):
        return None, R_WORKSPACE
    dirty = g.is_dirty(wt)
    if dirty is None:
        return None, R_UNKNOWN_GIT
    if dirty:
        return False, R_DIRTY
    pr_head = str((info or {}).get("head") or "")
    head = g.head_sha(wt) or ""
    if pr_head and head and pr_head != head:
        if g.commits_between(wt, pr_head, "HEAD", limit=1) != []:
            return False, R_UNMERGED
    return True, (W_PR_MERGED if state == "MERGED" else W_PR_CLOSED)


def _pending_timers(inst, title: str) -> list:
    """Timers the worker's CLI armed inside itself (a ``/loop`` wakeup, a
    cron job — ``providers.claude_timers``): they read idle with no process
    alive, yet the agent will wake. [] when none or unknown. Never raises."""
    try:
        from backend import providers as _providers

        provider = _providers.resolve(getattr(inst, "Program", "") or "")
        wt = inst.GetWorktreePath() or ""
        return list(
            provider.pending_timers(tmux.to_mindflock_tmux_name(title), wt) or []
        )
    except Exception:  # noqa: BLE001
        return []


def _last_poke(srv, title: str) -> float:
    """When anything last reached the session: a delivered message, a queued
    prompt sent, a person typing."""
    clocks = [0.0]
    for src in ("_QUEUE_STATE", "_MAIL_STATE"):
        try:
            clocks.append(
                float((getattr(srv, src).get(title) or {}).get("sent_at") or 0.0)
            )
        except Exception:  # noqa: BLE001
            pass
    try:
        clocks.append(float(srv._HUMAN_INPUT_AT.get(title, 0.0) or 0.0))
    except Exception:  # noqa: BLE001
        pass
    return max(clocks)


def _parent_busy(srv, parent: str) -> bool:
    """Whether the live session ``parent`` is mid-turn (its agent neither
    idle nor gone). Unknown counts as busy: a close can always wait a pass."""
    inst = srv.ENGINE.instances.get(parent)
    if inst is None:
        return False
    try:
        return srv._agent_activity(inst, parent) not in ("idle", "offline")
    except Exception:  # noqa: BLE001
        return True


def _has_live_children(instances: Mapping, title: str) -> bool:
    return any(
        t != title and (getattr(i, "Parent", "") or "") == title
        for t, i in instances.items()
    )


def _route_running(title: str, parent: str, created: Optional[float] = None) -> bool:
    """Whether a route still needs ``title``: its OWN route is in the air, or
    its parent's route has a stop running (or parked on you) that still
    waits on it — one that names it among its workers (an agent stop's
    workers, a split's, a review stop's reviewer), or the stop it was
    spawned during. A worker of a stop the route has already passed is no
    longer the route's: it closes by the ordinary rules. (Holding every
    worker for the whole route kept finished reviewers open for hours while
    the route sat at a later stop, e.g. waiting on PR comments.)"""
    from backend.web.core import flights as _flights

    if _flights.for_session(title) is not None:
        return True
    if not parent:
        return False
    pf = _flights.for_session(parent)
    if pf is None:
        return False
    return _route_waits_on(pf, title, created)


def _on_route(parent: str) -> bool:
    """Whether ``parent`` is a session a route is flying. Can't tell: no."""
    if not parent:
        return False
    try:
        from backend.web.core import flights as _flights

        return _flights.for_session(parent) is not None
    except Exception:  # noqa: BLE001
        return False


def _route_waits_on(flight: Mapping, title: str, created: Optional[float]) -> bool:
    from backend.web.core import flights as _flights

    try:
        states = flight.get("step_states") or {}
        active = [
            s
            for s in flight.get("steps") or []
            if (states.get(s.get("id")) or {}).get("state") in _flights.ACTIVE
        ]
        for s in active:
            kids = ((states.get(s["id"]) or {}).get("detail") or {}).get(
                "children"
            ) or []
            for k in kids:
                name = k.get("title") if isinstance(k, Mapping) else k
                if str(name or "") == title:
                    return True
        if not active:
            return False
        spawned_in = _flights.branch_step(dict(flight), title, created)
        return any(s["id"] == spawned_in for s in active)
    except Exception:  # noqa: BLE001 — can't tell: the route keeps it
        return True


def quiet_reason(srv, inst, title: str, row: Mapping, instances=None) -> Optional[str]:
    """Why ``title``'s agent is not done for now (rule 2's second half), or
    None when it is quiet: idle or gone (asleep counts), no question or
    dialog up, no background job, no wakeup armed inside its CLI, no prompt
    queued, no mail waiting, not shipping by itself, no open workers of its
    own. Also used by :mod:`core.leftovers` for a worker the report rules
    held. Unknown reads as not quiet."""
    if instances is None:
        instances = srv.ENGINE.instances
    asleep = bool(row.get("sleeping"))
    activity = str(row.get("activity") or "")
    if not asleep and activity not in ("idle", "offline"):
        return R_BUSY
    since = float(row.get("activity_since") or 0.0)
    if not asleep and since <= 0:
        return R_BUSY  # not read yet: never "idle for ages"
    if row.get("asking"):
        return R_ASKING
    if row.get("background"):
        return R_BACKGROUND
    if _pending_timers(inst, title):
        return R_TIMER
    try:
        from backend.web.core import prompt_queue as _prompt_queue

        if _prompt_queue.get_state(title)["items"]:
            return R_QUEUE
    except Exception:  # noqa: BLE001
        return R_QUEUE
    try:
        from backend.web.core import mailbox as _mailbox

        if _mailbox.next_pending(title) is not None:
            return R_MAIL
    except Exception:  # noqa: BLE001
        return R_MAIL
    try:
        if srv._autopilot_running(title):
            return R_AUTOPILOT
    except Exception:  # noqa: BLE001
        return R_AUTOPILOT
    if _has_live_children(instances, title):
        return R_WORKERS
    return None


def judge(
    srv,
    inst,
    title: str,
    row: Optional[Mapping],
    now: float,
    grace_s: float,
    *,
    disk=None,
    store: Optional[Mapping] = None,
) -> Tuple[str, str, Optional[float]]:
    """``(verdict, reason, closes_at)`` for one session: :data:`CLOSE`,
    :data:`WAIT` (finished and accounted for, ``closes_at`` when the window
    ends), :data:`KEEP` or :data:`ORPHAN` (parent gone, work unaccounted:
    kept and flagged). ``row`` is its published ``/api/instances`` row,
    ``disk`` an ``engine.disk_view()``, ``store`` a loaded store. Cheap
    rules first; git and the probes that shell out last."""
    row = row or {}
    store = store if store is not None else _load()
    created = _created(inst)
    instances = srv.ENGINE.instances

    # --- 1. a sub-session ------------------------------------------------- #
    orphan = store.get("orphans", {}).get(title)
    if orphan is not None and not _same(_num(orphan.get("created_at")), created):
        orphan = None
    # A session an agent on ANOTHER device started here has no parent on
    # this server: it closes by its own rule (core.remote_origin) — done
    # and idle past the grace window, nobody attached.
    from backend.web.core import remote_origin as _remote_origin

    if disk is None or title in getattr(disk, "live", frozenset()):
        remote = _remote_origin.judge(srv, inst, title, row, now, grace_s)
        if remote is not None:
            return remote
    if not getattr(inst, "Spawned", False):
        return KEEP, R_NOT_SUB, None
    stored = getattr(inst, "Parent", "") or ""
    parent = stored if stored and stored != title and stored in instances else ""
    if not parent and orphan is None and stored and stored != title:
        # Not in THIS server's ENGINE is not gone: only a tombstone on disk
        # says the parent left (the other server may have just made it).
        if disk is not None and stored in getattr(disk, "tombstoned", {}):
            orphan = {"parent": stored, "report": None}
        else:
            return KEEP, R_PARENT_ELSEWHERE, None
    if not parent and orphan is None:
        return KEEP, R_NOT_SUB, None
    from backend.web.core import pending as _pending

    # A ticket / PR / issue session (the intake's): finished when ITS PR
    # merged or was closed — not on a report or a merge into a parent.
    intake = bool(_pending.session_kind(title, str(getattr(inst, "Branch", "") or "")))
    if getattr(inst, "InPlace", False):
        return KEEP, R_IN_PLACE, None
    if getattr(inst, "PeerShare", "") or "":
        return KEEP, R_PEER, None
    if row.get("hidden_by"):
        return KEEP, R_HIDDEN, None
    kept = store.get("keep_open", {}).get(title)
    if kept is not None and _same(_num(kept.get("created_at")), created):
        return KEEP, R_KEEP_OPEN, None
    if _favorite(title):
        return KEEP, R_FAVORITE, None
    adrift = orphan is not None and not parent  # flagged unless it closes

    def _stay(why: str) -> Tuple[str, str, Optional[float]]:
        return (ORPHAN if adrift else KEEP), why, None

    try:
        from backend.web.core import team_runs as _team_runs

        if _team_runs.owner_of_title(title) is not None:
            return KEEP, R_TEAM, None
    except Exception:  # noqa: BLE001
        return KEEP, R_TEAM, None
    try:
        if _route_running(title, parent, created):
            return KEEP, R_ROUTE, None
    except Exception:  # noqa: BLE001
        return KEEP, R_ROUTE, None
    if disk is not None and title not in getattr(disk, "live", frozenset()):
        return KEEP, R_GONE, None
    try:
        if not inst.Started() or inst.Status in (session.Paused, session.Loading):
            return _stay(R_STATUS)
    except Exception:  # noqa: BLE001
        return _stay(R_STATUS)
    if row.get("workspace_missing"):
        return _stay(R_WORKSPACE)

    # --- 2. finished ------------------------------------------------------ #
    rep = row.get("last_report") if parent else None
    if not isinstance(rep, Mapping) and orphan is not None:
        rep = orphan.get("report")
    # No report at all: finished only if its merged commits say so (rule 3).
    unreported = not isinstance(rep, Mapping)
    rep_ts = 0.0
    if not unreported:
        status = str(rep.get("status") or "")
        if status == "blocked":
            return _stay(R_BLOCKED)
        if status not in ("done", "failed"):
            return _stay(R_NO_REPORT)
        rep_ts = float(rep.get("ts") or 0.0)
        if _last_poke(srv, title) > rep_ts:
            return _stay(R_NEW_WORK)
    quiet = quiet_reason(srv, inst, title, row, instances)
    if quiet:
        return _stay(quiet)
    asleep = bool(row.get("sleeping"))
    since = float(row.get("activity_since") or 0.0)

    # --- 3. accounted for (git) ------------------------------------------- #
    route_done = False
    if intake:
        ok, how = intake_finished(srv, inst, row)
        if not ok:
            return _stay(how)
    else:
        ok, how = work_accounted(srv, inst, title, row, parent, orphan)
        if not ok:
            return _stay(how)
        if how in _HANDED_OFF and adrift:
            # Its PR waits on someone and its parent, who would have carried it,
            # is gone: the row is the only place that still holds it.
            return ORPHAN, R_ORPHAN_PUSHED, None
        if unreported:
            # Merged means "had commits, all landed" only against a known fork
            # point (without one, a commitless worker reads as merged too).
            if how not in (W_MERGED, W_MERGED_HOME, W_PR_MERGED) or not _base_sha(inst):
                return _stay(R_NO_REPORT)  # nothing merged says it is done
            if parent and _parent_busy(srv, parent):
                # The parent merged it mid-turn and may still be using it.
                return WAIT, R_PARENT_BUSY, None
        # A reported, commitless worker of a session on a route (a reviewer, as a
        # rule) answers to the ROUTE, which has moved past its stop (rule 1 let
        # it through): the parent's agent being mid-turn, or parked on a
        # question for hours, is no reason to keep it.
        route_done = how == W_NO_COMMITS and not unreported and _on_route(parent)
        if (
            (how == W_NO_COMMITS or how in _HANDED_OFF)
            and parent
            and not route_done
            and _parent_busy(srv, parent)
        ):
            # Nothing to merge (or a PR the parent now carries) is not "nothing
            # left to do with it": its parent, still mid-turn, may be about to
            # send it, read its folder or ship_session it.
            return WAIT, R_PARENT_BUSY, None

    # --- 4. the grace window, and nobody looking -------------------------- #
    if route_done:
        # A finished worker of a session a route is flying (a reviewer, as a
        # rule): it reported, it changed nothing, and the stop that waited
        # on it has moved on (rule 1 let it through). A route starts
        # several per stop, so ten minutes each kept 8-10 finished reviewers
        # open at once and filled the agent-spawned limit.
        grace_s = min(grace_s, ROUTE_WORKER_GRACE_S)
    finished_at = max(rep_ts, since if not asleep else 0.0)
    if now - finished_at < grace_s:
        return WAIT, R_GRACE, finished_at + grace_s
    human = 0.0
    try:
        human = float(srv._HUMAN_INPUT_AT.get(title, 0.0) or 0.0)
    except Exception:  # noqa: BLE001
        pass
    if now - human < grace_s:
        return WAIT, R_TYPED, human + grace_s
    from backend.web.core import ownership as _ownership
    from backend.web.core import sleep as _sleep

    name = tmux.to_mindflock_tmux_name(title)
    if _ownership.terminals(title) > 0:
        return WAIT, R_VIEWED, None
    try:
        if _sleep._outside_clients(name) > 0:
            return WAIT, R_VIEWED, None
    except Exception:  # noqa: BLE001
        pass
    try:
        if srv._tmux_client_input_recent(title, grace_s):
            return WAIT, R_TYPED, None
    except Exception:  # noqa: BLE001
        pass
    return CLOSE, how, None


def _live_check(srv, inst, title: str, row: Mapping) -> Optional[str]:
    """Re-read live what the row could have gone stale on, right before a
    close: a turn that started since, a background job, a dialog. None = go."""
    if row.get("sleeping"):
        return None
    try:
        name = tmux.to_mindflock_tmux_name(title)
        if srv._live_session_name(name) is None:
            return None  # no agent running: nothing to cut off
        if srv._agent_activity(inst, title) not in ("idle", "offline"):
            return R_BUSY
        if srv._background_jobs(inst, title):
            return R_BACKGROUND
        if srv._dialog_on_screen(inst, name):
            return R_DIALOG
    except Exception:  # noqa: BLE001 — unknown is not "go"
        return R_BUSY
    return None


# --------------------------------------------------------------------------- #
# closing
# --------------------------------------------------------------------------- #
def _close(srv, title: str, parent: str, how: str) -> Optional[str]:
    """Close ``title`` the way ✕ does (worktree + branch kept, Recently
    closed) → its Recently closed entry id ("" when none was found), or None
    when the close failed."""
    from backend.web.core import session_end as _session_end

    reply = _remote_reply(srv, title)
    try:
        _session_end.end_session(srv.ENGINE, title, wipe=False)
    except Exception as err:  # noqa: BLE001
        _info("auto-close %s: close failed (%s)", title, err)
        return None
    _info(
        "auto-close: closed finished worker %s of %s (%s; reopen it from "
        "Recently closed)",
        title,
        parent or "a closed parent",
        how,
    )
    try:
        for e in srv._load_recently_closed():
            if isinstance(e, dict) and e.get("title") == title:
                if reply:
                    from backend.web.core import recently_closed as _rc

                    _rc.annotate(str(e.get("id") or ""), last_reply=reply)
                return str(e.get("id") or "")
    except Exception:  # noqa: BLE001
        pass
    return ""


def _remote_reply(srv, title: str) -> str:
    """The last reply of a session another device's agent started (kept
    readable in Recently closed once it closes itself); "" for any other."""
    inst = srv.ENGINE.instances.get(title)
    if inst is None or not _remote_started(inst):
        return ""
    try:
        from backend.web.core import remote_origin as _remote_origin

        return _remote_origin._last_reply(srv, title)
    except Exception:  # noqa: BLE001
        return ""


def _names(titles: List[str]) -> str:
    return ", ".join(titles[:5]) + (
        " and %d more" % (len(titles) - 5) if len(titles) > 5 else ""
    )


def notice_text(parent: str, titles: List[str], failed: Iterable[str] = ()) -> str:
    """``Closed 2 finished workers of api-lead: a, b.``; with workers whose
    last report was FAILED, ``Closed 3 workers of api-lead: 2 finished (a,
    b), 1 failed (c).`` (day-two audit: a failed worker is closed, not
    finished)."""
    of = " of %s" % parent if parent else ""
    bad = [t for t in titles if t in set(failed)]
    if not bad:
        count = (
            "1 finished worker"
            if len(titles) == 1
            else "%d finished workers" % len(titles)
        )
        return "Closed %s%s: %s." % (count, of, _names(titles))
    good = [t for t in titles if t not in bad]
    parts = []
    if good:
        parts.append("%d finished (%s)" % (len(good), _names(good)))
    parts.append("%d failed (%s)" % (len(bad), _names(bad)))
    count = "1 worker" if len(titles) == 1 else "%d workers" % len(titles)
    return "Closed %s%s: %s." % (count, of, ", ".join(parts))


def _report_status(row: Mapping, store: dict, title: str) -> str:
    """The status of the last report a worker closed on ("" with none)."""
    rep = row.get("last_report")
    if not isinstance(rep, Mapping):
        orphan = (store.get("orphans") or {}).get(title)
        rep = orphan.get("report") if isinstance(orphan, Mapping) else None
    return str(rep.get("status") or "") if isinstance(rep, Mapping) else ""


def announce(
    parent: str, closed: List[Tuple[str, str]], failed: Iterable[str] = ()
) -> Optional[dict]:
    """ONE :data:`EVENT` for the workers of ``parent`` a pass closed
    (``closed`` = ``[(title, entry id)]``; ``failed``: the titles among them
    whose last report was FAILED). Never raises."""
    try:
        from backend.web.core import events as _events

        titles = [t for t, _ in closed]
        bad = [t for t in titles if t in set(failed)]
        return _events.BUS.emit(
            EVENT,
            session=parent,
            new=str(len(titles)),
            data={
                "parent": parent,
                "count": len(titles),
                "titles": titles,
                "entries": [{"title": t, "id": i} for t, i in closed],
                "failed": bad,
                "detail": notice_text(parent, titles, bad),
            },
        )
    except Exception:  # noqa: BLE001 — a notice must never break the sweep
        return None


def tick(srv=None, now: Optional[float] = None) -> List[str]:
    """One pass → the titles closed. Blocking (git, tmux) — off the loop.
    Never raises."""
    if srv is None:
        srv = _server()
    if now is None:
        now = time.time()
    closed: List[str] = []
    try:
        if not enabled():
            with _LOCK:
                _VERDICTS.clear()
            return closed
        from backend.web.core import sleep as _sleep

        # One sweeper per config dir (two servers would race to close the
        # same worker and announce it twice).
        if not _sleep._lease_note(LEASE, _sleep.hold_lease(LEASE, LEASE_TTL_S)):
            with _LOCK:
                _VERDICTS.clear()
            return closed
        from backend.web.core import engine as _engine
        from backend.web.core import events as _events

        grace_s = grace_seconds()
        disk = _engine.disk_view()
        store = _load()
        rows = [r for r in _events.sessions_snapshot() if isinstance(r, dict)]
        by_title = {r.get("title"): r for r in rows if not r.get("device")}
        with srv.ENGINE.lock:
            items = list(srv.ENGINE.instances.items())
        verdicts: Dict[str, dict] = {}
        todo: List[Tuple[str, object, str, str]] = []
        for title, inst in items:
            row = by_title.get(title)
            if row is None:
                continue
            try:
                verdict, why, at = judge(
                    srv, inst, title, row, now, grace_s, disk=disk, store=store
                )
            except Exception:  # noqa: BLE001 — one bad session can't stop the pass
                continue
            verdicts[title] = {"verdict": verdict, "why": why, "closes_at": at}
            if verdict == CLOSE:
                parent = getattr(inst, "Parent", "") or ""
                if parent not in srv.ENGINE.instances:
                    parent = str(
                        (store["orphans"].get(title) or {}).get("parent") or parent
                    )
                todo.append((title, inst, parent, why))
        with _LOCK:
            _VERDICTS.clear()
            _VERDICTS.update(verdicts)
        by_parent: Dict[str, List[Tuple[str, str]]] = {}
        failed_of: Dict[str, List[str]] = {}
        for title, inst, parent, how in todo[:MAX_PER_PASS]:
            row = by_title.get(title) or {}
            stale = _live_check(srv, inst, title, row)
            if stale:
                with _LOCK:
                    _VERDICTS[title] = {
                        "verdict": KEEP,
                        "why": stale,
                        "closes_at": None,
                    }
                continue
            watch = (
                _watch_record(srv, inst, title, parent, now)
                if (how in _HANDED_OFF)
                else None
            )
            entry = _close(srv, title, parent, how)
            if entry is None:
                continue
            closed.append(title)
            if watch is not None:
                _remember_pr(title, watch)
            by_parent.setdefault(parent, []).append((title, entry))
            if _report_status(row, store, title) == "failed":
                failed_of.setdefault(parent, []).append(title)
        for parent, done in by_parent.items():
            announce(parent, done, failed_of.get(parent, ()))
        _prune(disk.live | set(srv.ENGINE.instances), disk.tombstoned)
        watch_prs(srv, now, live=disk.live | set(srv.ENGINE.instances))
    except Exception as err:  # noqa: BLE001 — the sweep must never die
        _info("auto-close: pass failed (%s)", err)
    return closed


# --------------------------------------------------------------------------- #
# the PRs of closed handed-off workers
# --------------------------------------------------------------------------- #
def _watch_record(srv, inst, title: str, parent: str, now: float) -> Optional[dict]:
    """What :func:`watch_prs` needs to keep announcing a handed-off worker's
    PR once it is closed — read BEFORE the close (the worktree stays, but the
    row and the instance go). None when the branch can't be told."""
    try:
        g = _git()
        wt = inst.GetWorktreePath() or ""
        branch = g.git(wt, "symbolic-ref", "--short", "-q", "HEAD") or str(
            getattr(inst, "Branch", "") or ""
        )
        if not branch:
            return None
        try:
            info = srv._pr_info(wt, branch)  # the row's 60 s cache
        except Exception:  # noqa: BLE001
            info = None
        return {
            "branch": branch,
            "folder": wt,
            "repo": g.canonical_repo_root(wt) or "",
            "url": str((info or {}).get("url") or ""),
            "state": str((info or {}).get("state") or "").upper(),
            "parent": parent,
            "created_at": _created(inst),
            "closed_at": now,
            "checked_at": now,
        }
    except Exception:  # noqa: BLE001
        return None


def _remember_pr(title: str, rec: Mapping) -> None:
    try:
        with _Txn() as data:
            data["pr_watch"][title] = dict(rec)
    except Exception as err:  # noqa: BLE001 — bookkeeping, never the close
        _info("auto-close: remembering %s's PR failed (%s)", title, err)


def announce_pr(title: str, rec: Mapping, old: str, new: str, url: str) -> None:
    """``session.pr_state_changed`` for a CLOSED worker's PR — the event its
    live row would have sent (same ``session``/``old``/``new``/``data.url``;
    ``data.closed`` and ``data.parent`` say who carries it now). Also moves
    the live-row memory (``agent_state._LAST_PR_STATE``), so reopening the
    worker doesn't announce the same move twice. Never raises."""
    try:
        from backend.web.core import agent_state as _agent_state

        with _agent_state._LAST_PR_STATE_LOCK:
            _agent_state._LAST_PR_STATE[title] = (str(rec.get("branch") or ""), new)
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(
            "session.pr_state_changed",
            session=title,
            old=old,
            new=new,
            data={
                "url": url,
                "closed": True,
                "parent": str(rec.get("parent") or ""),
            },
        )
    except Exception:  # noqa: BLE001 — a notice must never break the sweep
        pass


def watch_prs(srv, now: float, live: Iterable[str] = ()) -> List[str]:
    """One look at the PRs of workers closed as handed off (``pr_watch`` in
    the store): each is asked at most every :data:`PR_WATCH_EVERY_S` through
    the same cached ``_pr_info`` its row used (at most
    :data:`PR_WATCH_PER_PASS` a pass), and a real move — OPEN → MERGED /
    CLOSED, or back — is announced like the live row would
    (:func:`announce_pr`). Stops watching once it merged or closed, after
    :data:`PR_WATCH_MAX_S`, or when nothing is left to ask from. A title live
    again (reopened) is skipped: its row speaks for it. → titles announced.
    Never raises."""
    announced: List[str] = []
    try:
        watched = dict(_load().get("pr_watch") or {})
    except Exception:  # noqa: BLE001
        return announced
    if not watched:
        return announced
    live = set(live)
    done: List[str] = []
    seen: Dict[str, dict] = {}
    asked = 0
    for title, rec in sorted(
        watched.items(), key=lambda kv: float(kv[1].get("checked_at") or 0.0)
    ):
        closed_at = float(rec.get("closed_at") or 0.0)
        if now - closed_at > PR_WATCH_MAX_S:
            done.append(title)
            continue
        if title in live:
            continue
        if now - float(rec.get("checked_at") or 0.0) < PR_WATCH_EVERY_S:
            continue
        if asked >= PR_WATCH_PER_PASS:
            break
        branch = str(rec.get("branch") or "")
        folder = next(
            (
                f
                for f in (str(rec.get("folder") or ""), str(rec.get("repo") or ""))
                if f and os.path.isdir(f)
            ),
            "",
        )
        if not branch or not folder:
            done.append(title)
            continue
        asked += 1
        try:
            info = srv._pr_info(folder, branch)
        except Exception:  # noqa: BLE001
            info = None
        new = str((info or {}).get("state") or "").upper()
        old = str(rec.get("state") or "").upper()
        url = str((info or {}).get("url") or rec.get("url") or "")
        upd = dict(rec, checked_at=now)
        if new:  # None = no PR or the lookup failed: never a move
            if old and new != old:
                announce_pr(title, rec, old, new, url)
                announced.append(title)
            upd.update(state=new, url=url)
            if new in ("MERGED", "CLOSED"):
                done.append(title)
                continue
        seen[title] = upd
    if not done and not seen:
        return announced
    try:
        with _Txn() as data:
            part = data["pr_watch"]
            for title in done:
                part.pop(title, None)
            for title, upd in seen.items():
                if title in part and _same(
                    _num(part[title].get("closed_at")), _num(upd.get("closed_at"))
                ):
                    part[title] = upd
    except Exception as err:  # noqa: BLE001
        _info("auto-close: PR watch not saved (%s)", err)
    return announced


async def run_loop(srv=None) -> None:
    """Drive :func:`tick` forever (started by the server lifespan). Waits out
    the boot quiet window first: the rows it reads are not settled before,
    and a restart must not read as a burst of closes."""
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
                runner = getattr(srv, "_in_bg_pool", None)
                await (runner(tick, srv) if runner else asyncio.to_thread(tick, srv))
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(TICK_SECONDS)
    finally:
        # Shutting down: hand the sweep to the other server now.
        _sleep.release_lease(LEASE)


# --------------------------------------------------------------------------- #
# undo
# --------------------------------------------------------------------------- #
async def undo(entry_ids: Iterable[str], srv=None) -> dict:
    """The toast's Undo: reopen each Recently closed entry and mark the
    reopened session Keep open, so the next pass leaves it be →
    ``{"reopened": [titles], "failed": {id: error}}``."""
    if srv is None:
        srv = _server()
    import json as _json

    reopened: List[str] = []
    failed: Dict[str, str] = {}
    for eid in entry_ids:
        eid = str(eid or "")
        if not eid:
            continue
        try:
            resp = await srv._reopen_closed_entry(eid)
            body = _json.loads(bytes(resp.body).decode("utf-8") or "{}")
        except Exception as err:  # noqa: BLE001
            failed[eid] = str(err)
            continue
        if resp.status_code >= 300:
            failed[eid] = str(body.get("error") or resp.status_code)
            continue
        title = str(body.get("title") or "")
        if not title:
            continue
        inst = srv.ENGINE.instances.get(title)
        try:
            set_keep_open(title, True, _created(inst) if inst is not None else None)
        except Exception as err:  # noqa: BLE001
            _info("auto-close undo %s: keep-open not saved (%s)", title, err)
        reopened.append(title)
    return {"reopened": reopened, "failed": failed}
