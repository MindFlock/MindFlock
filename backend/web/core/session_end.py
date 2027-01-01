"""Ending a session: the one function behind DELETE, /close, /cleanup, the
bulk end and the workspace delete.

Every way a session is ended on purpose used to be its own route body, and
the bodies drifted: DELETE skipped the Recently-closed record, /cleanup
removed a folder a second session (a copy) was still working in, and each
orphaned its children differently. :func:`end_session` is the single path:

* stop the agent (its tmux session and PTY) and the shell pane;
* ``wipe=False`` keeps the worktree and branch exactly as they are;
* ``wipe=True`` removes both — but only after :func:`folder_in_use` says no
  other live session has the same folder (compared by resolved real path),
  else :class:`FolderInUse` is raised and **nothing** has changed. A branch
  with commits that are nowhere else stays unless ``delete_branch`` says so
  (core.branch_keep, decided by the teardown);
* the session is **always** recorded in Recently closed, so an ended session
  can be found again whichever button ended it (a wiped one is listed with
  its folder gone);
* its children keep running: their ``Parent`` becomes the ended session's
  own parent (or none), so lineage never dangles, and they are reported back
  so the UI can tell the user.

**Two halves.** The *commit* (:func:`end_sessions`) is everything that
decides and records the end, and it is quick — no subprocess: the
folder-in-use refusal, the Recently closed record, a teardown journal entry,
the children's new parent, the registry pop, ``engine.save`` and the
``session.deleted`` event. When it returns the session is gone for every
reader and can be reopened. The *teardown*
(:mod:`backend.web.core.session_teardown`) is what takes time — stopping
tmux and reaping the process tree, removing the worktree, dropping the
per-title stores, the removal hooks — and runs behind the answer on its own
small pool, with retries, from the record the commit captured. ``wait=True``
(the default) runs it before returning, for callers that need the session
fully gone; the person's Close and Delete pass ``wait=False``.

The routes keep their paths and success shapes; they add the keys of the
returned dict. Server-side state (registry, per-title caches, red zones,
IDE window) is reached through the lazily imported server module, the way
the other ``core`` modules do, so the route tests' seams still apply.
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, Iterable, List, Optional

from backend import log


def _server():
    """The ``backend.web.server`` module, imported lazily (it imports this
    module at startup, so a top-level import would be circular)."""
    from backend.web import server

    return server


class SessionNotFound(LookupError):
    """``end_session`` was asked for a title that is not in the registry."""


class FolderInUse(RuntimeError):
    """A wipe was refused: other live sessions work in the same folder.

    ``sessions`` holds their titles; the route answers **409**
    ``{"error": "folder in use", "sessions": [...]}`` with it.
    """

    def __init__(self, sessions: List[str]):
        super().__init__("folder in use")
        self.sessions = list(sessions)

    def to_json(self) -> dict:
        return {"error": "folder in use", "sessions": list(self.sessions)}


class ShellBusy(RuntimeError):
    """A Delete was not gone ahead with: the session's Shell tab still runs
    programs the person started (session_reap.jobs_of: never a shell's own
    prompt helpers), and they are the person's (judge 14). The
    route answers **409** ``{"error": "shell busy", "programs": [names],
    "detached": [names]}``; the dialog offers "End them and delete"
    (``end_shell``), which ends them, or Cancel. Nothing has changed.

    ``others`` (judge 17, Z2): processes of this user that are not the
    session's but work inside its folder (the person's own terminal, a dev
    server started outside MindFlock). MindFlock never signals them; they
    are named, and alone they answer ``{"error": "in use", "others":
    [names]}``: "Delete anyway" (``anyway``) or Cancel."""

    def __init__(
        self,
        running: List[dict],
        detached: List[dict],
        here: Optional[List[dict]] = None,
        others: Optional[List[dict]] = None,
    ):
        super().__init__("shell busy" if running or here else "in use")
        self.running = list(running)
        self.here = list(here or ())
        self.others = list(others or ())
        mine = {int(r["pid"]) for r in self.here}
        self.detached = [r for r in detached if int(r.get("pid") or 0) not in mine]

    def to_json(self) -> dict:
        def names(rows: List[dict]) -> List[str]:
            # Each job by its own first process (``sleep``, ``vim``,
            # ``make``), not every compiler a build started.
            lead = [r for r in rows if r.get("leader", True)] or rows
            return sorted({r["command"] for r in lead})

        out = {
            "error": "shell busy" if self.running or self.here else "in use",
            "programs": names(self.running),
            "detached": names(self.detached),
            # Everything that would keep running in the folder that moves
            # (judge 15, X5; judge 17, Z2): the session's own and others.
            "here": sorted({r["command"] for r in self.here + self.others}),
        }
        if self.others:
            # Of those, what MindFlock didn't start: never signalled. Only
            # when there are some, so the body without them stays as it was.
            out["others"] = sorted({r["command"] for r in self.others})
        return out


def shell_busy(
    title: str,
    inst: Any = None,
    others_ok: bool = False,
    users: Optional[tuple] = None,
    siblings: Iterable[str] = (),
) -> Optional[ShellBusy]:
    """:class:`ShellBusy` when ``title``'s Shell tab runs programs the
    person started, or (``inst`` given, its folder moving: not an in-place
    session) anything from either pane would keep running inside its
    folder (judge 15, X5: :func:`session_reap.survivors_in`), or — unless
    ``others_ok`` (the person's "Delete anyway") — a process that is not
    the session's works inside it (judge 17, Z2: one
    :func:`session_reap.cwd_users` look; ``users`` is that look's answer
    when the caller made it for several sessions at once; ``siblings``:
    live sessions in the same folder, whose processes are theirs, not
    strangers'). None otherwise,
    also when nothing can be read: a look that couldn't run names no one
    and promises nothing."""
    from backend.session import tmux
    from backend.web.core import session_reap

    srv = _server()
    try:
        got = session_reap.shell_programs(srv._shell_tmux_name(title))
    except Exception:  # noqa: BLE001
        got = {"running": [], "detached": []}
    here: List[dict] = []
    others: List[dict] = []
    folder = _worktree_of(inst) if inst is not None else ""
    if folder and not getattr(inst, "InPlace", False):
        agent = tmux.to_mindflock_tmux_name(title)
        shell = srv._shell_tmux_name(title)
        try:
            here = session_reap.survivors_in(agent, shell, folder)
        except Exception:  # noqa: BLE001
            here = []
        if not others_ok:
            try:
                found, _looked = users or session_reap.cwd_users([folder])
                own = session_reap.session_pids(agent, shell)
                for sib in siblings:
                    own |= session_reap.session_pids(
                        tmux.to_mindflock_tmux_name(sib), srv._shell_tmux_name(sib)
                    )
                own |= {int(r["pid"]) for r in here}
                others = [
                    r for r in found.get(folder) or () if int(r["pid"]) not in own
                ]
            except Exception:  # noqa: BLE001
                others = []
    if not got["running"] and not here and not others:
        return None
    return ShellBusy(got["running"], got["detached"], here, others)


#: How long a resolved path is remembered. Short: it only has to span the
#: closes of one burst.
REAL_TTL_S = 5.0
_REAL: Dict[str, tuple] = {}
_REAL_MAX = 4096


def real_path(path: str, now: "float | None" = None) -> str:
    """``os.path.realpath(path)``, remembered for :data:`REAL_TTL_S`.

    The folder checks resolve every live session's worktree on every close;
    ten closes at once resolved the same paths a hundred times, and that is
    where they spent their time (each resolve is one ``lstat`` per path
    component). A session's worktree path does not change under it, so the
    answer is kept for a few seconds. Raises what ``realpath`` raises."""
    at = time.monotonic() if now is None else now
    hit = _REAL.get(path)
    if hit is not None and at - hit[1] < REAL_TTL_S:
        return hit[0]
    real = os.path.realpath(path)
    if len(_REAL) >= _REAL_MAX:
        _REAL.clear()
    _REAL[path] = (real, at)
    return real


def _worktree_of(inst: Any) -> str:
    try:
        return inst.GetWorktreePath() or ""
    except Exception:  # noqa: BLE001
        return ""


def folder_in_use(engine: Any, title: str, folder: str) -> List[str]:
    """Titles of every live instance other than ``title`` whose worktree is
    ``folder`` (both sides resolved with ``os.path.realpath``), sorted.

    The check behind refusing to remove a folder: a session made by
    "Duplicate session" runs in place in its origin's worktree, and one more
    can be adopted on the same directory by hand, so the folder belongs to all
    of them until the last one is gone.
    """
    if not folder:
        return []
    try:
        real = os.path.realpath(folder)
    except OSError:
        return []
    others = []
    for t, inst in list(engine.instances.items()):
        if t == title:
            continue
        wp = _worktree_of(inst)
        if not wp:
            continue
        try:
            if wp == folder or real_path(wp) == real:
                others.append(t)
        except OSError:
            continue
    return sorted(others)


def reparent_children(engine: Any, title: str) -> List[str]:
    """Move every child of ``title`` to ``title``'s own parent (or to none)
    and return their titles, sorted. The caller persists (``engine.save``).

    Children keep running when their parent is ended; only the link moves up
    one step, so an orchestrator's workers land under *its* orchestrator
    rather than dangling on a name the next session may take.
    """
    # Finished workers close themselves (core.auto_close): note which of them
    # lose the parent they were spawned by, with their report to it, before
    # the links move and its mailbox goes.
    from backend.web.core import auto_close as _auto_close

    _auto_close.note_parent_gone(
        dict(engine.instances), title, engine.instances.get(title)
    )
    with engine.lock:
        me = engine.instances.get(title)
        grand = (getattr(me, "Parent", "") or "") if me is not None else ""
        if grand == title or grand not in engine.instances:
            grand = ""
        kids = sorted(
            t
            for t, i in engine.instances.items()
            if t != title and (getattr(i, "Parent", "") or "") == title
        )
        for t in kids:
            engine.instances[t].Parent = grand
    return kids


def _removal_context(srv: Any, title: str, wipe: bool) -> Optional[dict]:
    """What the removal hooks need from NOW (session_removal.note_removal):
    the session's last row and its parent's creation time, and whether it was
    closed or deleted — read at the commit, because the teardown may run
    after the next tick has replaced the snapshot."""
    try:
        rows = {r.get("title"): r for r in srv._events.sessions_snapshot()}
        row = rows.get(title)
        parent_row = rows.get((row or {}).get("parent")) or {}
        return {
            "row": dict(row) if row else None,
            "parent_created": parent_row.get("created_at"),
            "how": "deleted" if wipe else "closed",
        }
    except Exception:  # noqa: BLE001 — the hook falls back to reading it itself
        return None


def _event_data(wipe: bool, scrub: bool, children: List[str]) -> Optional[dict]:
    data: Optional[dict] = None
    if not wipe:
        data = {"closed": True}
    elif scrub:
        data = {"cleaned": True}
    if children:
        data = dict(data or {}, children=list(children))
    return data


def end_sessions(
    engine: Any,
    titles: Iterable[str],
    *,
    wipe: bool,
    force: bool = False,
    scrub: bool = False,
    wait: bool = False,
    delete_branch: bool = False,
    pressed: bool = False,
    reap_shell: bool = False,
    _record_each: bool = False,
) -> dict:
    """Commit the end of every session in ``titles`` together: ONE Recently
    closed write, one journal write, one ``engine.save``. Then start each
    teardown (``wait``: and run them here before returning).

    Returns ``{"ended": [{"title", "wiped", "children"}], "in_use": {title:
    [sessions]}, "failed": {title: why}}``. Nothing is raised for one title's
    sake: an unknown title is in ``failed``, a refused wipe in ``in_use``,
    and neither has changed anything. Titles are judged in order, each as if
    the ones before it had already ended — two selected sessions that share
    a folder end exactly as two single ends in a row would.

    No subprocess runs here. Blocking all the same (file writes, the state
    lock): call it off the event loop.
    """
    from backend.web.core import recently_closed as _rc
    from backend.web.core import session_teardown as _teardown

    srv = _server()
    out: dict = {"ended": [], "in_use": {}, "failed": {}}
    seen: set = set()
    accepted: List[dict] = []
    for title in titles:
        if title in seen:
            continue
        seen.add(title)
        inst = engine.instances.get(title)
        if inst is None:
            out["failed"][title] = "instance not found: %s" % title
            continue
        wt = _worktree_of(inst)
        in_place = bool(getattr(inst, "InPlace", False))
        gone = {a["title"] for a in accepted}
        others = [t for t in folder_in_use(engine, title, wt) if t not in gone]

        # A. Refuse to pull the folder out from under a sibling — and change
        # nothing: no record, no kill, no registry change.
        # ...but only when the wipe would actually remove something: an in-place
        # session's folder is the user's own checkout (never removed), and a
        # folder that is already gone has nothing left to lose. Refusing those
        # would make a Duplicate copy undeletable while its origin runs, and a
        # "clean up missing" sweep fail for every session that shared the folder.
        if wipe and not force and not in_place and wt and os.path.isdir(wt):
            if others:
                out["in_use"][title] = sorted(others)
                continue
        accepted.append(
            {"title": title, "inst": inst, "wt": wt, "shared": bool(others)}
        )
    if not accepted:
        return out

    # The undo record FIRST, while the instance still serializes with its
    # worktree, branch and program intact. A wiped session is listed with its
    # folder gone (the page shows it as not reopenable); a kept one reopens.
    # It is on disk before the answer, so an Undo pressed at once finds it.
    if _record_each:
        for a in accepted:
            a["entry"] = srv._record_closed(a["inst"], wiped=wipe)
    else:
        for a in accepted:
            a["entry"] = _rc._closed_entry(a["inst"], wiped=wipe)
        _rc.record_entries([a["entry"] for a in accepted])

    # The teardown records, read off the instances while they are still
    # registered, and journalled BEFORE anything leaves the registry: from
    # here a crash cannot leave a tmux session or a folder nobody owns.
    records = []
    for a in accepted:
        entry = a.get("entry")
        a["record"] = _teardown.capture(
            engine,
            a["inst"],
            a["title"],
            wipe=wipe,
            scrub=scrub,
            force=force,
            shared=a["shared"],
            worktree=a["wt"],
            entry=entry if isinstance(entry, dict) else None,
            context=_removal_context(srv, a["title"], wipe),
            delete_branch=delete_branch,
            pressed=pressed,
            reap_shell=reap_shell,
        )
        records.append(a["record"])
    _teardown.register(records)
    from backend.web.core import launch_guard as _launch_guard

    for a in accepted:
        title = a["title"]
        # C. Children keep running under the ended session's own parent, so
        # the removal teardown finds nothing left to orphan.
        a["children"] = reparent_children(engine, title)
        with engine.lock:
            gone = engine.instances.pop(title, None)
            # A Start of it still under way stops its agent (core.launch_guard).
            _launch_guard.mark_ended(gone if gone is not None else a["record"].inst)
    # Merge-on-save with the ended titles excluded removes them from disk
    # without the stale-set rewrite that storage.DeleteInstance would do (which
    # would both clobber other processes' instances and reconstruct/attach
    # every other session via LoadInstances). The children's new parent is
    # saved by the same write. Synchronous: a crash after the answer must not
    # bring the session back.
    engine.save(exclude_titles={a["title"] for a in accepted})
    # The list API answers from the published snapshot while its titles match
    # the registry: take the ended rows out, so the read that follows
    # ``session.deleted`` is the cheap one. (The hooks' copy of each row was
    # read above, into the teardown record.)
    try:
        srv._events.drop_session_snapshot([a["title"] for a in accepted])
    except Exception:  # noqa: BLE001 — a slower first read, nothing else
        pass
    for a in accepted:
        title = a["title"]
        # In-memory only; everything on disk under the title goes with the
        # teardown. A recreated same-title session must start with a fresh
        # event baseline and branch baseline.
        srv._EVENT_SNAPSHOT.pop(title, None)
        srv._BUDGET_FIRED.pop(title, None)
        srv._LAST_BRANCH.pop(title, None)
        data = _event_data(wipe, scrub, a["children"])
        if data is None:
            srv._events.BUS.emit("session.deleted", session=title)
        else:
            srv._events.BUS.emit("session.deleted", session=title, data=data)
        out["ended"].append(
            {"title": title, "wiped": bool(wipe), "children": list(a["children"])}
        )
    for a in accepted:
        _teardown.start(a["record"], wait=wait)
    return out


def end_session(
    engine: Any,
    title: str,
    *,
    wipe: bool,
    force: bool = False,
    scrub: bool = False,
    wait: bool = True,
    delete_branch: bool = False,
    pressed: bool = False,
    end_shell: bool = False,
    anyway: bool = False,
) -> dict:
    """End the session ``title``; see the module docstring for the contract.

    ``wipe`` moves the worktree whole to the holding folder (Left over ›
    Put away) and drops the branch (``inst.Kill``); without it only
    the agent and shell panes are stopped. A branch with commits that are
    nowhere else stays unless ``delete_branch`` (core.branch_keep). ``force`` skips the folder-in-use
    refusal (the caller has confirmed the other sessions may lose the folder).
    ``scrub`` (the /cleanup route) additionally ``rmtree``s whatever ``Kill``
    left behind — never for an in-place session, whose folder is the user's
    own checkout. ``pressed``: a person pressed it (the routes): only then
    does the teardown end what the agent left in its pane
    (core.session_teardown ``Teardown.pressed``). A pressed wipe whose Shell
    tab runs programs raises :class:`ShellBusy` unless ``end_shell`` (the
    person pressed "End them and delete"): nothing has changed. So does one
    whose folder another program works in (``ShellBusy.others``), unless
    ``anyway`` (the person pressed "Delete anyway") or ``end_shell`` (the
    card that offered it named them too); they are never signalled.

    ``wait`` (the default) returns once the teardown has run too: tmux is
    stopped, the folder of a wipe is gone, the per-title stores are dropped.
    With ``wait=False`` it returns after the commit — the session is out of
    the registry and in Recently closed — and the teardown follows on its
    own pool (:mod:`backend.web.core.session_teardown`).

    Returns ``{"title", "wiped", "children"}``. Raises :class:`SessionNotFound`
    and :class:`FolderInUse`; everything else is logged, because the removal
    has already begun and must not be reported as failed by its housekeeping.
    Blocking: call it off the event loop.
    """
    if wipe and pressed and not end_shell and title in engine.instances:
        inst = engine.instances.get(title)
        wt = _worktree_of(inst)
        sibs = folder_in_use(engine, title, wt) if wt else []
        # A sibling session in the same folder: refused below as "folder in
        # use" first; when the wipe goes on anyway (forced, in place), the
        # siblings' own processes are no strangers in it.
        refused = (
            sibs and not force and not getattr(inst, "InPlace", False)
        ) and os.path.isdir(wt)
        busy = (
            None
            if refused
            else shell_busy(title, inst, others_ok=anyway, siblings=sibs)
        )
        if busy is not None:
            raise busy
    out = end_sessions(
        engine,
        [title],
        wipe=wipe,
        force=force,
        scrub=scrub,
        wait=wait,
        delete_branch=delete_branch,
        pressed=pressed,
        reap_shell=wipe and pressed and end_shell,
        _record_each=True,
    )
    if title in out["in_use"]:
        raise FolderInUse(out["in_use"][title])
    if not out["ended"]:
        raise SessionNotFound(title)
    return out["ended"][0]
