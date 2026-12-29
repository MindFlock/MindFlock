"""The slow half of ending a session, run behind the answer.

:func:`core.session_end.end_session` commits an end in a few milliseconds —
the session is recorded in Recently closed, its children moved up, it is out
of the registry and out of ``state.json`` — and hands a :class:`Teardown`
record to this module. The teardown does what takes time: stop the agent's
tmux session and the shell pane, reap the process tree the hangup left
behind, remove the worktree and branch (a Delete), close the IDE window, and
drop the per-title stores and run the removal hooks.

What keeps that safe:

* **The record, never the name.** A teardown acts on what it captured at the
  commit (the instance object, the tmux names, the worktree path). Titles
  come straight back, so before anything keyed by title or tmux name it
  checks that no *other* session has taken the title since
  (:func:`_namesake`), and leaves that work alone when one has.
* **Namesakes wait.** While a record is pending its tmux name is in
  :data:`ENDING`: ``_ensure_agent_session`` refuses to launch under it (a
  terminal socket reconnecting to a session that is ending must not start
  its agent again), the title pickers treat the title as taken, and Create,
  Reopen and Rename to that title first :func:`wait` for the teardown.
* **A journal.** Every record is written to ``teardowns.json`` before the
  session leaves the registry and removed when its teardown is done.
  :func:`replay` runs what is left at boot, so a crash between the answer
  and the teardown leaks neither a tmux session nor a folder.
* **Failures are said.** Each step is tried :data:`TRIES` times. A step that
  still fails emits ``session.teardown_failed {id, title, step, error}``
  and the record stays in the journal, listed by :func:`failed` (``GET
  /api/leftovers`` carries it as ``teardowns``) until :func:`retry` finishes
  it or :func:`dismiss` drops it.

Blocking callers — a flight's land step, auto-close, the workspace delete —
pass ``wait=True`` to ``end_session`` and get the old contract: everything
is gone when it returns.
"""

from __future__ import annotations

import concurrent.futures
import os
import shutil
import threading
import time
from typing import Any, Callable, Dict, Iterable, List, Optional

from backend import config, log
from backend.fsutil import atomic_write_json, read_json
from backend.session import tmux

__all__ = [
    "ENDING",
    "ENDING_REFUSED",
    "Teardown",
    "capture",
    "dismiss",
    "drain",
    "failed",
    "is_ending",
    "pending",
    "register",
    "replay",
    "retry",
    "start",
    "wait",
]

#: What ``_ensure_agent_session`` answers for a tmux name in :data:`ENDING`.
ENDING_REFUSED = "session is closing"

#: Teardowns at once. Small on purpose: tmux is one single-threaded server
#: and a worktree removal holds its repository's lock, so more workers only
#: queue on those; and never a request thread.
WORKERS = 2
#: How often a step is tried, and the pause before each further try.
TRIES = 3
BACKOFF_S = (0.5, 2.0)
#: How long Create / Reopen / Rename wait for a pending teardown of the title
#: they want before giving up.
JOIN_TIMEOUT_S = 30.0
#: Run every teardown in the caller's thread (``start`` returns when it is
#: done). The test suite turns this on (tests/conftest.py) so a route test
#: can look at the result as soon as the route answers; a server never does.
INLINE = False

#: Pending teardowns (queued or running), by the agent's tmux session name.
ENDING: Dict[str, "Teardown"] = {}
#: Teardowns that failed for good this run, by record id (also in the journal).
_FAILED: Dict[str, "Teardown"] = {}
_LOCK = threading.RLock()
_SEQ = [0]
_POOL: Optional[concurrent.futures.ThreadPoolExecutor] = None


def _server():
    """The ``backend.web.server`` module, imported lazily (circular import)."""
    from backend.web import server

    return server


def _warn(fmt: str, *args) -> None:
    if log.ErrorLog is not None:
        log.ErrorLog.Printf(fmt, *args)


