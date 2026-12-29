"""Finished work leaves no folder behind, and nothing is ever lost.

Why: on the owner's Mac on 2026-12-28, ``~/.mindflock/worktrees`` held 197
folders (144 GB). 176 of them belonged to sessions closed hours before and
were kept only so Recently closed could reopen them; 173 of those were clean
with every commit on a branch. Each held about 1 GB of ``.venv`` /
``node_modules`` for 14 days so that a Reopen would find its folder.

A Reopen doesn't need the folder kept: it needs the folder BACK, at the same
path (an agent's conversation is filed under its working directory, so the
same path finds it again). So a finished session's folder goes, and Reopen
puts it back.

**When** (:func:`due`): a closed session an agent started (``spawned``),
:data:`WAIT_S` after its close — minutes, so an Undo is instant — and a
closed session the person started a day after (:data:`PERSON_WAIT_S`).
Work closed before this version first ran is the **backlog**
(:func:`backlog`): it never goes by itself unless the person chose
``cleanup.mode = auto``; the app asks once (``worktree_gc_driver``).
``cleanup.mode = off`` turns all of it off.

**What must hold** (:func:`check`, every rule a reason to keep, said in
plain words; when unsure, keep):

* the session is closed, not in place, not a General folder, and was not
  wiped; nothing live uses the folder (another session, a route, a team run,
  a queued prompt or launch, a live process — :class:`worktree_gc.Usage`);
* MindFlock made the folder: strictly under the worktrees root, a linked
  worktree (``.git`` is a file) that its repository still lists, not locked;
* no uncommitted change and no untracked file (``git status``) — except in
  the folder a finished move left (:func:`moved_away`): it may go while it
  is still at the tree it had as it went (``left_tree``) and the other
  computer still lists the copy; its uncommitted work is then pinned here
  too (a commit of that tree on top of its HEAD, under the same ref), the
  tree is checked again right before, and Reopen lays that work back as
  uncommitted files. Changed since, or that computer can't be asked: it
  stays;
* HEAD is on a branch, or a detached HEAD whose commit some branch or remote
  already has (a detached HEAD with commits of its own stays);
* no stash made on its branch or at its HEAD;
* no other git checkout inside it (git deletes ignored folders with the
  worktree);
* its gitignored files that exist nowhere else (``.env``, notes) are few and
  small enough to keep aside (:data:`KEEP_MAX_BYTES`) and could all be read.
  Rebuildable folders (``.venv``, ``node_modules``, caches) never count.

**The tidy** (:func:`tidy`), re-checked right before: the kept-aside files
are copied to ``<config>/kept-work/tidied/<id>/``, a hidden ref
``refs/mindflock/tidied/<id>`` pins its HEAD (so even a branch deleted later
loses nothing), the Recently closed entry is marked ``tidied`` — all BEFORE
anything is removed, so a crash at any point leaves either the folder or
everything needed to rebuild it — then plain ``git worktree remove`` (never
``--force``: git itself refuses a tree with changes). The BRANCH is never
deleted, nor the conversation, nor the Recently closed entry.

**The way back** (:func:`bring_back`), called by the one reopen every door
uses (``server._reopen_closed_entry``: Recently closed, Undo, a follow-up to
a closed session, Not done yet, sent-back work, the CLI, MCP, the phone):
``git worktree add`` at the SAME path from the branch (or, when the branch
was deleted meanwhile, a new branch of that name at the pinned commit), the
kept-aside files put back (over what a checkout hook made, never over a file
git tracks; a copy that can't go back stays kept), the worktree's
preparation (dependencies) started again, and the reopen goes on as before.
A path taken by something else, a missing repository or a full disk refuse
with the reason and change nothing; a half-made folder is taken back out.
"""

from __future__ import annotations

import datetime as _dt
import filecmp
import os
import re
import shutil
import threading
import time
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from backend.web.core import worktree_gc as gc

#: An agent's session: its folder goes this long after the close (an Undo
#: inside it finds the folder untouched).
WAIT_S = 10 * 60.0
#: A session the person started: a day after the close.
PERSON_WAIT_S = 24 * 3600.0
#: Gitignored files kept aside per folder at most; more keeps the folder.
KEEP_MAX_BYTES = 20 * 1024**2
#: A folder is put back only with at least this much free disk.
MIN_FREE_BYTES = 256 * 1024**2
#: Folders tidied per pass at most (the next pass goes on).
MAX_PER_PASS = 40
#: Between passes of the background loop.
INTERVAL_S = 120.0

KEPT_SUBDIR = "tidied"
REF_PREFIX = "refs/mindflock/tidied/"
#: The entry key, ``{"at", "head", "branch", "repo", "kept", "ref", "state"}``;
#: ``state`` is ``going`` until ``git worktree remove`` returned, then ``gone``.
MARK = "tidied"

#: Plain-words reasons a folder stays (``check`` returns one).
K_IN_PLACE = "it works in a folder of your own, not one MindFlock made"
K_GENERAL = "it is a General folder"
K_WIPED = "it was deleted already"
K_MISSING = "its folder is not there"
K_NOT_OURS = "MindFlock didn't make this folder"
K_NOT_WORKTREE = "it isn't a git worktree MindFlock can rebuild"
K_UNREGISTERED = "its repository no longer lists it"
K_LOCKED = "git has it locked"
K_IN_USE = "it is in use: %s"
K_UNCOMMITTED = "it has changes nobody committed"
K_UNTRACKED = "it has new files git doesn't track yet"
K_STATUS = "git couldn't say whether it has changes"
K_DETACHED = "it is on a detached commit no branch has"
K_STASH = "a stash was made on its branch"
K_NESTED = "it has another git checkout inside it"
K_IGNORED_BIG = (
    "its ignored files that exist nowhere else are too large to keep aside (%s)"
)
K_IGNORED_UNREAD = "its ignored files couldn't all be checked"
K_HIDDEN = "it has an edit git was told not to look at"
K_LOOSE = "it has a commit no branch has"
K_HEAD = "its commit couldn't be read"
K_MOVED_CHANGED = "it moved to another computer, and changed here since"
K_MOVED_UNSURE = (
    "it moved to another computer, which can't be asked now whether it still " "has it"
)
K_MOVED_PIN = "git couldn't keep its uncommitted work"
K_CAME_HOME_IGNORED = (
    "its session came back into a new folder, %s; this folder still holds files "
    "git ignores that are nowhere else (%s)"
)
K_CAME_HOME_GONE = (
    "its session came back into a new folder, %s, which is gone without its "
    "work kept: this folder keeps it"
)
K_CAME_HOME_FILTERED = (
    "its session came back into a new folder, %s; this folder holds the "
    "bytes of files a git filter changes, which differ there (%s)"
)
K_CAME_HOME_UNREAD = (
    "its session came back into a new folder, %s; the files git ignores here "
    "couldn't all be checked"
)

