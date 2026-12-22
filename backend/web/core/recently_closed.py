"""Recently-closed sessions: the undo store behind reopen / Ctrl+Z.

Ending a session (the ✕ button / Delete key) keeps its worktree on disk and
stashes the instance's serialized data here, so it can be reopened later as a
fresh agent session pointed at the same worktree. Persisted next to the engine
state in ``~/.mindflock/recently_closed.json``. Every closed session is kept
until it is reopened or forgotten: there is no cap.

Split out of ``backend.web.server`` (which re-imports these names — the
recently-closed routes and tests reference them through the server namespace).

Entries can also carry a ``reason`` — why the session left, when it was not
the user closing it. The engine records one for a session it drops at load
because its folder AND its tmux are gone (:func:`record_missing_workspace`),
with ``branch_exists`` saying whether its branch survives in the repo, so a
session never disappears without a trace.
"""

from __future__ import annotations

import datetime as _datetime
import json
import os
import sys
import tempfile
import threading
import time

from backend import config, gitutil, log, session


def _server():
    """The ``backend.web.server`` module, imported lazily (it imports this
    module at startup, so a top-level import would be circular)."""
    from backend.web import server

    return server


#: ``reason`` of an entry the engine recorded for a session whose folder and
#: tmux were both gone at load (not reopenable — ``wiped`` is set too).
REASON_WORKSPACE_MISSING = "workspace missing"


def _path_fn():
    """``server._recently_closed_path`` when the server is loaded (tests patch
    it there), else this module's own — the engine records into this store
    while ``backend.web.server`` is still importing, where reaching for the
    half-built module would fail."""
    srv = sys.modules.get("backend.web.server")
    return getattr(srv, "_recently_closed_path", None) or _recently_closed_path


def _recently_closed_path() -> str:
    return os.path.join(config.GetConfigDir(), "recently_closed.json")


def _load_recently_closed() -> list:
    try:
        with open(_path_fn()()) as f:
            items = json.load(f)
        return items if isinstance(items, list) else []
    except (OSError, ValueError):
        return []


def _save_recently_closed(items: list) -> None:
    """Write the whole list, atomically: a temp file in the same directory,
    then ``os.replace``. A reader never sees a half-written file (it used to
    read a truncated one as "no entries", and the next save then replaced the
    whole list with one entry)."""
    tmp = ""
    try:
        path = _path_fn()()
        folder = os.path.dirname(path) or "."
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(
            prefix=os.path.basename(path) + ".", suffix=".tmp", dir=folder
        )
        with os.fdopen(fd, "w") as f:
            json.dump(items, f)
        os.replace(tmp, path)
        tmp = ""
    except OSError as err:  # noqa: BLE001
        if log.ErrorLog is not None:
            log.ErrorLog.Printf("failed to save recently-closed: %v", err)
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass


#: One lock around every read-modify-write of the store. Reentrant: a
#: callback passed to :func:`update` may call another helper that takes it.
_LOCK = threading.RLock()


def _io(srv=None):
    """``(load, save)``: the server namespace's when it is loaded (the routes
    and tests reach the store through it), else this module's own. ``srv`` is
    a caller's own server object (the drivers are handed one)."""
    if srv is None:
        srv = sys.modules.get("backend.web.server")
    return (
        getattr(srv, "_load_recently_closed", None) or _load_recently_closed,
        getattr(srv, "_save_recently_closed", None) or _save_recently_closed,
    )


def update(fn, srv=None):
    """Read the list, hand it to ``fn`` and write back what ``fn`` returns,
    all under the store's lock — the only way to change the store. ``fn``
    returns the new list, or None to leave the file untouched. Returns what
    ``fn`` returned.

    Every writer goes through here, so two closes at once cannot drop each
    other's entry and a reopen cannot write back a list it read before a
    close. ``fn`` must be quick (no subprocess, no network): closes wait on
    this lock."""
    load, save = _io(srv)
    with _LOCK:
        new = fn(list(load()))
        if new is not None:
            save(new)
        return new


def remove(ids) -> None:
    """Drop the entries whose ``id`` is in ``ids`` (one id or several),
    keeping every other entry as it is on disk now."""
    gone = {ids} if isinstance(ids, str) else set(ids or ())
    if not gone:
        return

    def _drop(items: list):
        kept = [e for e in items if not (isinstance(e, dict) and e.get("id") in gone)]
        return kept if len(kept) != len(items) else None

    update(_drop)