# --------------------------------------------------------------------------- #
# The record
# --------------------------------------------------------------------------- #
class Teardown:
    """One session's teardown, captured at the commit.

    ``inst`` (the instance object itself) and ``engine`` are kept in memory
    only; everything else is written to the journal, with the instance's
    serialized ``data`` so a wipe can be finished after a restart."""

    FIELDS = (
        "id",
        "title",
        "agent_tmux",
        "shell_tmux",
        "worktree",
        "in_place",
        "wipe",
        "scrub",
        "force",
        "shared",
        "delete_branch",
        "kept_branch",
        "created",
        "at",
        "entry_id",
        "done",
        "failed",
        "data",
    )

    def __init__(self, **kw: Any) -> None:
        self.id: str = str(kw.get("id") or "")
        self.title: str = str(kw.get("title") or "")
        self.agent_tmux: str = str(kw.get("agent_tmux") or "")
        self.shell_tmux: str = str(kw.get("shell_tmux") or "")
        self.worktree: str = str(kw.get("worktree") or "")
        self.in_place: bool = bool(kw.get("in_place"))
        self.wipe: bool = bool(kw.get("wipe"))
        self.scrub: bool = bool(kw.get("scrub"))
        self.force: bool = bool(kw.get("force"))
        #: Another live session worked in the same folder at the commit (a
        #: copy and its origin): the IDE window, the red-zone guard file, the
        #: code index and the trust entry stay.
        self.shared: bool = bool(kw.get("shared"))
        #: The Delete said so explicitly: its branch goes even with commits
        #: that are nowhere else. Without it such a branch stays
        #: (core.branch_keep; SPEC's command table).
        self.delete_branch: bool = bool(kw.get("delete_branch"))
        #: ``{"branch", "commits"}`` once the teardown kept the branch.
        self.kept_branch: Optional[dict] = kw.get("kept_branch") or None
        #: The instance's creation time (ISO text): how :func:`replay` tells
        #: the session this record ended from a later one of the same title.
        self.created: str = str(kw.get("created") or "")
        self.at: float = float(kw.get("at") or 0.0)
        #: The Recently closed entry the commit wrote ("" when unknown).
        self.entry_id: str = str(kw.get("entry_id") or "")
        self.done: List[str] = [str(s) for s in (kw.get("done") or [])]
        #: ``{"step", "error", "at"}`` once a teardown failed for good.
        self.failed: Optional[dict] = kw.get("failed") or None
        self.data: Optional[dict] = kw.get("data") or None
        # In memory only.
        self.inst: Any = kw.get("inst")
        self.engine: Any = kw.get("engine")
        #: Removal context for the hooks (session_removal.note_removal).
        self.context: Optional[dict] = kw.get("context")
        self.finished = threading.Event()
        #: First run, as opposed to a retry or a replay after a restart.
        self.first = True
        #: A wipe that left the folder on purpose (another session is in it).
        self.kept = False

    def to_json(self) -> dict:
        return {k: getattr(self, k) for k in self.FIELDS}

    def public(self) -> dict:
        """What ``GET /api/leftovers`` lists for a failed teardown."""
        f = self.failed or {}
        return {
            "id": self.id,
            "title": self.title,
            "folder": self.worktree,
            "wipe": self.wipe,
            "step": str(f.get("step") or ""),
            "error": str(f.get("error") or ""),
            "at": float(f.get("at") or self.at or 0.0),
        }


def _created_of(inst: Any) -> str:
    c = getattr(inst, "CreatedAt", None)
    try:
        return c.isoformat() if c is not None else ""
    except Exception:  # noqa: BLE001
        return str(c or "")


def capture(
    engine: Any,
    inst: Any,
    title: str,
    *,
    wipe: bool,
    scrub: bool = False,
    force: bool = False,
    shared: bool = False,
    worktree: str = "",
    entry: Optional[dict] = None,
    context: Optional[dict] = None,
    delete_branch: bool = False,
) -> Teardown:
    """The teardown record for ``inst``, read while it is still registered.
    Touches nothing: no file, no subprocess."""
    srv = _server()
    data = (entry or {}).get("data") if isinstance(entry, dict) else None
    if data is None:
        try:
            data = inst.ToInstanceData().to_dict()
        except (
            Exception
        ):  # noqa: BLE001 — a wipe after a restart needs it; nothing else does
            data = None
    with _LOCK:
        _SEQ[0] += 1
        seq = _SEQ[0]
    return Teardown(
        id="%s-%d-%d" % (title, int(time.time() * 1000), seq),
        title=title,
        agent_tmux=tmux.to_mindflock_tmux_name(title),
        shell_tmux=srv._shell_tmux_name(title),
        worktree=worktree,
        in_place=bool(getattr(inst, "InPlace", False)),
        wipe=wipe,
        scrub=scrub,
        force=force,
        shared=shared,
        delete_branch=delete_branch,
        created=_created_of(inst),
        at=time.time(),
        entry_id=str((entry or {}).get("id") or "") if isinstance(entry, dict) else "",
        data=data if isinstance(data, dict) else None,
        inst=inst,
        engine=engine,
        context=context,
    )