_lock = threading.Lock()
#: Folders just put back by a Reopen → when: the pass leaves them alone
#: for :data:`RESTORED_HOLD_S` (the reopen is still booting its agent).
_restored: Dict[str, float] = {}
RESTORED_HOLD_S = 30 * 60.0
#: Plain-words reasons the pass itself adds.
K_REOPENED = "it was reopened"
K_JUST_BACK = "it was just reopened"


# ------------------------------------------------------------------ entries


def folder_of(entry: dict) -> str:
    data = entry.get("data") if isinstance(entry.get("data"), dict) else {}
    wt = data.get("worktree") if isinstance(data.get("worktree"), dict) else {}
    return str(wt.get("worktree_path") or entry.get("folder") or "")


def repo_of(entry: dict) -> str:
    data = entry.get("data") if isinstance(entry.get("data"), dict) else {}
    wt = data.get("worktree") if isinstance(data.get("worktree"), dict) else {}
    return str(wt.get("repo_path") or "")


def closed_ts(entry: dict) -> float:
    try:
        return _dt.datetime.fromisoformat(str(entry.get("closed_at") or "")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def started_by_agent(entry: dict) -> bool:
    data = entry.get("data") if isinstance(entry.get("data"), dict) else {}
    return bool(data.get("spawned"))


def tidied(entry: dict) -> Optional[dict]:
    m = entry.get(MARK)
    return m if isinstance(m, dict) and m.get("head") else None


def due(entry: dict, now: Optional[float] = None) -> bool:
    """Whether ``entry``'s wait is over (agent: minutes, person: a day)."""
    now = time.time() if now is None else now
    ts = closed_ts(entry)
    if not ts:
        return False
    wait = WAIT_S if started_by_agent(entry) else PERSON_WAIT_S
    return now - ts >= wait


def backlog(entry: dict, since: float) -> bool:
    """Closed before this version first ran: it waits for the person."""
    ts = closed_ts(entry)
    return bool(since) and ts < since


def restorable(entry: dict) -> bool:
    """A Reopen can bring it back: its folder is there, or it was tidied and
    its repository is there to rebuild it from."""
    f = folder_of(entry)
    if f and os.path.isdir(f):
        return True
    m = tidied(entry)
    return bool(m) and os.path.isdir(str(m.get("repo") or ""))


# ------------------------------------------------------------------ the check


def _worktree_listed(repo: str, path: str) -> Tuple[bool, bool]:
    """``(listed, locked)`` for ``path`` in ``git worktree list`` of ``repo``."""
    cp = gc._git(repo, "worktree", "list", "--porcelain")
    if cp.returncode != 0:
        return False, False
    want = gc.norm(path)
    cur, locked = "", False
    for line in (cp.stdout or "").splitlines() + [""]:
        if line.startswith("worktree "):
            cur, locked = gc.norm(line[len("worktree ") :]), False
        elif line.startswith("locked"):
            locked = True
        elif not line.strip():
            if cur == want:
                return True, locked
            cur, locked = "", False
    return False, False


def _head(path: str) -> Tuple[str, str]:
    """``(branch, sha)`` of ``path``'s HEAD; branch "" when detached."""
    sha = gc._out(path, "rev-parse", "--verify", "HEAD") or ""
    ref = gc._git(path, "symbolic-ref", "-q", "HEAD")
    branch = ""
    if ref.returncode == 0:
        r = (ref.stdout or "").strip()
        branch = r[len("refs/heads/") :] if r.startswith("refs/heads/") else ""
    return branch, sha


def _held_elsewhere(repo: str, sha: str) -> bool:
    """Some branch or remote-tracking ref already has ``sha``."""
    cp = gc._git(
        repo,
        "for-each-ref",
        "--count=1",
        "--contains",
        sha,
        "--format=%(refname)",
        "refs/heads",
        "refs/remotes",
    )
    return cp.returncode == 0 and bool((cp.stdout or "").strip())


def _hidden_edits(path: str) -> bool:
    """A tracked file marked assume-unchanged or skip-worktree holds other
    bytes than git has (``git status`` never says so). Unsure: True."""
    cp = gc._git(path, "ls-files", "-v", "-z")
    if cp.returncode != 0:
        return True
    marked = [
        e[2:]
        for e in (cp.stdout or "").split("\0")
        if len(e) > 2 and (e[0].islower() or e[0] == "S")
    ]
    # A sparse checkout marks what it leaves out: those are not on disk.
    marked = [f for f in marked if os.path.lexists(os.path.join(path, f))]
    if len(marked) > 200:
        return True
    for f in marked:
        listed = gc._git(path, "ls-files", "-s", "-z", "--", ":(literal)" + f)
        want = (listed.stdout or "").split()
        if os.path.islink(os.path.join(path, f)):
            return True
        have = gc._git(path, "hash-object", "--", f)
        if listed.returncode != 0 or have.returncode != 0 or len(want) < 2:
            return True
        if (have.stdout or "").strip() != want[1]:
            return True
    return False


#: How the reflog of a worktree's HEAD names a commit made there. What a
#: rebase picks ("rebase (pick)") is not one: it lands on the branch.
_MADE_RE = re.compile(r"^(?:commit|cherry-pick|revert|am|merge)\b")


def loose_commits(
    path: str, repo: str, branch: str, landed: Optional[list] = None
) -> Optional[List[str]]:
    """The commits made in this folder that no branch has and that were never
    on its branch (made on a detached HEAD, or on a branch deleted since),
    newest first: only this folder's own reflog names them, and that goes
    with the folder. None when git couldn't say. An amended or rebased commit
    is on the branch's reflog, which stays."""

    def made(ref: str) -> Optional[List[Tuple[str, str]]]:
        cp = gc._git(path, "log", "-g", "--format=%H%x09%gs", ref, "--")
        if cp.returncode != 0:
            return None
        return [
            (ln.split("\t", 1)[0], ln.split("\t", 1)[-1])
            for ln in (cp.stdout or "").splitlines()
            if "\t" in ln
        ]

    here = made("HEAD")
    if here is None:
        return None
    known = {s for s, _ in (made("refs/heads/" + branch) or [])} if branch else set()
    out = []
    for sha, what in here:
        if sha in known or not _MADE_RE.match(what):
            continue
        known.add(sha)
        if not _held_elsewhere(repo, sha):
            out.append(sha)
    if out and branch:
        out = [sha for sha in out if not _work_landed(repo, sha, branch, landed)]
    return out


def _work_landed(repo: str, sha: str, branch: str, into: Optional[list]) -> bool:
    """Whether the work of a commit no branch has is in the branch (or its
    base) already, byte for byte: amended in the middle of a rebase and
    rebased again, or a side branch squash-merged into it and deleted
    (judge 12). Nothing is lost with it; its sha is noted in ``into`` so a
    ref under our own prefix can keep it anyway (:func:`keep_landed`)."""
    bases = ["refs/heads/" + branch] + [
        b for b in gc.base_refs(repo, "") if b != "refs/heads/" + branch
    ]
    try:
        found = bool(gc.merged_into(repo, sha, bases) or gc.landed(repo, sha, bases))
    except Exception:  # noqa: BLE001 — unsure: it counts
        return False
    if found and into is not None:
        into.append(sha)
    return found


#: Where the commits a folder made whose work landed in its branch are kept
#: by name when the folder goes (out of the branch list, never pushed).
LANDED_PREFIX = "refs/mindflock/landed/"


def keep_landed(path: str, branch: str) -> List[str]:
    """Name the commits of ``path`` whose work landed in ``branch``
    (:func:`loose_commits`' ``landed``) under :data:`LANDED_PREFIX` before
    the folder goes → the refs made."""
    repo = gc.main_repo_of(path)
    if not repo or not branch:
        return []
    landed: list = []
    loose_commits(path, repo, branch, landed)
    refs = []
    for sha in landed:
        ref = LANDED_PREFIX + sha
        if gc._git(repo, "update-ref", ref, sha).returncode == 0:
            refs.append(ref)
    return refs


def name_loose_commits(path: str, branch: str) -> List[str]:
    """Give each such commit a branch before the folder is deleted ("feat"
    → "feat-loose-1a2b3c4") → the branches made. A commit that another of
    them holds gets none of its own."""
    repo = gc.main_repo_of(path)
    if not repo:
        return []
    names = []
    for sha in loose_commits(path, repo, branch) or []:
        if _held_elsewhere(repo, sha):
            continue
        name = "%s-loose-%s" % (branch or "session", sha[:7])
        if gc._git(repo, "branch", "--", name, sha).returncode == 0:
            names.append(name)
    return names


def unseen_work(path: str, repo: str, branch: str) -> str:
    """The work in a folder that ``git status`` never shows and that goes
    with the folder: an edit git was told not to look at, or a commit no
    branch has → the plain-words reason it stays ("" when there is none).
    The one rule for every door that deletes a folder: "Clear it"
    (:func:`check`) and Disk cleanup (``worktree_gc._classify``, the look,
    the button and the automatic pass)."""
    if _hidden_edits(path):
        return K_HIDDEN
    if loose_commits(path, repo, branch) != []:
        return K_LOOSE
    return came_home_keeps(path, repo)


def _came_home(path: str) -> Optional[dict]:
    """The finished move whose session came back from ``path`` into a new
    folder (``placement_handoff.came_home_from``), else None."""
    try:
        from backend.web.core import placement_handoff as _ph

        return _ph.came_home_from(path)
    except Exception:  # noqa: BLE001
        return None


def came_home_keeps(path: str, repo: str) -> str:
    """A folder a session left and then came back from into a new folder
    (core.come_home: its files and index were never touched, only its HEAD
    let go of the branch) stays while it holds files git ignores that can't
    be made again and are nowhere else: not rebuilt output (node_modules,
    .venv, __pycache__, build, dist ...), not the same bytes as in the new
    folder or the main checkout (a copied ``.env``). Its uncommitted work
    goes only as moved work (``moved_away``), pinned. When git can't say,
    it stays. "" = no such move, or nothing held. Read-only."""
    m = _came_home(path)
    if not m:
        return ""
    new = str((m.get("came_home") or {}).get("folder") or "")
    risk = gc.at_risk_ignored(path, new, full=True)
    if not risk["complete"]:
        return K_CAME_HOME_UNREAD % (new or "?")
    # Tracked files whose bytes a git filter changes: git calls them clean,
    # yet those bytes may be only here.
    try:
        filtered = filtered_only_here(path, new) if os.path.isdir(new) else []
    except Exception:  # noqa: BLE001
        filtered = None
    if filtered is None:
        return K_CAME_HOME_UNREAD % (new or "?")
    if filtered:
        shown = ", ".join(filtered[:5]) + (
            " and %d more" % (len(filtered) - 5) if len(filtered) > 5 else ""
        )
        return K_CAME_HOME_FILTERED % (new or "?", shown)
    main = (
        repo if repo and os.path.isdir(repo) and gc.norm(repo) != gc.norm(path) else ""
    )
    files = [
        rel
        for rel in risk["files"]
        if not (
            main and gc._same_file(os.path.join(path, rel), os.path.join(main, rel))
        )
    ]
    if not files:
        return ""
    shown = ", ".join(files[:5]) + (
        " and %d more" % (len(files) - 5) if len(files) > 5 else ""
    )
    return K_CAME_HOME_IGNORED % (new or "?", shown)


def filtered_only_here(old: str, new: str) -> Optional[List[str]]:
    """Tracked files of ``old`` that a git filter covers (a clean filter
    that drops output, Git LFS) whose bytes are not the same file's in
    ``new``: git calls them unchanged, yet those bytes are only in ``old``.
    → their paths, or None when git can't say. Read-only (no locks)."""
    cp = gc._git(old, "ls-files", "-z")
    files = [p for p in (cp.stdout or "").split("\0") if p]
    if cp.returncode != 0 or not files:
        return None if cp.returncode != 0 else []
    chk = gc._git(
        old,
        "check-attr",
        "-z",
        "--stdin",
        "filter",
        input=("\0".join(files) + "\0").encode("utf-8", "surrogateescape"),
        text=False,
    )
    if chk.returncode != 0:
        return None
    parts = [x.decode("utf-8", "surrogateescape") for x in chk.stdout.split(b"\0")]
    out: List[str] = []
    for rel, value in zip(parts[0::3], parts[2::3]):
        a, b = os.path.join(old, rel), os.path.join(new, rel)
        if value in ("unspecified", "unset", "") or os.path.islink(a):
            continue
        # Unreadable, or not the same bytes there: only here.
        if os.path.isfile(a) and (os.path.islink(b) or not gc._same_file(a, b)):
            out.append(rel)
    return out


def check(entry: dict, usage: Optional[gc.Usage] = None) -> dict:
    """Whether ``entry``'s folder may go → ``{"ok", "why", "path", "repo",
    "branch", "head", "keep": [files to keep aside], "keep_bytes"}``. ``why``
    is the plain-words reason it stays ("" when ok). Read-only."""
    path = folder_of(entry)
    out: dict = {"ok": False, "why": "", "path": path, "repo": "", "branch": ""}
    out.update({"head": "", "keep": [], "keep_bytes": 0})

    def keep(why: str) -> dict:
        out["why"] = why
        return out

    data = entry.get("data") if isinstance(entry.get("data"), dict) else {}
    if entry.get("in_place") or data.get("in_place"):
        return keep(K_IN_PLACE)
    if data.get("general"):
        return keep(K_GENERAL)
    if entry.get("wiped"):
        return keep(K_WIPED)
    if not path or not os.path.isdir(path):
        return keep(K_MISSING)
    if os.path.islink(path) or not gc.strictly_under(path, gc.worktrees_root()):
        return keep(K_NOT_OURS)
    repo = gc.main_repo_of(path)
    if not repo or not os.path.isdir(repo):
        return keep(K_NOT_WORKTREE)
    out["repo"] = repo
    listed, locked = _worktree_listed(repo, path)
    if not listed:
        return keep(K_UNREGISTERED)
    if locked:
        return keep(K_LOCKED)
    if usage is not None:
        why = usage.using(path)
        if why:
            return keep(K_IN_USE % why)
    counts = gc.status_counts(path)
    if counts is None:
        return keep(K_STATUS)
    out["moved"] = None
    if counts["tracked"] or counts["untracked"]:
        # Uncommitted work stays, unless it is the folder a finished move
        # left, as it left, and the other computer still has the copy.
        moved, why = moved_away(entry, path)
        if moved is None:
            return keep(why or (K_UNCOMMITTED if counts["tracked"] else K_UNTRACKED))
        out["moved"] = moved
    branch, sha = _head(path)
    if not sha:
        return keep(K_HEAD)
    out["branch"], out["head"] = branch, sha
    if not branch and not _held_elsewhere(repo, sha):
        return keep(K_DETACHED)
    stashes = gc.stash_made_on(repo, branch, sha)
    if stashes is None or stashes:
        return keep(K_STASH)
    if gc.nested_checkout(path):
        return keep(K_NESTED)
    unseen = unseen_work(path, repo, branch)
    if unseen:
        return keep(unseen)
    risk = gc.at_risk_ignored(path, repo, full=True, output=True)
    if not risk["complete"]:
        return keep(K_IGNORED_UNREAD)
    files = list(risk["files"])
    total = 0
    for rel in files:
        try:
            total += os.lstat(os.path.join(path, rel)).st_size
        except OSError:
            return keep(K_IGNORED_UNREAD)
    if total > KEEP_MAX_BYTES:
        return keep(K_IGNORED_BIG % gc._human_bytes(total))
    out["keep"], out["keep_bytes"] = files, total
    out["ok"] = True
    return out


def moved_away(entry: dict, path: str) -> Tuple[Optional[dict], str]:
    """Whether ``path``, with uncommitted work, may go as moved work →
    ``({"id", "tree", "where"}, "")``; ``(None, why)`` when a move left it
    but it must stay; ``(None, "")`` when no finished move left it.

    It may go only when a finished move left this very folder
    (``left_folder``), the folder is still at the tree it had as it went
    (``left_tree``: nothing in it the other computer lacks), and that
    computer still lists the copy (``placement_handoff.still_away``)."""
    try:
        from backend.web.core import placement_handoff as _ph

        m = _ph.left_from(path)
    except Exception:  # noqa: BLE001
        return None, ""
    home = str(((m or {}).get("came_home") or {}).get("folder") or "")
    if not m or not m.get("left_tree") or (home and gc.norm(home) == gc.norm(path)):
        return None, ""  # (or it came home into this very folder: an older record)
    try:
        tree = _ph.tree_of(path)
    except Exception:  # noqa: BLE001
        tree = ""
    if not tree or tree != m.get("left_tree"):
        return None, K_MOVED_CHANGED
    title = str(entry.get("title") or m.get("title") or "")
    try:
        away = _ph.still_away(title, path)
    except Exception:  # noqa: BLE001
        away = None
    if not away:
        # Came back here (core.come_home) into a folder that is gone now
        # with nothing kept of it: this folder is the only copy left.
        return None, (K_CAME_HOME_GONE % home) if home else K_MOVED_UNSURE
    moved = {"id": m.get("id"), "tree": tree, "where": away.get("where")}
    if home and not away.get("device"):
        moved["home"] = home
    return moved, ""


def _pinned(repo: str, folder: str) -> bool:
    """``folder`` was tidied away with its work kept under the tidy's pin."""
    if not repo:
        return False
    cp = gc._git(repo, "rev-parse", "--verify", "-q", REF_PREFIX + gc.item_id(folder))
    return cp.returncode == 0 and bool((cp.stdout or "").strip())


def _pin_moved(repo: str, head: str, moved: dict, title: str) -> str:
    """A commit of the moved folder's whole tree (its uncommitted work, as
    it went) on top of its HEAD → its sha, "" when git couldn't make it."""
    if moved.get("home"):
        why = (
            "MindFlock: %s's uncommitted work as it left this folder (it came "
            "back into %s)" % (title or "a session", moved["home"])
        )
    else:
        why = "MindFlock: %s's uncommitted work as it moved to %s" % (
            title or "a session",
            moved.get("where") or "another computer",
        )
    cp = gc._git(
        repo,
        "commit-tree",
        str(moved.get("tree") or ""),
        "-p",
        head,
        "-m",
        why,
    )
    sha = (cp.stdout or "").strip() if cp.returncode == 0 else ""
    return sha if re.fullmatch(r"[0-9a-f]{40,64}", sha) else ""


# ------------------------------------------------------------------ the tidy


def kept_dir(path: str) -> str:
    return os.path.join(gc.kept_root(), KEPT_SUBDIR, gc.item_id(path))


def _mark_all(path: str, mark: Optional[dict], srv=None) -> None:
    """Set (or, with None, clear) the tidy mark on every Recently closed entry
    whose folder is ``path``: two closed sessions sharing a folder both come
    back from it."""
    from backend.web.core import recently_closed as rc

    want = gc.norm(path)

    def fn(items: list):
        changed = False
        for e in items:
            if isinstance(e, dict) and gc.norm(folder_of(e)) == want:
                if mark is None:
                    changed = e.pop(MARK, None) is not None or changed
                else:
                    e[MARK] = dict(mark)
                    changed = True
        return items if changed else None

    rc.update(fn, srv)


def _keep_aside(path: str, files: Iterable[str]) -> str:
    """Copy ``files`` (relative to ``path``) to a fresh kept folder → its
    path ("" when there was nothing). Raises OSError when any copy failed."""
    files = list(files)
    dest = kept_dir(path)
    if os.path.lexists(dest):
        shutil.rmtree(dest)
    if not files:
        return ""
    target = os.path.join(dest, "ignored")
    for rel in files:
        src = os.path.join(path, rel)
        dst = os.path.join(target, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        gc.copy_kept(src, dst)
    with open(os.path.join(dest, "README.txt"), "w", encoding="utf-8") as f:
        f.write(
            "Gitignored files that existed only in %s, kept here when its "
            "session's folder was tidied away. Reopening the session puts "
            "them back.\n%s\n" % (path, "\n".join(files))
        )
    return dest


#: Test seam: called between the mark and the removal (a crash half way).
_before_remove: Optional[Callable[[str], None]] = None


def tidy(entry: dict, usage: Optional[gc.Usage] = None, srv=None) -> dict:
    """Take ``entry``'s folder away when :func:`check` allows it, re-checked
    right before → ``{"ok", "why", "path", "bytes"}``. Never raises."""
    path = folder_of(entry)
    try:
        with _lock:
            return _tidy_locked(entry, usage, srv)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "why": "couldn't tidy it: %s" % exc, "path": path}


def _current(entry: dict, srv=None) -> Optional[dict]:
    """``entry`` as the Recently closed store has it now (None when it is no
    longer there: reopened or forgotten). An entry with no id is taken as
    given."""
    eid = str(entry.get("id") or "")
    if not eid:
        return entry
    from backend.web.core import recently_closed as rc

    load, _save = rc._io(srv)
    for e in load():
        if isinstance(e, dict) and str(e.get("id") or "") == eid:
            return e
    return None


def _live_user(path: str, srv) -> str:
    """A session of this server working in ``path`` now ("" = none): a
    Reopen in flight is in the engine before its entry leaves the store."""
    engine = getattr(srv, "ENGINE", None) if srv is not None else None
    want = gc.norm(path)
    for title, inst in list(getattr(engine, "instances", {}).items()):
        try:
            at = inst.GetWorktreePath() or ""
            if not at and getattr(inst, "InPlace", False):
                # Not started yet (queued behind others): it will work in
                # its Path, which may be the folder it once left.
                at = getattr(inst, "Path", "") or ""
            if at and gc.norm(at) == want:
                return "session '%s'" % title
        except Exception:  # noqa: BLE001
            continue
    return ""


def _held(path: str, srv) -> str:
    """Why the folder must stay right now, beyond :func:`check`."""
    at = _restored.get(gc.norm(path), 0.0)
    if at and time.time() - at < RESTORED_HOLD_S:
        return K_JUST_BACK
    live = _live_user(path, srv)
    return K_IN_USE % live if live else ""


#: A process list older than this is read again before it decides a folder
#: (Clear it may run for minutes: a terminal opened meanwhile must be seen).
PROCS_FRESH_S = 20.0


def fresh(usage: Optional[gc.Usage]) -> None:
    """Read ``usage``'s processes again when they are older than
    :data:`PROCS_FRESH_S`. A usage made with a ``refresh_procs`` (a
    function returning a fresh ``disk_ledger.Procs``) and ``procs_at`` (its
    ``time.monotonic()``) is refreshed; any other is used as given."""
    again = getattr(usage, "refresh_procs", None)
    if usage is None or again is None:
        return
    if time.monotonic() - float(getattr(usage, "procs_at", 0.0) or 0.0) < PROCS_FRESH_S:
        return
    try:
        procs = again()
    except Exception:  # noqa: BLE001 — unknown: keep the older list
        return
    usage.proc_index = procs
    usage.procs = procs.using
    usage.procs_at = time.monotonic()


def _tidy_locked(entry: dict, usage, srv) -> dict:
    now_entry = _current(entry, srv)
    if now_entry is None:
        return {"ok": False, "why": K_REOPENED, "path": folder_of(entry)}
    entry = now_entry
    held = _held(folder_of(entry), srv)
    if held:
        return {"ok": False, "why": held, "path": folder_of(entry)}
    fresh(usage)
    res = check(entry, usage)
    path = res["path"]
    if not res["ok"]:
        return {"ok": False, "why": res["why"], "path": path}
    repo, head = res["repo"], res["head"]
    moved = res.get("moved")
    # Moved work: its uncommitted files are kept here too, as a commit on
    # top of its HEAD under the same pin, so nothing rests on the other
    # computer alone and a Reopen after a lost copy brings them back.
    pin = head
    if moved:
        pin = _pin_moved(repo, head, moved, str(entry.get("title") or ""))
        if not pin:
            return {"ok": False, "why": K_MOVED_PIN, "path": path}
    kept = _keep_aside(path, res["keep"])
    ref = REF_PREFIX + gc.item_id(path)
    cp = gc._git(repo, "update-ref", ref, pin)
    if cp.returncode != 0:
        if kept:
            shutil.rmtree(kept, ignore_errors=True)
        return {"ok": False, "why": "git couldn't pin its commit", "path": path}
    mark = {
        "at": time.time(),
        "head": head,
        "branch": res["branch"],
        "repo": repo,
        "kept": kept,
        "ref": ref,
        "state": "going",
    }
    if moved:
        mark["snapshot"] = pin
        mark["moved"] = moved.get("id")
    _mark_all(path, mark, srv)
    if _before_remove is not None:
        _before_remove(path)
    # Right before: nothing changed in the folder and nothing started in it.
    again = gc.status_counts(path)
    fresh(usage)
    late = (usage.using(path) if usage is not None else "") or ""
    why_late = (K_IN_USE % late) if late else _held(path, srv)
    if not why_late and _current(entry, srv) is None:
        why_late = K_REOPENED
    if moved and not why_late:
        # Still exactly as it went, and still on the other computer.
        now_moved, why_moved = moved_away(entry, path)
        if not now_moved or now_moved.get("tree") != moved.get("tree"):
            why_late = why_moved or K_MOVED_CHANGED
    dirty = again is None or (not moved and (again["tracked"] or again["untracked"]))
    if dirty or why_late:
        _undo(path, repo, ref, kept, srv)
        return {"ok": False, "why": why_late or K_UNCOMMITTED, "path": path}
    size = _freed(path)
    try:
        # Its commits whose work landed in the branch keep a name too.
        keep_landed(path, str(res.get("branch") or ""))
    except Exception:  # noqa: BLE001
        pass
    # Moved work has changes git would refuse to remove: they are pinned
    # above and the tree was checked again just now, so --force loses none.
    err = gc._remove_worktree(repo, path, force=bool(moved))
    if err:
        _undo(path, repo, ref, kept, srv)
        return {"ok": False, "why": "git didn't remove it: %s" % err, "path": path}
    mark["state"] = "gone"
    _mark_all(path, mark, srv)
    _drop_empty_parents(path)
    return {"ok": True, "why": "", "path": path, "bytes": size}


def _freed(path: str) -> int:
    """Bytes removing ``path`` gives back (files nothing else hard-links;
    :func:`worktree_gc.walk_sizes`), 0 when it can't be measured."""
    try:
        m = gc.walk_sizes(path) or {}
        return int(m.get("free") if m.get("free") is not None else m.get("size") or 0)
    except Exception:  # noqa: BLE001
        return 0


def _undo(path: str, repo: str, ref: str, kept: str, srv) -> None:
    """The folder stays after all: drop the mark, the pin and the copies."""
    _mark_all(path, None, srv)
    gc._git(repo, "update-ref", "-d", ref)
    if kept:
        shutil.rmtree(kept, ignore_errors=True)


def _drop_empty_parents(path: str) -> None:
    """Remove the now-empty folders above ``path`` up to the worktrees root
    (an owner's folder with nothing left in it). ``rmdir`` only: a folder
    with anything in it stays."""
    root = gc.norm(gc.worktrees_root())
    parent = os.path.dirname(gc.norm(path))
    while parent and parent != root and gc.strictly_under(parent, root):
        try:
            os.rmdir(parent)
        except OSError:
            return
        parent = os.path.dirname(parent)


# ------------------------------------------------------------------ the way back


class BringBackError(Exception):
    """A tidied folder couldn't be put back: ``status`` is the HTTP status
    the reopen answers with, the message says why in plain words."""

    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


#: Test seam: free bytes on the disk that holds ``path``.
_free_bytes: Callable[[str], int] = lambda p: shutil.disk_usage(p).free


def _existing_parent(path: str) -> str:
    p = os.path.dirname(path)
    while p and not os.path.isdir(p):
        nxt = os.path.dirname(p)
        if nxt == p:
            break
        p = nxt
    return p or "/"


def bring_back(entry: dict, srv=None, *, prepare: bool = True) -> bool:
    """Put a tidied folder back at its own path before a reopen → True when
    it was rebuilt, False when there was nothing to do (the folder is there,
    or it was never tidied: the reopen goes on as before). Raises
    :class:`BringBackError` when it can't be put back; nothing is changed
    then, and a half-made folder is taken back out."""
    path = folder_of(entry)
    mark = tidied(entry)
    if not path:
        return False
    if mark and not os.path.isdir(path):
        _refuse_came_home(entry, path)
    if not mark:
        with _lock:  # a tidy of this very folder may be under way: wait
            mark = tidied(_current(entry, srv) or entry)
        if not mark:
            if os.path.isdir(path):
                _restored[gc.norm(path)] = time.time()
            return False
    with _lock:
        # The pass may have tidied it since the caller read the entry.
        mark = tidied(_current(entry, srv) or entry) or mark
        left = _left_behind(path, mark)
        if left == "there":
            # Never removed (a crash before the removal), or cut short and
            # mended: what a cut removal took of the kept files goes back.
            if mark.get("state") == "going":
                _finish_there(path, mark)
            _restored[gc.norm(path)] = time.time()
            _mark_all(path, None, srv)
            return False
        if left == "half":
            _set_aside(path, mark)
        built = _bring_back_locked(path, mark, entry)
        _restored[gc.norm(path)] = time.time()
    _mark_all(path, None, srv)
    if prepare:
        try:
            from backend.web.core import worktree_setup as _wts

            _wts.start_setup(str(entry.get("title") or ""), mark["repo"], path)
        except Exception:  # noqa: BLE001 — the agent can still start
            pass
    return built


def _refuse_came_home(entry: dict, path: str) -> None:
    """Its session came back into a new folder (core.come_home) and lives
    on (``placement_handoff.still_away``): putting this folder back for a
    Reopen would make a second agent of one session. Raises
    :class:`BringBackError` (nothing is changed), with the same words as a
    Reopen of a folder still there."""
    if not _came_home(path):
        return
    try:
        from backend.web.core import placement_handoff as _ph

        away = _ph.still_away(str(entry.get("title") or ""), path)
        words = _ph.still_away_words(away) if away else ""
    except Exception:  # noqa: BLE001
        words = ""
    if words:
        raise BringBackError(words, 409)


#: Where the remains of a removal cut half way are moved, under the kept
#: root: never deleted by MindFlock, the person may look through them.
LEFT_SUBDIR = "left-behind"


def _left_behind(path: str, mark: dict) -> str:
    """What is at ``path`` before a reopen puts it back:

    * ``"gone"`` — nothing (an empty folder is taken away so git can use it);
    * ``"there"`` — a worktree (a ``.git`` file): the removal never ran, or
      someone put it back. A ``git worktree remove`` cut half way (killed,
      power) while the mark said "going" leaves it with tracked files
      missing and nothing else changed: those files are written back from
      git, only where nothing is, and it is used as it is;
    * ``"half"`` — our own folder, cut half way after its ``.git`` went
      (mark "going", under the worktrees root): :func:`_set_aside`;
    * ``"other"`` — anything else: the reopen refuses (nothing is changed).
    """
    if not os.path.lexists(path):
        return "gone"
    if os.path.islink(path) or not os.path.isdir(path):
        return "other"
    if os.path.isfile(os.path.join(path, ".git")):
        if mark.get("state") == "going":
            _write_back_missing(path)
        return "there"
    try:
        os.rmdir(path)  # only when empty
        return "gone"
    except OSError:
        pass
    if mark.get("state") == "going" and gc.strictly_under(path, gc.worktrees_root()):
        return "half"
    return "other"


def _write_back_missing(path: str) -> None:
    """Write back the tracked files a cut-short removal deleted, when that
    is all that changed (every change is a deletion in the work tree):
    ``git checkout`` of exactly those paths, so no file that is there is
    ever written over. Anything else is left as it is."""
    cp = gc._git(path, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if cp.returncode != 0 or not cp.stdout:
        return
    gone = []
    for rec in cp.stdout.split("\0"):
        if not rec:
            continue
        if rec[:2] != " D":
            return  # an edit, a new file, a staged change: not ours to touch
        gone.append(rec[3:])
    if gone:
        gc._git(path, "checkout", "--", *gone)


def _finish_there(path: str, mark: dict) -> None:
    """The folder stayed (or was mended): put back any kept file it lacks,
    then drop the pin and the copies as a rebuild does. Never raises."""
    try:
        left = _put_back_files(str(mark.get("kept") or ""), path)
    except OSError:
        return  # the copies stay with the mark's pin: nothing is dropped
    repo, ref = str(mark.get("repo") or ""), str(mark.get("ref") or "")
    if repo and ref and os.path.isdir(repo):
        gc._git(repo, "update-ref", "-d", ref)
    kept = str(mark.get("kept") or "")
    if kept and not left and gc.strictly_under(kept, gc.kept_root()):
        shutil.rmtree(kept, ignore_errors=True)


def _set_aside(path: str, mark: dict) -> str:
    """Move the remains of our own half-removed folder (no ``.git`` left) to
    ``<kept root>/left-behind/`` so the folder can be rebuilt at its path →
    where they went. Raises :class:`BringBackError` when they can't be moved
    (nothing is changed then)."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = os.path.join(
        gc.kept_root(), LEFT_SUBDIR, "%s_%s" % (stamp, gc.item_id(path))
    )
    dest, n = base, 1
    while os.path.lexists(dest):
        n += 1
        dest = "%s-%d" % (base, n)
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.move(path, dest)
        with open(os.path.join(dest, "README.txt"), "a", encoding="utf-8") as f:
            f.write(
                "MindFlock was taking the folder %s away (its work is saved on "
                "branch %s) and was stopped half way. This is what was left of "
                "it; the folder was put back from git. Nothing here is needed "
                "by MindFlock: delete it when you have looked.\n"
                % (path, mark.get("branch") or "(none)")
            )
    except OSError as exc:
        raise BringBackError(
            "Part of its old folder is still at %s and couldn't be moved aside "
            "(%s). Move it somewhere else and reopen again." % (path, exc)
        ) from exc
    return dest


def _bring_back_locked(path: str, mark: dict, entry: dict) -> bool:
    repo = str(mark.get("repo") or "")
    head = str(mark.get("head") or "")
    branch = str(mark.get("branch") or "")
    ref = str(mark.get("ref") or "")
    if not repo or not os.path.isdir(repo):
        raise BringBackError(
            "Its folder was tidied away and its repository %s is gone, so it "
            "can't be rebuilt." % (repo or "(unknown)"),
            410,
        )
    if os.path.lexists(path):
        raise BringBackError(
            "Its folder %s can't be put back: something else is there now. "
            "Nothing was changed." % path
        )
    if _free_bytes(_existing_parent(path)) < MIN_FREE_BYTES:
        raise BringBackError(
            "The disk is full, so its folder %s can't be put back yet. Free "
            "some space and reopen it again." % path,
            507,
        )
    # A stale registration of this very path (the folder went without git
    # being told) would make git refuse the add.
    _drop_registration(repo, path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    snap = str(mark.get("snapshot") or "")
    if branch and gitutil_ref(repo, "refs/heads/" + branch):
        args = ["worktree", "add", path, branch]
    elif branch:
        # A moved folder's pin is its uncommitted work on top of HEAD: the
        # branch comes back at HEAD, that work as uncommitted files.
        start = ref if ref and gitutil_ref(repo, ref) and not snap else head
        args = ["worktree", "add", "-b", branch, path, start]
    else:
        args = ["worktree", "add", "--detach", path, head if snap else (ref or head)]
    cp = gc._git(repo, *args, timeout=600)
    if cp.returncode != 0:
        _take_back(repo, path)
        msg = (cp.stderr or cp.stdout or "").strip().splitlines()
        raise BringBackError(
            "Its folder %s couldn't be put back: %s"
            % (path, msg[-1] if msg else "git worktree add failed")
        )
    if snap:
        err = _put_back_uncommitted(path, head, snap)
        if err:
            _take_back(repo, path)
            raise BringBackError(
                "Its folder %s couldn't be put back with the changes it had "
                "when it moved: %s. They are kept at %s." % (path, err, ref or snap)
            )
    try:
        left = _put_back_files(str(mark.get("kept") or ""), path, rebuilt=True)
    except OSError as exc:
        _take_back(repo, path)
        raise BringBackError(
            "Its folder %s couldn't be put back: %s" % (path, exc), 507
        ) from exc
    try:
        from backend.session.git.created import record_created

        record_created(
            path,
            repo,
            branch,
            title=str(entry.get("title") or ""),
            existing_branch=True,
        )
    except Exception:  # noqa: BLE001
        pass
    if ref:
        gc._git(repo, "update-ref", "-d", ref)
    kept = str(mark.get("kept") or "")
    if kept and not left and gc.strictly_under(kept, gc.kept_root()):
        shutil.rmtree(kept, ignore_errors=True)
    return True


def _put_back_uncommitted(path: str, head: str, snap: str) -> str:
    """Lay the moved folder's uncommitted work (``snap``: a commit of its
    whole tree on top of ``head``) over the rebuilt folder, as uncommitted
    files — changed, new and removed ones alike → "" or what went wrong."""
    import subprocess

    try:
        diff = subprocess.run(
            ["git", "-C", path, "diff", "--binary", "--no-renames", head, snap],
            capture_output=True,
            timeout=gc.GIT_TIMEOUT,
        )
        if diff.returncode != 0:
            return (diff.stderr or b"").decode("utf-8", "replace").strip() or (
                "git couldn't read them"
            )
        if not diff.stdout:
            return ""
        cp = subprocess.run(
            ["git", "-C", path, "apply", "--whitespace=nowarn", "-"],
            input=diff.stdout,
            capture_output=True,
            timeout=gc.GIT_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc)
    if cp.returncode != 0:
        lines = (cp.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        return lines[-1] if lines else "git couldn't apply them"
    return ""


def gitutil_ref(repo: str, ref: str) -> bool:
    from backend import gitutil

    return gitutil.ref_exists(repo, ref, timeout=gc.GIT_TIMEOUT)


def _put_back_files(kept: str, path: str, *, rebuilt: bool = False) -> List[str]:
    """Copy the kept-aside files into ``path`` → the ones that could NOT go
    back (their only copy is still under ``kept``, which must then stay).

    ``rebuilt``: the folder was made a moment ago, so a different file already
    there came from the checkout's own hook (a ``.env`` from
    ``.env.example``), and the real one replaces it. Otherwise nothing that is
    there is written over. A file git tracks, or whose folder is a link or a
    file by now, is always left alone."""
    src_root = os.path.join(kept, "ignored") if kept else ""
    if not src_root or not os.path.isdir(src_root):
        return []
    left = []
    root = os.path.realpath(path)
    for dirpath, dirs, files in os.walk(src_root):
        # A kept link to a folder is listed with the folders (never walked).
        links = [d for d in dirs if os.path.islink(os.path.join(dirpath, d))]
        for fn in files + links:
            src = os.path.join(dirpath, fn)
            rel = os.path.relpath(src, src_root)
            dst = os.path.join(path, rel)
            parent = os.path.dirname(dst)
            if os.path.realpath(parent) != os.path.normpath(
                os.path.join(root, os.path.dirname(rel))
            ) or (os.path.lexists(parent) and not os.path.isdir(parent)):
                left.append(rel)
                continue
            if os.path.lexists(dst):
                if _same_file(src, dst):
                    continue
                if not rebuilt:
                    left.append(rel)
                    continue
                tracked = gc._git(path, "ls-files", "--error-unmatch", "--", rel)
                is_dir = os.path.isdir(dst) and not os.path.islink(dst)
                if tracked.returncode != 1 or is_dir:
                    left.append(rel)
                    continue
                os.unlink(dst)
            os.makedirs(parent, exist_ok=True)
            gc.copy_kept(src, dst)
    return left


def _same_file(a: str, b: str) -> bool:
    if os.path.islink(a) or os.path.islink(b):
        return (
            os.path.islink(a) and os.path.islink(b) and os.readlink(a) == os.readlink(b)
        )
    return os.path.isfile(b) and filecmp.cmp(a, b, shallow=False)


def _take_back(repo: str, path: str) -> None:
    """Undo a half-made ``git worktree add`` of ``path``: it holds only what
    git just checked out (the path was empty before), so it may go whole."""
    if os.path.isdir(path):
        gc._remove_worktree(repo, path, force=True)
    if os.path.isdir(path) and gc.strictly_under(path, gc.worktrees_root()):
        shutil.rmtree(path, ignore_errors=True)
    _drop_registration(repo, path)


def _drop_registration(repo: str, path: str) -> None:
    """Make git forget the worktree ``path``, whose folder is gone. Never
    ``git worktree prune``: that drops every missing worktree of the
    repository, a person's own on an unplugged drive too."""
    if not os.path.lexists(path):
        gc._git(repo, "worktree", "remove", "--force", path)


