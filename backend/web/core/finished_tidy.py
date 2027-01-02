"""Finished work leaves no folder behind, and nothing is ever lost.

Why: on the owner's Mac on 2026-12-28, ``~/.mindflock/worktrees`` held 197
folders (144 GB). 176 of them belonged to sessions closed hours before and
were kept only so Recently closed could reopen them. A Reopen doesn't need
the folder kept: it needs the folder BACK, at the same path. So a finished
session's folder goes, and Reopen puts it back.

**By itself** (:func:`pass_once`, :func:`due`: an agent's session
:data:`WAIT_S` after its close, the person's a day after; the backlog only
with ``cleanup.mode = auto``; ``off`` stops all of it), a closed session's
folder goes ONLY when nothing in it can be lost by the way it goes
(:func:`check`, every rule a reason to keep, said in plain words):

* git says it is clean, tracked and untracked, and holds no edit git was
  told not to look at and no commit only its own reflog names;
* its HEAD is held by a branch or a remote-tracking ref (no pin needed);
* every file git ignores in it is rebuildable (``node_modules``, ``.venv``,
  build caches: ``worktree_gc``'s list) or the same bytes as the same file
  in the project's main checkout (a copied ``.env``, which Reopen copies
  back from there);
* no other git checkout is inside it;
* no program runs in it, and the process reading could really tell
  (checked last, and again after the mark, right before the removal).

It is measured first, then removed by ``git worktree remove`` WITHOUT
``--force``: git itself is the last check, and refuses a tree with any
change. Nothing is pinned or copied; the entry is marked ``tidied`` (no
``ref``) and Reopen checks the branch out again.

**Anything else stays.** Only its rebuildable folders go (:func:`slim`:
``node_modules``, ``.venv``, caches — never ``dist``/``build``/``out``,
where an agent may write work), so most of the space comes back anyway, and
the folder is offered in Tidy up with its one reason and its size
(``core.kept_work``).

**When the person presses it there** (:func:`tidy` with ``person=True``),
the folder's uncommitted work is pinned exactly (``core.work_pin``: index
and working tree as two commits under ``refs/mindflock/tidied/<id>``, read
back), its few small ignored files are kept aside under
``<config>/kept-work/tidied/<id>/``, the entry is marked ``going`` — all
before anything is removed — and only then ``git worktree remove`` (with
``--force`` only for the pinned, verified work). A removal cut half way is
recognised by its mark: Reopen puts the pinned work back, never the
committed text over it.

**The way back** (:func:`bring_back`), called by the one reopen every door
uses: ``git worktree add`` at the SAME path from the branch (or the pinned
commit), the pinned work laid back staged as staged, the kept files put
back, the worktree's preparation started again. A path taken by something
else, a missing repository or a full disk refuse with the reason and change
nothing.

Every removal goes through :mod:`backend.web.core.removals`.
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

from backend.web.core import removals
from backend.web.core import worktree_gc as gc
from backend import gitutil as _gitutil
from backend.fsutil import stat_sig

#: An agent's session: its folder goes this long after the close (an Undo
#: inside it finds the folder untouched).
WAIT_S = 10 * 60.0
#: A session the person started: a day after the close.
PERSON_WAIT_S = 24 * 3600.0
#: Gitignored files kept aside per folder at most (the person's door); more
#: keeps the folder unless the person said Delete.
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
#: ``ref`` is set only when the person's door pinned the folder.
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
K_BLIND = (
    "MindFlock can't see which programs are running on this computer, so it "
    "keeps the folder"
)
K_UNCOMMITTED = "it has changes nobody committed"
K_UNTRACKED = "it has new files git doesn't track yet"
K_STATUS = "git couldn't say whether it has changes"
K_DETACHED = "it is on a detached commit no branch has"
K_NESTED = "it has another git checkout inside it"
K_IGNORED = "it holds %s git ignores that exist nowhere else (%s)"
K_IGNORED_BIG = "it holds %s of files git doesn't track, that exist nowhere else: too large to keep aside"
K_IGNORED_UNREAD = "its ignored files couldn't all be checked"
K_HIDDEN = "it has an edit git was told not to look at"
K_FILTER = (
    "a git filter covers some of its files (%s): git calls them clean even "
    "when their bytes here are not what it keeps"
)
K_FILTER_BYTES = (
    "some of its files' bytes are not what git would check out (%s): they "
    "exist only here"
)
K_FILTER_UNSURE = "git couldn't prove its files' bytes are the ones it keeps"
K_LOOSE = "it has a commit no branch has"
K_UNDELETABLE = (
    "it holds %s, which you can't delete (made by another user, or read-only), "
    "so emptying it could never free it"
)
K_HEAD = "its commit couldn't be read"
K_PIN = "git couldn't keep its uncommitted work"
K_SAVE_CHANGED = "it changed while its work was being saved"
K_TIDIED_HALF = (
    "It was being put away and was stopped half way: Reopen it, and its work "
    "comes back as it was."
)
K_THERE_NOW = (
    "Its folder %s can't be put back: something else is there now. "
    "Nothing was changed."
)
K_LEFT_AS_IS = (
    "Something was put in its folder %s while it was being rebuilt, so "
    "MindFlock left it as it is."
)
K_BRANCH_MOVED = (
    "Its folder %s can't be put back with its saved work: its branch %s has "
    "new commits since. The work is kept at %s. Nothing was changed."
)


class _HomeLock:
    """The module's lock: this process's threads AND every other server on
    the same home (an ``flock`` on ``<home>/finished_tidy.lock``, dropped by
    the kernel if its holder dies). Several servers may share one home; a
    tidy on one must never run between the other's Reopen check and its
    rebuild. Not reentrant. A lock file that can't be opened is best effort
    (the thread lock still holds)."""

    def __init__(self) -> None:
        self._threads = threading.Lock()
        self._fd: Optional[int] = None

    def __enter__(self) -> "_HomeLock":
        from backend import compat

        self._threads.acquire()
        fd = None
        try:
            home = gc.config_dir()
            os.makedirs(home, exist_ok=True)
            fd = os.open(
                os.path.join(home, "finished_tidy.lock"),
                os.O_CREAT | os.O_RDWR,
                0o600,
            )
            compat.flock(fd, compat.LOCK_EX)
        except Exception:  # noqa: BLE001 — best effort: the thread lock holds
            if fd is not None:
                os.close(fd)
            fd = None
        self._fd = fd
        return self

    def __exit__(self, *exc) -> None:
        fd, self._fd = self._fd, None
        try:
            if fd is not None:
                os.close(fd)  # closing the fd releases the flock
        finally:
            self._threads.release()


_lock = _HomeLock()
#: Folders just put back by a Reopen → when: the pass leaves them alone
#: for :data:`RESTORED_HOLD_S` (the reopen is still booting its agent).
_restored: Dict[str, float] = {}
RESTORED_HOLD_S = 30 * 60.0
#: Plain-words reasons the pass itself adds.
K_REOPENED = "it was reopened"
K_JUST_BACK = "it was just reopened"
#: Why a closed session's folder is not offered yet (:func:`may_put_away`).
K_WAITING = "closed %s: a closed session's folder waits %s before it can be put away"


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


def half_away(entry: dict) -> bool:
    """Marked "going" while its folder still stands (a tidy or a Put it away
    stopped before its removal): the folder and its work are still the
    person's, listed as kept until :func:`settle` decides."""
    m = tidied(entry)
    return bool(m) and m.get("state") == "going" and os.path.isdir(folder_of(entry))


def due(entry: dict, now: Optional[float] = None) -> bool:
    """Whether ``entry``'s wait is over (agent: minutes, person: a day)."""
    now = time.time() if now is None else now
    ts = closed_ts(entry)
    if not ts:
        return False
    wait = WAIT_S if started_by_agent(entry) else PERSON_WAIT_S
    return now - ts >= wait


def wait_words(entry: dict) -> str:
    """How long ``entry``'s folder waits after the close, in words."""
    return "10 minutes" if started_by_agent(entry) else "a day"


def may_put_away(
    entry: dict, usage: Optional[gc.Usage] = None, *, now: Optional[float] = None
) -> dict:
    """May a closed session's folder be put away now, losing nothing? →
    :func:`check`'s answer once its wait is over (:func:`due`), else one that
    says the wait (``wait``: True). The ONE judgement of a folder a Recently
    closed entry names: Left over's Folders list (finished_tidy_driver.judge)
    and Settings › Disk cleanup (worktree_gc_driver.scan) both show it, so
    the two never disagree about one folder. Read-only."""
    now = time.time() if now is None else now
    if not tidied(entry) and not entry.get("wiped") and not due(entry, now):
        ts = closed_ts(entry)
        return {
            "ok": False,
            "why": K_WAITING
            % (
                gc._ago(now - ts) if ts else "at a time not recorded",
                wait_words(entry),
            ),
            "path": folder_of(entry),
            "repo": "",
            "branch": "",
            "wait": True,
        }
    out = check(entry, usage)
    out["wait"] = False
    return out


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