def _hidden_by_of(title: str) -> str:
    """The session's web-metadata hidden flag ("" when none), stashed so a
    reopen can restore it; never raises."""
    try:
        from backend.web.core import hidden_sessions as _hs

        return _hs.hidden_by(title) or ""
    except Exception:  # noqa: BLE001
        return ""


def _person_of(title: str) -> str:
    """The person ``title`` was created for (core.person_sessions), or ""."""
    try:
        from backend.web.core import person_sessions as _ps

        return _ps.person(title) or ""
    except Exception:  # noqa: BLE001
        return ""


def _shared_branch_of(title: str) -> dict:
    """The session's shared-branch record ({remote, branch}) or {} — stashed so
    a reopened session keeps working on the branch it shared. Never raises."""
    try:
        from backend.web.core import shared_branch as _sb

        return dict(_sb.shared(title) or {})
    except Exception:  # noqa: BLE001
        return {}


def _closed_entry(inst, wiped: bool = False) -> "dict | None":
    """The Recently closed entry for ``inst`` as it is now, or None when it
    does not serialize (logged). Reads the instance and its per-title stores;
    writes nothing."""
    try:
        data = inst.ToInstanceData().to_dict()
    except Exception as err:  # noqa: BLE001
        if log.ErrorLog is not None:
            log.ErrorLog.Printf("record-closed %s: %v", inst.Title, err)
        return None
    # Reopen should bring it back as a running session, not paused/loading.
    data["status"] = int(session.Running)
    try:
        folder = inst.GetWorktreePath() or inst.Path or ""
    except Exception:  # noqa: BLE001
        folder = getattr(inst, "Path", "") or ""
    entry = {
        "id": "%s-%d" % (inst.Title, int(time.time() * 1000)),
        "title": inst.Title,
        "branch": inst.Branch,
        "folder": folder,
        "in_place": bool(getattr(inst, "InPlace", False)),
        "provisioned": bool(getattr(inst, "Provisioned", False)),
        "closed_at": _datetime.datetime.now().astimezone().isoformat(),
        "wiped": bool(wiped),
        "hidden_by": _hidden_by_of(inst.Title),
        "shared_branch": _shared_branch_of(inst.Title),
        "person": _person_of(inst.Title),
        "data": data,
    }
    # Its chain, as it was before the close cancels it: a reopen of THIS
    # entry brings it back (flight_driver.restore_on_reopen).
    try:
        from backend.web.core import flights as _flights

        snap = _flights.removal_snapshot(inst.Title)
    except Exception:  # noqa: BLE001
        snap = None
    if snap:
        entry["flight"] = snap
    return entry


def _same_session(e, key, title) -> bool:
    """Whether stored entry ``e`` is an earlier close of the session with
    this ``title`` in the folder whose real path is ``key`` (None: no folder)."""
    ef = e.get("folder") or ""
    same_folder = (key and ef and os.path.realpath(ef) == key) or (not key and not ef)
    return bool(same_folder) and e.get("title") == title


def record_entries(entries: list) -> None:
    """Put ``entries`` (from :func:`_closed_entry`, oldest first) at the top
    of the store in ONE locked read-modify-write — what a bulk close uses so
    N sessions cost one file write.

    De-dupe: drop any prior entry for the SAME worktree dir AND title, so the
    newest close of a given session wins without a stale pile-up. Keying on the
    title too (not folder alone) is what lets a copy and its origin — which
    share one worktree — both stay recoverable, so Ctrl+Z can reopen each in
    turn instead of only the last one closed."""
    entries = [e for e in entries if e]
    if not entries:
        return
    keys = [
        (os.path.realpath(e["folder"]) if e.get("folder") else None, e.get("title"))
        for e in entries
    ]

    def _insert(items: list) -> list:
        kept = [
            e
            for e in items
            if not any(_same_session(e, key, title) for key, title in keys)
        ]
        for entry in entries:
            kept.insert(0, entry)
        return kept

    # Through the server module, as before the lock: its seams are how the
    # tests (and the routes) point the store somewhere else.
    update(_insert, _server())


def _record_closed(inst, wiped: bool = False) -> "dict | None":
    """Stash a closed session's serialized data. ``wiped`` records that the
    worktree was removed (listed but not reopenable; the orchestrator's
    Thread shows the worker as deleted, not closed). Returns the entry it
    wrote (None when the instance would not serialize)."""
    entry = _closed_entry(inst, wiped=wiped)
    if entry is not None:
        record_entries([entry])
    return entry