def forget(entry: dict, *, wiped: bool = False) -> None:
    """A tidied entry leaves the list. "Remove from the list" (``wiped``
    False) takes away its row only: the pin and the kept files (its own
    ``.env``) stay, they may be the only copy. ``wiped``: the person asked to
    delete the folder too, so they go with it, unless another entry of the
    same folder still needs them. Never raises."""
    try:
        mark = tidied(entry)
        if not mark or not wiped:
            return
        from backend.web.core import recently_closed as rc

        mine, folder = str(entry.get("id") or ""), gc.norm(folder_of(entry))
        for e in rc._io()[0]():
            if not isinstance(e, dict) or str(e.get("id") or "") == mine:
                continue
            if tidied(e) and gc.norm(folder_of(e)) == folder:
                return
        repo, ref, kept = mark.get("repo"), mark.get("ref"), mark.get("kept")
        if _came_home(folder_of(entry)):
            # Its session came back (core.come_home), and the words of that
            # return point the person to the files set aside here: they stay.
            return
        if repo and ref and os.path.isdir(repo):
            gc._git(repo, "update-ref", "-d", ref)
        if kept and gc.strictly_under(kept, gc.kept_root()):
            shutil.rmtree(kept, ignore_errors=True)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ the pass


def candidates(
    entries: List[dict],
    *,
    now: Optional[float] = None,
    since: float = 0.0,
    include_backlog: bool = False,
) -> List[dict]:
    """The entries whose folder may be looked at now, oldest close first."""
    now = time.time() if now is None else now
    out = []
    seen = set()
    for e in entries:
        if not isinstance(e, dict) or tidied(e) or e.get("wiped"):
            continue
        f = folder_of(e)
        if not f or not os.path.isdir(f) or gc.norm(f) in seen:
            continue
        if not include_backlog and backlog(e, since):
            continue
        if not due(e, now):
            continue
        seen.add(gc.norm(f))
        out.append(e)
    out.sort(key=closed_ts)
    return out