def held(entry: dict) -> bool:
    """A deleted or put-away session whose folder waits in Left over: Reopen
    brings it back (for a deleted one :func:`restorable` says no, its folder
    not being where it was)."""
    return _left_over(entry, "find")


def in_trash(entry: dict) -> bool:
    """A deleted or put-away session whose folder went from Left over to the
    Trash: Reopen can't bring that folder back until it is put back from the
    Trash (a put-away one reopens on a new folder from its branch)."""
    return _left_over(entry, "trashed")


def _left_over(entry: dict, how: str) -> bool:
    f = folder_of(entry)
    if not (entry.get("wiped") or tidied(entry)) or not f or os.path.isdir(f):
        return False
    try:
        from backend.web.core import holding

        return getattr(holding, how)(f) is not None
    except Exception:  # noqa: BLE001
        return False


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


def _held_elsewhere(repo: str, sha: str, pin: str = "") -> bool:
    """A local branch or tag already has ``sha``, or ``pin`` (the ref the
    caller wrote for it this very tidy). Never a remote-tracking ref: it is
    only a cache of the server's branch, gone at the next ``fetch
    --prune`` once the branch is deleted there."""
    refs = ["refs/heads", "refs/tags"] + ([pin] if pin else [])
    cp = gc._git(
        repo,
        "for-each-ref",
        "--count=1",
        "--contains",
        sha,
        "--format=%(refname)",
        *refs,
    )
    return cp.returncode == 0 and bool((cp.stdout or "").strip())


def _new_pin(repo: str, path: str, sha: str) -> str:
    """Write a new ref under :data:`REF_PREFIX` holding ``sha`` for the
    folder ``path`` → its name ("" when git couldn't). Never over an
    earlier pin: that may hold work no other ref has, so a free name is
    taken (``<id>-2``, ``<id>-3``…)."""
    base = REF_PREFIX + gc.item_id(path)
    cp = gc._git(
        repo, "for-each-ref", "--format=%(objectname) %(refname)", base, base + "-*"
    )
    for line in (cp.stdout or "").splitlines() if cp.returncode == 0 else ():
        obj, _sp, name = line.partition(" ")
        if obj == sha and name:
            return name  # an earlier pin holds this very commit: no new ref
    ref = _free_pin(repo, path)
    if ref and gc._git(repo, "update-ref", ref, sha, "").returncode == 0:
        return ref
    return ""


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
    path: str, repo: str, branch: str, landed: Optional[list] = None, pin: str = ""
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
        if not _held_elsewhere(repo, sha, pin):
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


def unseen_work(path: str, repo: str, branch: str, pin: str = "") -> str:
    """The work in a folder that ``git status`` never shows and that goes
    with the folder: a merge, rebase, bisect, cherry-pick or revert under
    way (its marks live in the worktree's own git folder:
    ``work_pin.refusal``), an edit git was told not to look at, or a commit
    no branch has → the plain-words reason it stays ("" when there is none).
    The one rule for every door that deletes or moves a folder: the tidy
    (:func:`check`, both doors), Disk cleanup (``worktree_gc._classify``),
    the re-run reclaim and the hand-off."""
    from backend.web.core import work_pin

    cant = work_pin.refusal(path)
    if cant:
        return cant
    if _hidden_edits(path):
        return K_HIDDEN
    if loose_commits(path, repo, branch, pin=pin) != []:
        return K_LOOSE
    return ""


def _came_home(path: str) -> Optional[dict]:
    """The finished move whose session came back from ``path`` into a new
    folder (``placement_handoff.came_home_from``), else None."""
    try:
        from backend.web.core import placement_handoff as _ph

        return _ph.came_home_from(path)
    except Exception:  # noqa: BLE001
        return None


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


def _shown(files: List[str]) -> str:
    more = len(files) - 3
    return ", ".join(files[:3]) + (" and %d more" % more if more > 0 else "")


def check(
    entry: dict,
    usage: Optional[gc.Usage] = None,
    *,
    person: bool = False,
    drop_ignored: bool = False,
    pin: str = "",
) -> dict:
    """Whether ``entry``'s folder may go → ``{"ok", "why", "path", "repo",
    "branch", "head", "save", "keep": [files to keep aside], "keep_bytes"}``.
    ``why`` is the plain-words reason it stays ("" when ok). By itself
    (``person`` False) only a folder that can lose nothing may go (module
    docstring); the person's door also takes uncommitted work (``save``:
    pinned) and small ignored files (``keep``: kept aside), and, with
    ``drop_ignored`` (they said Delete, told the size), large ones go with
    it. ``pin``: a ref the caller wrote for its HEAD (a detached one). Read-only."""
    path = folder_of(entry)
    out: dict = {"ok": False, "why": "", "path": path, "repo": "", "branch": ""}
    out.update({"head": "", "save": False, "keep": [], "keep_bytes": 0})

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
    return _judge(path, out, usage, person, drop_ignored, pin)


def _blank(path: str) -> dict:
    out: dict = {"ok": False, "why": "", "path": path, "repo": "", "branch": ""}
    out.update({"head": "", "save": False, "keep": [], "keep_bytes": 0})
    return out


def _judge(
    path: str, out: dict, usage, person: bool, drop_ignored: bool, pin: str = ""
) -> dict:
    """:func:`check`'s questions of the folder itself (:func:`may_go` asks
    the same, ``person`` False)."""

    def keep(why: str) -> dict:
        out["why"] = why
        return out

    if not path or not os.path.isdir(path):
        return keep(K_MISSING)
    try:
        root = gc.worktrees_root()
    except OSError:  # no config dir to read it from: not ours, so it never goes
        root = ""
    if os.path.islink(path) or not root or not gc.strictly_under(path, root):
        return keep(K_NOT_OURS)
    if not os.path.isfile(os.path.join(path, ".git")):
        return keep(K_NOT_WORKTREE)
    repo = gc.main_repo_of(path)
    if not repo or not os.path.isdir(repo):
        return keep(K_NOT_WORKTREE)
    out["repo"] = repo
    listed, locked = _worktree_listed(repo, path)
    if not listed:
        return keep(K_UNREGISTERED)
    if locked:
        return keep(K_LOCKED)
    counts = gc.status_counts(path)
    if counts is None:
        return keep(K_STATUS)
    if counts["tracked"] or counts["untracked"]:
        if not person:
            return keep(K_UNCOMMITTED if counts["tracked"] else K_UNTRACKED)
        out["save"] = True
    # git's "clean" is no proof where a filter or a line-ending rule stands
    # between the disk and what git keeps (a notebook's outputs a clean
    # filter drops): by itself such a folder stays; the person's door pins
    # those bytes as they are (work_pin.snapshot).
    from backend.web.core import work_pin

    uf = work_pin.unfaithful(path, stop_at_filter=not person)
    if uf is None:
        return keep(K_FILTER_UNSURE)
    if not person and uf["filtered"]:
        return keep(K_FILTER % _shown(uf["filtered"]))
    if uf["differ"]:
        if not person:
            return keep(K_FILTER_BYTES % _shown(uf["differ"]))
        out["save"] = True
    branch, sha = _head(path)
    if not sha:
        return keep(K_HEAD)
    out["branch"], out["head"] = branch, sha
    if not branch and not _held_elsewhere(repo, sha, pin):
        return keep(K_DETACHED)
    if gc.nested_checkout(path):
        return keep(K_NESTED)
    unseen = unseen_work(path, repo, branch, pin)
    if unseen:
        return keep(unseen)
    if not person:
        stuck = undeletable(path)
        if stuck:
            return keep(K_UNDELETABLE % stuck)
    risk = gc.at_risk_ignored(path, repo, full=True, output=True)
    if not risk["complete"]:
        return keep(K_IGNORED_UNREAD)
    files, total = list(risk["files"]), int(risk["bytes"] or 0)
    if files:
        out["ignored_bytes"] = total
        out["ignored_files"] = files[:5]
    if files and not person:
        n = "1 file" if len(files) == 1 else "%d files" % len(files)
        return keep(K_IGNORED % (n, _shown(files)))
    if total > KEEP_MAX_BYTES:
        if not drop_ignored:
            return keep(K_IGNORED_BIG % gc._human_bytes(total))
        files, total = [], 0
    out["keep"], out["keep_bytes"] = files, total
    # Last: a program that started in it while the rest was read is seen.
    if usage is not None:
        why = usage.using(path)
        if why:
            return keep(_in_use(why))
    out["ok"] = True
    return out