# --------------------------------------------------------------------------- #
# The journal
# --------------------------------------------------------------------------- #
def _journal_path() -> str:
    """``$MINDFLOCK_TEARDOWNS_FILE`` (tests point it at a tmp file), else
    ``<config dir>/teardowns.json``."""
    return os.environ.get("MINDFLOCK_TEARDOWNS_FILE") or os.path.join(
        config.GetConfigDir(), "teardowns.json"
    )


def _journal_load() -> List[dict]:
    try:
        items = read_json(_journal_path(), [])
    except Exception:  # noqa: BLE001
        return []
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def _journal_update(fn: Callable[[List[dict]], Optional[List[dict]]]) -> None:
    """One locked read-modify-write of the journal. Never raises: a journal
    that cannot be written costs the crash safety, not the teardown."""
    with _LOCK:
        try:
            new = fn(_journal_load())
            if new is None:
                return
            path = _journal_path()
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            atomic_write_json(path, new)
        except Exception as err:  # noqa: BLE001
            _warn("teardown journal: %v", err)


def _journal_put(records: Iterable[Teardown]) -> None:
    recs = {r.id: r.to_json() for r in records}
    if not recs:
        return

    def _put(items: List[dict]) -> List[dict]:
        return [i for i in items if i.get("id") not in recs] + list(recs.values())

    _journal_update(_put)


def _journal_drop(record_id: str) -> None:
    def _drop(items: List[dict]) -> Optional[List[dict]]:
        kept = [i for i in items if i.get("id") != record_id]
        return kept if len(kept) != len(items) else None

    _journal_update(_drop)


# --------------------------------------------------------------------------- #
# Pending records: who is ending, and waiting for them
# --------------------------------------------------------------------------- #
def register(records: Iterable[Teardown]) -> None:
    """Enter ``records`` in :data:`ENDING` and in the journal (one write for
    all of them). Call BEFORE the sessions leave the registry."""
    records = list(records)
    with _LOCK:
        for r in records:
            ENDING[r.agent_tmux] = r
    _journal_put(records)


def is_ending(tmux_name: str) -> bool:
    """Whether the agent tmux session ``tmux_name`` belongs to a session
    whose teardown is pending."""
    return tmux_name in ENDING


def _pending_for(title: str) -> Optional[Teardown]:
    return ENDING.get(tmux.to_mindflock_tmux_name(title)) if title else None


def pending(title: str) -> bool:
    """Whether a teardown of a session called ``title`` is queued or running
    (its tmux name, its folder and its per-title stores are not free yet)."""
    return _pending_for(title) is not None


def wait(title: str, timeout: Optional[float] = None) -> bool:
    """Wait for the pending teardown of ``title``, if there is one. True
    when none is pending any more (at once when none was), False when it is
    still running after ``timeout`` (default :data:`JOIN_TIMEOUT_S`) seconds.
    Blocking: off the event loop when :func:`pending` says there is one."""
    deadline = time.monotonic() + (JOIN_TIMEOUT_S if timeout is None else timeout)
    while True:
        rec = _pending_for(title)
        if rec is None:
            return True
        left = deadline - time.monotonic()
        if left <= 0:
            return False
        rec.finished.wait(min(left, 1.0))


def agent_gone(title: str, timeout: Optional[float] = None) -> bool:
    """Whether the agent of the last session called ``title`` has really
    stopped: its pending teardown (if any) ended within ``timeout`` seconds
    (:func:`wait`) and tmux ANSWERED that its session is not there. False
    while it is still closing, when its stop failed (the teardown is over,
    its tmux session still runs), or when tmux did not answer. Blocking:
    call it off the event loop."""
    if not title or not wait(title, timeout):
        return False
    return _tmux_gone(tmux.to_mindflock_tmux_name(title))