def pass_once(
    entries: List[dict],
    usage: Optional[gc.Usage],
    *,
    srv=None,
    now: Optional[float] = None,
    since: float = 0.0,
    include_backlog: bool = False,
    limit: int = MAX_PER_PASS,
    progress: Optional[Callable[[int, int, int], None]] = None,
) -> dict:
    """Tidy what is due → ``{"tidied": [paths], "kept": {path: why},
    "bytes"}``. Never raises."""
    todo = candidates(entries, now=now, since=since, include_backlog=include_backlog)
    if limit:
        todo = todo[:limit]
    done: List[str] = []
    kept: Dict[str, str] = {}
    total = 0
    for i, e in enumerate(todo):
        r = tidy(e, usage, srv)
        if r.get("ok"):
            done.append(r["path"])
            total += int(r.get("bytes") or 0)
        else:
            kept[r.get("path") or folder_of(e)] = r.get("why") or ""
        if progress is not None:
            try:
                progress(i + 1, len(todo), total)
            except Exception:  # noqa: BLE001
                pass
    return {"tidied": done, "kept": kept, "bytes": total}


# ------------------------------------------------------------------ strays
#
# The same rule for what holds no work at all: a ``*.clone-tmp`` a crashed
# clone left (every byte came from a remote; the clone that made it renames
# it on success and deletes it on failure), an empty folder under the
# worktrees root, and a ``git worktree list`` entry whose folder is gone.