def _branch_exists(repo: str, branch: str) -> bool:
    """Whether ``branch`` is still a local branch of ``repo`` (one cheap
    ``git show-ref``). False when either is unknown or git fails."""
    if not repo or not branch or not os.path.isdir(repo):
        return False
    # No git / timeout = "can't say it does".
    return gitutil.ref_exists(repo, "refs/heads/" + branch, timeout=10)


def record_missing_workspace(data) -> None:
    """Record a session the engine dropped at load because its folder and its
    tmux session are both gone (``data`` is its serialized ``InstanceData``):
    a Recently closed entry with ``reason: "workspace missing"``, ``wiped``
    (nothing left to reopen) and ``branch_exists`` (whether the branch is
    still in the repo, so the work can be recovered by hand), plus a log
    line. Uses the module's own load/save (never the server namespace): this
    runs while the server module is still being imported. Never raises."""
    try:
        wt = getattr(data, "worktree", None)
        folder = (getattr(wt, "worktree_path", "") or "").strip()
        repo = (getattr(wt, "repo_path", "") or "").strip()
        branch = (
            getattr(data, "branch", "") or getattr(wt, "branch_name", "") or ""
        ).strip()
        exists = _branch_exists(repo, branch)
        try:
            payload = data.to_dict()
        except Exception:  # noqa: BLE001
            payload = {}
        entry = {
            "id": "%s-%d" % (data.title, int(time.time() * 1000)),
            "title": data.title,
            "branch": branch,
            "folder": folder,
            "in_place": bool(getattr(data, "in_place", False)),
            "provisioned": bool(getattr(data, "provisioned", False)),
            "closed_at": _datetime.datetime.now().astimezone().isoformat(),
            "wiped": True,
            "hidden_by": "",
            "reason": REASON_WORKSPACE_MISSING,
            "branch_exists": exists,
            "repo": repo,
            "data": payload,
        }
        if log.ErrorLog is not None:
            log.ErrorLog.Printf(
                "dropped session %s at load: workspace %s and its tmux are gone"
                " (branch %s %s); recorded in Recently closed",
                data.title,
                folder or "?",
                branch or "?",
                "still exists" if exists else "is gone",
            )
        # Same de-dupe as _record_closed: one entry per (folder, title).
        key = os.path.realpath(folder) if folder else None
        with _LOCK:
            kept = [
                e
                for e in _load_recently_closed()
                if not _same_session(e, key, data.title)
            ]
            kept.insert(0, entry)
            _save_recently_closed(kept)
    except Exception as err:  # noqa: BLE001 — recording must never break load
        if log.ErrorLog is not None:
            log.ErrorLog.Printf(
                "record missing workspace %s: %v", getattr(data, "title", "?"), err
            )


def closed_hint(title: str, now: "float | None" = None) -> "dict | None":
    """The newest Recently closed entry for ``title`` → ``{id, closed_at,
    minutes, sentence}`` — what a send that names a session which just left
    (an auto-closed worker) answers with: "tripwire-w1 was closed 3 min ago
    — reopen it (mindflock reopen tripwire-w1, or Recently closed in the
    sidebar) and try again". None when no entry has that title. Never
    raises."""
    import shlex

    try:
        entries = [
            e
            for e in _load_recently_closed()
            if isinstance(e, dict) and e.get("title") == title
        ]
    except Exception:  # noqa: BLE001
        return None
    if not entries:
        return None
    entry = max(entries, key=lambda e: str(e.get("closed_at") or ""))
    when = str(entry.get("closed_at") or "")
    minutes = None
    try:
        at = _datetime.datetime.fromisoformat(when).timestamp()
        minutes = max(0, int(((time.time() if now is None else now) - at) // 60))
    except (TypeError, ValueError):
        pass
    if minutes is None:
        ago = ""
    elif minutes == 0:
        ago = " just now"
    elif minutes < 120:
        ago = " %d min ago" % minutes
    else:
        ago = " %d h ago" % (minutes // 60)
    return {
        "id": str(entry.get("id") or ""),
        "closed_at": when,
        "minutes": minutes,
        "sentence": "%s was closed%s — reopen it (mindflock reopen %s, or "
        "Recently closed in the sidebar) and try again"
        % (title, ago, shlex.quote(title)),
    }


def annotate(entry_id: str, **fields) -> bool:
    """Add ``fields`` to the Recently closed entry ``entry_id`` (e.g. the
    ``last_reply`` of a session that closed itself). False when not found."""
    if not entry_id:
        return False
    found = []

    def _annotate(items: list):
        for e in items:
            if isinstance(e, dict) and str(e.get("id") or "") == entry_id:
                e.update(fields)
                found.append(e)
                return items
        return None

    update(_annotate)
    return bool(found)