def start_refusal(title: str, timeout: Optional[float] = None) -> str:
    """The one guard every start path passes (``user_guards.check_start``,
    before a session exists): wait for the pending teardown of the last
    session called ``title``, so the new one never takes a tmux name, a
    folder or per-title state that is still being cleaned up. ``""`` when
    the title is free (at once when nothing was pending), else the sentence
    to refuse the start with. Blocking: call it off the event loop."""
    if not title or not pending(title):
        return ""
    if wait(title, timeout):
        return ""
    return "The last session called %s is still closing. Try again in a moment." % title


def drain(timeout: float = 30.0) -> bool:
    """Wait for every pending teardown (tests, shutdown). True when none is
    left."""
    deadline = time.monotonic() + timeout
    while True:
        with _LOCK:
            recs = list(ENDING.values())
        if not recs:
            return True
        left = deadline - time.monotonic()
        if left <= 0:
            return False
        recs[0].finished.wait(min(left, 0.5))


def _pool() -> concurrent.futures.ThreadPoolExecutor:
    global _POOL
    with _LOCK:
        if _POOL is None:
            _POOL = concurrent.futures.ThreadPoolExecutor(
                max_workers=WORKERS, thread_name_prefix="mf-teardown"
            )
        return _POOL


def start(record: Teardown, wait: bool = False) -> None:
    """Run ``record``'s teardown: in this thread when ``wait`` (or
    :data:`INLINE`), else on the teardown pool. Never raises."""
    if wait or INLINE:
        _run(record)
        return
    try:
        _pool().submit(_run, record)
    except Exception as err:  # noqa: BLE001 — pool shut down: do it here
        _warn("teardown %s: no pool (%v); running inline", record.title, err)
        _run(record)


# --------------------------------------------------------------------------- #
# The steps
# --------------------------------------------------------------------------- #
def _namesake(record: Teardown) -> bool:
    """Whether a DIFFERENT session has the record's title now. Then its tmux
    name and its per-title stores are that session's, not ours to touch."""
    engine = record.engine or _server().ENGINE
    cur = engine.instances.get(record.title)
    return cur is not None and cur is not record.inst


def _tmux_live(name: str) -> bool:
    from backend.web.core import agent_sessions as _as

    return _as.session_probe(name) == _as.PROBE_LIVE


def _tmux_gone(name: str) -> bool:
    """tmux ANSWERED that there is no session ``name`` (a probe with no
    answer is not "gone")."""
    from backend.web.core import agent_sessions as _as

    return _as.session_probe(name) == _as.PROBE_GONE


def _folder_users(record: Teardown) -> List[str]:
    """Live sessions working in the record's folder now."""
    from backend.web.core import session_end as _session_end

    engine = record.engine or _server().ENGINE
    users = _session_end.folder_in_use(engine, record.title, record.worktree)
    if not _namesake(record):
        return users
    # A namesake in the very folder counts too (folder_in_use skips the title).
    try:
        cur = engine.instances.get(record.title)
        wp = cur.GetWorktreePath() or ""
        if wp and os.path.realpath(wp) == os.path.realpath(record.worktree):
            users = sorted(set(users) | {record.title})
    except Exception:  # noqa: BLE001
        pass
    return users


def _reopenable_elsewhere(record: Teardown) -> bool:
    """Whether a Recently closed entry OTHER than this record's own still
    offers to reopen the record's folder (a later session used the same
    path and was closed, not deleted). Only asked on a retry or a replay."""
    try:
        real = os.path.realpath(record.worktree)
        for e in _server()._load_recently_closed():
            if not isinstance(e, dict) or e.get("wiped"):
                continue
            if record.entry_id and e.get("id") == record.entry_id:
                continue
            ef = str(e.get("folder") or "")
            if ef and os.path.realpath(ef) == real:
                return True
    except Exception:  # noqa: BLE001 — cannot tell: keep the folder
        return True
    return False