#: A ``*.clone-tmp`` untouched this long, with no process in it, may go.
CLONE_TMP_IDLE_S = 3600.0


def _newest_mtime(path: str, limit: int = 5000) -> float:
    newest = 0.0
    seen = 0
    for root, dirs, files in os.walk(path):
        for n in dirs + files:
            seen += 1
            if seen > limit:
                return time.time()  # too big to tell: treat as fresh
            try:
                newest = max(newest, os.lstat(os.path.join(root, n)).st_mtime)
            except OSError:
                continue
    try:
        newest = max(newest, os.lstat(path).st_mtime)
    except OSError:
        pass
    return newest


#: An empty folder under the worktrees root untouched this long may go (a
#: worktree being made is an empty folder for a moment first).
EMPTY_IDLE_S = 3600.0
#: Branch-slug levels looked at under the worktrees root (``a/b/c_<hex>``).
EMPTY_DEPTH = 3
#: A folder named like a worktree (``<slug>_<hex stamp>``): its insides are
#: the worktree's own, never looked into.
_STAMPED = re.compile(r"_[0-9a-f]{12,}$")


def _sweep_empty(root: str, named: set, now: float) -> List[str]:
    """Remove the empty folders of the worktrees root's own levels → the
    paths removed. One ``scandir`` per folder looked at, and only the
    root's branch-slug levels are looked at: never below a folder that holds
    a ``.git``, that is named like a worktree, or that a session, a closed
    entry or a creation record names (``named``). A folder goes only when it
    is empty and untouched for :data:`EMPTY_IDLE_S`."""
    gone: List[str] = []

    def look(d: str, level: int) -> None:
        try:
            with os.scandir(d) as it:
                kids = [e for e in it]
        except OSError:
            return
        for e in kids:
            try:
                if not e.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            p = gc.norm(e.path)
            if p in named:
                continue
            try:
                with os.scandir(p) as it2:
                    inner = [x.name for x in it2]
            except OSError:
                continue
            if not inner:
                try:
                    idle = now - os.lstat(p).st_mtime >= EMPTY_IDLE_S
                except OSError:
                    idle = False
                if idle:
                    try:
                        os.rmdir(p)  # empty only
                        gone.append(p)
                    except OSError:
                        pass
                continue
            if ".git" in inner or _STAMPED.search(e.name) or level >= EMPTY_DEPTH:
                continue  # a worktree (or one being made): its insides are its own
            look(p, level + 1)

    look(root, 1)
    return gone


