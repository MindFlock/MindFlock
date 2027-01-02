"""Recently-closed sessions: the undo store behind reopen / Ctrl+Z.

Ending a session (the ✕ button / Delete key) keeps its worktree on disk and
stashes the instance's serialized data here, so it can be reopened later as a
fresh agent session pointed at the same worktree. Persisted next to the engine
state in ``~/.mindflock/recently_closed.json``. Every closed session is kept
until it is reopened or forgotten. A deleted session's entry (``wiped``:
its folder is in Left over, and Reopen brings it back from there, branch
and uncommitted work included: finished_tidy.bring_back) is capped: the
newest :data:`WIPED_KEEP`, and any younger than :data:`WIPED_MIN_AGE_S`.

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
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from backend import config, gitutil, log, session
from backend.fsutil import stat_sig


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


#: ``(path, mtime_ns, size)`` of the store as last read or written whole and
#: well: a save that finds the file still like that skips reading it again.
_GOOD_SIG: "tuple | None" = None


def _sig(path: str, wrote: bool = False) -> "tuple | None":
    """The file's signature; ``wrote``: taken just after our own write, so
    an unsettled file's bytes are not vouched for (fsutil.stat_sig)."""
    try:
        st = os.stat(path)
        return (path,) + stat_sig(st, None if wrote else path)
    except OSError:
        return None


def _read(path: str) -> "tuple[list, bool]":
    """``(entries, ok)`` for the file at ``path``. A file that is not there
    is an empty store (``[], True``). One that is there and cannot be read as
    a JSON list is ``[], False``: damaged, which is NOT the same as empty."""
    try:
        with open(path) as f:
            items = json.load(f)
    except FileNotFoundError:
        return [], True
    except (OSError, ValueError):
        return [], False
    return (items, True) if isinstance(items, list) else ([], False)


def _load_recently_closed() -> list:
    """The stored entries. A store that cannot be read is not taken for an
    empty one: the last good copy (``<file>.bak``, kept by every save) is
    read instead, so the next save carries the history forward."""
    global _GOOD_SIG
    try:
        path = _path_fn()()
    except (OSError, ValueError):  # no store to name: nothing is recorded
        return []
    sig = _sig(path)  # before the read: a later write must not pass for it
    items, ok = _read(path)
    if ok:
        _GOOD_SIG = sig
        return items
    kept, bak_ok = _read(path + ".bak")
    if log.ErrorLog is not None:
        log.ErrorLog.Printf(
            "recently-closed store %s is unreadable; using %s",
            path,
            "its last good copy (%d entries)" % len(kept) if bak_ok else "nothing",
        )
    return kept if bak_ok else []


def _keep_what_is_there(path: str) -> None:
    """Before ``path`` is replaced: a readable store becomes ``<file>.bak``
    (a hard link, so the file itself is never away); an unreadable one is
    moved to ``<file>.unreadable`` and the ``.bak`` is left as it is — a
    damaged history is never written over, and never becomes the backup."""
    sig = _sig(path)
    if sig is None:
        return  # nothing there yet
    good = sig == _GOOD_SIG or _read(path)[1]
    bak = path + ".bak"
    if not good:
        os.replace(path, path + ".unreadable")
        if log.ErrorLog is not None:
            log.ErrorLog.Printf(
                "recently-closed store %s was unreadable; kept as %s.unreadable",
                path,
                path,
            )
        return
    try:
        try:
            os.unlink(bak)
        except FileNotFoundError:
            pass
        os.link(path, bak)
    except OSError:
        try:
            shutil.copyfile(path, bak)  # a filesystem with no hard links
        except OSError:
            pass


def _save_recently_closed(items: list) -> None:
    """Write the whole list, atomically: a temp file in the same directory,
    then ``os.replace``. A reader never sees a half-written file (it used to
    read a truncated one as "no entries", and the next save then replaced the
    whole list with one entry). What was there is kept first
    (:func:`_keep_what_is_there`)."""
    global _GOOD_SIG
    tmp = ""
    try:
        path = _path_fn()()
        folder = os.path.dirname(path) or "."
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(
            prefix=os.path.basename(path) + ".", suffix=".tmp", dir=folder
        )
        # One ``dumps`` (the C encoder), then one write: ``json.dump`` to a
        # file goes through the pure-Python encoder in small pieces, which
        # was most of what a close paid once the list was long (the store
        # keeps every closed session, so it only grows).
        text = json.dumps(items)
        with os.fdopen(fd, "w") as f:
            f.write(text)
        _keep_what_is_there(path)
        os.replace(tmp, path)
        tmp = ""
        _GOOD_SIG = _sig(path, wrote=True)
        from backend import fsutil

        fsutil.sweep_stale_temps(
            folder, os.path.basename(path) + ".", ".tmp", keep=path
        )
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