def undeletable(path: str, limit: int = 200000) -> str:
    """The first folder inside ``path`` its owner can't delete from (no
    write permission: made by another user, or read-only) → its path
    relative to ``path`` ("" when there is none). Past ``limit`` folders, or
    one that can't be read: "?" (can't tell). Read-only."""
    seen = 0
    stack = [path]
    while stack:
        d = stack.pop()
        seen += 1
        if seen > limit:
            return "?"
        if not os.access(d, os.W_OK | os.X_OK):
            return os.path.relpath(d, path)
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
        except OSError:
            return os.path.relpath(d, path)
    return ""


def may_go(
    path: str,
    usage: Optional[gc.Usage] = None,
    *,
    judged: Optional[list] = None,
    root: str = "",
    pin: str = "",
) -> str:
    """May ``path`` go by itself, losing nothing? → the one true reason it
    stays, or a ``removals.Pass`` ("": it may) — the only key
    ``removals.away`` takes. Every removal of a worktree nobody asked for
    asks it: the tidy, Disk cleanup (its automatic pass and its Clear), the
    re-run and review reclaims, the General sweep.

    A worktree: :func:`check`'s own questions of the folder (MindFlock's,
    registered, unlocked, clean, nothing under way, its commit on a branch,
    no checkout inside, every ignored file rebuildable or the main
    checkout's), then the programs, read fresh. An empty folder strictly
    under ``root`` (a General folder): nothing to lose, but a program in it
    keeps it. Last of all the files git ignores are read again and compared
    with ``judged`` (what the caller judged; None: what this call saw
    first): anything new or changed keeps it. A commit only a
    remote-tracking ref has is not held: it needs a local branch or tag,
    or ``pin``, a ref the caller wrote for it first (the tidy pins every
    detached HEAD). Read-only."""
    from backend.web.core import removals

    if root and path and not os.path.islink(path) and gc.strictly_under(path, root):
        try:
            empty = os.path.isdir(path) and not os.listdir(path)
        except OSError:
            empty = False
        if empty:
            return _using_now(path, usage) or removals.grant(
                path, "", recheck=lambda: _using_now(path, usage)
            )
    seen = _ignored_seen(path) if judged is None and os.path.isdir(path) else judged
    res = _judge(path, _blank(path), None, False, False, pin)
    why = res["why"] if not res["ok"] else _using_now(path, usage)
    if not why and (seen is None or _ignored_seen(path) != seen):
        why = K_IGNORED_MOVED

    # away() reads the processes once more right before it moves the
    # folder, and LAST compares the ignored files again: one written while
    # the processes were read keeps it.
    def recheck() -> str:
        late = _using_now(path, usage)
        if not late and (seen is None or _ignored_seen(path) != seen):
            late = K_IGNORED_MOVED
        return late

    return why or removals.grant(path, res["repo"], recheck=recheck)


def usage_now() -> gc.Usage:
    """The processes read now, for a caller that has no reading (one per
    sweep, not one per folder). Raises when they can't be read."""
    from backend.web.core import worktree_gc_driver as drv

    u = gc.Usage()
    procs = drv.procs_now()
    u.proc_index, u.procs, u.procs_at = procs, procs.using, time.monotonic()
    u.refresh_procs = drv.procs_now
    return u


def _using_now(path: str, usage: Optional[gc.Usage]) -> str:
    """A program or session in ``path`` now → why it stays ("" = none, for
    sure): the processes are read NOW (a usage that has a
    ``refresh_procs``; never a reading the pass made earlier), or read now
    when ``usage`` has none. A usage with neither is the caller's own
    answer, used as given."""
    try:
        if usage is None or usage.procs is None:
            named = usage.using(path) if usage is not None else ""
            usage = named and usage or usage_now()
        else:
            fresh(usage, now=True)
        why = usage.using(path)
    except Exception:  # noqa: BLE001 — can't tell: it stays
        return K_BLIND
    return _in_use(why) if why else ""


def _pinned(repo: str, folder: str) -> bool:
    """``folder`` was tidied away with its work kept under the tidy's pin."""
    if not repo:
        return False
    base = REF_PREFIX + gc.item_id(folder)
    cp = gc._git(
        repo, "for-each-ref", "--count=1", "--format=%(refname)", base, base + "-*"
    )
    return cp.returncode == 0 and bool((cp.stdout or "").strip())


# ------------------------------------------------------------------ the tidy


def kept_dir(path: str) -> str:
    return os.path.join(gc.kept_root(), KEPT_SUBDIR, gc.item_id(path))


#: On a Recently closed entry: when a Reopen put its folder back. Every
#: server on the home reads it (``_restored`` is only this process's).
BACK_AT = "back_at"


def _mark_all(path: str, mark: Optional[dict], srv=None, *, back: bool = False) -> None:
    """Set (or, with None, clear) the tidy mark on every Recently closed entry
    whose folder is ``path``: two closed sessions sharing a folder both come
    back from it. ``back``: a Reopen just put it back — say so on the
    entries (:data:`BACK_AT`), so no server tidies it again meanwhile."""
    from backend.web.core import recently_closed as rc

    want = gc.norm(path)
    now = time.time()

    def fn(items: list):
        changed = False
        for e in items:
            if isinstance(e, dict) and gc.norm(folder_of(e)) == want:
                if mark is None:
                    changed = e.pop(MARK, None) is not None or changed
                else:
                    e[MARK] = dict(mark)
                    changed = True
                if back:
                    e[BACK_AT] = now
                    changed = True
        return items if changed else None

    rc.update(fn, srv)


def _closed_ts(entry: dict) -> float:
    """When ``entry``'s session was closed (epoch s; 0.0 unknown)."""
    try:
        return _dt.datetime.fromisoformat(str(entry.get("closed_at") or "")).timestamp()
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _just_back(entry: dict) -> bool:
    """A Reopen (on any server of this home) put the folder back lately. A
    time in the future (a clock that jumped) holds it too: unsure keeps. A
    Close after that Reopen ends the hold: the agent it waited for is gone
    (:func:`_held`)."""
    try:
        at = float(entry.get(BACK_AT) or 0.0)
    except (TypeError, ValueError):
        return False
    return bool(at) and time.time() - at < RESTORED_HOLD_S and at >= _closed_ts(entry)


def _free_kept(path: str) -> str:
    """A kept folder's name for ``path`` that nothing has yet. An older copy
    of the same folder (one a Reopen could not put back) stays: the new one
    gets its own name beside it."""
    dest = base = kept_dir(path)
    n = 1
    while os.path.lexists(dest):
        n += 1
        dest = "%s-%d" % (base, n)
    return dest


def _free_pin(repo: str, path: str) -> str:
    """A pin's name for ``path`` that no ref has yet ("" when git can't
    say): never over an earlier pin, it may hold work nothing else has."""
    base = REF_PREFIX + gc.item_id(path)
    for n in range(1, 50):
        ref = base if n == 1 else "%s-%d" % (base, n)
        if gc._git(repo, "show-ref", "--verify", "-q", ref).returncode != 0:
            return ref  # a create-only update-ref refuses it if it is taken after all
    return ""


def _keep_aside(path: str, files: Iterable[str], dest: str = "") -> str:
    """Copy ``files`` (relative to ``path``) to ``dest`` (a fresh kept
    folder, :func:`_free_kept` when not named) → its path ("" when there
    was nothing). Raises OSError when any copy failed."""
    files = list(files)
    if not files:
        return ""
    dest = dest or _free_kept(path)
    if os.path.lexists(dest):
        raise OSError("%s is there already" % dest)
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


def tidy(
    entry: dict,
    usage: Optional[gc.Usage] = None,
    srv=None,
    drop_ignored: bool = False,
    *,
    person: bool = False,
    kind: str = "auto",
) -> dict:
    """Move ``entry``'s folder into the holding folder when :func:`check`
    allows it → ``{"ok", "why", "path", "bytes"}`` (``bytes``: measured
    before any check). Nothing is deleted: one rename (``holding.put``), and
    Reopen or Put back brings it back as it was. ``person``: the person's
    Put it away (any folder of ours no program uses, its work as it is);
    ``kind``: who asked, as the held list says it ("auto", "removed",
    "cleared"). ``drop_ignored`` is no longer needed (nothing is dropped)
    and is ignored. Never raises."""
    path = folder_of(entry)
    try:
        with _lock:
            return _tidy_locked(entry, usage, srv, person, drop_ignored or False, kind)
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


def _held(path: str, srv, closed: float = 0.0) -> str:
    """Why the folder must stay right now, beyond :func:`check`. A Reopen
    holds it while its agent boots, unless the session was closed again
    since (``closed``, its entry's close time): then the person's Put away
    was refused for half an hour with "it was just reopened" (the walk)."""
    at = _restored.get(gc.norm(path), 0.0)
    if at and time.time() - at < RESTORED_HOLD_S and at >= closed:
        return K_JUST_BACK
    live = _live_user(path, srv)
    return K_IN_USE % live if live else ""