def _instance_of(record: Teardown) -> Any:
    """The instance to ``Kill``: the captured one, or (after a restart) one
    rebuilt from the journal's data, never attached to tmux."""
    if record.inst is not None:
        return record.inst
    if not record.data:
        return None
    from backend.session.instance import FromInstanceData
    from backend.session.storage import InstanceData

    # Never the registered instance of a namesake: _namesake compares by
    # identity, and this object is registered nowhere.
    record.inst = FromInstanceData(
        InstanceData.from_dict(dict(record.data)), attach=False
    )
    return record.inst


def _step_agent(record: Teardown, srv: Any) -> None:
    """Stop the agent: its tmux session by exact name, then whatever of the
    pane's process tree outlives the hangup (an MCP server that ignores a
    closed stdin). A Delete also removes the worktree and branch here,
    through the instance's own ``Kill``."""
    from backend.web.core import sleep as _sleep

    namesake = _namesake(record)
    tree: list = []
    if not namesake:
        try:
            tree = _sleep._pane_tree(record.agent_tmux)
        except Exception:  # noqa: BLE001
            tree = []
    wt = record.worktree
    if record.wipe:
        _wipe(record, srv, namesake)
    elif not namesake:
        # Keep the worktree: only the agent's tmux session (and PTY) goes.
        srv._kill_agent_session(record.title)
    if not namesake:
        if _tmux_live(record.agent_tmux):
            # Kill is a no-op for an instance that never finished starting.
            srv._kill_named_session(record.agent_tmux)
            if _tmux_live(record.agent_tmux):
                raise RuntimeError("the agent's tmux session is still running")
        if tree:
            _sleep._reap(tree)
    if record.wipe and wt and not record.in_place and not record.kept:
        if os.path.isdir(wt):
            raise RuntimeError("the folder could not be removed: %s" % wt)


def _wipe(record: Teardown, srv: Any, namesake: bool) -> None:
    wt = record.worktree
    record.kept = False
    removable = bool(wt) and not record.in_place and os.path.isdir(wt)
    if removable and not record.force:
        # Asked again, now: the refusal at the commit was true then, and a
        # session may have been started in the folder since.
        users = _folder_users(record)
        if users:
            record.kept = True
            _warn(
                "teardown %s: folder %s kept, in use by %s",
                record.title,
                wt,
                ", ".join(users),
            )
    if removable and not record.kept and not record.first:
        if _reopenable_elsewhere(record):
            record.kept = True
            _warn(
                "teardown %s: folder %s kept, a closed session can reopen it",
                record.title,
                wt,
            )
    if record.kept:
        if not namesake:
            srv._kill_agent_session(record.title)
        return
    if namesake:
        # The title — and with it the tmux name and very likely the branch
        # name — is another session's now. ``Kill`` works by those names, so
        # nothing is removed; the record stays listed until that session is
        # gone and a retry can tell what is whose.
        if removable:
            raise RuntimeError(
                "the name was taken again before the folder could be removed: %s" % wt
            )
        return
    # Red zones: drop the feed cursor/plan latches (titles are reused) and
    # tombstone the title so the reconcile loop can't re-adopt it while
    # Kill runs; when no other session shares the worktree, remove its
    # guard file. BEFORE Kill, while the worktree path still resolves the
    # way the guard file's name was derived from it. The worktree-scope
    # zones are settled AFTER Kill (after_kill), once we know whether the
    # folder is really gone — an in-place session's folder is the user's
    # own checkout and keeps its "This worktree" zones.
    inst = _instance_of(record)
    srv._red_zone_monitor.forget(
        record.title, wt, record.shared, worktree_removed=False, inst=inst
    )
    if inst is not None and not record.delete_branch:
        # A branch with commits that are nowhere else stays unless the
        # Delete said so (core.branch_keep): asked now, at the last moment.
        from backend.web.core import branch_keep as _keep

        risk = _keep.at_risk(inst)
        if _keep.holds_branch(risk):
            _keep.keep_on_kill(inst)
            record.kept_branch = risk
    if inst is not None:
        if removable:
            # A commit made off the branch is named by this folder alone.
            from backend.web.core import finished_tidy as _tidy

            try:
                named = _tidy.name_loose_commits(wt, str(inst.Branch or ""))
            except Exception as err:  # noqa: BLE001
                named = []
                _warn("teardown %s: loose commits not checked: %v", record.title, err)
            if named:
                _warn(
                    "teardown %s: commits off its branch kept as %s",
                    record.title,
                    ", ".join(named),
                )
    try:
        if inst is not None:
            inst.Kill()
    except Exception as err:  # noqa: BLE001
        # The checks after this step say whether anything is really left.
        _warn("kill error for %s: %v", record.title, err)
    if record.scrub and wt and not record.in_place:
        # Belt and braces over Kill: whatever it left (a worktree remove
        # that failed on a lock file, a clone it does not own) goes too.
        shutil.rmtree(wt, ignore_errors=True)
    # The dying agent's last Post hooks can recreate the feed file between
    # forget and Kill; and the zones go only with a folder that is gone.
    srv._red_zone_monitor.after_kill(record.title, wt, record.shared)