def _children_of(title: str) -> list:
    """``title``'s live workers → ``[{"title", "lineage_id"}]``."""
    try:
        live = dict(_server().ENGINE.instances)
    except Exception:  # noqa: BLE001 — no engine: none known
        return []
    return [
        {"title": t, "lineage_id": str(getattr(i, "LineageId", "") or "")}
        for t, i in sorted(live.items())
        if t != title and (getattr(i, "Parent", "") or "") == title
    ]


def give_children_back(engine, entry: dict, title: str) -> list:
    """The workers ``entry`` had when it closed are ``title``'s again → their
    titles. Only the same sessions (by identity), and only where the close
    left them (its own parent, or none): one given another parent since
    stays there. The caller holds ``engine.lock`` and saves."""
    was = str((entry.get("data") or {}).get("parent") or "")
    out = []
    for kid in entry.get("children") or []:
        if not isinstance(kid, dict):
            continue
        name = str(kid.get("title") or "")
        inst = engine.instances.get(name)
        lid = str(kid.get("lineage_id") or "")
        if inst is None or name == title or not lid:
            continue
        if str(getattr(inst, "LineageId", "") or "") != lid:
            continue
        if (getattr(inst, "Parent", "") or "") not in ("", was):
            continue
        inst.Parent = title
        out.append(name)
    return out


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
    # Its workers, by identity: a reopen gives those still running back
    # (:func:`give_children_back`).
    kids = _children_of(inst.Title)
    if kids:
        entry["children"] = kids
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
    # The title first: it is a string compare, and it rules out all but a
    # few entries. ``realpath`` then runs for those only — it used to run
    # once per stored entry on every close, which is what several closes at
    # once spent their time in.
    if e.get("title") != title:
        return False
    ef = e.get("folder") or ""
    if not key or not ef:
        return not key and not ef
    return ef == key or os.path.realpath(ef) == key


#: Deleted sessions' entries kept (newest first), and the age under which
#: one is never dropped.
WIPED_KEEP = 200
WIPED_MIN_AGE_S = 7 * 86400.0


def _closed_epoch(e: dict) -> float:
    import datetime as _dt

    v = e.get("closed_at")
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return _dt.datetime.fromisoformat(str(v)).timestamp()
    except (TypeError, ValueError):
        return 0.0


def cap_wiped(items: list, now: "float | None" = None) -> list:
    """``items`` (newest first) without the deleted sessions' entries past
    the newest :data:`WIPED_KEEP` that are older than
    :data:`WIPED_MIN_AGE_S`. A closed (reopenable) entry is never dropped;
    one whose date can't be read is kept."""
    now = time.time() if now is None else now
    out, n = [], 0
    for e in items:
        if isinstance(e, dict) and e.get("wiped"):
            n += 1
            ts = _closed_epoch(e)
            if n > WIPED_KEEP and ts and now - ts > WIPED_MIN_AGE_S:
                continue
        out.append(e)
    return out


#: Why a row has nothing left to reopen (``reopen_reason``).
NOTHING_TO_REOPEN = "its folder and its branch are gone"
#: The reason its project itself is gone (the folder it worked in is not
#: there, and the disk it was on is): nothing to make a folder again from.
PROJECT_GONE = "its folder and its project are gone"

#: Folders that hold disks (a missing repository right under one may be a
#: disk that isn't connected, not a deleted project).
_MOUNT_BASES = ("/Volumes", "/mnt", "/media", "/run/media")

#: (repo, branch) → (when asked, git's answer: True there, False a clean
#: "no such ref", None unsure). Asked again after this many seconds.
_BRANCH_TTL_S = 300.0
_branch_seen: dict = {}