def _in_use(why: str) -> str:
    """The keep reason for a usage answer: a blind process reading says it
    can't tell, never "in use"."""
    from backend.web.core import disk_ledger as dl

    if why == dl.BLIND_WHY:
        return K_BLIND
    return why if dl.cant_tell(why) else K_IN_USE % why


#: A process list older than this is read again before it decides a folder
#: (Clear it may run for minutes: a terminal opened meanwhile must be seen).
PROCS_FRESH_S = 20.0


def fresh(usage: Optional[gc.Usage], *, now: bool = False) -> None:
    """Read ``usage``'s processes again when they are older than
    :data:`PROCS_FRESH_S` (``now``: whatever their age — the reading that
    lets a folder go). A usage made with a ``refresh_procs`` (a function
    returning a fresh ``disk_ledger.Procs``) and ``procs_at`` (its
    ``time.monotonic()``) is refreshed; any other is used as given. A
    reading that fails is blind: nothing reads as free on it."""
    again = getattr(usage, "refresh_procs", None)
    if usage is None or again is None:
        return
    age = time.monotonic() - float(getattr(usage, "procs_at", 0.0) or 0.0)
    if not now and age < PROCS_FRESH_S:
        return
    from backend.web.core import disk_ledger as dl

    try:
        procs = again()
    except Exception:  # noqa: BLE001 — unread: blind, never the older list
        procs = dl.Procs()
        procs.blind = True
    usage.proc_index = procs
    usage.procs = procs.using
    usage.procs_at = time.monotonic()


def _tidy_locked(
    entry: dict,
    usage,
    srv,
    person: bool = False,
    drop_ignored: bool = False,
    kind: str = "auto",
) -> dict:
    now_entry = _current(entry, srv)
    if now_entry is None:
        return {"ok": False, "why": K_REOPENED, "path": folder_of(entry)}
    entry = now_entry
    path = folder_of(entry)
    if (tidied(entry) or {}).get("state") == "going":
        # An earlier tidy of it stopped before its removal: settled first.
        _settle_locked(entry, usage, srv, finish=not person, mend=True)
        entry = _current(entry, srv) or entry
        if tidied(entry):
            why = K_TIDIED_HALF if os.path.isdir(path) else ""
            return {"ok": bool(not why), "why": why, "path": path}
    held = K_JUST_BACK if _just_back(entry) else _held(path, srv, _closed_ts(entry))
    if held:
        return {"ok": False, "why": held, "path": path}
    # Measured BEFORE the checks: nothing walks the folder between the last
    # check and the removal.
    size = _freed(path) if os.path.isdir(path) else 0
    fresh(usage)
    if person:
        why = _may_move(entry, path, usage)
        if why:
            return {"ok": False, "why": why, "path": path, "bytes": size}
        return _hold_for_person(entry, usage, srv, size)
    # A detached HEAD is pinned first (cheap; an earlier pin of the same
    # commit is used again): only a local branch, a tag or this pin holds a
    # commit. No pass and no undo ever deletes a pin.
    pin = _pin_detached(path)
    res = check(entry, usage, pin=pin)
    if not res["ok"]:
        return {"ok": False, "why": res["why"], "path": path, "bytes": size}
    res["ignored_seen"] = _ignored_seen(path)  # what was judged, read again last
    repo = res["repo"]
    mark = {"at": time.time(), "head": res["head"], "branch": res["branch"]}
    mark.update({"repo": repo, "kept": "", "ref": pin, "state": "going", "moves": True})
    same = _env_names(path)
    if same:
        # The same bytes as the main checkout's: a Reopen after an Empty
        # (rebuilt from the branch) copies them back from there.
        mark["from_main"] = same
    _mark_all(path, mark, srv)
    if _before_remove is not None:
        _before_remove(path)
    why_late = _late(entry, path, usage, srv)
    ok = why_late or may_go(path, usage, judged=res["ignored_seen"], pin=pin)
    if ok:
        _mark_all(path, None, srv)
        return {"ok": False, "why": ok, "path": path, "bytes": size}
    err = removals.away(
        ok,
        "a closed session's folder: clean, its commit on a local branch or "
        "pinned, and every ignored file rebuildable or in the main checkout",
        kind=kind,
    )
    if err:
        # Nothing moved (one rename, or none): the folder is as it was.
        _mark_all(path, None, srv)
        return {"ok": False, "why": err, "path": path, "bytes": size}
    _held_mark(path, mark, srv, kind, entry)
    _drop_empty_parents(path)
    return {"ok": True, "why": "", "path": path, "bytes": size}


def _held_mark(path: str, mark: dict, srv, kind: str, entry: dict) -> None:
    """The folder is in the holding folder: say so on its entries (Reopen
    puts it back from there) and on its record (who, and why)."""
    from backend.web.core import holding

    rec = holding.find(path) or {}
    if rec:
        holding.label(str(rec["id"]), title=str(entry.get("title") or ""), kind=kind)
    _mark_all(path, dict(mark, state="held", held=str(rec.get("id") or "")), srv)


def _may_move(entry: dict, path: str, usage) -> str:
    """Why the person's Put it away can't move ``path`` ("" = it can): a
    move loses nothing, so only what makes a move wrong is asked — the
    folder is MindFlock's own registered, unlocked worktree, and no program
    or session is in it."""
    data = entry.get("data") if isinstance(entry.get("data"), dict) else {}
    if entry.get("in_place") or data.get("in_place"):
        return K_IN_PLACE
    if data.get("general"):
        return K_GENERAL
    if not path or not os.path.isdir(path):
        return K_MISSING
    if os.path.islink(path) or not gc.strictly_under(path, gc.worktrees_root()):
        return K_NOT_OURS
    if not os.path.isfile(os.path.join(path, ".git")):
        return K_NOT_WORKTREE
    repo = gc.main_repo_of(path)
    if not repo or not os.path.isdir(repo):
        return K_NOT_WORKTREE
    listed, locked = _worktree_listed(repo, path)
    if not listed:
        return K_UNREGISTERED
    if locked:
        return K_LOCKED
    return _using_now(path, usage)


def _hold_for_person(entry: dict, usage, srv, size: int) -> dict:
    """The person's Put it away: the folder moves whole into the holding
    folder, every byte as it is (uncommitted work, ignored files, its
    index), and Reopen or Put back brings it back as it was. The mark
    "going" first, then the last look (a program started, a Reopen
    meanwhile), then the one rename."""
    from backend.web.core import holding

    path = folder_of(entry)
    repo = gc.main_repo_of(path)
    branch, head = _head(path)
    mark = {"at": time.time(), "head": head, "branch": branch, "repo": repo}
    mark.update({"kept": "", "ref": "", "state": "going", "moves": True})
    _mark_all(path, mark, srv)
    if _before_remove is not None:
        _before_remove(path)
    why_late = _late(entry, path, usage, srv)
    if why_late:
        _mark_all(path, None, srv)
        return {"ok": False, "why": why_late, "path": path, "bytes": size}
    rec, err = holding.put(
        path,
        "the person put it away in Tidy up",
        repo=repo,
        title=str(entry.get("title") or ""),
        kind="put_away",
        size=size,
    )
    if err:
        _mark_all(path, None, srv)
        return {"ok": False, "why": err, "path": path, "bytes": size}
    _mark_all(path, dict(mark, state="held", held=rec["id"]), srv)
    _drop_empty_parents(path)
    return {"ok": True, "why": "", "path": path, "bytes": size}


def _pin_detached(path: str) -> str:
    """A ref holding the folder's HEAD when it is detached → its name, ""
    when it is on a branch (or git can't say: the check then keeps it)."""
    if not os.path.isfile(os.path.join(path, ".git")):
        return ""
    branch, sha = _head(path)
    repo = gc.main_repo_of(path)
    if branch or not sha or not repo:
        return ""
    return _new_pin(repo, path, sha)


def _env_names(path: str) -> List[str]:
    """The ``.env*`` files at the top of ``path`` (the check found each the
    same as the main checkout's): a Reopen copies them back from there."""
    try:
        return sorted(
            n
            for n in os.listdir(path)
            if n.startswith(".env") and os.path.isfile(os.path.join(path, n))
        )
    except OSError:
        return []


def _copy_from_main(repo: str, path: str, names) -> None:
    """Copy each of ``names`` from the main checkout ``repo`` into the
    rebuilt ``path`` where nothing is. Never raises."""
    for n in names:
        n = os.path.basename(str(n))
        src, dst = os.path.join(repo, n), os.path.join(path, n)
        try:
            if n and os.path.isfile(src) and not os.path.lexists(dst):
                shutil.copy2(src, dst)
        except OSError:
            pass


#: A file git ignores was written or changed while the folder was judged.
K_IGNORED_MOVED = "a file git ignores changed in it while MindFlock looked"