def _step_shell(record: Teardown, srv: Any) -> None:
    if _namesake(record):
        return
    # Most sessions never opened a shell: when tmux ANSWERS that there is no
    # such session there is nothing to kill, and the kill (a second tmux
    # process, a fifth of a plain close) is skipped. No answer is not "gone".
    if _tmux_gone(record.shell_tmux):
        return
    srv._kill_shell_session(record.title)
    if _tmux_live(record.shell_tmux):
        raise RuntimeError("the shell's tmux session is still running")


def _step_window(record: Teardown, srv: Any) -> None:
    # Keep the IDE window open if another live session (e.g. a copy) still
    # shares this worktree — only close it when this is the last one on the
    # dir. Same for the Atlas index and the ~/.claude.json trust entry, which
    # only a removed folder has no further use for.
    wt = record.worktree
    if record.shared or srv._worktree_in_use_by_other(wt, record.title):
        return
    if _namesake(record) and record.title in _folder_users(record):
        return
    srv._close_cursor_window(wt)
    if record.wipe and not record.kept:
        srv._code_outline.forget(wt)
        # GC the trust entry pre_trust_workdir seeded for this worktree
        # (G3) — guarded internally to MindFlock-owned paths only.
        srv._remove_trust_entry(wt)


def _step_state(record: Teardown, srv: Any) -> None:
    """The per-title stores and the removal hooks. Titles come straight back
    — a reopen restores this very one — so the rolling record goes with the
    session rather than lingering to be inherited. Skipped when a namesake
    has the title: what is stored under it now is that session's."""
    if _namesake(record):
        _warn(
            "teardown %s: the title was taken again; its state left alone", record.title
        )
        return
    from backend.web.core import session_removal as _removal

    title = record.title
    srv._aliases.drop(title)
    srv._forget_session_state(title)
    srv._ports.release(title)
    # The flock-wide teardown every removal runs (mailbox, autopilot record,
    # MCP run file, …). Its orphaning pass is a no-op here: the children
    # moved up at the commit.
    _removal.note_removal(title, record.context)
    try:
        srv._on_session_removed(title)
    finally:
        _removal.note_removal(title, None)


#: The steps, in order. Each is safe to run again.
STEPS = (
    ("agent", _step_agent),
    ("shell", _step_shell),
    ("window", _step_window),
    ("state", _step_state),
)


def _sleep_between(seconds: float) -> None:
    time.sleep(seconds)