def _branch_gone(repo: str, branch: str, now: float) -> bool:
    """``branch`` is gone from ``repo``: git's clean "no such ref" (exit 1)
    for the local branch, and no remote's copy of it as last fetched
    (``refs/remotes/<remote>/<branch>``: no network call) — a remote copy
    is something to reopen, Reopen can check it out again. A repository
    that isn't there or can't be read, a timeout, or anything else is
    unsure → False. Cached a few minutes: the list is read often."""
    if not repo or not branch or branch.startswith("-"):
        return False
    key = (repo, branch)
    hit = _branch_seen.get(key)
    if hit and now - hit[0] < _BRANCH_TTL_S:
        return hit[1] is False
    verdict = None
    if os.path.isdir(repo):
        cp = gitutil.git(
            ["rev-parse", "--verify", "--quiet", "refs/heads/" + branch],
            repo,
            timeout=10,
            stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        verdict = True if cp.returncode == 0 else False if cp.returncode == 1 else None
        if verdict is False:
            verdict = _on_a_remote(repo, branch)
    if len(_branch_seen) > 2000:
        _branch_seen.clear()
    _branch_seen[key] = (now, verdict)
    return verdict is False


def _on_a_remote(repo: str, branch: str) -> "bool | None":
    """Whether a remote-tracking copy of ``branch`` is in ``repo``
    (``refs/remotes/*/<branch>``, the ``*`` one remote's name) → True,
    False for a clean none, None when git can't say."""
    cp = gitutil.git(
        [
            "for-each-ref",
            "--count=1",
            "--format=%(refname)",
            "refs/remotes/*/" + branch,
        ],
        repo,
        timeout=10,
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if cp.returncode != 0:
        return None
    return bool((cp.stdout or "").strip())


def nothing_to_reopen(e: dict, folder_back: bool, repo: str, now: float) -> str:
    """Why the Recently closed entry ``e`` has nothing left to reopen, or ""
    (the owner's rule, 2027-01-02): its folder can't come back
    (``folder_back`` False: not on disk, not rebuildable from a tidy, not in
    Left over or the Trash) AND its branch is gone (a clean no from git, for
    the local branch and for every remote's copy as last fetched). Unsure
    is reopenable."""
    if folder_back or e.get("in_place"):
        return ""
    if _project_gone(repo):
        return PROJECT_GONE
    branch = str(e.get("branch") or "")
    return NOTHING_TO_REOPEN if _branch_gone(repo, branch, now) else ""


def _project_gone(repo: str) -> bool:
    """The repository folder ``repo`` is surely gone: not there, while the
    folder it was in is (so its disk is connected), and that folder isn't
    where disks are attached. Anything unsure (no path, a relative one, a
    missing parent) → False."""
    if not repo or not os.path.isabs(repo) or os.path.lexists(repo):
        return False
    parent = os.path.dirname(os.path.normpath(repo))
    if not parent or not os.path.isdir(parent):
        return False
    norm = parent.rstrip("/") or "/"
    return not any(norm == b or norm.startswith(b + "/") for b in _MOUNT_BASES)


def repo_of(e: dict) -> str:
    """The repository the entry ``e`` worked in ("" for a general session)."""
    data = e.get("data") if isinstance(e.get("data"), dict) else {}
    if data.get("general"):
        return ""
    wt = data.get("worktree") if isinstance(data.get("worktree"), dict) else {}
    return str(wt.get("repo_path") or data.get("path") or e.get("repo") or "")


def reopen_check(e: dict, folder_back: bool, now: float) -> str:
    """:func:`nothing_to_reopen` with the entry's own repository; a general
    session (no repository: its folder is made again) is always reopenable.
    Both Recently closed lists (``/api/recently-closed``, ``/api/recent``)
    ask this one question."""
    data = e.get("data") if isinstance(e.get("data"), dict) else {}
    back = bool(folder_back or data.get("general"))
    return nothing_to_reopen(e, back, repo_of(e), now)


class RebuildError(Exception):
    """A Reopen couldn't make the row's folder again: ``status`` is what the
    reopen answers with, the message says why in a plain sentence."""

    def __init__(self, words: str, status: int = 409):
        super().__init__(words)
        self.status = status


#: One rebuild at a time: two presses of Reopen never make two folders.
_REBUILD_LOCK = threading.Lock()

#: Sibling names tried when something stands at the old path.
_SIBLINGS = 50


def _registered(repo: str) -> "dict":
    """git's worktree list of ``repo`` → ``{realpath: locked}``."""
    cp = gitutil.git(
        ["worktree", "list", "--porcelain"],
        repo,
        timeout=60,
        stdin=subprocess.DEVNULL,
    )
    out: dict = {}
    if cp.returncode != 0:
        return out
    for block in (cp.stdout or "").split("\n\n"):
        lines = block.splitlines()
        if lines and lines[0].startswith("worktree "):
            out[os.path.realpath(lines[0][len("worktree ") :])] = any(
                ln == "locked" or ln.startswith("locked ") for ln in lines
            )
    return out


def _branch_source(repo: str, branch: str) -> str:
    """What a rebuilt folder checks out: ``refs/heads/<branch>`` when the
    local branch is there, else a remote's copy as last fetched
    (``refs/remotes/<remote>/<branch>``, origin first), else ""."""
    if gitutil.ref_exists(repo, "refs/heads/" + branch, timeout=10):
        return "refs/heads/" + branch
    cp = gitutil.git(
        ["for-each-ref", "--format=%(refname)", "refs/remotes/*/" + branch],
        repo,
        timeout=10,
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    refs = sorted((cp.stdout or "").split()) if cp.returncode == 0 else []
    if not refs:
        return ""
    origin = "refs/remotes/origin/" + branch
    return origin if origin in refs else refs[0]


def _free_place(path: str, taken: dict) -> str:
    """``path`` when nothing stands there (git's note of a missing folder
    there doesn't count: it is cleared for this path), else the first free
    ``<path>-2``, ``-3``… that git doesn't list either."""
    if not os.path.lexists(path) and not taken.get(os.path.realpath(path)):
        return path
    for n in range(2, _SIBLINGS + 2):
        cand = "%s-%d" % (path, n)
        if not os.path.lexists(cand) and os.path.realpath(cand) not in taken:
            return cand
    return ""


def is_worktree_folder(path: str) -> bool:
    """Whether ``path`` is a folder git can work in (it has its ``.git``):
    a folder there without one is something else standing at the path."""
    return (
        bool(path)
        and os.path.isdir(path)
        and os.path.lexists(os.path.join(path, ".git"))
    )


def stands_in(e: dict, path: str) -> bool:
    """Whether the folder at ``path`` is something else standing where the
    worktree session ``e``'s folder was: the row names its repository and
    branch, and the folder has no ``.git`` (a worktree always has one)."""
    data = e.get("data") if isinstance(e.get("data"), dict) else {}
    if data.get("general") or not may_rebuild(e):
        return False
    if not repo_of(e) or not e.get("branch"):
        return False
    return os.path.isdir(path) and not is_worktree_folder(path)


def may_rebuild(e: dict) -> bool:
    """A row Reopen makes a folder for when its own is gone: a worktree
    session's (never an in-place one's: that folder is the person's own), or
    a General session's. One whose folder waits in Left over or the Trash
    is brought back from there instead."""
    data = e.get("data") if isinstance(e.get("data"), dict) else {}
    if data.get("general"):
        return True
    return not (e.get("in_place") or data.get("in_place"))


def rebuild_folder(e: dict, path: str) -> dict:
    """Make the Recently closed row ``e``'s folder again; its own (``path``)
    is gone (the owner's ruling, 2027-01-02):

    * a worktree session: a new worktree of its repository at ``path``, or
      at the first free sibling name when something stands there, on its
      branch — the local one, else a remote's copy as last fetched (no
      network), from which the local branch is made first;
    * a General session: its folder under the General root, made again.

    → ``{"path", "from", "conversation": "resumed"|"fresh", "words"}``;
    the agent picks up its conversation where the provider can find it (the
    same folder, or carried to the new one, ``carries_conversation``), else
    starts fresh there. Raises :class:`RebuildError` with a plain sentence:
    its repository gone or unreadable, no branch anywhere, its branch open
    in another folder, a full disk, no free name."""
    data = e.get("data") if isinstance(e.get("data"), dict) else {}
    title = str(e.get("title") or data.get("title") or "it")
    program = str(data.get("program") or "")
    if data.get("general"):
        from backend.session import general as _general

        if not path or not _general.IsGeneralFolder(path):
            raise RebuildError(
                "%s's folder is gone and wasn't in MindFlock's General folder, "
                "so it isn't made again." % title,
                410,
            )
        with _REBUILD_LOCK:
            os.makedirs(path, exist_ok=True)
        return _rebuilt(title, program, path, path, "", "as an empty folder")
    repo = repo_of(e)
    branch = str(e.get("branch") or "")
    if not repo or not os.path.isdir(repo):
        raise RebuildError(
            "%s's folder is gone, and so is its project %s, so there is nothing "
            "to make it again from." % (title, repo or "(unknown)"),
            410,
        )
    if not path:
        raise RebuildError(
            "%s has no folder on record, so it can't be reopened." % title
        )
    with _REBUILD_LOCK:
        if is_worktree_folder(path):  # made meanwhile (another press): use it
            return _rebuilt(title, program, path, path, "", "")
        listed = gitutil.git(
            ["rev-parse", "--git-dir"], repo, timeout=10, stdin=subprocess.DEVNULL
        )
        if listed.returncode != 0:
            raise RebuildError(
                "%s's folder is gone and its project %s can't be read as a git "
                "repository, so it isn't made again." % (title, repo),
                410,
            )
        src = _branch_source(repo, branch) if branch else ""
        if not src:
            raise RebuildError(
                "%s's folder and its branch %s are gone, so there is nothing to "
                "reopen." % (title, branch or "(none)"),
                410,
            )
        parent = os.path.dirname(path)
        if not os.path.isdir(parent):
            raise RebuildError(
                "%s's folder can't be made again: the folder it was in, %s, isn't "
                "there (a disk that isn't connected?)." % (title, parent)
            )
        from backend.web.core import finished_tidy as _tidy
        from backend.web.core import removals

        if _tidy._free_bytes(parent) < _tidy.MIN_FREE_BYTES:
            raise RebuildError(
                "The disk is full, so %s's folder can't be made again yet. Free "
                "some space and reopen it again." % title,
                507,
            )
        taken = _registered(repo)
        if taken.get(os.path.realpath(path)) is False:
            # git still lists the folder deleted by hand (or the one now
            # standing there, without a .git): only that note goes, so its
            # branch is free again — never a locked one (a held folder's),
            # never the folder standing there.
            removals.forget(
                repo,
                path,
                "a Reopen makes its missing folder again",
                stand_in=os.path.lexists(path),
            )
            taken = _registered(repo)
        where = _free_place(path, taken)
        if not where:
            raise RebuildError(
                "%s's folder can't be made again: %s and its next %d names are all "
                "taken." % (title, path, _SIBLINGS)
            )
        made_branch = ""
        if not src.startswith("refs/heads/"):
            cp = gitutil.git(
                ["branch", "--no-track", branch, src],
                repo,
                timeout=30,
                stdin=subprocess.DEVNULL,
            )
            if cp.returncode != 0:
                raise RebuildError(
                    "%s's folder can't be made again: its branch %s couldn't be "
                    "made from %s (%s)."
                    % (title, branch, src[len("refs/remotes/") :], _last(cp))
                )
            made_branch = src[len("refs/remotes/") :]
            # It follows the copy it came from where that remote is set up
            # (a ref alone, with no remote, follows nothing): best effort.
            gitutil.git(
                ["branch", "--set-upstream-to=" + made_branch, branch],
                repo,
                timeout=30,
                stdin=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        cp = gitutil.git(
            ["worktree", "add", where, branch],
            repo,
            timeout=600,
            stdin=subprocess.DEVNULL,
        )
        if cp.returncode != 0:
            why = _last(cp)
            if "already checked out" in why or "already used by worktree" in why:
                raise RebuildError(
                    "%s can't be reopened on its branch %s: that branch is open "
                    "in another folder now (%s)." % (title, branch, why)
                )
            raise RebuildError(
                "%s's folder couldn't be made again at %s: %s." % (title, where, why)
            )
    try:  # its setup (dependencies, hooks), as for a put-away folder put back
        from backend.web.core import worktree_setup as _wts

        _wts.start_setup(title, repo, where)
    except Exception:  # noqa: BLE001 — the agent can still start
        pass
    return _rebuilt(title, program, path, where, made_branch, "")


def _last(cp) -> str:
    lines = ((cp.stderr or "") + "\n" + (cp.stdout or "")).strip().splitlines()
    return lines[-1].strip() if lines else "git failed"


def _rebuilt(
    title: str, program: str, old: str, where: str, remote: str, how: str
) -> dict:
    """The rebuild's answer, and its conversation carried when it can be."""
    conversation = "fresh"
    try:
        from backend import providers

        prov = providers.resolve(program) if program else None
    except Exception:  # noqa: BLE001
        prov = None
    try:
        can_resume = bool(prov is not None and prov.launcher_spec().resume_flag)
    except Exception:  # noqa: BLE001
        can_resume = False
    if can_resume:
        if where == old:
            conversation = "resumed"
        elif prov.carries_conversation():
            try:
                prov.carry_workdir(old, where)
                conversation = "resumed"
            except Exception:  # noqa: BLE001 — it starts fresh instead
                conversation = "fresh"
    made = how or (
        "from its branch's copy on %s (as last fetched)" % remote
        if remote
        else "from its branch"
    )
    words = "Its folder was gone, so it was made again %s%s; %s." % (
        made,
        "" if where == old else " at %s (something else was at %s)" % (where, old),
        (
            "the agent picks up its conversation"
            if conversation == "resumed"
            else "the agent starts fresh (its conversation can't follow it there)"
        ),
    )
    try:
        from backend import log

        if log.InfoLog is not None:
            log.InfoLog.Printf("reopen %s: %s", title, words)
    except Exception:  # noqa: BLE001
        pass
    return {
        "path": where,
        "from": remote or "",
        "conversation": conversation,
        "words": words,
    }


def stale_unreopenable(e: dict, now: float) -> bool:
    """A row with nothing to reopen leaves the list on its own once older
    than :data:`WIPED_MIN_AGE_S`, the deleted sessions' age rule (one whose
    date can't be read stays). Asked only for :data:`NOTHING_TO_REOPEN`:
    a row whose project is gone (:data:`PROJECT_GONE`) stays listed."""
    ts = _closed_epoch(e)
    return bool(ts) and now - ts > WIPED_MIN_AGE_S


#: The notice of rows the age rule took off the list, kept until the person
#: has seen it (:func:`removed_notice`).
REMOVED_NOTICE = "recently_closed_removed.json"


def _notice_path() -> str:
    return os.path.join(os.path.dirname(_path_fn()()), REMOVED_NOTICE)


def forget_stale(ids, now: "float | None" = None) -> int:
    """Take the rows ``ids`` (each with nothing to reopen and past the age
    rule, :func:`stale_unreopenable`) off the list → how many went. Each
    one that went is one line in removals.log (the entry's closed_at and
    why; no title, nor the id, which starts with the title), and they are
    counted in the notice the list shows once (:func:`removed_notice`): a
    list that shrinks on its own says so."""
    gone = {i for i in ([ids] if isinstance(ids, str) else (ids or ())) if i}
    if not gone:
        return 0
    took: list = []

    def _drop(items: list):
        kept = []
        for e in items:
            if isinstance(e, dict) and e.get("id") in gone:
                took.append(e)
            else:
                kept.append(e)
        return kept if took else None

    update(_drop)
    if not took:
        return 0
    from backend.web.core import removals

    for e in took:
        removals._log(
            "forget a Recently closed row",
            "closed_at=%s" % (e.get("closed_at") or "?"),
            "%s, and it was closed more than %d days ago"
            % (NOTHING_TO_REOPEN, int(WIPED_MIN_AGE_S // 86400)),
            "done",
        )
    _add_to_notice(len(took), time.time() if now is None else now)
    return len(took)


def _read_notice() -> dict:
    try:
        with open(_notice_path(), encoding="utf-8") as f:
            got = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(got, dict):
        return {}
    try:
        n = int(got.get("count") or 0)
        at = float(got.get("at") or 0)
    except (TypeError, ValueError):
        return {}
    return {"count": n, "at": at} if n > 0 else {}


def _add_to_notice(n: int, at: float) -> None:
    with _LOCK:
        got = _read_notice()
        data = {"count": int(got.get("count") or 0) + n, "at": at}
        path = _notice_path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".removed-")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(tmp, path)
        except OSError as exc:
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("recently closed: the removed-rows notice: %s", exc)


def removed_notice() -> "dict | None":
    """The rows the age rule took off the list since the person last saw
    it → ``{"count", "at" (the latest, epoch seconds), "words"}``, or None.
    It stays until :func:`removed_notice_seen` (the page that showed it
    says so), so a poll from another page never eats it."""
    got = _read_notice()
    if not got:
        return None
    n = got["count"]
    words = (
        "1 closed session with nothing left to reopen was removed from this list"
        if n == 1
        else "%d closed sessions with nothing left to reopen were removed from "
        "this list" % n
    )
    return {"count": n, "at": got["at"], "words": words}


def removed_notice_seen() -> bool:
    """The person saw the notice: it goes → whether there was one."""
    with _LOCK:
        try:
            os.remove(_notice_path())
            return True
        except FileNotFoundError:
            return False
        except OSError as exc:
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("recently closed: the removed-rows notice: %s", exc)
            return False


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
        return cap_wiped(kept)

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