def _ignored_seen(path: str) -> Optional[list]:
    """Every file git ignores in ``path``, with its size and time (None:
    git or the disk couldn't say). Read before the check and again as the
    last thing before the removal: anything new or changed keeps it."""
    cp = gc._git(path, "ls-files", "-z", "--others", "--ignored", "--exclude-standard")
    if cp.returncode != 0:
        return None
    seen = []
    for rel in (cp.stdout or "").split("\0"):
        try:
            full = os.path.join(path, rel)
            st = os.lstat(full) if rel else None
        except OSError:
            return None
        if st is not None:
            seen.append((rel,) + stat_sig(st, full))
    return seen


def _late(entry: dict, path: str, usage, srv) -> str:
    """Right before the removal, after the mark: a program that started in
    the folder, a session that holds it, a Reopen meanwhile → why it stays
    ("" = none)."""
    fresh(usage)
    late = (usage.using(path) if usage is not None else "") or ""
    why = _in_use(late) if late else _held(path, srv, _closed_ts(entry))
    if not why:
        cur = _current(entry, srv)
        if cur is None:
            why = K_REOPENED
        elif _just_back(cur) or (tidied(cur) or {}).get("state") != "going":
            why = K_JUST_BACK  # another server put it back meanwhile
    return why


def slim(entry: dict, usage: Optional[gc.Usage], srv=None) -> int:
    """1.0: no pass deletes anything in place, so a closed folder that stays
    keeps its ``node_modules``, ``.venv`` and caches too (a "rebuildable"
    folder named so may hold a file git tracks, or the person's own). → 0.
    The whole folder goes to the holding folder or stays."""
    return 0


def _freed(path: str) -> int:
    """Bytes removing ``path`` gives back (files nothing else hard-links;
    :func:`worktree_gc.walk_sizes`), 0 when it can't be measured."""
    try:
        m = gc.walk_sizes(path) or {}
        return int(m.get("free") if m.get("free") is not None else m.get("size") or 0)
    except Exception:  # noqa: BLE001
        return 0


def _drop_empty_parents(path: str) -> None:
    """Remove the now-empty folders above ``path`` up to the worktrees root
    (an owner's folder with nothing left in it). ``rmdir`` only: a folder
    with anything in it stays."""
    root = gc.norm(gc.worktrees_root())
    parent = os.path.dirname(gc.norm(path))
    while parent and parent != root and gc.strictly_under(parent, root):
        if not os.path.isdir(parent) or os.listdir(parent):
            return
        if removals.remove(parent, "empty above a removed worktree", empty_only=True):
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
    if not os.path.lexists(path) or (mark or {}).get("state") == "held":
        # 1.0: a folder that went is in the holding folder, whole: it comes
        # back by one rename, exactly as it was.
        _refuse_came_home(entry, path)
        # A Delete still stopping the session would move it away again:
        # wait for it first, before taking the lock (holding.put_back).
        from backend.web.core import holding

        try:
            holding.after_its_delete(path)
        except ValueError as exc:
            raise BringBackError("Its folder can't be put back: %s." % exc) from exc
        with _lock:
            back = _put_back_held(entry, srv)
        if back is not None:
            return back
    if mark and not os.path.isdir(path):
        _refuse_came_home(entry, path)
    if not mark:
        with _lock:  # a tidy of this very folder may be under way: wait
            mark = tidied(_current(entry, srv) or entry)
            if not mark and os.path.isdir(path):
                # Reopened as it is: every server on the home must leave it
                # now, not only this one — said on the store, under the lock.
                _restored[gc.norm(path)] = time.time()
                _mark_all(path, None, srv, back=True)
        if not mark:
            return False
    with _lock:
        # The pass may have tidied it since the caller read the entry.
        mark = tidied(_current(entry, srv) or entry) or mark
        if mark.get("state") == "held" or not os.path.lexists(path):
            # Moved to the holding folder while this Reopen waited for the
            # lock: it comes back from there, never rebuilt beside it.
            back = _put_back_held(entry, srv)
            if back is not None:
                return back
        left = _left_behind(path, mark)
        if left == "there":
            # Never removed (a crash before the removal), or cut short and
            # mended, or rebuilt by a Reopen that died before it dropped the
            # pin: what is missing of the kept files goes back.
            if mark.get("state") in ("going", BUILT):
                _finish_there(path, mark, srv)
            _restored[gc.norm(path)] = time.time()
            _mark_all(path, None, srv, back=True)
            return False
        if left == "half":
            _set_aside(path, mark)
        elif left == "half-built":
            _clear_half_built(path, mark)
        built = _bring_back_locked(path, mark, entry)
        _restored[gc.norm(path)] = time.time()
        # Still under the lock: no server's tidy runs between the rebuild
        # and this word on the entry.
        _mark_all(path, None, srv, back=True)
    if prepare:
        try:
            from backend.web.core import worktree_setup as _wts

            _wts.start_setup(str(entry.get("title") or ""), mark["repo"], path)
        except Exception:  # noqa: BLE001 — the agent can still start
            pass
    return built


def _put_back_held(entry: dict, srv=None) -> Optional[bool]:
    """Put the entry's folder back from the holding folder → True, or None
    when nothing is held for it. Raises :class:`BringBackError` when it is
    held and can't come back (something is at its path): nothing changed."""
    from backend.web.core import holding

    path = folder_of(entry)
    mark = tidied(_current(entry, srv) or entry) or {}
    rec = holding.read(str(mark.get("held") or "")) if mark.get("held") else None
    if rec is None and not os.path.lexists(path):
        rec = holding.find(path)
    if rec is None:
        return None
    try:
        holding.put_back(str(rec["id"]))
    except ValueError as exc:
        raise BringBackError("Its folder can't be put back: %s." % exc) from exc
    _restored[gc.norm(path)] = time.time()
    _mark_all(path, None, srv, back=True)
    return True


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
      someone put it back. A ``git worktree remove`` of a CLEAN folder cut
      half way (killed, power) while the mark said "going" leaves it with
      tracked files missing and nothing else changed: those files are
      written back from git, only where nothing is, and it is used as is;
    * ``"half"`` — our own folder, cut half way (mark "going", under the
      worktrees root) after its ``.git`` went, or a PINNED one cut at any
      point: what is left is set aside whole (:func:`_set_aside`) and the
      folder is rebuilt from the pin — never the committed text over the
      work the pin holds;
    * ``"other"`` — anything else: the reopen refuses (nothing is changed).
    """
    if not os.path.lexists(path):
        return "gone"
    if os.path.islink(path) or not os.path.isdir(path):
        return "other"
    going = mark.get("state") == "going"
    if os.path.isfile(os.path.join(path, ".git")):
        if going and isinstance(mark.get("pin"), dict) and not _whole(path, mark):
            # Cut once its removal had begun: rebuilt from the pin. Stopped
            # before it: what stands is the person's, newer, and wins.
            return "half" if mark.get("took") else "there"
        if going:
            _write_back_missing(path, mark, legacy=True)
        if mark.get("state") == REBUILDING:
            return "half-built"
        return "there"
    if not os.listdir(path) and not removals.remove(
        path, "an empty folder where a reopen puts its worktree back", empty_only=True
    ):
        return "gone"
    if mark.get("state") == REBUILDING and not _ours(path, mark):
        return "other"  # made at its path meanwhile, by someone else
    if mark.get("state") in ("going", REBUILDING) and gc.strictly_under(
        path, gc.worktrees_root()
    ):
        return "half"
    return "other"


#: The mark's state while a Reopen rebuilds the folder, and once it is
#: rebuilt (before the pin and the kept copies are dropped): a Reopen killed
#: part way is told apart from a folder that stayed.
REBUILDING = "rebuilding"
BUILT = "built"


def _clear_half_built(path: str, mark: dict) -> None:
    """A Reopen died after ``git worktree add`` and before every saved file
    was back. Only the folder that Reopen made itself (:func:`_ours`) is
    touched; another one at the path is refused, nothing changed. Exactly
    the commit and nothing else (no change, no new or ignored file): taken
    back out, losing nothing. Anything more: moved aside whole
    (:func:`_set_aside`), never deleted. Then it is rebuilt."""
    if not _ours(path, mark):
        raise BringBackError(K_THERE_NOW % path)
    repo = str(mark.get("repo") or "")
    head = (gc._out(path, "rev-parse", "HEAD") or "").strip()
    cp = gc._git(path, "status", "--porcelain=v1", "--ignored", "--untracked-files=all")
    bare = (
        cp.returncode == 0
        and not (cp.stdout or "").strip()
        and head
        and head == str(mark.get("head") or "")
    )
    if bare and repo and gc.strictly_under(path, gc.worktrees_root()):
        if not _take_back(repo, path, mark) and not os.path.lexists(path):
            return
    _set_aside(path, mark)


def _cut(path: str, mark: Optional[dict] = None) -> bool:
    """The worktree lacks a tracked file the mark's pin has (no pin: any
    tracked file), or a ``.env`` the mark says came from the main
    checkout, or git can't say: a removal was cut short in it. A file the
    pin itself has deleted is the person's deletion, not a cut."""
    mark = mark or {}
    cp = gc._git(path, "ls-files", "-z", "--deleted")
    if cp.returncode != 0:
        return True
    gone = [r for r in (cp.stdout or "").split("\0") if r]
    pin = mark.get("pin")
    if gone and isinstance(pin, dict):
        from backend.web.core import work_pin

        work = work_pin._ls_tree(path, str(pin.get("work_tree") or ""))
        if work is None:
            return True
        gone = [r for r in gone if r in work]
    if gone:
        return True
    return any(
        not os.path.lexists(os.path.join(path, os.path.basename(str(n))))
        for n in mark.get("from_main") or ()
    )