def _run(record: Teardown) -> None:
    """Run the record's remaining steps, each up to :data:`TRIES` times; then
    drop it from :data:`ENDING`, and from the journal unless a step failed
    for good. Never raises."""
    srv = _server()
    failure: Optional[dict] = None
    try:
        for name, step in STEPS:
            if name in record.done:
                continue
            err: Optional[BaseException] = None
            for attempt in range(TRIES):
                if attempt:
                    _sleep_between(BACKOFF_S[min(attempt - 1, len(BACKOFF_S) - 1)])
                try:
                    step(record, srv)
                    err = None
                    break
                except Exception as e:  # noqa: BLE001
                    err = e
                    _warn(
                        "teardown %s: %s failed (try %d of %d): %v",
                        record.title,
                        name,
                        attempt + 1,
                        TRIES,
                        e,
                    )
            if err is None:
                record.done.append(name)
            elif failure is None:
                # Carry on with the other steps: a tmux session that will not
                # die is no reason to leave the stores behind too.
                failure = {
                    "step": name,
                    "error": str(err) or err.__class__.__name__,
                    "at": time.time(),
                }
    except BaseException as err:  # noqa: BLE001 — never lose the record
        failure = failure or {"step": "teardown", "error": str(err), "at": time.time()}
    finally:
        record.first = False
        record.failed = failure
        with _LOCK:
            if ENDING.get(record.agent_tmux) is record:
                ENDING.pop(record.agent_tmux, None)
            if failure is None:
                _FAILED.pop(record.id, None)
            else:
                _FAILED[record.id] = record
        if failure is None:
            _journal_drop(record.id)
        else:
            _journal_put([record])
        record.finished.set()
    if failure is not None:
        try:
            srv._events.BUS.emit(
                "session.teardown_failed",
                session=record.title,
                data={
                    "id": record.id,
                    "title": record.title,
                    "step": failure["step"],
                    "error": failure["error"],
                    "folder": record.worktree,
                    "wipe": record.wipe,
                },
            )
        except Exception as err:  # noqa: BLE001
            _warn("teardown %s: event not sent: %v", record.title, err)


# --------------------------------------------------------------------------- #
# Failed teardowns: list, retry, dismiss
# --------------------------------------------------------------------------- #
def failed() -> List[dict]:
    """Teardowns that failed for good and are still in the journal, oldest
    first: ``[{id, title, folder, wipe, step, error, at}]``."""
    with _LOCK:
        return sorted((r.public() for r in _FAILED.values()), key=lambda r: r["at"])


def retry(record_id: str, wait: bool = False) -> bool:
    """Run a failed teardown's remaining steps again. False when there is no
    such record, or the title's tmux name is busy with another teardown."""
    with _LOCK:
        rec = _FAILED.get(record_id)
        if rec is None or rec.agent_tmux in ENDING:
            return False
        _FAILED.pop(record_id, None)
        rec.failed = None
        rec.finished = threading.Event()
        ENDING[rec.agent_tmux] = rec
    start(rec, wait=wait)
    return True


def dismiss(record_id: str) -> bool:
    """Forget a failed teardown without finishing it (the person dealt with
    what was left by hand)."""
    with _LOCK:
        rec = _FAILED.pop(record_id, None)
    if rec is None:
        return False
    _journal_drop(record_id)
    return True


# --------------------------------------------------------------------------- #
# Boot
# --------------------------------------------------------------------------- #
def replay(engine: Any, wait: bool = False) -> int:
    """Finish the teardowns a crash (or a restart) interrupted: every record
    still in the journal. Returns how many were started.

    A record whose session is still registered — same title, same creation
    time — was written by a commit that never saved: the session was never
    ended, so the record (and the Recently closed entry it wrote) is dropped
    and the session stays. Everything else runs like a first teardown, except
    that the instance is rebuilt from the journal and a folder a later
    session used is kept."""
    started = 0
    for item in _journal_load():
        try:
            rec = Teardown(**{k: item.get(k) for k in Teardown.FIELDS})
        except Exception as err:  # noqa: BLE001
            _warn("teardown journal: bad record dropped: %v", err)
            _journal_drop(str(item.get("id") or ""))
            continue
        if not rec.id or not rec.title or not rec.agent_tmux:
            _journal_drop(rec.id)
            continue
        with _LOCK:
            if rec.agent_tmux in ENDING or rec.id in _FAILED:
                continue
        rec.engine = engine
        rec.first = False
        rec.failed = None
        live = engine.instances.get(rec.title)
        if live is not None and rec.created and _created_of(live) == rec.created:
            _warn("teardown %s: its close never finished; the session stays", rec.title)
            _journal_drop(rec.id)
            if rec.entry_id:
                try:
                    from backend.web.core import recently_closed as _rc

                    _rc.remove(rec.entry_id)
                except Exception:  # noqa: BLE001
                    pass
            continue
        with _LOCK:
            ENDING[rec.agent_tmux] = rec
        start(rec, wait=wait)
        started += 1
    return started