def sweep_strays(
    roots: Iterable[str],
    repos: Iterable[str],
    usage: Optional[gc.Usage] = None,
    now: Optional[float] = None,
    keep: Iterable[str] = (),
) -> dict:
    """Clear what holds no work under MindFlock's own ``roots`` (the
    worktrees root and the provisioning workspace dirs) → ``{"clone_tmp":
    [paths], "empty": [paths], "pruned": [repos]}``. ``keep``: the folders a
    session, a closed entry or a creation record names (never removed or
    looked into). Never raises."""
    now = time.time() if now is None else now
    out: dict = {"clone_tmp": [], "empty": [], "pruned": []}
    roots = [gc.norm(r) for r in roots if r and os.path.isdir(r)]
    wt_root = gc.norm(gc.worktrees_root())
    for root in roots:
        try:
            for e in os.scandir(root):
                if not e.name.endswith(".clone-tmp"):
                    continue
                if not e.is_dir(follow_symlinks=False):
                    continue
                p = gc.norm(e.path)
                if usage is not None and usage.using(p):
                    continue
                if now - _newest_mtime(p) < CLONE_TMP_IDLE_S:
                    continue
                if not gc._delete_tree(p):
                    out["clone_tmp"].append(p)
        except OSError:
            continue
    if os.path.isdir(wt_root):
        named = {gc.norm(p) for p in (keep or ()) if p}
        with _lock:  # never between a reopen's mkdir and its worktree add
            out["empty"] = _sweep_empty(wt_root, named, now)
    for repo in {gc.norm(r) for r in repos if r and os.path.isdir(r)}:
        cp = gc._git(repo, "worktree", "list", "--porcelain")
        if cp.returncode != 0:
            continue
        prunable, cur = [], ""
        for line in (cp.stdout or "").splitlines():
            if line.startswith("worktree "):
                cur = line[len("worktree ") :]
            elif line.startswith("prunable"):
                prunable.append(cur)
        # Prune drops every stale entry of the repository at once: only when
        # each one is a folder of MindFlock's own that is gone.
        if prunable and all(
            any(gc.strictly_under(p, r) for r in roots) and not os.path.exists(p)
            for p in prunable
        ):
            if gc._git(repo, "worktree", "prune").returncode == 0:
                out["pruned"].append(repo)
    return out