def _whole(path: str, mark: dict) -> bool:
    """``path`` holds every byte of the mark's pin (its commit, its index
    and its working tree, untracked files too) and no tracked file is
    missing: only then may the pin go."""
    pin = mark.get("pin")
    if not isinstance(pin, dict):
        return True
    from backend.web.core import work_pin

    head = str(mark.get("head") or "")
    idx, work = str(pin.get("index_tree") or ""), str(pin.get("work_tree") or "")
    return not _cut(path, mark) and not work_pin.verify(path, head, idx, work)


def _write_back_missing(path: str, mark: dict, *, legacy: bool = False) -> None:
    """Write back what MindFlock's own removal took, cut short: only files
    the mark says it takes (``took``: the commit the folder was clean at),
    and only when every change in the folder is the deletion of one of
    them — ``git checkout`` of exactly those paths, so no file that is there
    is ever written over — then the ``.env`` files the mark says were the
    main checkout's, where nothing is. A mark that names nothing it took
    changes nothing (``legacy``: a Reopen of an older install's automatic
    mark, clean at its head when made, takes that head)."""
    took = mark.get("took") if isinstance(mark.get("took"), dict) else {}
    tree = str(took.get("tree") or "")
    if (
        not tree
        and legacy
        and not mark.get("took")
        and not mark.get("pin")
        and not mark.get("kept")
    ):
        tree = str(mark.get("head") or "")
    if not tree:
        return
    from backend.web.core import work_pin

    taken = work_pin._ls_tree(path, tree + "^{tree}")
    cp = gc._git(path, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if taken is None or cp.returncode != 0:
        return
    gone = []
    for rec in (cp.stdout or "").split("\0"):
        if not rec:
            continue
        if rec[:2] != " D" or rec[3:] not in taken:
            return  # an edit, a new file, a staged change: not ours to touch
        gone.append(rec[3:])
    if gone:
        why = "files a cut removal deleted, written back from the commit they were clean at"
        removals.git(path, ["checkout", "--", *gone], why)
    repo = str(mark.get("repo") or "")
    if repo:
        _copy_from_main(repo, path, mark.get("from_main") or ())


def _finish_there(path: str, mark: dict, srv=None) -> None:
    """The folder stayed (or was mended): put back any kept file it lacks,
    then drop the pin and the copies as a rebuild does. A Put it away
    stopped before its removal, worked on since: what stands is the
    person's and newer; the pin's older copies of the files that differ go
    aside with a note (:func:`_pin_aside`), never over them. Never
    raises."""
    try:
        left = _put_back_files(str(mark.get("kept") or ""), path)
    except OSError:
        return  # the copies stay with the mark's pin: nothing is dropped
    if _whole(path, mark):  # else the pin stays: it holds what isn't here
        _drop_pin(mark, left, "its folder is back with every kept file")
    elif mark.get("state") == "going" and not mark.get("took"):
        if _pin_aside(path, mark):
            _drop_pin(
                mark, left, "its folder is the person's; the older copies are set aside"
            )


def _kept_left(kept: str, path: str) -> List[str]:
    """The kept-aside files the folder doesn't hold the same (read only)."""
    src_root = os.path.join(kept, "ignored") if kept else ""
    out: List[str] = []
    if not src_root or not os.path.isdir(src_root):
        return out
    for dirpath, dirs, files in os.walk(src_root):
        links = [d for d in dirs if os.path.islink(os.path.join(dirpath, d))]
        for fn in files + links:
            src = os.path.join(dirpath, fn)
            rel = os.path.relpath(src, src_root)
            dst = os.path.join(path, rel)
            if not os.path.lexists(dst) or not _same_file(src, dst):
                out.append(rel)
    return out


def _pin_aside(path: str, mark: dict) -> bool:
    """A Put it away stopped before its removal, and the folder changed
    since: the pin's copies of the files that differ from the folder now
    (older: what was saved when Put it away began) are written under
    ``<kept root>/left-behind/`` with a note saying so → True when nothing
    of the pin is left only in it (written aside, or nothing differs)."""
    from backend.web.core import work_pin

    pin = mark.get("pin") if isinstance(mark.get("pin"), dict) else {}
    head = str(mark.get("head") or "")
    base = work_pin._ls_tree(path, head + "^{tree}") if head else None
    work = work_pin._ls_tree(path, str(pin.get("work_tree") or ""))
    if base is None or work is None:
        return False
    filemode = work_pin._filemode(path)
    differ = []
    for rel, want in sorted(work.items()):
        if want == base.get(rel) or want[0] == "160000":
            continue  # as the commit has it: git keeps that copy for ever
        have = work_pin._disk(path, rel, filemode)
        if have is None or have[1] != want[1]:
            differ.append((rel, want))
    if not differ:
        return True
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base_dir = os.path.join(
        gc.kept_root(), LEFT_SUBDIR, "%s_%s-saved" % (stamp, gc.item_id(path))
    )
    dest, n = base_dir, 1
    while os.path.lexists(dest):
        n += 1
        dest = "%s-%d" % (base_dir, n)
    try:
        for rel, (mode, obj) in differ:
            cp = gc._git(path, "cat-file", "blob", obj, text=False)
            if cp.returncode != 0:
                return False
            full = os.path.join(dest, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            if mode == "120000":
                os.symlink(os.fsdecode(cp.stdout), full)
            else:
                with open(full, "wb") as fh:
                    fh.write(cp.stdout)
        with open(os.path.join(dest, "README.txt"), "w", encoding="utf-8") as f:
            f.write(
                "When MindFlock began putting the folder %s away, it saved the "
                "work in it. It was stopped before the folder went, and the "
                "work went on in that folder afterwards, so the folder was kept "
                "as it is now: those are your newer copies. Here are the copies "
                "MindFlock had saved of the files that are different now, the "
                "OLDER ones:\n%s\nCompare them with the folder; delete this "
                "when you have looked.\n" % (path, "\n".join(r for r, _w in differ))
            )
    except OSError:
        return False
    return True


def _drop_pin(mark: dict, left: List[str], why: str) -> None:
    """The folder is back (an older version's mark). 1.0 (after judge 8):
    nothing is deleted here. The pin stays: a pin goes only with the Empty
    of its held folder. The kept copies, once every one of them went back
    (``left`` names those that could not), move whole to the holding
    folder, where only the person's Move to Trash sends them on. Never raises."""
    kept = str(mark.get("kept") or "")
    if (
        kept
        and not left
        and gc.strictly_under(kept, gc.kept_root())
        and os.path.isdir(kept)
    ):
        from backend.web.core import holding

        try:
            holding.put(kept, why, kind="copy")
        except Exception:  # noqa: BLE001 — the copies stay where they are
            pass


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
        err = removals.remove(path, "what a cut removal left, set aside", aside=dest)
        if err:
            raise OSError(err)
        with open(os.path.join(dest, "README.txt"), "a", encoding="utf-8") as f:
            f.write(
                "MindFlock was taking the folder %s away (its work is saved on "
                "branch %s) and was stopped half way. This is what was left of "
                "it, set aside as it was; the folder was rebuilt from git and "
                "what MindFlock had saved when it began. If you changed anything "
                "here after that stop, this is the only copy of it: compare it "
                "with the rebuilt folder before you delete it.\n"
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
        raise BringBackError(K_THERE_NOW % path)
    if _free_bytes(_existing_parent(path)) < MIN_FREE_BYTES:
        raise BringBackError(
            "The disk is full, so its folder %s can't be put back yet. Free "
            "some space and reopen it again." % path,
            507,
        )
    # A removal of ours cut short (the mark says so) or remains just set
    # aside can leave git's registration of this very path: it would make
    # git refuse the add. Never one of a folder that is merely missing.
    if mark.get("state") in ("going", REBUILDING):
        removals.forget(repo, path, "its own cut removal, before the reopen")
    snap = str(mark.get("snapshot") or "")
    work = mark.get("pin") if isinstance(mark.get("pin"), dict) else None
    if work:
        from backend.web.core import work_pin

        if not work_pin.read_back(repo, work):
            raise BringBackError(
                "Its folder %s can't be put back: its saved work can't be read "
                "from %s. Nothing was changed." % (path, ref or "its pin")
            )
        tip = ""
        if branch and gitutil_ref(repo, "refs/heads/" + branch):
            tip = (gc._out(repo, "rev-parse", "refs/heads/" + branch) or "").strip()
            if tip != head:
                raise BringBackError(
                    K_BRANCH_MOVED % (path, branch, ref or work["work"])
                )
        snap = ""  # laid back below, exactly
    if work and branch and tip:
        args = ["worktree", "add", path, branch]
    elif work and branch:
        args = ["worktree", "add", "-b", branch, path, head]
    elif work:
        args = ["worktree", "add", "--detach", path, head]
    elif branch and gitutil_ref(repo, "refs/heads/" + branch):
        args = ["worktree", "add", path, branch]
    elif branch:
        # A moved folder's pin is its uncommitted work on top of HEAD: the
        # branch comes back at HEAD, that work as uncommitted files.
        start = ref if ref and gitutil_ref(repo, ref) and not snap else head
        args = ["worktree", "add", "-b", branch, path, start]
    else:
        args = ["worktree", "add", "--detach", path, head if snap else (ref or head)]
    # The folder is made here, by this Reopen (mkdir fails if anything is
    # there), and said on the entry with its inode before git fills it: a
    # Reopen killed from here on is seen as one, and its undo can tell this
    # folder from one made at the same path meanwhile.
    before = mark
    mark = dict(mark, state=REBUILDING, made=_make_own(path))
    _mark_all(path, mark)

    def undo(words: str, status: int = 409):
        left = _take_back(repo, path, mark)
        if left:
            _mark_all(path, before)  # not ours to rebuild over: as it was
        raise BringBackError(words + (" " + left if left else ""), status)

    cp = gc._git(repo, *args, timeout=600)
    if cp.returncode != 0:
        msg = (cp.stderr or cp.stdout or "").strip().splitlines()
        undo(
            "Its folder %s couldn't be put back: %s"
            % (path, msg[-1] if msg else "git worktree add failed")
        )
    if work:
        err = work_pin.lay_back(path, work)
        if err:
            undo(
                "Its folder %s couldn't be put back with the work saved from "
                "it: %s. It is kept at %s." % (path, err, ref or work["work"])
            )
    if snap:
        err = _put_back_uncommitted(path, head, snap)
        if err:
            undo(
                "Its folder %s couldn't be put back with the changes it had "
                "when it moved: %s. They are kept at %s." % (path, err, ref or snap)
            )
    try:
        left = _put_back_files(str(mark.get("kept") or ""), path, rebuilt=True)
    except OSError as exc:
        undo("Its folder %s couldn't be put back: %s" % (path, exc), 507)
    _copy_from_main(repo, path, mark.get("from_main") or ())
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
    # Every saved file is back: from here a killed Reopen only has the pin
    # and the copies left to drop (:func:`_finish_there`).
    mark = dict(mark, state=BUILT)
    _mark_all(path, mark)
    _drop_pin(mark, left, "its folder is rebuilt with every saved file")
    return True


def _put_back_uncommitted(path: str, head: str, snap: str) -> str:
    """Lay the moved folder's uncommitted work (``snap``: a commit of its
    whole tree on top of ``head``) over the rebuilt folder, as uncommitted
    files — changed, new and removed ones alike → "" or what went wrong."""
    import subprocess

    try:
        diff = subprocess.run(
            _gitutil.pin_argv(["git", "-C", path, "diff", *gc.PATCH_FLAGS, head, snap]),
            env=_gitutil.safe_env(),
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
            env=_gitutil.safe_env(),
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
                if removals.remove(
                    dst, "made by the checkout's hook; the kept file goes back"
                ):
                    left.append(rel)
                    continue
            os.makedirs(parent, exist_ok=True)
            if not _place_new(src, dst):
                left.append(rel)  # a file written there meanwhile stays
    return left


def _place_new(src: str, dst: str) -> bool:
    """Copy the kept file ``src`` to ``dst`` only if nothing is at ``dst``
    at the very moment it lands → whether it landed. A file written there
    since the caller looked is never written over: a temp copy is linked
    into place (refused when the name is taken), or, where links can't be
    made, ``dst`` is created exclusively."""
    if os.path.islink(src):
        try:
            os.symlink(os.readlink(src), dst)
            return True
        except FileExistsError:
            return False
    tmp = os.path.join(
        os.path.dirname(dst),
        ".%s.mindflock-%d-%s.tmp"
        % (os.path.basename(dst), os.getpid(), os.urandom(3).hex()),
    )
    # Made here, exclusively (never over a file of that name), and proven
    # ours right after its last write: only then is it deleted in place.
    tfd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(tfd, "wb") as out, open(src, "rb") as f:
        shutil.copyfileobj(f, out)
    shutil.copystat(src, tmp)
    proof = removals.made(tmp)
    try:
        try:
            os.link(tmp, dst)
            return True
        except FileExistsError:
            return False
        except OSError:
            pass  # no hard links here: create it exclusively
        try:
            fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return False
        with os.fdopen(fd, "wb") as out, open(tmp, "rb") as f:
            shutil.copyfileobj(f, out)
        shutil.copystat(tmp, dst)
        return True
    finally:
        removals.remove(tmp, "MindFlock's own temp copy of a kept file", proof=proof)


def _same_file(a: str, b: str) -> bool:
    if os.path.islink(a) or os.path.islink(b):
        return (
            os.path.islink(a) and os.path.islink(b) and os.readlink(a) == os.readlink(b)
        )
    return os.path.isfile(b) and filecmp.cmp(a, b, shallow=False)


def _make_own(path: str) -> List[int]:
    """Make the folder a Reopen rebuilds → its ``[device, inode]``, the
    proof that a folder at ``path`` later is the one this Reopen made.
    Raises :class:`BringBackError` when anything is there (nothing is
    changed)."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.mkdir(path)
        st = os.lstat(path)
    except FileExistsError as exc:
        raise BringBackError(K_THERE_NOW % path) from exc
    except OSError as exc:
        raise BringBackError(
            "Its folder %s can't be put back: %s. Nothing was changed." % (path, exc)
        ) from exc
    return [st.st_dev, st.st_ino]


def _ours(path: str, mark: dict) -> bool:
    """``path`` is the very folder a Reopen made (:func:`_make_own`): the
    same device and inode the mark says, and not a link."""
    made = mark.get("made")
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return (
        isinstance(made, list)
        and len(made) == 2
        and os.path.isdir(path)
        and not os.path.islink(path)
        and [st.st_dev, st.st_ino] == [int(x) for x in made]
    )


def _take_back(repo: str, path: str, mark: dict) -> str:
    """Undo this Reopen's own half-made folder → "" when nothing of it is
    left, else why it was left as it is. Only the folder the Reopen made
    (:func:`_ours`) is touched; one git never filled goes only while empty
    (the person may have saved a file into it meanwhile: that made git
    refuse, and it stays)."""
    why = "a reopen's own half-made checkout"
    if not os.path.lexists(path):
        removals.forget(repo, path, why)
        return ""
    if not _ours(path, mark):
        return K_LEFT_AS_IS % path
    if not os.path.lexists(os.path.join(path, ".git")):
        if removals.remove(path, why, empty_only=True):
            return K_LEFT_AS_IS % path
        return ""
    # 1.0: even its own checkout is moved, not deleted (the person may have
    # saved a file into it meanwhile): Left over lists it.
    from backend.web.core import holding

    _rec, err = holding.put(path, why, repo=repo, kind="reopen")
    return K_LEFT_AS_IS % path if err else ""


def forget(entry: dict, *, wiped: bool = False) -> None:
    """A tidied entry leaves the list. "Remove from the list" (``wiped``
    False) takes away its row only: the pin and the kept files (its own
    ``.env``) stay, they may be the only copy. ``wiped``: the person asked to
    delete the folder too: its kept files move to the holding folder (Empty
    there deletes them), unless another entry of the same folder still needs
    them; the pin stays. Never raises."""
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
        kept = mark.get("kept")
        if _came_home(folder_of(entry)):
            # Its session came back (core.come_home), and the words of that
            # return point the person to the files set aside here: they stay.
            return
        # 1.0: nothing is deleted in place. The pin stays (it may be all
        # that holds a commit); the kept copies move to the holding folder,
        # where Move to Trash sends it to the person's Trash.
        if kept and os.path.isdir(kept) and gc.strictly_under(kept, gc.kept_root()):
            from backend.web.core import holding

            holding.put(kept, "the person deleted the closed session", kind="copy")
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ the pass


def _settle_locked(
    entry: dict, usage, srv, finish: bool, mend: Optional[bool] = None
) -> str:
    """One entry marked "going" whose tidy died before its removal (a mark
    is a claim, not a fact; the tidy's lock is held, so none is running) →
    what was done: "finished", "back", "gone" or "" (left as it is).

    ``finish``: the automatic door's folder may be finished through
    :func:`may_go`, asked again. ``mend`` (default ``finish``): files may be
    written — only what the mark says MindFlock's own removal took
    (:func:`_write_back_missing`), the kept copies, and the pin's older copies
    set aside (:func:`_pin_aside`). Without it (cleanup off) no file is
    touched: a mark is taken back only where the folder holds everything
    as it is; anything else is left for a Reopen."""
    mend = finish if mend is None else mend
    cur = _current(entry, srv)
    mark = tidied(cur) if cur else None
    if not mark or mark.get("state") != "going":
        return ""
    path = folder_of(cur)
    if not os.path.lexists(path):
        # The move ran; the tidy died before it said so.
        from backend.web.core import holding

        rec = holding.find(path)
        if rec:
            _mark_all(path, dict(mark, state="held", held=rec["id"]), srv)
            return "held"
        _mark_all(path, dict(mark, state="gone"), srv)
        return "gone"
    if os.path.islink(path) or not os.path.isfile(os.path.join(path, ".git")):
        return ""  # what a cut removal left: a Reopen sets it aside, rebuilds
    ref = str(mark.get("ref") or "")
    kept = str(mark.get("kept") or "")
    if isinstance(mark.get("pin"), dict) or kept:
        # The person's door: the folder and its work are theirs again once
        # it is proved to hold every byte of the pin and the kept files.
        if _whole(path, mark):
            left = _kept_left(kept, path)
            if left and mend:
                try:
                    left = _put_back_files(kept, path)
                except OSError:
                    return ""
            if left and not mend:
                return ""  # a kept file isn't back: nothing is touched
            _mark_all(path, None, srv)
            _drop_pin(mark, left, "a Put it away that stopped before its removal")
            return "back"
        if mark.get("took") or not mend:
            return ""  # cut once its removal began: a Reopen rebuilds
        # Stopped before its removal and worked on since: what stands is
        # the person's and newer. The pin's older copies go aside.
        if not _pin_aside(path, mark):
            return ""
        _mark_all(path, None, srv)
        _drop_pin(
            mark,
            _kept_left(kept, path),
            "the folder is the person's; older copies set aside",
        )
        return "back"
    # 1.0's mark ("moves"): its removal is one rename, so a folder that
    # stands was never touched by it; whatever is in it is the person's.
    if not mark.get("moves") and _cut(path, mark):
        # An older version's removal cut half way: only what the mark says it took
        # is written back from git, and only when mending.
        if not mend:
            return ""
        _write_back_missing(path, mark)
        if _cut(path, mark):
            return ""  # not ours to mend: a Reopen sets it aside
    ok = ""
    if finish:
        fresh(usage)
        ok = _held(path, srv) or may_go(path, usage, pin=ref)
    if isinstance(ok, removals.Pass):
        err = removals.away(
            ok,
            "a closed session's folder whose tidy stopped before its removal, "
            "asked again: clean, its commit held, nothing of its own",
        )
        if not err:
            _held_mark(path, mark, srv, "auto", cur)
            _drop_empty_parents(path)
            return "finished"
    # The folder stays: its mark is taken back. The pin stays too (no pass
    # and no undo deletes a pin: it may be all that holds a commit now).
    _mark_all(path, None, srv)
    return "back"


def settle(
    entries: List[dict],
    usage: Optional[gc.Usage],
    srv=None,
    *,
    finish: bool = True,
    mend: Optional[bool] = None,
) -> Dict[str, str]:
    """Every entry marked "going" whose folder still stands is looked at
    again, each under the tidy's lock: finished through :func:`may_go`
    (asked again; only with ``finish``) or its mark taken back, so it is
    never called tidied while its folder stands → ``{id: what was done}``.
    ``mend`` (default ``finish``): see :func:`_settle_locked`; cleanup off
    passes neither and no file is touched. Run by every pass and at
    startup. Never raises."""
    done: Dict[str, str] = {}
    for e in entries:
        if not isinstance(e, dict) or (tidied(e) or {}).get("state") != "going":
            continue
        try:
            with _lock:
                what = _settle_locked(e, usage, srv, finish, mend)
        except Exception:  # noqa: BLE001 — looked at again next pass
            continue
        if what:
            done[str(e.get("id") or folder_of(e))] = what
    return done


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
    kind: str = "auto",
) -> dict:
    """Move what is due into the holding folder (``kind``: "auto" for the
    pass, "cleared" for Clear it); nothing is deleted in place (:func:`slim`
    does nothing in 1.0) → ``{"tidied": [paths], "kept": {path: why},
    "sizes": {path: bytes left}, "bytes", "slimmed", "settled"}``. A tidy
    that died before its removal is settled first (:func:`settle`). Never
    raises."""
    settled = settle(entries, usage, srv)
    if settled:
        from backend.web.core import recently_closed as rc

        load, _save = rc._io(srv)
        entries = list(load())
    todo = candidates(entries, now=now, since=since, include_backlog=include_backlog)
    if limit:
        todo = todo[:limit]
    done: List[str] = []
    kept: Dict[str, str] = {}
    sizes: Dict[str, int] = {}
    total = slimmed = 0
    for i, e in enumerate(todo):
        r = tidy(e, usage, srv, kind=kind)
        if r.get("ok"):
            done.append(r["path"])
            total += int(r.get("bytes") or 0)
        else:
            path = r.get("path") or folder_of(e)
            kept[path] = r.get("why") or ""
            try:
                less = slim(e, usage, srv)
            except Exception:  # noqa: BLE001
                less = 0
            slimmed += less
            sizes[path] = max(0, int(r.get("bytes") or 0) - less)
        if progress is not None:
            try:
                progress(i + 1, len(todo), total + slimmed)
            except Exception:  # noqa: BLE001
                pass
    return {
        "tidied": done,
        "kept": kept,
        "sizes": sizes,
        "bytes": total + slimmed,
        "slimmed": slimmed,
        "settled": settled,
    }


# ------------------------------------------------------------------ strays
#
# What holds no work at all: a ``*.clone-tmp`` a crashed clone left (every
# byte came from a remote; the clone that made it renames it on success and
# deletes it on failure) and an empty folder under the worktrees root. Git's
# registrations are never swept: only the one folder a step removed is
# forgotten, by that step (``removals.forget``).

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
                if idle and not removals.remove(
                    p, "an empty folder under the worktrees root", empty_only=True
                ):
                    gone.append(p)
                continue
            if ".git" in inner or _STAMPED.search(e.name) or level >= EMPTY_DEPTH:
                continue  # a worktree (or one being made): its insides are its own
            look(p, level + 1)

    look(root, 1)
    return gone


def sweep_strays(
    roots: Iterable[str],
    repos: Iterable[str] = (),
    usage: Optional[gc.Usage] = None,
    now: Optional[float] = None,
    keep: Iterable[str] = (),
) -> dict:
    """Clear what holds no work under MindFlock's own ``roots`` (the
    worktrees root and the provisioning workspace dirs) → ``{"clone_tmp":
    [paths], "empty": [paths]}``. ``keep``: the folders a session, a closed
    entry or a creation record names (never removed or looked into).
    ``repos`` is not read: no registration is swept. Never raises."""
    now = time.time() if now is None else now
    out: dict = {"clone_tmp": [], "empty": []}
    roots = [gc.norm(r) for r in roots if r and os.path.isdir(r)]
    wt_root = gc.norm(gc.worktrees_root())
    named = {gc.norm(p) for p in (keep or ()) if p}
    for root in roots:
        try:
            for e in os.scandir(root):
                if not e.name.endswith(".clone-tmp"):
                    continue
                if not e.is_dir(follow_symlinks=False):
                    continue
                p = gc.norm(e.path)
                if p in named or any(gc.strictly_under(p, k) for k in named):
                    continue  # a session's own folder may carry that name too
                if usage is not None and usage.using(p):
                    continue
                if now - _newest_mtime(p) < CLONE_TMP_IDLE_S:
                    continue
                # ``*.clone-tmp``: the name MindFlock gives its own clone
                # until it is done. A name is no proof: what is there is
                # moved to the holding folder, never deleted.
                if not removals.remove(
                    p, "what a failed clone left", kind="clone_failed"
                ):
                    out["clone_tmp"].append(p)
        except OSError:
            continue
    if os.path.isdir(wt_root):
        with _lock:  # never between a reopen's mkdir and its worktree add
            out["empty"] = _sweep_empty(wt_root, named, now)
    return out
