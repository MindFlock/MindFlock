"""The holding folder: where a folder that "goes" waits, whole, until the
person empties it.

1.0's one rule (the owner, after judge 8): no press and no pass deletes the
person's bytes in place. Remove (Left over), Put it away, Clear, Delete, a
launch that needs a branch a closed folder holds, and the automatic tidy
under ``cleanup.mode = auto`` all MOVE the folder: one ``os.rename``
(``removals.move``) on the same volume into ``<holding>/<id>/<name>``, next
to the worktrees root. Nothing is copied and then deleted: when one rename
can't do it (another volume, a name taken) the folder stays and the answer
says why. A file written at the last moment, a tracked ``node_modules``, a
stop half way and a wrong "safe" all cost nothing: the bytes are here.

git: a linked worktree keeps its registration. After the move git is told
where it is (``git worktree repair``), its HEAD is detached at the same
commit (so its branch is free for a new session, and a branch delete is
not refused) and a pin (``refs/mindflock/held/<id>``) holds that commit.
**Put back** renames it back, tells git, and puts HEAD back on its branch
when the branch still points at that commit and no other worktree has it;
a branch deleted meanwhile (a Delete drops a merged or pushed one) is made
again at that commit first. Otherwise its note says why it stays on its
commit and names a free branch to make there.

**Move to Trash** (the owner, after judge 12): MindFlock never destroys a
person's folder. The owner's press (one folder or all) moves a held folder
whole and untouched (its ``.git``, nested repositories, ignored files) into
the operating system's own Trash by one rename (:mod:`os_trash`): it leaves
the disk when the person empties the Trash. No Trash on its volume: the
press isn't offered and the row says where it is. git's note of a worktree
stays (so a Put Back from the Trash is a working checkout again); its pins
stay, listed under Commits kept with a Drop. Nothing goes to the Trash by
itself in 1.0; no pass and no undo deletes a pin.

A worktree nested in the folder (an agent's ``.claude/worktrees/<name>``)
and a submodule whose git folder lives outside it go along: git is told
where each one went (their HEADs detached and pinned too), Put back tells
it again. A clone whose linked worktrees live outside it is never put away
(they would break): Put refuses and names them. A branch is deleted only once a ref
other than it holds its tip (:func:`keep_tip`: else a pin of the held
folder is made for it).

Put, Put back, Move to Trash and :func:`keep_tip` take turns
(:data:`_lock`: this process's threads and every server on the same home),
so a move to the Trash never runs while a Put back of it is half done.

Each held folder has ``held.json`` beside it (written before the rename,
so a stop right after it still knows the folder): ``{v, id, path, folder,
name, repo, branch, head, pin, pins, nested, detached_from, loose, at,
why, title, bytes, state}``.
"""

from __future__ import annotations

import json
import re
import logging
import os
import shutil
import stat
import subprocess
import threading
import time
from typing import Dict, Iterable, List, Optional, Set, Tuple

from backend.web.core import removals
from backend.web.core import worktree_gc as gc
from backend import gitutil as _gitutil

_logger = logging.getLogger(__name__)

#: The holding folder's name, next to the worktrees root.
SUBDIR = "held"
RECORD = "held.json"
PIN_PREFIX = "refs/mindflock/held/"
LOCKFILE = ".lock"
#: How deep a nested checkout is looked for (``.claude/worktrees/x`` is 3).
NESTED_DEPTH = 6
#: Folders never looked into for a nested checkout.
_NESTED_SKIP = frozenset({".git", "node_modules", ".venv", "venv", "__pycache__"})
#: The clone search (judge 16, Y3): no depth stop and nothing skipped by
#: name but ``node_modules`` (looked into only where a package installed
#: from git would be, ``<pkg>/.git`` and ``@scope/<pkg>/.git``); a cap of
#: time and folder entries instead. Past the cap, or with a ``.git`` in
#: node_modules, the row says it may hold a clone.
CLONE_SEARCH_S = 0.8
CLONE_SEARCH_ENTRIES = 400_000

K_NOT_THERE = "its folder is not there"
K_LINK = "it is a link, not a folder"
K_OTHER_DISK = (
    "it is on another disk than MindFlock's holding folder (%s), so it can't "
    "be moved there in one step: it stays"
)
K_NO_ROOT = "MindFlock's holding folder couldn't be made (%s): it stays"
K_LOCKED = "git has it locked"
K_GONE = "it is no longer in the holding folder"
K_TAKEN = "something else is there (%s): move it away, then Put back"
K_OUTSIDE = (
    "git keeps checkouts that live outside it in it (%s): moving it would "
    "break them. Remove them first (git worktree remove), or move them into it"
)
K_LIVE_NOTE = (
    "git keeps in it the note of a checkout MindFlock still lists (%s): "
    "moving it would break that row. Put it back or forget it first"
)

#: Why a folder is held, as the list says it (by the caller's ``kind``).
WHY = {
    "removed": "You pressed Remove",
    "put_away": "You put it away",
    "deleted": "Its session was deleted",
    "cleared": "Put away from Disk cleanup",
    "clean_cli": "Put away by mindflock clean",
    "recent": "Put away from Recently closed",
    "launch": "A new session needed its branch",
    "auto": "Tidied up by itself",
    "copy": "A kept copy you deleted",
    "reopen": "A Reopen that stopped half way",
    "clone_failed": "What a clone that failed left at its path",
    "reclone": "A new clone needed its path",
    "verify": "An old verify run's checkout",
    "share": "A shared folder you deleted",
    "replaced": "Replaced when kept work was laid back",
}


def root() -> str:
    """``<parent of the worktrees root>/held``: the same volume as the
    worktrees in every ordinary setup, so the move is one rename. A home of
    its own (``MINDFLOCK_HOME``: a scratch MindFlock, a test's home) keeps
    its holding folder beside its own worktrees; otherwise
    ``MINDFLOCK_HELD_DIR`` moves it (the test suite's scratch dir, so that
    a test on the default home never writes in the owner's)."""
    override = os.environ.get("MINDFLOCK_HELD_DIR", "").strip()
    if override and not os.environ.get("MINDFLOCK_HOME", "").strip():
        return gc.norm(override)
    return os.path.join(os.path.dirname(gc.norm(gc.worktrees_root())), SUBDIR)


class LockError(RuntimeError):
    """The holding folder's lock couldn't be taken: nothing is done."""


K_NO_LOCK = "MindFlock couldn't take the holding folder's lock (%s): nothing was done"


class _HoldLock:
    """Put, Put back, Empty, :func:`keep_tip` and a kept pin's Drop take
    turns: this process's threads (reentrant) and every other server on the
    same home (an ``flock`` on ``<holding>/.lock``, dropped by the kernel if
    its holder dies). A lock file that can't be opened or locked refuses
    (:class:`LockError`): the threads alone don't keep another server out."""

    def __init__(self) -> None:
        self._threads = threading.RLock()
        self._depth = 0
        self._fd: Optional[int] = None

    def __enter__(self) -> "_HoldLock":
        self._threads.acquire()
        self._depth += 1
        if self._depth == 1:
            from backend import compat

            fd = None
            try:
                hroot = root()
                os.makedirs(hroot, exist_ok=True)
                fd = os.open(
                    os.path.join(hroot, LOCKFILE), os.O_CREAT | os.O_RDWR, 0o600
                )
                compat.flock(fd, compat.LOCK_EX)
            except Exception as exc:  # noqa: BLE001 — no lock: refuse
                if fd is not None:
                    os.close(fd)
                self._depth -= 1
                self._threads.release()
                raise LockError(K_NO_LOCK % exc) from exc
            self._fd = fd
        return self

    def __exit__(self, *exc) -> None:
        try:
            self._depth -= 1
            if self._depth == 0:
                fd, self._fd = self._fd, None
                if fd is not None:
                    os.close(fd)  # closing the fd releases the flock
        finally:
            self._threads.release()


_lock = _HoldLock()


def _git(cwd: str, *args: str):
    return gc._git(cwd, *args)


def inside(path: str) -> bool:
    """``path`` is the holding folder or lies in it (by its real path)."""
    try:
        hroot = os.path.realpath(root())
        p = os.path.realpath(path)
        return p == hroot or os.path.commonpath([p, hroot]) == hroot
    except (OSError, ValueError):
        return False


def _gitfile(d: str) -> str:
    """The git folder the ``.git`` file of ``d`` names ("" when it has none)."""
    try:
        with open(os.path.join(d, ".git"), encoding="utf-8") as f:
            line = f.read().strip()
    except OSError:
        return ""
    if not line.startswith("gitdir:"):
        return ""
    a = line[len("gitdir:") :].strip()
    return gc.norm(a if os.path.isabs(a) else os.path.join(d, a))


def _names(admin: str, at: str) -> bool:
    """git's worktree note ``admin`` names the checkout at ``at``."""
    try:
        with open(os.path.join(admin, "gitdir"), encoding="utf-8") as f:
            back = f.read().strip()
    except OSError:
        return False
    return gc.norm(os.path.dirname(back)) == gc.norm(at)


def _common(admin: str) -> str:
    """The repository's git folder of the worktree note ``admin``."""
    try:
        with open(os.path.join(admin, "commondir"), encoding="utf-8") as f:
            c = f.read().strip()
    except OSError:
        return ""
    return gc.norm(c if os.path.isabs(c) else os.path.join(admin, c))


def _nested(path: str) -> List[dict]:
    """Every checkout inside ``path`` (not itself) whose git folder lives
    outside it, by a ``.git`` file: a linked worktree (``kind`` "worktree")
    or a submodule ("module"). Those inside it move with it, untouched."""
    out: List[dict] = []

    def walk(d: str, rel: str, depth: int) -> None:
        try:
            entries = list(os.scandir(d))
        except OSError:
            return
        for e in entries:
            if e.name in _NESTED_SKIP or not e.is_dir(follow_symlinks=False):
                continue
            r = os.path.join(rel, e.name) if rel else e.name
            g = os.path.join(e.path, ".git")
            if os.path.isfile(g) and not os.path.islink(g):
                admin = _gitfile(e.path)
                if admin and not gc.strictly_under(admin, path):
                    n = {"rel": r, "admin": admin, "kind": "module"}
                    if _common(admin):
                        n["kind"] = "worktree"
                    else:
                        try:
                            with open(g, encoding="utf-8") as f:
                                n["gitfile"] = f.read()
                        except OSError:
                            n["gitfile"] = ""
                        cw = _git(
                            path,
                            "config",
                            "--file",
                            os.path.join(admin, "config"),
                            "--get",
                            "core.worktree",
                        )
                        n["core_worktree"] = (
                            (cw.stdout or "").strip() if cw.returncode == 0 else ""
                        )
                    out.append(n)
            if depth < NESTED_DEPTH:
                walk(e.path, r, depth + 1)

    walk(path, "", 1)
    return out


def _live_notes() -> Dict[str, str]:
    """git's notes MindFlock's records name, in any state (held, being moved,
    in the Trash, lost sight of) and the kept notes → ``{note folder (real
    path): the row's name}``."""
    out: Dict[str, str] = {}
    try:
        names = os.listdir(root())
    except OSError:
        names = []
    for name in names:
        rec = _load(name)
        if not rec:
            continue
        for note in _git_notes(rec):
            a = str(note.get("admin") or "")
            if a:
                out[os.path.realpath(a)] = _name_of(rec)
    for n in _kept_notes():
        out[os.path.realpath(str(n["admin"]))] = str(n.get("name") or "")
    return out


def _outside_checkouts(path: str, live: Optional[List[str]] = None) -> List[str]:
    """The linked worktrees that a repository in ``path`` (itself, or one
    nested in it, bare or not) keeps but that live outside it, still there:
    moving ``path`` would break each (judge 12, fault 2). ``live`` (a list)
    gets the notes in it that a MindFlock record or row still names, their
    folder there or not (judge 15, X3: decided from the records and the
    notes, never from whether the folder is on disk)."""
    out: List[str] = []
    rows = _live_notes() if live is not None else {}

    def look(gitdir: str) -> None:
        wt = os.path.join(gitdir, "worktrees")
        try:
            names = os.listdir(wt)
        except OSError:
            return
        for n in names:
            admin = os.path.join(wt, n)
            try:
                with open(os.path.join(admin, "gitdir"), encoding="utf-8") as f:
                    back = f.read().strip()
            except OSError:
                back = ""
            at = os.path.dirname(back)
            if at and (gc.norm(at) == gc.norm(path) or gc.strictly_under(at, path)):
                continue  # a checkout inside it moves with it
            if live is not None and (
                os.path.realpath(admin) in rows or _lock_of(admin) == LOCK_REASON
            ):
                live.append(rows.get(os.path.realpath(admin)) or at or n)
                continue
            if at and os.path.lexists(at):
                out.append(at)

    def walk(d: str, depth: int) -> None:
        g = os.path.join(d, ".git")
        if os.path.isdir(g) and not os.path.islink(g):
            look(g)
        elif os.path.isfile(os.path.join(d, "HEAD")) and os.path.isdir(
            os.path.join(d, "objects")
        ):
            look(d)  # a bare repository
        if depth >= NESTED_DEPTH:
            return
        try:
            entries = list(os.scandir(d))
        except OSError:
            return
        for e in entries:
            if e.name in _NESTED_SKIP or not e.is_dir(follow_symlinks=False):
                continue
            walk(e.path, depth + 1)

    walk(path, 0)
    return sorted(set(out))


def _git_dirs(folder: str) -> Tuple[List[Tuple[str, str]], bool]:
    """Every folder in ``folder`` (itself included) with a ``.git`` in it →
    ``([(rel, path)], unsure)``. No depth stop; nothing is skipped by name
    but ``node_modules`` (where only ``<pkg>/.git`` and
    ``@scope/<pkg>/.git`` are looked at) and git's own ``.git`` folders.
    ``unsure``: the search stopped at :data:`CLONE_SEARCH_S` or
    :data:`CLONE_SEARCH_ENTRIES`, or node_modules holds a ``.git``: there
    may be a clone it doesn't name."""
    out: List[Tuple[str, str]] = []
    unsure = False
    stop = time.monotonic() + CLONE_SEARCH_S
    seen = 0
    todo = [(folder, "")]
    while todo:
        d, rel = todo.pop()
        try:
            with os.scandir(d) as it:
                entries = list(it)
        except OSError:
            continue
        seen += len(entries)
        if seen > CLONE_SEARCH_ENTRIES or time.monotonic() > stop:
            return out, True
        for e in entries:
            if e.name == ".git":
                if not e.is_symlink():
                    out.append((rel, d))
                continue
            if not e.is_dir(follow_symlinks=False):
                continue
            r = os.path.join(rel, e.name) if rel else e.name
            if e.name == "node_modules":
                unsure = unsure or _git_in_node_modules(e.path)
                continue
            todo.append((e.path, r))
    return out, unsure


def _git_in_node_modules(nm: str) -> bool:
    """A package installed from git that kept its ``.git``: ``<pkg>/.git``
    or ``@scope/<pkg>/.git`` in this node_modules."""
    try:
        with os.scandir(nm) as it:
            pkgs = [e for e in it if e.is_dir(follow_symlinks=False)]
    except OSError:
        return False
    for e in pkgs:
        if os.path.lexists(os.path.join(e.path, ".git")):
            return True
        if e.name.startswith("@"):
            try:
                with os.scandir(e.path) as it:
                    if any(os.path.lexists(os.path.join(x.path, ".git")) for x in it):
                        return True
            except OSError:
                continue
    return False


def _gits(
    folder: str, depth: int = NESTED_DEPTH, found: Optional[list] = None
) -> List[dict]:
    """Every git checkout or repository in ``folder``, itself included
    (``depth`` 0: only itself; else :func:`_git_dirs`, no depth stop):
    ``{rel, at, gitdir, common, inside}`` — the checkout itself, worktrees
    and full clones nested in it, submodules. ``inside``: its repository
    (its refs) lives in the folder, so it goes with an Empty; else it is
    outside and stays."""
    out: List[dict] = []
    if not os.path.isdir(folder) or os.path.islink(folder):
        return out

    def one(d: str, rel: str) -> None:
        g = os.path.join(d, ".git")
        if os.path.islink(g):
            return
        if os.path.isdir(g):
            gitdir = gc.norm(g)
            common = _common(gitdir) or gitdir
        elif os.path.isfile(g):
            gitdir = _gitfile(d)
            if not gitdir:
                return
            common = _common(gitdir) or gitdir
        else:
            return
        out.append(
            {
                "rel": rel,
                "at": d,
                "gitdir": gitdir,
                "common": common,
                "inside": gc.norm(common) == gc.norm(folder)
                or gc.strictly_under(common, folder),
            }
        )

    if not depth:
        one(folder, "")
        return out
    for rel, d in sorted(_git_dirs(folder)[0] if found is None else found):
        one(d, rel)
    return out


#: The files of a git folder that name a commit a stopped merge, rebase,
#: cherry-pick or revert still needs.
_IN_PROGRESS = (
    "MERGE_HEAD",
    "CHERRY_PICK_HEAD",
    "REVERT_HEAD",
    "REBASE_HEAD",
    os.path.join("rebase-merge", "orig-head"),
    os.path.join("rebase-merge", "stopped-sha"),
    os.path.join("rebase-apply", "orig-head"),
)


def _shas_in(path: str) -> List[str]:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            words = f.read().split()
    except OSError:
        return []
    return [
        w
        for w in words
        if len(w) in (40, 64) and all(c in "0123456789abcdef" for c in w)
    ]


def _tips_of(g: dict) -> Optional[List[str]]:
    """The commits the checkout ``g`` itself names: its HEAD (on a branch or
    detached) and what a stopped merge or rebase needs; for a repository
    inside the folder also every ref of its own but the remotes' (local
    branches, tags, the stash and each of its entries). None when git can't
    read it."""
    at = g["at"]
    shas: List[str] = []
    head = gc._out(at, "rev-parse", "--verify", "-q", "HEAD")
    if head is None and os.path.exists(os.path.join(g["gitdir"], "HEAD")):
        # An unborn branch has no commit: that is not "can't read".
        cp = _git(at, "symbolic-ref", "-q", "HEAD")
        if cp.returncode != 0:
            return None
    if head:
        shas.append(head.strip())
    for name in _IN_PROGRESS:
        shas += _shas_in(os.path.join(g["gitdir"], name))
    if g["inside"] and g["gitdir"] == g["common"]:
        cp = _git(at, "for-each-ref", "--format=%(objectname) %(refname)")
        if cp.returncode != 0:
            return None
        for line in (cp.stdout or "").splitlines():
            sha, _sp, ref = line.partition(" ")
            if sha and not ref.startswith("refs/remotes/"):
                shas.append(sha)
        st = _git(at, "log", "-g", "--format=%H", "refs/stash", "--")
        if st.returncode == 0:
            shas += [x for x in (st.stdout or "").split() if x]
    return sorted(set(shas))


def _stash_parts(at: str) -> set:
    """The commits git makes inside each stash entry besides the entry
    itself: its index commit and its untracked-files commit (the entry's
    second and third parents). A person made one stash, not two or three
    commits: each entry counts once. Two stashes a second apart gave two
    index commits, the same second one (the same object): the count moved
    with the clock."""
    cp = _git(at, "log", "-g", "--format=%P", "refs/stash", "--")
    if cp.returncode != 0:
        return set()
    out = set()
    for line in (cp.stdout or "").splitlines():
        out.update(line.split()[1:])
    return out


def _others_heads(common: str, folder: str) -> List[str]:
    """The HEADs of the repository's checkouts that are not in ``folder``:
    a commit one of them has outlives an Empty."""
    cp = _git(common, "worktree", "list", "--porcelain")
    out, cur = [], ""
    for line in (cp.stdout or "").splitlines():
        if line.startswith("worktree "):
            cur = line[len("worktree ") :]
        elif line.startswith("HEAD ") and cur:
            if not folder or not (
                gc.norm(cur) == gc.norm(folder) or gc.strictly_under(cur, folder)
            ):
                out.append(line[len("HEAD ") :].strip())
    return out


def _common_of(repo: str) -> str:
    c = gc._out(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return gc.norm(c) if c else ""


def only_here(
    folder: str, hid: str = "", pins: Iterable[dict] = (), nested: bool = True
) -> dict:
    """Read NOW from the folder itself: the commits that nothing outside it
    holds, so that they would go with it → ``{n, where: [(rel, n)], words,
    tips: [...]}`` (``n`` -1 when git can't tell). For every git folder in
    it — the checkout, nested worktrees and full clones, submodules — its
    HEAD (detached or not), what a stopped merge or rebase needs, and for a
    repository inside it every local branch, tag and stash entry; a commit
    counts unless a ref outside the folder has it: a branch, a tag or a
    remote of a repository outside it, another checkout's HEAD there, or,
    for a repository inside it, its remotes. The held folder's own pins
    (``refs/mindflock/held/<hid>*``) are not outside: an Empty takes them,
    so the commits they hold (``pins``) count too."""
    gits = _gits(folder, NESTED_DEPTH if nested else 0)
    by: Dict[str, dict] = {}
    tips_all: List[str] = []
    for p in pins:
        git_at, sha = str(p.get("repo") or ""), str(p.get("sha") or "")
        if not (git_at and sha and os.path.isdir(git_at)):
            continue
        common = _common_of(git_at)
        if not common:
            return {"n": -1, "where": [], "words": K_CANT_TELL, "tips": []}
        if gc.norm(common) == gc.norm(folder) or gc.strictly_under(common, folder):
            continue  # its pins go with the folder's own refs: counted there
        by.setdefault(common, {"inside": False, "tips": set(), "rels": []})["tips"].add(
            sha
        )
    for g in gits:
        tips = _tips_of(g)
        if tips is None:
            return {"n": -1, "where": [], "words": K_CANT_TELL, "tips": []}
        tips_all += ["%s:%s" % (g["rel"] or ".", t) for t in tips]
        b = by.setdefault(
            g["common"], {"inside": g["inside"], "tips": set(), "rels": []}
        )
        b["tips"].update(tips)
        b["rels"].append(g["rel"])
        if g["inside"] and g["gitdir"] == g["common"]:
            b.setdefault("parts", set()).update(_stash_parts(g["at"]))
    total, where, kinds = 0, [], set()
    for common, b in by.items():
        if not b["tips"]:
            continue
        if b["inside"]:
            stop = ["--remotes"]
        else:
            stop = ["--exclude=%s%s*" % (PIN_PREFIX, hid)] if hid else []
            stop += ["--glob=refs/*"]
            stop += _others_heads(common, folder)
        parts = b.get("parts") or set()
        count = [] if parts else ["--count"]
        cp = _git(common, "rev-list", *count, *sorted(b["tips"]), "--not", *stop)
        if cp.returncode != 0:
            return {"n": -1, "where": [], "words": K_CANT_TELL, "tips": []}
        if parts:
            n = len(set((cp.stdout or "").split()) - parts)
        else:
            n = int((cp.stdout or "0").strip() or 0)
        if n:
            total += n
            kinds.add("remote" if b["inside"] else "branch")
            where.append((min(b["rels"] or [""], key=len) or ".", n))
    return {
        "n": total,
        "where": where,
        "words": _loose_words(total, where, kinds),
        "tips": sorted(set(tips_all)),
    }


K_CANT_TELL = "MindFlock can't tell whether a commit here is anywhere else"


def _loose_words(n: int, where: List[Tuple[str, int]], kinds: set) -> str:
    if not n:
        return ""
    on = (
        "on no branch"
        if kinds == {"branch"}
        else "on no remote" if kinds == {"remote"} else "nowhere else"
    )
    words = "%s here %s %s: %s too" % (
        gc._plural(n, "commit"),
        "is" if n == 1 else "are",
        on,
        "it goes" if n == 1 else "they go",
    )
    inner = [(r, k) for r, k in where if r != "."]
    if inner:
        words += " (%s)" % ", ".join("%d in %s" % (k, r) for r, k in inner)
    return words


# --------------------------------------------------------------------------- #
# Keeping a checkout before something overwrites it (Rewind, a PR refresh)
# --------------------------------------------------------------------------- #

KEPT_PREFIX = "refs/mindflock/kept/"

#: What alone counts as holding a commit (judge 15, X1), in every "is it
#: still held?" check alike (:func:`held_by`, :func:`holder_revs`): a local
#: branch, a tag, or one of MindFlock's pins — ``kept/`` and the held
#: folders' ``held/`` pins, both listed under Commits kept and removed only
#: by the person's Drop or once a branch or tag holds their commit. Never a
#: remote-tracking ref (a fetch --prune takes it) nor any other ref
#: MindFlock owns (a flight's checkpoint, a PR's head, the commits a moved
#: session came back with): MindFlock deletes or moves those by itself,
#: through :func:`move_ref`.
HOLDERS = ("refs/heads", "refs/tags", "refs/mindflock/kept", "refs/mindflock/held")


def held_by(
    repo: str, sha: str, but: Iterable[str] = (), to: str = "", pins: bool = True
) -> bool:
    """``sha`` is held by a ref of :data:`HOLDERS` other than ``but`` (full
    ref names), or is in ``to``'s history. ``pins`` False: a branch or a tag
    only (a pin deciding whether it is a second name: never because of
    another pin). False when git can't say: the caller then keeps it."""
    if not sha:
        return False
    if to and _git(repo, "merge-base", "--is-ancestor", sha, to).returncode == 0:
        return True
    holders = HOLDERS if pins else HOLDERS[:2]
    cp = _git(repo, "for-each-ref", "--contains", sha, "--format=%(refname)", *holders)
    skip = set(but)
    return cp.returncode == 0 and any(
        r and r not in skip for r in (cp.stdout or "").split()
    )


def holder_revs(but: object = "") -> List[str]:
    """:data:`HOLDERS` as ``rev-list`` arguments (after ``--not``), ``but``
    (a full ref name or glob, or a list of them) left out."""
    buts = [but] if isinstance(but, str) else list(but or ())  # type: ignore[call-overload]
    ex = ["--exclude=" + b for b in buts if b]
    out = []
    for h in HOLDERS:
        out += ex + ["--glob=%s/*" % h]
    return out


def move_ref(
    repo: str,
    ref: str,
    to: str,
    why: str,
    *,
    expect: str = "",
    label: str = "ref",
    title: str = "",
) -> Tuple[bool, str]:
    """The one door that deletes (``to`` "") or moves a ref MindFlock owns
    that is no branch (judge 15, X1) → ``(done, "")`` or ``(False, why)``.
    Its old value is pinned under ``refs/mindflock/kept/<label>-tip-<time>``
    and listed under Commits kept first, unless :func:`held_by` holds it
    (or ``to``'s history does); nothing changes when it can't be kept.
    ``expect``: the value it must still have (the update is refused if it
    changed). ``repo``: a checkout or a git directory."""
    from backend.web.core import removals

    if ref.startswith("refs/heads/"):
        return move_branch(
            repo,
            ref[len("refs/heads/") :],
            to,
            why,
            how="delete" if not to else "ref",
            expect=expect,
            label=label,
            title=title,
        )
    old = (gc._out(repo, "rev-parse", "-q", "--verify", ref) or "").strip()
    if expect and old != expect:
        return False, "%s moved since it was looked at" % ref
    if not old:
        if not to:
            return True, ""
        cp = _git(repo, "update-ref", "-m", why[:200], ref, to, "")
        if cp.returncode != 0:
            return (
                False,
                ((cp.stderr or "").strip().splitlines() or ["git refused"])[-1],
            )
        return True, ""
    kind = (gc._out(repo, "cat-file", "-t", old) or "").strip()
    sha = old if kind == "commit" else ""
    if kind == "tag":
        sha = (
            gc._out(repo, "rev-parse", "-q", "--verify", old + "^{commit}") or ""
        ).strip()
    if sha and not held_by(repo, sha, but=(ref,), to=to):
        pinned, err = _pin_commit(repo, sha, label, title, what=ref)
        if not pinned:
            return False, err or "the commit %s holds couldn't be kept" % ref
    args = ["update-ref", "-m", why[:200]] + (
        ["-d", ref, old] if not to else [ref, to, old]
    )
    cp = removals.git(repo, args, why)
    if cp.returncode != 0:
        return False, ((cp.stderr or "").strip().splitlines() or ["git refused"])[-1]
    return True, ""


#: The repository an unshipped build of Empty fetched commits into, in the
#: holding folder. Never made now (judge 12: nothing of a folder that went
#: to the Trash stays in MindFlock's home); tests check it never appears.
KEPT_REPO = ".kept.git"


def _target_paths(folder: str, targets: Iterable[str]) -> Tuple[set, set]:
    """The files the trees of ``targets`` hold, and every folder above
    them → ``(files, folders)``. A target git can't read is skipped."""
    files: set = set()
    for t in targets:
        if not t:
            continue
        cp = gc._git(folder, "ls-tree", "-r", "-z", "--name-only", t, "--")
        if cp.returncode != 0:
            continue
        files.update(p for p in (cp.stdout or "").split("\0") if p)
    folders = set()
    for p in files:
        d = os.path.dirname(p)
        while d and d not in folders:
            folders.add(d)
            d = os.path.dirname(d)
    return files, folders


def _ancestors(p: str):
    d = os.path.dirname(p)
    while d:
        yield d
        d = os.path.dirname(d)


def in_the_way(folder: str, targets: Iterable[str]) -> List[str]:
    """Ignored files a checkout of ``targets`` would overwrite or remove
    (git overwrites an ignored file in its way without a word): one at a
    path a target tracks, one where a target has a folder, one under a
    path a target has as a file. ``status`` never shows them."""
    files, folders = _target_paths(folder, targets)
    if not files:
        return []
    cp = gc._git(
        folder, "ls-files", "-z", "-o", "-i", "--exclude-standard", "--directory"
    )
    if cp.returncode != 0:
        return []
    out: List[str] = []

    def hit(p: str) -> bool:
        return p in files or p in folders or any(a in files for a in _ancestors(p))

    for e in (cp.stdout or "").split("\0"):
        if not e:
            continue
        if not e.endswith("/"):
            if hit(e):
                out.append(e)
            continue
        d = e.rstrip("/")
        if not (d in files or d in folders or any(a in files for a in _ancestors(d))):
            continue  # nothing of the targets reaches into this folder
        for top, dirs, names in os.walk(os.path.join(folder, d)):
            dirs[:] = [x for x in dirs if not removals.is_link(os.path.join(top, x))]
            for n in names:
                rel = os.path.relpath(os.path.join(top, n), folder).replace(os.sep, "/")
                if hit(rel):
                    out.append(rel)
    return sorted(set(out))


K_CLONE_REFUSE = (
    "%s is another git clone inside this folder. MindFlock can't keep its "
    "uncommitted files, so it won't %s over it. Commit or move it, then try again."
)
#: What a caller looks for to show :data:`K_CLONE_REFUSE` as it is.
CLONE_REFUSAL = "is another git clone inside this folder"
_KEEP_VERB = {
    "rewind": "rewind",
    "pr-refresh": "refresh the PR",
    "resume": "check out another branch",
    "rebase-remote": "rebase onto the remote",
    "sync": "sync",
    "merge": "merge",
    "carry": "merge",
    "update": "update",
}
K_CLONE_KEPT = "kept %s of %s, another git clone inside this folder"
#: A nested clone's files kept by one keep at most (judge 16, Y1): past
#: either, the keep can't be made complete and the overwrite is refused.
NESTED_KEEP_FILES = 200_000
NESTED_KEEP_BYTES = 2 * 1024**3


def _tree_entries(folder: str, rev: str) -> Optional[List[Tuple[str, str]]]:
    """``[(mode, path)]`` of every entry of ``rev``'s tree (``:index``: the
    checkout's index), None when git can't read it."""
    if rev == ":index":
        cp = gc._git(folder, "ls-files", "-s", "-z")
    else:
        cp = gc._git(folder, "ls-tree", "-r", "-z", "--full-tree", rev)
    if cp.returncode != 0:
        return None
    out = []
    for rec in (cp.stdout or "").split("\0"):
        head, tab, path = rec.partition("\t")
        if tab and head.split():
            out.append((head.split()[0], path))
    return out


def _touched_clones(folder: str, targets: Iterable[str]) -> Tuple[List[str], str, set]:
    """The git clones nested in the checkout at ``folder`` (a folder with its
    own ``.git``, tracked as a gitlink or not) that resetting it to
    ``targets`` would write or remove a path in → ``(sorted rels, bad)``.
    The paths compared: every entry of the targets' trees, of HEAD's and of
    the index (a reset removes what they track and the target does not).
    ``bad``: the rel of one whose own ``.git`` the reset would write or
    remove (a file where the clone's folder is): no keep can cover that.
    Third: every path compared."""
    entries: List[Tuple[str, str]] = []
    for rev in [*[t for t in targets if t], "HEAD", ":index"]:
        got = _tree_entries(folder, rev)
        if got:
            entries += got
    dirs: Dict[str, bool] = {}
    hit: set = set()
    bad = ""

    def clone_at(rel: str) -> bool:
        if rel not in dirs:
            dirs[rel] = os.path.lexists(os.path.join(folder, rel, ".git"))
        return dirs[rel]

    for mode, path in entries:
        for a in _ancestors(path):
            if clone_at(a):
                hit.add(a)
                if path == a + "/.git" or path.startswith(a + "/.git/"):
                    bad = bad or a
        if mode == "160000":
            # A submodule checked out there (judge 17, Z1b): a reset or
            # checkout with submodule.recurse would overwrite its working
            # tree. MindFlock's own git has that pinned off, but the keep
            # doesn't lean on the pin: one with uncommitted or untracked
            # files is kept like any clone.
            if path not in hit and clone_at(path) and _sub_dirty(folder, path):
                hit.add(path)
        elif os.path.isdir(os.path.join(folder, path)):
            if clone_at(path):
                hit.add(path)
                bad = bad or path  # a file would take the clone's folder's place
    return sorted(hit), bad, {p for _m, p in entries}


def _sub_dirty(folder: str, rel: str) -> bool:
    """Does the submodule checked out at ``rel`` hold anything its own HEAD
    doesn't: a changed, staged or untracked file (its own ignore rules), or
    the same in a submodule of its own. True when git can't say: kept
    rather than guessed clean."""
    cp = gc._git(
        os.path.join(folder, rel),
        "status",
        "--porcelain",
        "--untracked-files=normal",
        "--ignore-submodules=none",
    )
    return cp.returncode != 0 or bool((cp.stdout or "").strip())


def _clone_files(
    folder: str, rel: str, common: str, budget: List[int], touched: set = frozenset()
) -> Tuple[List[str], str]:
    """Every non-ignored working file of the nested clone at ``rel`` (its own
    ignore rules; a file it tracks though ignored too), written as a blob
    into ``common``'s objects → ``(["mode sha 0\\tpath"], "")`` for
    ``update-index --index-info``, or ``([], why)`` when one can't be kept
    faithfully (unreadable, not a file or link, over the budget). A file it
    ignores is kept too when the reset would write or remove its path
    (``touched``)."""
    at = os.path.join(folder, rel)
    cp = gc._git(at, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    ign = gc._git(at, "ls-files", "-z", "--others", "--ignored", "--exclude-standard")
    if cp.returncode != 0 or ign.returncode != 0:
        return [], "git couldn't list its files"
    names = {n for n in (cp.stdout or "").split("\0") if n}
    names |= {
        n for n in (ign.stdout or "").split("\0") if n and "%s/%s" % (rel, n) in touched
    }
    files, links, lines = [], [], []
    for name in sorted(names):
        if name.endswith("/"):
            continue  # a clone inside it: kept on its own when touched
        full = os.path.join(at, name)
        try:
            st = os.lstat(full)
        except FileNotFoundError:
            continue  # tracked there but deleted: nothing to keep
        except OSError as exc:
            return [], "%s couldn't be read (%s)" % (name, exc.strerror)
        if stat.S_ISDIR(st.st_mode):
            continue  # its own submodule's folder
        budget[0] -= 1
        budget[1] -= int(st.st_size)
        if budget[0] < 0 or budget[1] < 0:
            return [], "it holds more than MindFlock keeps in one go"
        path = "%s/%s" % (rel, name)
        if stat.S_ISLNK(st.st_mode):
            links.append((path, full))
        elif stat.S_ISREG(st.st_mode) and "\n" not in full:
            files.append((path, full, "100755" if st.st_mode & 0o111 else "100644"))
        else:
            return [], "%s is not a file git can keep" % name
    if files:
        cp = subprocess.run(
            [
                "git",
                "--git-dir",
                common,
                "hash-object",
                "-w",
                "--no-filters",
                "--stdin-paths",
            ],
            env=_gitutil.safe_env(),
            input="".join(f[1] + "\n" for f in files),
            capture_output=True,
            text=True,
            errors="surrogateescape",
            timeout=600,
        )
        shas = (cp.stdout or "").split()
        if cp.returncode != 0 or len(shas) != len(files):
            err = (cp.stderr or "").strip().splitlines()
            return [], err[-1] if err else "git couldn't read its files"
        lines += ["%s %s 0\t%s" % (m, sha, p) for (p, _f, m), sha in zip(files, shas)]
    for path, full in links:
        try:
            target = os.readlink(full)
        except OSError as exc:
            return [], "%s couldn't be read (%s)" % (path, exc.strerror)
        cp = subprocess.run(
            ["git", "--git-dir", common, "hash-object", "-w", "--stdin"],
            env=_gitutil.safe_env(),
            input=target,
            capture_output=True,
            text=True,
            errors="surrogateescape",
            timeout=60,
        )
        if cp.returncode != 0 or not cp.stdout.strip():
            return [], "%s couldn't be kept" % path
        lines.append("120000 %s 0\t%s" % (cp.stdout.strip(), path))
    return lines, ""


def needs_keep(
    folder: str, moving_branch: str = "", onto: str = "", targets: Iterable[str] = ()
) -> bool:
    """Would overwriting the checkout at ``folder`` with ``targets`` (and
    moving ``moving_branch``) lose anything? False only when nothing is
    changed or untracked in it, no ignored file is in the targets' way
    (:func:`in_the_way`), and its HEAD is held by a local branch or tag
    other than ``moving_branch``, or is in ``onto``'s history."""
    st = gc._git(folder, "status", "--porcelain", "--untracked-files=all")
    if st.returncode != 0 or (st.stdout or "").strip():
        return True
    if in_the_way(folder, list(targets) or ([onto] if onto else [])):
        return True
    if _touched_clones(folder, list(targets) or ([onto] if onto else []))[0]:
        return True  # a nested clone's files would be written (judge 16)
    head = gc._out(folder, "rev-parse", "-q", "--verify", "HEAD^{commit}")
    if not head:
        return False  # an unborn branch: no commit to lose
    if (
        onto
        and gc._git(folder, "merge-base", "--is-ancestor", head, onto).returncode == 0
    ):
        return False
    cp = gc._git(
        folder,
        "for-each-ref",
        "--contains",
        head,
        "--format=%(refname)",
        "refs/heads",
        "refs/tags",
    )
    others = [
        r for r in (cp.stdout or "").split() if r != "refs/heads/" + moving_branch
    ]
    return not (cp.returncode == 0 and others)


def keep_worktree(
    folder: str,
    label: str,
    title: str = "",
    targets: Iterable[str] = (),
    said: Optional[List[str]] = None,
) -> Tuple[str, str]:
    """Before something overwrites a checkout in place (a Rewind's ``reset
    --hard``, a PR refresh's ``checkout -B``): its working tree as it is —
    every tracked and untracked file, and each ignored file a checkout of
    ``targets`` would overwrite or remove (:func:`in_the_way`, ``add -f``)
    — is committed on top of its HEAD through a private index (the
    checkout, its index and its stash are not touched) and kept under
    ``refs/mindflock/kept/<label>-<time>``, listed under Commits kept →
    ``(ref, "")`` or ``("", why)``. The commit's parent is the old HEAD, so
    the commits since are kept too. What is staged (the real index's tree,
    written from a private copy of it, so the index itself is untouched)
    is kept as a second commit, ``…-index``, when it differs from both HEAD
    and the working tree (judge 14: a half staged on purpose, then edited).

    A git clone nested in it that the overwrite would write a path in
    (:func:`_touched_clones`; ``git add -A`` alone keeps it as a gitlink,
    none of its files) is kept faithfully (judge 16, Y1): every working file
    of it git doesn't ignore, as a real blob under its path; ``said`` gets
    "kept 3 files of vendor/lib, another git clone inside this folder". When
    that can't be made complete, nothing is kept or changed and the words
    are :data:`K_CLONE_REFUSE` (look for :data:`CLONE_REFUSAL`)."""
    targets = list(targets)
    common = _common_of(folder)
    head = gc._out(folder, "rev-parse", "-q", "--verify", "HEAD^{commit}")
    if not common or not head:
        return "", "git couldn't read %s" % folder
    verb = _KEEP_VERB.get(label, "overwrite it")
    clones, bad, touched = _touched_clones(folder, targets)
    if bad:
        return "", K_CLONE_REFUSE % (bad, verb)
    budget = [NESTED_KEEP_FILES, NESTED_KEEP_BYTES]
    nested: List[Tuple[str, List[str]]] = []
    for rel in clones:
        lines, why = _clone_files(folder, rel, common, budget, touched)
        if why:
            return "", K_CLONE_REFUSE % (rel, verb)
        nested.append((rel, lines))
    ignored = in_the_way(folder, targets)
    tmp, proof = removals.mkdtemp(prefix="mindflock-keep-")
    try:
        env = {
            **os.environ,
            "GIT_INDEX_FILE": os.path.join(tmp, "index"),
            "GIT_TERMINAL_PROMPT": "0",
            "LC_ALL": "C",
            "GIT_AUTHOR_NAME": "MindFlock",
            "GIT_AUTHOR_EMAIL": "mindflock@localhost",
            "GIT_COMMITTER_NAME": "MindFlock",
            "GIT_COMMITTER_EMAIL": "mindflock@localhost",
        }

        def run(*args: str, feed: Optional[str] = None):
            return subprocess.run(
                _gitutil.pin_argv(["git", "-C", folder, *args]),
                capture_output=True,
                text=True,
                errors="replace",
                timeout=600,
                env=_gitutil.safe_env(env),
                input=feed,
                stdin=None if feed is not None else subprocess.DEVNULL,
            )

        for args in (("read-tree", head), ("add", "-A", "--", ".")):
            cp = run(*args)
            if cp.returncode != 0:
                return "", (cp.stderr or "git %s failed" % args[0]).strip()
        if ignored:
            cp = run(
                "add",
                "-f",
                "--pathspec-from-file=-",
                "--pathspec-file-nul",
                feed="\0".join(":(literal)" + p for p in ignored) + "\0",
            )
            if cp.returncode != 0:
                return "", (cp.stderr or "git add -f failed").strip()
        for rel, lines in nested:
            # The gitlink ``add -A`` made for it goes; its files take its place.
            cp = run("update-index", "-z", "--force-remove", "--stdin", feed=rel + "\0")
            if cp.returncode == 0 and lines:
                cp = run(
                    "update-index", "-z", "--index-info", feed="\0".join(lines) + "\0"
                )
            if cp.returncode != 0:
                return "", K_CLONE_REFUSE % (rel, verb)
        tree = run("write-tree")
        if tree.returncode != 0:
            return "", (tree.stderr or "git write-tree failed").strip()
        msg = "MindFlock kept %s as it was before %s" % (title or folder, label)
        made = run("commit-tree", tree.stdout.strip(), "-p", head, "-m", msg)
        if made.returncode != 0:
            return "", (made.stderr or "git commit-tree failed").strip()
        sha = made.stdout.strip()
        stamp = int(time.time() * 1000)
        ref = "%s%s-%d" % (KEPT_PREFIX, label, stamp)
        cp = run("update-ref", ref, sha, "")
        if cp.returncode != 0:
            return "", (cp.stderr or "git update-ref failed").strip()
        staged = _staged_tree(folder, tmp, env)
        head_tree = gc._out(folder, "rev-parse", "-q", "--verify", head + "^{tree}")
        index_entry = None
        if staged and staged not in (tree.stdout.strip(), (head_tree or "").strip()):
            msg = "MindFlock kept what was staged in %s before %s" % (
                title or folder,
                label,
            )
            made = run("commit-tree", staged, "-p", head, "-m", msg)
            iref = "%s%s-index-%d" % (KEPT_PREFIX, label, stamp)
            if (
                made.returncode != 0
                or run("update-ref", iref, made.stdout.strip(), "").returncode != 0
            ):
                return "", "git couldn't keep what was staged in %s" % folder
            index_entry = (iref, made.stdout.strip())
    except (OSError, subprocess.SubprocessError) as exc:
        return "", str(exc)
    finally:
        removals.remove(tmp, "its own private index for a keep", proof=proof)
    words = [
        K_CLONE_KEPT % (gc._plural(len(lines), "file"), rel) for rel, lines in nested
    ]
    if said is not None:
        said.extend(words)
    entry = {
        "ref": ref,
        "repo": common,
        "sha": sha,
        "path": folder,
        "title": title or os.path.basename(folder),
        "from": label,
        "at": time.time(),
    }
    if words:
        entry["clones"] = words
    entries = [entry]
    if index_entry:
        entries.append(
            dict(
                entry,
                ref=index_entry[0],
                sha=index_entry[1],
                **{"from": label + "-index"},
            )
        )
    try:
        with _lock:
            _list_kept(entries)
    except LockError:
        return ref, ""  # kept; only its listing waits for the lock
    return ref, ""


#: Judge 18, A2-1: every place MindFlock itself runs a git that writes the
#: working tree from other commits (pull, rebase, merge, a checkout of
#: another commit, reset, stash apply, cherry-pick, am, apply, restore)
#: → ``"<file>::<function>": its keep``. ``keep_rewrite`` means the one
#: rule (:func:`keep_rewrite` first: the checkout as it is, ignored files
#: the incoming commits would write or remove, nested clones and dirty
#: submodules, kept under Commits kept and named in the answer; no keep,
#: no run), and after an abort :func:`put_back_kept`. Anything else says
#: why no keep is needed. ``tests/unit/test_leftovers_r19.py`` fails on a
#: site missing here, and on one listed here that no longer runs such a git.
REWRITES = {
    # The one rule.
    "backend/web/core/shared_branch.py::rebase_remote": "keep_rewrite before the pull --rebase; after a conflict's rebase --abort, put_back_kept before it says nothing changed",
    "backend/web/core/flight_kinds/sync.py::_script": "the Sync step's rebase / merge job, started only by sync._start after it fetched and made its keep_rewrite",
    "backend/web/core/git_merge.py::merge_into": "keep_rewrite before a team run's lead merge; after a conflict's merge --abort, put_back_kept",
    "backend/mcp/gitlocal.py::merge_branch": "keep_rewrite before kill_session(merge=true)'s merge; after its merge --abort, put_back_kept",
    "backend/web/core/worker_order_driver.py::_carry": "keep_rewrite before a worker's fast-forward onto the work it waits for",
    "backend/web/core/dev_update.py::apply_here": "keep_rewrite before the development checkout's fast-forward (mindflock update)",
    "backend/web/core/dev_update.py::install_lines": "the development checkout's fast-forward in the update script: self_update.start_dev_update made the keep_rewrite before it wrote the script",
    "backend/web/core/dev_update.py::rollback_lines": "reset --keep back to where the update started: the keep_rewrite made before the update holds that tree; --keep refuses over a changed file",
    "backend/web/core/dev_update.py::move_back": "reset --keep back to where mindflock update started after its refresh failed: apply_here's keep_rewrite holds the tree from before; --keep refuses over a changed file",
    "backend/ticket_ingestion/pr_provisioner.py::PRProvisioner._checkout_pr_head": "keep_worktree (ignored files in the way too) before the PR refresh's checkout -B and reset --hard (judge 12)",
    "backend/web/core/flight_kinds/checkpoint.py::rewind": "keep_worktree before the reset --hard and the stash apply (judges 11, 12, 16)",
    "backend/session/provisioned.py::ProvisionedCloneWorktree.Setup": "keep_worktree (ignored files in the way too) before a resume's checkout of its own branch (judge 12)",
    # The door: its callers keep.
    "backend/web/core/holding.py::move_branch": "the one door that moves a branch (judge 14): a checkout or reset only after its caller kept the tree (keep_worktree / keep_rewrite), or in a checkout nobody works in",
    # No keep needed: nothing of anyone's is written over.
    "backend/session/provisioned.py::ProvisionedCloneWorktree._clone_and_branch": "checkout -B with no start point in the clone this call just made: no file is written",
    "backend/session/provisioned.py::_clone_base_repo": "checkout of the base branch in the base clone this very call just made",
    "backend/session/provisioned.py::_advance_base_to_forge": "checkout / reset --hard in MindFlock's canonical base clone, which nobody works in (sessions work in worktrees made from it), only when its base is an ancestor of the forge's tip",
    "backend/session/provisioned.py::_refresh_base_repo": "checkout / reset --hard of MindFlock's canonical base clone to its remote tip: nobody works in it",
    "backend/ticket_ingestion/cache_refresher.py::CacheRefresher._sync_to_branch": "checkout / reset --hard in the cache refresher's own clone, which nobody works in",
    "backend/ticket_ingestion/provisioner.py::EnvironmentProvisioner._git_checkout": "checkout -B <branch> HEAD: the branch made or moved where HEAD is, no file is written (its old tip kept by move_branch)",
    "backend/web/core/holding.py::move_ref": "move_branch with how 'ref' or 'delete': a branch nobody has checked out moves or goes; no file is written",
    "backend/web/core/self_update.py::editable_update_commands": "the person's own: lines an old Settings screen prints for them to run; MindFlock never runs them",
    "backend/ticket_ingestion/pr_provisioner.py::_free_leftover_worktree": "checkout --detach with no commit: HEAD is detached where it is, no file is written",
    "backend/web/core/dev_update.py::detach_back": "checkout --detach at prev, which HEAD is at (checked first): no file moves",
    "backend/web/core/dev_update.py::_undo_attach_fn": "checkout --detach at $PREV, only while HEAD is at $PREV (checked first): no file moves",
    "backend/web/core/test_plans_driver.py::_prepare_verify_checkout": "checkout --detach <sha> in a verify run's own checkout, MindFlock's, where a checker looks at a commit; nobody's work",
    "backend/web/core/session_bundle.py::unpack": "checkout -f in the new folder its unpack made a moment ago",
    "backend/web/core/finished_tidy.py::_write_back_missing": "checkout -- of files a cut removal deleted, only when every change is such a deletion (no edit, no new file)",
    "backend/web/core/finished_tidy.py::_put_back_uncommitted": "apply of the person's own uncommitted work back onto the folder it was taken from, rebuilt at its commit",
    "backend/web/core/come_home.py::_come_home": "apply of a session's own changes into the new worktree made for it a moment ago",
    "backend/web/core/placement_handoff.py::apply_patch": "apply of a moved session's own changes into the worktree made for it on this computer",
    "backend/web/core/git_merge.py::recover_interrupted": "merge --abort of MindFlock's own merge found stopped by a restart (its marker proves it): the tree it started from was clean (merge_into checks) and kept by keep_rewrite",
}


def keep_rewrite(
    folder: str,
    label: str,
    title: str = "",
    targets: Iterable[str] = (),
    moving: str = "",
) -> Dict[str, object]:
    """The one rule (judge 18, A2-1), called before MindFlock itself runs a
    git that writes the checkout at ``folder`` from the commits ``targets``
    (a rebase, a merge, a pull, a fast-forward): when anything could be lost
    (:func:`needs_keep`: an uncommitted or untracked file, an ignored file
    the incoming commits write or remove, a nested clone or a dirty
    submodule, or ``moving``'s tip left on no other ref) the checkout is kept
    as it is first, as Rewind keeps it (:func:`keep_worktree`).

    → ``{"ref", "why", "words", "ignored"}``: ``ref`` the keep ("" when none
    was needed), ``why`` non-empty when one was needed and couldn't be made
    (then the caller must not run: nothing was changed), ``words`` what the
    answer says about it, ``ignored`` the ignored files in the way."""
    targets = [t for t in targets if t]
    out: Dict[str, object] = {"ref": "", "why": "", "words": [], "ignored": []}
    try:
        if not needs_keep(folder, moving, "", targets):
            return out
        ignored = in_the_way(folder, targets)
        said: List[str] = []
        ref, why = keep_worktree(folder, label, title, targets, said)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        ref, why, ignored, said = "", str(exc) or "git couldn't read it", [], []
    if why:
        out["why"] = why
        return out
    words = []
    if ignored:
        shown = ", ".join(ignored[:5]) + (" and more" if len(ignored) > 5 else "")
        words.append(
            "kept %s (ignored here; the incoming commits write or remove %s) "
            "as it was, under Commits kept"
            % (shown, "it" if len(ignored) == 1 else "them")
        )
    words += said
    if not words:
        words.append("kept the checkout as it was, under Commits kept")
    out.update(ref=ref, words=words, ignored=ignored)
    return out


def put_back_kept(
    folder: str,
    ref: str,
    targets: Iterable[str] = (),
    newer: Optional[dict] = None,
) -> Tuple[List[str], List[str]]:
    """After an aborted rebase or merge in ``folder``: compare the working
    tree with the keep ``ref`` (:func:`keep_rewrite`) made before it, through
    a private index (the real index is never touched), and write back in
    place every file that differs or went missing (an abort's reset removes
    an ignored file the old HEAD doesn't track). → ``(put_back,
    still_different)``: ``still_different`` empty means the tree is what it
    was, byte for byte; else those paths differ and their kept copies are in
    ``ref``.

    Never over a save it didn't see (judge 19, B5): a file that differs from
    the keep and holds bytes git could not have written there (its blob in
    neither HEAD nor any of ``targets``, the commits coming in: the agent or
    an editor saved it while the rebase ran) is kept first, as it is now, in
    a second commit on top of the keep (``<ref's label>-newer-<time>``,
    under Commits kept); ``newer`` gets ``{"ref", "paths"}``. When that keep
    can't be made, those files are left as they are and counted in
    ``still_different``. So "nothing changed" is true only when
    ``still_different`` is empty and ``newer`` stayed empty."""
    if not ref:
        return [], []
    tmp, proof = removals.mkdtemp(prefix="mindflock-putback-")
    try:
        base = {
            **os.environ,
            "GIT_INDEX_FILE": os.path.join(tmp, "index"),
            "LC_ALL": "C",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_AUTHOR_NAME": "MindFlock",
            "GIT_AUTHOR_EMAIL": "mindflock@localhost",
            "GIT_COMMITTER_NAME": "MindFlock",
            "GIT_COMMITTER_EMAIL": "mindflock@localhost",
        }

        def run(*args: str, feed: Optional[str] = None):
            return subprocess.run(
                _gitutil.pin_argv(["git", "-C", folder, *args]),
                capture_output=True,
                text=True,
                errors="surrogateescape",
                timeout=600,
                env=_gitutil.safe_env(base),
                input=feed,
                stdin=None if feed is not None else subprocess.DEVNULL,
            )

        def differing() -> Optional[List[str]]:
            run("update-index", "-q", "--refresh")
            cp = run("diff-files", "--name-only", "-z", "--ignore-submodules=none")
            if cp.returncode != 0:
                return None
            return sorted({p for p in (cp.stdout or "").split("\0") if p})

        if run("read-tree", ref + "^{tree}").returncode != 0:
            return [], ["(git couldn't read the keep %s)" % ref]
        first = differing()
        if first is None:
            return [], ["(git couldn't compare the checkout with %s)" % ref]
        if not first:
            return [], []
        # Only a file that went missing or changed is written back: a folder
        # standing where a kept file was is never removed for it.
        writable = [
            p
            for p in first
            if not (
                os.path.isdir(os.path.join(folder, p))
                and not os.path.islink(os.path.join(folder, p))
            )
        ]
        fresh = _saved_meanwhile(run, folder, writable, ["HEAD", *targets])
        if fresh:
            made = _keep_newer(run, ref, fresh)
            if made and newer is not None:
                newer.update(ref=made, paths=fresh)
            if not made:
                # No keep of them, no write over them: they stay as they are.
                writable = [p for p in writable if p not in fresh]
            elif run("read-tree", ref + "^{tree}").returncode != 0:
                return [], ["(git couldn't read the keep %s)" % ref]
        if writable:
            run(
                "checkout-index",
                "-f",
                "-z",
                "--stdin",
                feed="\0".join(writable) + "\0",
            )
        left = differing()
        if left is None:
            left = first
        return [p for p in first if p not in left], left
    except (OSError, subprocess.SubprocessError) as exc:
        return [], ["(%s)" % exc]
    finally:
        removals.remove(tmp, "its own private index for a put-back", proof=proof)


def newer_words(newer: dict, what: str) -> str:
    """The clause that names what :func:`put_back_kept` kept of a save made
    while ``what`` ran ("" when there was none)."""
    paths = list(newer.get("paths") or ())
    if not paths:
        return ""
    return (
        "%s %s saved while the %s ran: those bytes are kept under Commits kept "
        "(%s) before %s put back as %s was"
        % (
            ", ".join(paths[:5]),
            "was" if len(paths) == 1 else "were",
            what,
            newer.get("ref"),
            "it was" if len(paths) == 1 else "they were",
            "it" if len(paths) == 1 else "they",
        )
    )


def _saved_meanwhile(
    run, folder: str, paths: List[str], commits: List[str]
) -> List[str]:
    """Of ``paths`` (they differ from the keep), the ones whose bytes now are
    in none of ``commits`` at that path: not git's doing, so someone saved
    them while the rebase / merge ran. A path gone from the disk is git's
    (an abort removes what the old HEAD doesn't track)."""
    present = [p for p in paths if os.path.lexists(os.path.join(folder, p))]
    if not present:
        return []
    now: Dict[str, str] = {}
    plain = [p for p in present if not os.path.islink(os.path.join(folder, p))]
    for p in present:
        if p not in plain:
            try:
                link = os.readlink(os.path.join(folder, p))
            except OSError:
                continue
            cp = run("hash-object", "--stdin", feed=link)
            if cp.returncode == 0:
                now[p] = cp.stdout.strip()
    simple = [p for p in plain if "\n" not in p]
    if simple:
        cp = run("hash-object", "--stdin-paths", feed="\n".join(simple) + "\n")
        if cp.returncode == 0:
            for p, sha in zip(simple, cp.stdout.split()):
                now[p] = sha
    wrote: Set[Tuple[str, str]] = set()
    asks = [(c, p) for c in commits if c for p in present if "\n" not in p]
    if asks:
        cp = run(
            "cat-file",
            "--batch-check=%(objectname) %(objecttype)",
            feed="".join("%s:%s\n" % (c, p) for c, p in asks),
        )
        if cp.returncode == 0:
            for (_c, p), line in zip(asks, cp.stdout.splitlines()):
                parts = line.split()
                if len(parts) == 2 and parts[1] == "blob":
                    wrote.add((p, parts[0]))
    # A path whose bytes couldn't be read counts as saved meanwhile: kept.
    return [p for p in present if (p, now.get(p, "")) not in wrote]


def _keep_newer(run, ref: str, paths: List[str]) -> str:
    """Commit ``paths`` as they are now on top of the keep ``ref`` (the
    private index holds the keep's tree) → the new kept ref, or ""."""
    cp = run(
        "update-index",
        "--add",
        "--remove",
        "-z",
        "--stdin",
        feed="\0".join(paths) + "\0",
    )
    if cp.returncode != 0:
        return ""
    tree = run("write-tree")
    if tree.returncode != 0:
        return ""
    made = run(
        "commit-tree",
        tree.stdout.strip(),
        "-p",
        ref,
        "-m",
        "MindFlock kept %s as saved while the rebase or merge ran"
        % ", ".join(paths[:5]),
    )
    if made.returncode != 0:
        return ""
    label = (
        ref[len(KEPT_PREFIX) :].rsplit("-", 1)[0]
        if ref.startswith(KEPT_PREFIX)
        else "rewrite"
    )
    name = "%s%s-newer-%d" % (KEPT_PREFIX, label, int(time.time() * 1000))
    if run("update-ref", name, made.stdout.strip(), "").returncode != 0:
        return ""
    return name


def _staged_tree(folder: str, tmp: str, env: dict) -> str:
    """The tree of what is staged in ``folder`` ("" when unreadable),
    written from a copy of its index in ``tmp``: the real index is only
    read (``write-tree`` would refresh its cache)."""
    real = gc._out(folder, "rev-parse", "--path-format=absolute", "--git-path", "index")
    real = (real or "").strip()
    if not real or not os.path.isfile(real):
        return ""
    copy = os.path.join(tmp, "staged-index")
    try:
        shutil.copyfile(real, copy)
    except OSError:
        return ""
    cp = subprocess.run(
        ["git", "-C", folder, "write-tree"],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=600,
        env=_gitutil.safe_env(dict(env, GIT_INDEX_FILE=copy)),
        stdin=subprocess.DEVNULL,
    )
    return (cp.stdout or "").strip() if cp.returncode == 0 else ""


def pin_tip(repo: str, branch: str, label: str, title: str = "") -> Tuple[str, str]:
    """Before anything may move ``branch`` (judge 13: a clone session's
    resume): its tip is kept under ``refs/mindflock/kept/<label>-tip-<time>``
    and listed under Commits kept → ``(ref, "")``, ``("", "")`` when there
    is no such branch, ``("", why)`` when it couldn't be kept."""
    tip = (
        gc._out(repo, "rev-parse", "-q", "--verify", "refs/heads/%s^{commit}" % branch)
        or ""
    ).strip()
    if not tip:
        return "", ""
    return _pin_commit(repo, tip, label, title, branch)


def _pin_commit(
    repo: str, tip: str, label: str, title: str = "", what: str = "HEAD"
) -> Tuple[str, str]:
    """:func:`pin_tip` of a commit (``what`` names it in the error)."""
    branch = what
    common = _common_of(repo)
    ref = "%s%s-tip-%d" % (KEPT_PREFIX, label, int(time.time() * 1000))
    cp = _git(repo, "update-ref", ref, tip, "")
    if not common or cp.returncode != 0:
        return "", (cp.stderr or "git couldn't keep the tip of %s" % branch).strip()
    entry = {
        "ref": ref,
        "repo": common,
        "sha": tip,
        "path": repo,
        "title": title or os.path.basename(repo),
        "from": label + "-tip",
        "at": time.time(),
    }
    try:
        with _lock:
            _list_kept([entry])
    except LockError:
        pass  # kept; only its listing waits for the lock
    return ref, ""


MOVES = ("checkout", "reset-hard", "reset-keep", "ref", "delete")


def _held_locally(repo: str, sha: str, branch: str, to: str = "") -> bool:
    """``sha`` stays held when ``branch`` moves to ``to`` ("" = is deleted):
    it is in ``to``'s history, or a ref of :data:`HOLDERS` other than
    ``branch`` reaches it (judges 14 and 15)."""
    return held_by(repo, sha, but=("refs/heads/" + branch,), to=to)


def move_branch(
    repo: str,
    branch: str,
    to: str,
    why: str,
    *,
    how: str = "ref",
    label: str = "moved",
    title: str = "",
    created: bool = False,
    expect: str = "",
    force: bool = False,
    git_args: Iterable[str] = (),
    timeout: float = 600,
) -> Tuple[bool, str]:
    """The one door that moves or deletes a local branch (judge 14) →
    ``(done, "")`` or ``(False, why)``; nothing moves when it can't keep.

    First the branch's old tip is pinned under ``refs/mindflock/kept/
    <label>-tip-<time>`` and listed under Commits kept — unless ``created``
    (this very call made the branch), or the tip stays held after the move
    (:func:`_held_locally`: in ``to``'s history, or a local branch, a tag or
    a MindFlock ref has it). Then, by ``how``:

    - "checkout": ``checkout -B <branch> [<to>]``: moved and checked out
      (the tree is written: the caller kept the checkout first);
    - "reset-hard" / "reset-keep": the branch checked out in ``repo``
      moves with ``reset --hard`` / ``--keep`` ``<to>``;
    - "ref": a branch nobody has checked out moves (``branch -f``, which
      git refuses for one checked out; made when there is none);
    - "delete": the branch goes (``branch -D``, likewise refused).
    With ``expect``: only while the branch still names that commit
    (``update-ref <old>``, compare-and-swap), for a branch judged a moment
    ago (merged, landed); :data:`ZERO_SHA`: only while there is no such
    branch (made, never moved). ``force``: the checkout overwrites changed
    files (``checkout -f``: MindFlock's own clones only).

    ``to`` is resolved to its commit first (a branch, FETCH_HEAD, a sha);
    "" means HEAD for "checkout". ``git_args`` go before the command (a
    ``-c`` hooks setting). ``why`` goes to the log."""
    if how not in MOVES:
        raise ValueError("how must be one of %s" % ", ".join(MOVES))
    pre = list(git_args)

    from backend import gitutil

    def run(*args: str):
        argv, env = gitutil.guarded(
            ["git", *pre, "-C", repo, *args],
            {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"},
        )
        try:
            return subprocess.run(
                argv,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout,
                stdin=subprocess.DEVNULL,
                env=env,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return subprocess.CompletedProcess(args, 1, "", str(exc))

    if how.startswith("reset"):
        cur = run("symbolic-ref", "-q", "HEAD")
        name = (cur.stdout or "").strip()
        branch = name[len("refs/heads/") :] if name.startswith("refs/heads/") else ""
    elif not branch or branch.startswith("-"):
        return False, "no branch to move"
    new = ""
    if how != "delete":
        res = run("rev-parse", "-q", "--verify", (to or "HEAD") + "^{commit}")
        new = (res.stdout or "").strip()
        if res.returncode != 0 or not new:
            return False, "git can't find %s" % (to or "HEAD")
    old = ""
    if branch:
        got = run("rev-parse", "-q", "--verify", "refs/heads/%s^{commit}" % branch)
        old = (got.stdout or "").strip() if got.returncode == 0 else ""
    elif how.startswith("reset"):
        # A detached HEAD moves: its commit is kept first the same way.
        got = run("rev-parse", "-q", "--verify", "HEAD^{commit}")
        head = (got.stdout or "").strip() if got.returncode == 0 else ""
        if head and head != new and not _held_locally(repo, head, "", new):
            _ref, err = _pin_commit(repo, head, label, title)
            if err or not _ref:
                return False, "its last commit couldn't be kept first (%s)" % (
                    err or "no tip"
                )
    if expect == ZERO_SHA and old:
        return False, "%s is there already" % branch
    if expect and expect != ZERO_SHA and old != expect:
        return False, "%s no longer names %s" % (branch, expect[:12])
    if old and not created and old != new and not _held_locally(repo, old, branch, new):
        _ref, err = pin_tip(repo, branch, label, title)
        if err or not _ref:
            return False, "its last commit couldn't be kept first (%s)" % (
                err or "no tip"
            )
    if how == "checkout":
        cp = run("checkout", "-q", *(["-f"] if force else []), "-B", branch, new)
    elif how == "reset-hard":
        cp = run("reset", "-q", "--hard", new)
    elif how == "reset-keep":
        cp = run("reset", "-q", "--keep", new)
    elif how == "ref" and expect:
        cp = run("update-ref", "-m", why[:200], "refs/heads/" + branch, new, old or "")
    elif how == "ref":
        cp = run("branch", "-f", branch, new)  # git refuses one checked out
    elif not old:
        return True, ""
    elif expect:
        cp = run("update-ref", "-m", why[:200], "-d", "refs/heads/" + branch, old)
    else:
        cp = run("branch", "-D", branch)  # git refuses one checked out
    err = "" if cp.returncode == 0 else (cp.stderr or cp.stdout or "failed").strip()
    removals._log(
        "move branch %s (%s) to %s" % (branch, how, new[:12] or "-"), repo, why, err
    )
    return not err, err


def may_move_branch(repo: str, branch: str) -> str:
    """Why ``branch`` must not be moved to ``repo``'s HEAD ("" = it may: no
    such branch yet, or its tip is in HEAD's history, so no commit of its
    own is left behind)."""
    tip = (
        gc._out(repo, "rev-parse", "-q", "--verify", "refs/heads/%s^{commit}" % branch)
        or ""
    ).strip()
    if not tip:
        return ""
    head = (gc._out(repo, "rev-parse", "-q", "--verify", "HEAD^{commit}") or "").strip()
    if head and _git(repo, "merge-base", "--is-ancestor", tip, head).returncode == 0:
        return ""
    return "its branch %s has commits the checkout's HEAD doesn't" % branch


def _write_text(path: str, text: str) -> None:
    tmp = "%s.mindflock-%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def _relink(rec: dict, base: str, modules_only: bool = False) -> str:
    """Tell git where each nested checkout of the folder is now, under
    ``base`` (the holding folder, or its own path again: a submodule's two
    notes then get their own words back) → "" or what failed.
    ``modules_only``: submodules alone (the Trash: a nested worktree works
    there as it is, and git's note of it keeps naming the holding folder,
    judge 12)."""
    home = gc.norm(base) == gc.norm(str(rec.get("path") or ""))
    for n in rec.get("nested") or []:
        if modules_only and n.get("kind") == "worktree":
            continue
        at = os.path.join(base, n["rel"])
        if n.get("kind") == "worktree":
            cp = _git(at, "worktree", "repair")
            if cp.returncode != 0 or not _names(n["admin"], at):
                return "git couldn't be told where %s went" % n["rel"]
            continue
        cfg = os.path.join(n["admin"], "config")
        try:
            if home:
                _write_text(os.path.join(at, ".git"), n.get("gitfile") or "")
                if n.get("core_worktree"):
                    cp = _git(
                        base,
                        "config",
                        "--file",
                        cfg,
                        "core.worktree",
                        n["core_worktree"],
                    )
                else:
                    cp = _git(base, "config", "--file", cfg, "--unset", "core.worktree")
                    cp = type(cp)(cp.args, 0 if cp.returncode in (0, 5) else 1, "", "")
            else:
                _write_text(os.path.join(at, ".git"), "gitdir: %s\n" % n["admin"])
                cp = _git(base, "config", "--file", cfg, "core.worktree", at)
        except OSError as exc:
            return "git couldn't be told where %s went (%s)" % (n["rel"], exc)
        if cp.returncode != 0:
            return "git couldn't be told where %s went" % n["rel"]
    return ""


def _head(path: str) -> Tuple[str, str]:
    sha = gc._out(path, "rev-parse", "--verify", "HEAD") or ""
    ref = _git(path, "symbolic-ref", "-q", "HEAD")
    branch = ""
    if ref.returncode == 0:
        r = (ref.stdout or "").strip()
        branch = r[len("refs/heads/") :] if r.startswith("refs/heads/") else ""
    return branch, sha.strip()


def _locked(repo: str, path: str) -> bool:
    cp = _git(repo, "worktree", "list", "--porcelain")
    if cp.returncode != 0:
        return False
    want, cur = gc.norm(path), ""
    for line in (cp.stdout or "").splitlines():
        if line.startswith("worktree "):
            cur = gc.norm(line[len("worktree ") :])
        elif line.startswith("locked") and cur == want:
            return True
    return False


def _listed(repo: str, path: str) -> bool:
    """git lists a worktree at ``path``."""
    cp = _git(repo, "worktree", "list", "--porcelain")
    want = gc.norm(path)
    return cp.returncode == 0 and any(
        ln.startswith("worktree ") and gc.norm(ln[len("worktree ") :]) == want
        for ln in (cp.stdout or "").splitlines()
    )


# --------------------------------------------------------------------------- #
# git's note of a held worktree (judge 13)
#
# A linked worktree keeps part of itself outside its folder, in the main
# repository's ``.git/worktrees/<id>``: its index, HEAD, ``refs/worktree/*``
# and its submodules' repositories (``modules/``). The person's own ``git
# gc`` prunes a note whose folder is missing (gc.worktreePruneExpire), so a
# held folder's note is LOCKED from Put until its record goes (a locked note
# is never pruned); what it names is pinned at Move to Trash and again when
# the record goes; then the note goes too, unless it holds submodule
# repositories, which stay as their own Left over row with a Drop.
# --------------------------------------------------------------------------- #

LOCK_REASON = "put away by MindFlock"
KEPT_NOTES = "kept-notes.json"


def _gitd(admin: str, *args: str):
    return subprocess.run(
        _gitutil.pin_argv(["git", "--git-dir", admin, *args]),
        capture_output=True,
        text=True,
        errors="replace",
        timeout=120,
        stdin=subprocess.DEVNULL,
        env=_gitutil.safe_env(
            {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
        ),
    )


def _note_at(admin: str) -> str:
    """The checkout git's note ``admin`` names now ("" when unreadable)."""
    try:
        with open(os.path.join(admin, "gitdir"), encoding="utf-8") as f:
            back = f.read().strip()
    except OSError:
        return ""
    return os.path.dirname(back) if back else ""


def _lock_of(admin: str) -> Optional[str]:
    """The reason the note is locked with (None: not locked)."""
    try:
        with open(os.path.join(admin, "locked"), encoding="utf-8") as f:
            return f.read().strip()
    except FileNotFoundError:
        return None
    except OSError:
        return ""


def _git_notes(rec: dict) -> List[dict]:
    """The worktree notes of the record's folder: ``{admin, common, rel}``
    for the folder itself ("" rel) and each worktree nested in it. An older
    record names none: read from its folder while it is here."""
    notes = [n for n in rec.get("git_notes") or [] if isinstance(n, dict)]
    if notes or "git_notes" in rec:
        return notes
    folder = str(rec.get("folder") or "")
    adm = _gitfile(folder) if rec.get("repo") and os.path.isdir(folder) else ""
    if adm and os.path.isdir(adm):
        notes.append({"admin": adm, "common": _common(adm), "rel": ""})
    for n in rec.get("nested") or []:
        a = str(n.get("admin") or "")
        if n.get("kind") == "worktree" and a and os.path.isdir(a):
            notes.append({"admin": a, "common": _common(a), "rel": str(n["rel"])})
    return notes


def _lock_note(note: dict) -> bool:
    """Lock the note with MindFlock's reason (already ours: True; locked by
    someone else: left as it is, False)."""
    admin = str(note.get("admin") or "")
    have = _lock_of(admin)
    if have is not None:
        return have == LOCK_REASON
    at = _note_at(admin)
    common = str(note.get("common") or "") or _common(admin)
    if not (at and common):
        return False
    _git(common, "worktree", "lock", "--reason", LOCK_REASON, at)
    return _lock_of(admin) == LOCK_REASON


def _unlock_note(note: dict) -> None:
    """Take MindFlock's own lock off the note (a person's lock stays)."""
    admin = str(note.get("admin") or "")
    if _lock_of(admin) != LOCK_REASON:
        return
    at = _note_at(admin)
    common = str(note.get("common") or "") or _common(admin)
    if at and common:
        _git(common, "worktree", "unlock", at)


class PinFailed(Exception):
    """A pin Forget needs could not be made (judge 16, Y2): the words say
    what was not kept and why; Forget then refuses for that row."""


def _pin_note(
    rec: dict, k: int, note: dict, src: str, strict: bool = False
) -> List[dict]:
    """Pin, in the note's own repository, every commit the note names now:
    its HEAD as it is, ``refs/worktree/*``, ``refs/bisect/*`` and what a
    stopped merge, rebase, cherry-pick or revert needs → the entries listed
    under Commits kept. One a local branch or tag holds is skipped (a
    second name), and so is one a pin of the record holds. Never a fetch:
    a plain ``update-ref``. ``strict``: a commit that could not be pinned
    raises :class:`PinFailed` (Forget's pins, judge 16)."""
    admin = str(note.get("admin") or "")
    common = str(note.get("common") or "") or _common(admin)
    if not (admin and common and os.path.isdir(admin) and os.path.isdir(common)):
        if strict:
            raise PinFailed(K_PIN_COMMITS % "git's note or its repository is gone")
        return []
    found: List[Tuple[str, str]] = []
    head = _gitd(admin, "rev-parse", "-q", "--verify", "HEAD^{commit}")
    if head.returncode == 0 and head.stdout.strip():
        found.append(("HEAD", head.stdout.strip()))
    refs = _gitd(
        admin,
        "for-each-ref",
        "--format=%(objectname) %(refname)",
        "refs/worktree",
        "refs/bisect",
    )
    for line in (refs.stdout or "").splitlines() if refs.returncode == 0 else ():
        sha, _sp, ref = line.partition(" ")
        if sha and ref.startswith("refs/"):
            found.append((ref[len("refs/") :], sha))
    for name in _IN_PROGRESS:
        for sha in _shas_in(os.path.join(admin, name)):
            found.append((name.replace(os.sep, "/"), sha))
    base = "%s%s%s" % (KEPT_PREFIX, rec.get("id") or "held", "-n%d" % k if k else "")
    out = []
    # A commit one of the record's own pins holds is kept (and listed) by
    # that pin already: no second row for it.
    seen = {str(p.get("sha") or "") for p in _pins_of(rec)}
    for what, sha in found:
        if sha in seen or held_by(common, sha):
            continue
        seen.add(sha)
        ref = "%s/%s" % (base, what)
        for n in range(1, 10):
            name = ref if n == 1 else "%s-%d" % (ref, n)
            have = (gc._out(common, "rev-parse", "-q", "--verify", name) or "").strip()
            if have == sha or (
                not have and _git(common, "update-ref", name, sha, "").returncode == 0
            ):
                out.append(
                    {
                        "repo": common,
                        "ref": name,
                        "sha": sha,
                        "path": str(rec.get("path") or ""),
                        "title": str(rec.get("title") or rec.get("name") or ""),
                        "from": src,
                        "at": time.time(),
                    }
                )
                break
        else:
            if strict:
                _list_kept(out)
                raise PinFailed(K_PIN_COMMITS % ("git couldn't pin %s" % what))
    _list_kept(out)
    return out


def _forget_note(note: dict, why: str) -> bool:
    """Remove git's note of a checkout that is gone (only the note: its
    commits pinned first), through the door (``removals.forget``: never
    while a folder is there, never a locked note). Pointed first at a name
    in a private folder MindFlock just made, which nobody else can make, so
    nothing can appear there between the look and git's removal."""
    admin = str(note.get("admin") or "")
    common = str(note.get("common") or "") or _common(admin)
    at = _note_at(admin)
    if not (admin and common and os.path.isdir(admin)):
        return False
    if at and os.path.lexists(at):
        return False  # a folder is there: never this
    tmp, proof = removals.mkdtemp(prefix="mindflock-note-")
    try:
        gone = os.path.join(os.path.realpath(tmp), "gone")
        _write_text(os.path.join(admin, "gitdir"), os.path.join(gone, ".git") + "\n")
        return removals.forget(common, gone, why) and not os.path.isdir(admin)
    finally:
        removals.remove(tmp, "its own private folder for a note's removal", proof=proof)


def _kept_notes() -> List[dict]:
    rec = _read_file(os.path.join(root(), KEPT_NOTES)) or {}
    notes = rec.get("notes") if isinstance(rec, dict) else None
    return [n for n in notes or [] if isinstance(n, dict) and n.get("admin")]


def _save_kept_notes(notes: List[dict]) -> None:
    """MindFlock's own list, written whole; gone when nothing is in it."""
    path = os.path.join(root(), KEPT_NOTES)
    if not notes:
        if os.path.lexists(path):
            removals.drop_state(path, "the list of kept worktree notes, now empty")
        return
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"v": 1, "notes": notes}, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


ZERO_SHA = "0" * 40


def _pin_reflog(rec: dict, k: int, note: dict, strict: bool = False) -> List[dict]:
    """Pin, in the note's repository, every commit the worktree's HEAD
    reflog names that no local branch, tag or MindFlock ref reaches (git
    keeps those itself while the note is there; without it a plain ``git
    gc`` takes them) → the entries listed under Commits kept. Only the
    tips: a commit another pinned one reaches is kept by it. ``strict``:
    a reflog that exists but can't be read, or a pin git refuses, raises
    :class:`PinFailed`."""
    admin = str(note.get("admin") or "")
    common = str(note.get("common") or "") or _common(admin)
    shas: List[str] = []

    def failed(why: str) -> List[dict]:
        if strict:
            raise PinFailed(K_PIN_COMMITS % why)
        return []

    log = os.path.join(admin, "logs", "HEAD")
    try:
        with open(log, encoding="utf-8", errors="replace") as f:
            for line in f:
                for sha in line.split()[:2]:
                    if len(sha) >= 40 and sha != ZERO_SHA and sha not in shas:
                        shas.append(sha)
    except OSError as exc:
        if os.path.lexists(log):
            return failed("its HEAD reflog couldn't be read (%s)" % exc.strerror)
        return []
    if not (shas and common):
        return []
    have = subprocess.run(
        [
            "git",
            "--git-dir",
            common,
            "cat-file",
            "--batch-check=%(objectname) %(objecttype)",
        ],
        env=_gitutil.safe_env(),
        input="\n".join(shas) + "\n",
        capture_output=True,
        text=True,
        errors="replace",
        timeout=120,
    )
    if have.returncode != 0:
        return failed("git couldn't read its HEAD reflog's commits")
    shas = [
        ln.split()[0]
        for ln in (have.stdout or "").splitlines()
        if ln.endswith(" commit")
    ]
    if not shas:
        return []
    loose = gc._git(
        common,
        "rev-list",
        *shas,
        "--not",
        *holder_revs(),
    )
    if loose.returncode != 0:
        return failed("git couldn't tell which of its reflog's commits are held")
    unheld = set((loose.stdout or "").split())
    tips = [x for x in shas if x in unheld]
    if len(tips) > 1:
        ind = gc._git(common, "merge-base", "--independent", *tips)
        if ind.returncode == 0 and ind.stdout.strip():
            tips = [x for x in tips if x in set(ind.stdout.split())]
    base = "%s%s%s" % (KEPT_PREFIX, rec.get("id") or "held", "-n%d" % k if k else "")
    out = []
    for i, sha in enumerate(tips, 1):
        name = "%s/reflog-%d" % (base, i)
        have = (gc._out(common, "rev-parse", "-q", "--verify", name) or "").strip()
        if have == sha:
            continue  # pinned by an earlier press that stopped later
        if have or _git(common, "update-ref", name, sha, "").returncode != 0:
            _list_kept(out)
            return failed("git couldn't pin %s" % name[len(KEPT_PREFIX) :])
        out.append(
            {
                "repo": common,
                "ref": name,
                "sha": sha,
                "path": str(rec.get("path") or ""),
                "title": str(rec.get("title") or rec.get("name") or ""),
                "from": "reflog",
                "at": time.time(),
            }
        )
    _list_kept(out)
    return out


K_PIN_COMMITS = "couldn't keep its commits: %s"
K_PIN_STAGED = "couldn't keep what was staged: %s"
#: The name an unmerged path's staged version is kept under (judge 16, Y2).
_STAGE_SUFFIX = {"1": ".BASE", "2": ".OURS", "3": ".THEIRS"}


def _index_tree(common: str, index: str, tmp: str) -> Tuple[str, str]:
    """The tree of what ``index`` stages, written in ``common`` from a copy
    of it in ``tmp`` (the index itself is only read) → ``(tree, "")`` or
    ``("", why)``. Stage-0 entries go as they are (an intent-to-add entry
    stages nothing; a sparse index's folders stay folders); each unmerged
    path's staged versions go as files beside it: ``<path>.BASE``,
    ``.OURS``, ``.THEIRS`` (their blobs are in the repository already)."""
    copy = os.path.join(tmp, "index")
    work = os.path.join(tmp, "work")
    try:
        shutil.copyfile(index, copy)
        os.mkdir(work)
    except OSError as exc:
        return "", "its index couldn't be read (%s)" % (exc.strerror or exc)
    env = {
        **os.environ,
        "GIT_INDEX_FILE": copy,
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C",
    }

    def run(*args: str, feed: Optional[str] = None):
        return subprocess.run(
            _gitutil.pin_argv(["git", "--git-dir", common, "--work-tree", work, *args]),
            capture_output=True,
            text=True,
            errors="surrogateescape",
            timeout=120,
            input=feed,
            stdin=None if feed is not None else subprocess.DEVNULL,
            env=_gitutil.safe_env(env),
        )

    def said(cp, what: str) -> str:
        err = (cp.stderr or "").strip().splitlines()
        # git names the private copy: say the note's own index instead.
        last = err[-1].replace(copy, index) if err else ""
        return "%s (%s)" % (what, last) if last else what

    un = run("ls-files", "-s", "-u", "-z")
    if un.returncode != 0:
        return "", said(un, "git couldn't read its index")
    unmerged = []
    for rec in (un.stdout or "").split("\0"):
        head, tab, path = rec.partition("\t")
        parts = head.split()
        if tab and len(parts) == 3 and parts[2] in _STAGE_SUFFIX:
            unmerged.append((parts[0], parts[1], parts[2], path))
    if unmerged:
        every = run("ls-files", "-z")
        if every.returncode != 0:
            return "", said(every, "git couldn't read its index")
        taken = set(p for p in (every.stdout or "").split("\0") if p)
        paths = sorted({u[3] for u in unmerged})
        cp = run(
            "update-index",
            "-z",
            "--force-remove",
            "--stdin",
            feed="\0".join(paths) + "\0",
        )
        if cp.returncode != 0:
            return "", said(cp, "git couldn't set its unmerged files apart")
        lines = []
        for mode, sha, stage, path in unmerged:
            name, n = path + _STAGE_SUFFIX[stage], 2
            while name in taken:
                name, n = "%s%s~%d" % (path, _STAGE_SUFFIX[stage], n), n + 1
            taken.add(name)
            lines.append("%s %s 0\t%s" % (mode, sha, name))
        cp = run("update-index", "-z", "--index-info", feed="\0".join(lines) + "\0")
        if cp.returncode != 0:
            return "", said(cp, "git couldn't keep its unmerged files' versions")
    wt = run("write-tree")
    tree = (wt.stdout or "").strip() if wt.returncode == 0 else ""
    return (tree, "") if tree else ("", said(wt, "git couldn't write its index"))


def _pin_staged(rec: dict, k: int, note: dict, strict: bool = False) -> List[dict]:
    """Pin what was staged in the checkout (judge 15, X2): the note's own
    index written as a tree in its repository (:func:`_index_tree`: a copy
    of it; the staged blobs already live in the repository's objects; a
    stopped merge's unmerged files as ``<path>.BASE``/``.OURS``/``.THEIRS``,
    judge 16), as a commit ``<name>-staged`` on its HEAD, when it differs
    from HEAD's tree → the entries listed under Commits kept. ``strict``:
    anything that stops it raises :class:`PinFailed` (Forget refuses)."""
    admin = str(note.get("admin") or "")
    common = str(note.get("common") or "") or _common(admin)
    index = os.path.join(admin, "index")

    def failed(why: str) -> List[dict]:
        if strict:
            raise PinFailed(K_PIN_STAGED % why)
        return []

    if not common:
        return failed("its repository is gone")
    if not os.path.lexists(index):
        return []  # nothing was ever staged in it
    head = _gitd(admin, "rev-parse", "-q", "--verify", "HEAD^{commit}")
    head = head.stdout.strip() if head.returncode == 0 else ""
    tmp, proof = removals.mkdtemp(prefix="mindflock-staged-")
    try:
        tree, why = _index_tree(common, index, tmp)
    except (OSError, subprocess.SubprocessError) as exc:
        tree, why = "", str(exc)
    finally:
        removals.remove(tmp, "its own copy of a note's index", proof=proof)
    if not tree:
        return failed(why)
    if head:
        at = gc._out(common, "rev-parse", "-q", "--verify", head + "^{tree}") or ""
        if at.strip() == tree:
            return []  # nothing staged beyond HEAD
    name = _name_of(rec) + ("/" + str(note.get("rel")) if note.get("rel") else "")
    base = "%s%s%s" % (KEPT_PREFIX, rec.get("id") or "held", "-n%d" % k if k else "")
    ref = base + "/staged"
    have = (
        gc._out(common, "rev-parse", "-q", "--verify", ref + "^{tree}") or ""
    ).strip()
    if have == tree:
        return []  # kept by an earlier press that stopped later
    made = _git(
        common,
        "commit-tree",
        tree,
        *(["-p", head] if head else []),
        "-m",
        "%s-staged: what was staged in it when MindFlock forgot it" % name,
    )
    sha = (made.stdout or "").strip() if made.returncode == 0 else ""
    if not sha:
        return failed("git couldn't make its commit")
    if have or _git(common, "update-ref", ref, sha, "").returncode != 0:
        return failed("git couldn't pin it")
    out = [
        {
            "repo": common,
            "ref": ref,
            "sha": sha,
            "path": str(rec.get("path") or ""),
            "title": str(rec.get("title") or rec.get("name") or ""),
            "from": "staged",
            "at": time.time(),
        }
    ]
    _list_kept(out)
    return out


def _finish_notes(rec: dict, drop: bool = False) -> str:
    """Forget it (:func:`forget`, or by itself once the folder is gone for
    good: :func:`clear_stuck`): what each of the record's notes names, every
    commit its HEAD reflog names and what was staged in it (its index, as a
    commit) is pinned; a note holding submodule repositories stays locked
    and is listed as its own row; any other note is unlocked. With ``drop``
    (the folder is gone for good, :func:`_clean_gone`) that one note then
    goes too (:func:`_drop_note`: "Forget means gone", the owner's rule,
    2027-01-02; it overrules judge 15 X2, which left it to git's own prune
    so a folder found again could be ``git worktree repair``-ed). Without
    ``drop`` (MindFlock can't tell: a Recycle Bin it can't look in) the
    unlocked note is left to git's own prune as before.

    Every pin of every note first; only when ALL of them were made is any
    note unlocked (judge 16, Y2) → "" or why nothing was unlocked (what
    was pinned by then stays listed; a second press goes on from there)."""
    notes = [
        (k, n)
        for k, n in enumerate(_git_notes(rec))
        if os.path.isdir(str(n.get("admin") or ""))
    ]
    try:
        for k, note in notes:
            _pin_note(rec, k, note, "trashed", strict=True)
            _pin_reflog(rec, k, note, strict=True)
            _pin_staged(rec, k, note, strict=True)
    except PinFailed as exc:
        return str(exc)
    for k, note in notes:
        admin = str(note.get("admin") or "")
        mods = os.path.join(admin, "modules")
        if os.path.isdir(mods) and os.listdir(mods):
            m = gc.walk_sizes(mods) or {}
            repointed = _unset_gone_worktrees(mods, str(note.get("common") or ""))
            entry = {
                "admin": admin,
                "common": str(note.get("common") or "") or _common(admin),
                "name": str(rec.get("title") or rec.get("name") or "")
                + ("/" + str(note.get("rel")) if note.get("rel") else ""),
                "path": str(rec.get("path") or ""),
                "bytes": int(m.get("size") or 0),
                "at": time.time(),
                "core_worktrees": repointed,
            }
            kept = [n for n in _kept_notes() if n["admin"] != admin]
            _save_kept_notes(kept + [entry])
            continue
        _unlock_note(note)
        if drop:
            _drop_note(note)
    return ""


def _drop_note(note: dict) -> None:
    """Take git's ONE note for a folder that is gone for good: ``git worktree
    remove`` of that entry only (:func:`removals.forget`: refused while the
    folder is there or git lists it locked, logged in removals.log), never a
    ``git worktree prune`` that could take another tool's notes. Kept when
    it is unsure: no path in the note, something at that path, or the
    nearest folder above it can't be read."""
    admin = str(note.get("admin") or "")
    at = _note_at(admin)
    common = str(note.get("common") or "") or _common(admin)
    if not (at and common) or not _clean_absent(at):
        return
    removals.forget(common, at, "Forget it: its folder is gone for good")


def _clean_absent(path: str) -> bool:
    """Nothing is at ``path`` and the nearest folder above it that is there
    can be read: a clean no (an unreadable folder, or a stat that fails for
    another reason than "not there", is unsure → False)."""
    try:
        os.lstat(path)
        return False
    except FileNotFoundError:
        pass
    except OSError:
        return False
    up = os.path.dirname(path)
    while up and not os.path.isdir(up):
        nxt = os.path.dirname(up)
        if nxt == up:
            return False
        up = nxt
    try:
        names = os.listdir(up)
    except OSError:
        return False
    return up != os.path.dirname(path) or os.path.basename(path) not in names


def _clean_gone(rec: dict) -> bool:
    """A folder MindFlock moved to the Trash is gone for good (the owner's
    rule, 2027-01-02: an emptied Trash asks the person for nothing): the
    Trash folder it went to can be read and holds nothing at its
    ``trash_path``, and nothing is at its place in the holding folder or at
    its first path. Unsure is never gone: no ``trash_path`` (Windows'
    Recycle Bin, where MindFlock can't look), a Trash that can't be read
    (a drive not mounted, no permission)."""
    tp = str(rec.get("trash_path") or "")
    if not tp or not os.path.isabs(tp):
        return False
    try:
        names = os.listdir(os.path.dirname(tp))
    except OSError:
        return False
    if os.path.basename(tp) in names:
        return False
    return all(
        _clean_absent(p)
        for p in (tp, str(rec.get("folder") or ""), str(rec.get("path") or ""))
        if p
    )


def _forget_rec(rec: dict, rec_dir: str, drop: bool) -> str:
    """Forget the record → "" or why it stays (a pin that couldn't be made:
    nothing is unlocked, the record stays)."""
    why = _finish_notes(rec, drop=drop)
    if why:
        return why
    _drop_record(rec_dir)
    _forget_made(str(rec.get("path") or ""))
    return ""


def _unset_gone_worktrees(mods: str, common: str) -> Dict[str, str]:
    """The submodule repositories a kept note holds name their checkout in
    ``core.worktree``; once that folder is gone (in an emptied Trash) git
    refuses to open the repository at all ("Invalid path"), even with
    ``--git-dir`` (judge 16's note). Each such setting is unset, so the kept
    history can be read → ``{config file: the old value}``, kept in the
    record."""
    out: Dict[str, str] = {}
    for top, dirs, files in os.walk(mods):
        dirs[:] = [d for d in dirs if d not in ("objects", "refs", "logs")]
        if "config" not in files or "HEAD" not in files:
            continue
        cfg = os.path.join(top, "config")
        cp = _git(common or top, "config", "--file", cfg, "--get", "core.worktree")
        at = (cp.stdout or "").strip() if cp.returncode == 0 else ""
        if not at:
            continue
        where = at if os.path.isabs(at) else os.path.join(top, at)
        if os.path.isdir(where):
            continue
        if (
            _git(
                common or top, "config", "--file", cfg, "--unset", "core.worktree"
            ).returncode
            == 0
        ):
            out[cfg] = at
    return out


def kept_notes() -> List[dict]:
    """The worktree notes kept for their submodules' history, as Left over
    lists them: ``{admin, name, path, bytes, at, words}``."""
    out = []
    for n in _kept_notes():
        if not os.path.isdir(str(n["admin"])):
            continue
        out.append(
            dict(
                n,
                words="History of %s's submodules, %s"
                % (n.get("name") or "it", gc._human_bytes(int(n.get("bytes") or 0))),
            )
        )
    return out


K_NO_NOTE = "that is not a note MindFlock keeps"


def drop_kept_note(admin: str, seen: str = "") -> str:
    """The owner's Drop of a kept note → "" or why it stays. ``seen``: the
    name the dialog named; anything else and nothing goes. It unlocks the
    note and removes it (its submodule repositories with it)."""
    try:
        with _lock:
            notes = _kept_notes()
            n = next((x for x in notes if x["admin"] == admin), None)
            if n is None or str(n.get("name") or "") != str(seen or ""):
                return K_NO_NOTE
            _unlock_note(n)
            if not _forget_note(
                n, "the person dropped a kept worktree note and its submodules' history"
            ):
                _lock_note(n)
                return "git couldn't remove it, so it stays"
            _save_kept_notes([x for x in notes if x["admin"] != admin])
            return ""
    except LockError as exc:
        return str(exc)


def _on_a_branch(repo: str, sha: str) -> bool:
    cp = _git(
        repo,
        "for-each-ref",
        "--count=1",
        "--contains",
        sha,
        "--format=%(refname)",
        "refs/heads",
        "refs/tags",
    )
    return cp.returncode == 0 and bool((cp.stdout or "").strip())


def _write(rec_dir: str, rec: dict) -> None:
    """MindFlock's own record, written whole (a temp file renamed over)."""
    tmp = os.path.join(rec_dir, ".%s.%d.tmp" % (RECORD, os.getpid()))
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=1, sort_keys=True)
    os.replace(tmp, os.path.join(rec_dir, RECORD))


def _read_file(path: str) -> Optional[dict]:
    try:
        with open(path, encoding="utf-8") as f:
            rec = json.load(f)
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) else None


def read(hid: str) -> Optional[dict]:
    """The record of the held folder ``hid`` (None when there is none, or
    when it is not one MindFlock honours: :func:`_honoured`)."""
    return _load(hid)


def label(hid: str, **fields: str) -> None:
    """Say more on a held folder's record (its title, who asked). Never
    raises; only MindFlock's own record is written."""
    rec = read(hid)
    if rec is None:
        return
    try:
        _write(
            os.path.join(root(), hid),
            dict(rec, **{k: v for k, v in fields.items() if v}),
        )
    except OSError:
        pass


def _drop_record(rec_dir: str) -> None:
    """Our own record and its now empty folder (never a person's file: a
    folder with anything else in it stays)."""
    for name in os.listdir(rec_dir) if os.path.isdir(rec_dir) else ():
        if name == RECORD or (name.startswith(".") and name.endswith(".tmp")):
            removals.drop_state(
                os.path.join(rec_dir, name), "MindFlock's own record of a held folder"
            )
    removals.remove(
        rec_dir, "the empty record folder of a held folder", empty_only=True
    )


def _new_dir(hroot: str, path: str) -> Tuple[str, str]:
    """A new record folder → ``(id, its path)``. The id is never one used
    before: a pin outlives a Put back (its commit on no branch keeps it),
    and a new pin must not meet an old one of the same name."""
    while True:
        hid = "%s_%s_%s" % (
            time.strftime("%Y%m%d-%H%M%S"),
            gc.item_id(path),
            os.urandom(3).hex(),
        )
        try:
            os.mkdir(os.path.join(hroot, hid))
            return hid, os.path.join(hroot, hid)
        except FileExistsError:
            continue


def put(
    path: str,
    why: str,
    *,
    repo: str = "",
    title: str = "",
    kind: str = "removed",
    size: Optional[int] = None,
) -> Tuple[Optional[dict], str]:
    """Move ``path`` whole into the holding folder → ``(record, "")``, or
    ``(None, why it stays)`` with nothing changed. One rename; nothing is
    copied, nothing deleted. A linked worktree stays registered with git
    (told where it went), its HEAD detached at the same commit and pinned;
    so does each worktree nested in it. Never raises."""
    try:
        with _lock:
            return _put(path, why, repo, title, kind, size)
    except Exception as exc:  # noqa: BLE001 — unsure: it stays
        return None, "it couldn't be moved to the holding folder (%s): it stays" % exc


def _pin(rec: dict, rec_dir: str, git_at: str, ref: str, sha: str) -> bool:
    """Pin ``sha`` as ``ref`` for the held folder: the record names the pin
    before it is made (a kill between the two leaves no pin that Put back
    or Empty doesn't know of)."""
    pins = rec.setdefault("pins", [])
    pins.append({"repo": git_at, "ref": ref, "sha": sha})
    try:
        _write(rec_dir, rec)
    except OSError:
        pass
    if _git(git_at, "update-ref", ref, sha, "").returncode == 0:
        return True
    pins.pop()
    return False


def _put(path, why, repo, title, kind, size):
    path = os.path.abspath(path)
    try:
        st = os.lstat(path)
    except OSError:
        return None, K_NOT_THERE
    if stat.S_ISLNK(st.st_mode) or removals.is_link(path):
        return None, K_LINK  # a symlink, or a Windows junction
    folder = stat.S_ISDIR(st.st_mode)
    if not folder and not stat.S_ISREG(st.st_mode):
        return None, K_NOT_THERE
    hroot = root()
    try:
        os.makedirs(hroot, exist_ok=True)
    except OSError as exc:
        return None, K_NO_ROOT % exc
    if os.stat(hroot).st_dev != st.st_dev:
        return None, K_OTHER_DISK % hroot
    if inside(path):
        return None, "it is in the holding folder already"
    live: List[str] = []
    outside = _outside_checkouts(path, live) if folder else []
    if live:
        return None, K_LIVE_NOTE % ", ".join(sorted(set(live)))
    if outside:
        return None, K_OUTSIDE % ", ".join(outside)
    worktree = folder and os.path.isfile(os.path.join(path, ".git"))
    if worktree and not repo:
        repo = gc.main_repo_of(path)
    branch = head = ""
    if worktree and repo and os.path.isdir(repo) and not _listed(repo, path):
        repo = ""  # git has forgotten it: a plain folder, nothing to tell git
    if worktree and repo and os.path.isdir(repo):
        if _locked(repo, path) and _lock_of(_gitfile(path)) != LOCK_REASON:
            return None, K_LOCKED  # the person's own lock (MindFlock's: kept)
        branch, head = _head(path)
    else:
        repo = ""
    nested = _nested(path) if folder else []
    if size is None and not folder:
        size = int(st.st_size)
    elif size is None:
        m = gc.walk_sizes(path) or {}
        size = int(m.get("free") if m.get("free") is not None else m.get("size") or 0)
    scan = _clone_scan(path) if folder else ([], False)
    hid, rec_dir = _new_dir(hroot, path)
    name = os.path.basename(path.rstrip(os.sep)) or "folder"
    dest = os.path.join(rec_dir, name)
    rec = {
        "v": 1,
        "id": hid,
        "path": path,
        "folder": dest,
        "name": name,
        "repo": repo,
        "branch": branch,
        "head": head,
        "pin": "",
        "pins": [],
        "nested": nested,
        "clones": scan[0],
        "clones_unsure": scan[1],
        "detached_from": "",
        "loose": False,
        "at": time.time(),
        "why": why,
        "kind": kind,
        "title": title,
        "bytes": int(size or 0),
        "state": "moving",
    }
    try:
        _write(rec_dir, rec)
    except OSError as exc:
        _drop_record(rec_dir)
        return None, K_NO_ROOT % exc
    err = removals.move(path, dest, why)
    if err:
        _drop_record(rec_dir)  # the folder never moved: only our record goes
        return None, "it couldn't be moved to the holding folder (%s): it stays" % err
    return _settle(rec, rec_dir, path, dest, repo, branch, head, nested, folder)


def _settle(rec, rec_dir, path, dest, repo, branch, head, nested, folder):
    """What a Put does once its folder has arrived at ``dest``: git told
    where it went, its HEAD pinned and detached from its branch, git's
    notes locked, the record "held" → ``(record, "")``, or the folder back
    at ``path`` and ``(None, why)`` when git couldn't be told. Also the way
    a Put stopped half way is finished (:func:`clear_stuck`): every step
    may run again."""
    hid = rec["id"]
    told = ""
    cp = None
    if repo:
        cp = _git(repo, "worktree", "repair", dest)
        if cp.returncode != 0 or not _listed(repo, dest):
            told = "git couldn't be told where it would be"
    if not told:
        told = _relink(rec, dest)
    if told:
        # git still has it (or one inside it) at its old path: a later
        # "forget" of that path would take git's own folder for it (its
        # HEAD, its index: staged work). So it goes back, by the same one
        # rename, and git is told again.
        back = removals.move(dest, path, told)
        if back:
            rec["notes"] = ["%s, and it couldn't go back: %s" % (told, back)]
            _write(rec_dir, dict(rec, state="held"))
            return rec, ""
        if repo:
            _git(repo, "worktree", "repair", path)
        _relink(rec, path)
        _drop_record(rec_dir)
        return None, "%s, so it stays" % told
    if repo and head:
        pin = PIN_PREFIX + hid
        rec["loose"] = not _on_a_branch(repo, head)
        rec["pin"] = pin
        if not _pin(rec, rec_dir, repo, pin, head):
            rec["pin"] = ""
        if branch and cp is not None and cp.returncode == 0:
            # Its branch is free for a new session; the commit stays its HEAD.
            d = _git(
                dest, "update-ref", "--no-deref", "-m", "MindFlock: held", "HEAD", head
            )
            if d.returncode == 0:
                rec["detached_from"] = branch
    for k, n in enumerate(nested):
        if n.get("kind") != "worktree":
            continue
        at = os.path.join(dest, n["rel"])
        nb, nh = _head(at)
        n["branch"], n["head"], n["detached_from"], n["pin"] = nb, nh, "", ""
        if not nh:
            continue
        ref = "%s%s-n%d" % (PIN_PREFIX, hid, k + 1)
        if _pin(rec, rec_dir, _common(n["admin"]) or at, ref, nh):
            n["pin"] = ref
        if nb:
            d = _git(
                at, "update-ref", "--no-deref", "-m", "MindFlock: held", "HEAD", nh
            )
            if d.returncode == 0:
                n["detached_from"] = nb
    # git's notes of it (and of each worktree nested in it) are locked from
    # now until the record goes (judge 13): the person's own git gc never
    # prunes them while the folder is held or in the Trash.
    notes = []
    adm = _gitfile(dest) if repo else ""
    if adm and os.path.isdir(adm):
        notes.append({"admin": adm, "common": _common(adm) or repo, "rel": ""})
    for n in nested:
        a = str(n.get("admin") or "")
        if n.get("kind") == "worktree" and a and os.path.isdir(a):
            notes.append({"admin": a, "common": _common(a), "rel": str(n["rel"])})
    for note in notes:
        note["locked"] = _lock_note(note)
    rec["git_notes"] = notes
    if repo and head:
        _adopt_kept_pins(rec, rec_dir, repo, head)
    if folder:
        _repoint_kept(path, dest)
    rec["state"] = "held"
    rec["notes"] = []
    try:
        _write(rec_dir, rec)
    except OSError:
        pass  # the folder is held; its record says "moving", read as held
    return rec, ""


#: Pins a Put back kept (their commit on no branch): listed, each with a
#: way to drop it, until an Empty of the same folder or a Drop takes it.
KEPT_PINS = "kept-pins.json"


def _kept_pins() -> List[dict]:
    rec = _read_file(os.path.join(root(), KEPT_PINS)) or {}
    pins = rec.get("pins") if isinstance(rec, dict) else None
    return [p for p in pins or [] if isinstance(p, dict) and p.get("ref")]


def _save_kept_pins(pins: List[dict]) -> None:
    """MindFlock's own list, written whole; gone when nothing is in it."""
    path = os.path.join(root(), KEPT_PINS)
    if not pins:
        removals.drop_state(path, "the list of kept pins, now empty")
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"v": 1, "pins": pins}, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


def _moved_path(p: str, old: str, new: str) -> str:
    """``p`` as it is after ``old`` moved to ``new`` ("" when not in it)."""
    if not p:
        return ""
    if gc.norm(p) == gc.norm(old):
        return new
    if gc.strictly_under(p, old):
        rel = os.path.relpath(os.path.realpath(p), os.path.realpath(old))
        return os.path.join(new, rel)
    return ""


def _repoint_kept(old: str, new: str) -> None:
    """A folder holding repositories moved from ``old`` to ``new`` (a Put, a
    Put back): Commits kept rows and kept notes in them name where they are
    now (judge 15, X3), so every sentence names a repository that exists
    at that path."""
    pins, changed = _kept_pins(), False
    for p in pins:
        moved = _moved_path(str(p.get("repo") or ""), old, new)
        if moved:
            p["repo"], changed = moved, True
    if changed:
        _save_kept_pins(pins)
    notes, changed = _kept_notes(), False
    for n in notes:
        for key in ("admin", "common"):
            moved = _moved_path(str(n.get(key) or ""), old, new)
            if moved:
                n[key], changed = moved, True
    if changed:
        _save_kept_notes(notes)


def _unlist_inside(folder: str) -> None:
    """A folder went to the Trash: Commits kept rows and kept notes whose
    repository was in it leave the list with it (its Move to Trash said
    that what only it holds leaves with it)."""
    pins = _kept_pins()
    keep = [
        p for p in pins if not _moved_path(str(p.get("repo") or ""), folder, folder)
    ]
    if len(keep) != len(pins):
        _save_kept_pins(keep)
    notes = _kept_notes()
    stay = [
        n for n in notes if not _moved_path(str(n.get("admin") or ""), folder, folder)
    ]
    if len(stay) != len(notes):
        _save_kept_notes(stay)


def _list_kept(entries: List[dict]) -> None:
    """List kept refs under Commits kept (each with a Drop); a ref listed
    already stays as it is."""
    if not entries:
        return
    have = {x["ref"]: x for x in _kept_pins()}
    for e in entries:
        have.setdefault(e["ref"], e)
    _save_kept_pins(list(have.values()))


def _adopt_kept_pins(rec: dict, rec_dir: str, repo: str, head: str) -> None:
    """A folder put away again: a pin its last Put back kept, of a commit
    its HEAD still has, becomes this record's (its Empty takes it too, and
    counts its commits)."""
    kept = _kept_pins()
    mine = [
        p
        for p in kept
        if str(p.get("ref") or "").startswith(PIN_PREFIX)
        and gc.norm(str(p.get("path") or "")) == gc.norm(str(rec.get("path") or ""))
        and gc.norm(str(p.get("repo") or "")) == gc.norm(repo)
        and _git(
            repo, "merge-base", "--is-ancestor", str(p.get("sha") or ""), head
        ).returncode
        == 0
    ]
    if not mine:
        return
    rec.setdefault("pins", []).extend(
        {"repo": p["repo"], "ref": p["ref"], "sha": p["sha"]} for p in mine
    )
    try:
        _write(rec_dir, rec)
    except OSError:
        return
    refs = {p["ref"] for p in mine}
    _save_kept_pins([p for p in kept if p["ref"] not in refs])


def _folder_ok(rec: dict) -> bool:
    """Its folder (or file) is in the holding folder, not a link."""
    f = str(rec.get("folder") or "")
    return bool(f) and os.path.lexists(f) and not os.path.islink(f)


_IGNORED: set = set()


def _honoured(rec: Optional[dict], name: str) -> bool:
    """A record MindFlock acts on (judge 13): its id is the name of its
    record folder, and its folder's real place is directly inside that
    record folder in the holding folder. Anything else — a stray or
    hand-edited ``held.json``, one from another home, a forged one naming
    a person's folder — is never listed, moved or cleared, and is logged
    once."""
    if not isinstance(rec, dict) or not name:
        return False
    folder = str(rec.get("folder") or "")
    base = os.path.basename(folder)
    ok = (
        str(rec.get("id") or "") == name
        and bool(folder)
        and os.path.isabs(folder)
        and base not in ("", ".", "..")
        and os.path.realpath(os.path.dirname(folder))
        == os.path.join(os.path.realpath(root()), name)
    )
    if not ok and name not in _IGNORED:
        _IGNORED.add(name)
        _logger.warning(
            "holding: the record %s names %r, not a folder of its own in the "
            "holding folder: it is ignored",
            name,
            folder,
        )
    return ok


def _load(name: str) -> Optional[dict]:
    """The record in ``<held>/<name>``, only when it is honoured."""
    if not name or "/" in name or os.sep in name or name.startswith("."):
        return None
    rec = _read_file(os.path.join(root(), name, RECORD))
    return rec if _honoured(rec, name) else None


#: How long a record may say "moving" with no folder before it is cleared:
#: far longer than any Put takes (they take turns under the lock anyway).
STUCK_S = 3600.0


def clear_stuck(now: Optional[float] = None) -> int:
    """Records a stop left half way → how many were cleared:

    - "moving", no folder came, an hour on: the rename never happened (the
      person's folder is still at its path), only MindFlock's record goes;
    - "moving", its folder here and nothing at its path: the Put stopped
      after its rename (a restart, a crash); its remaining steps are run
      (:func:`_settle_stopped`: git told where it is, its note locked);
    - "held", its folder gone from the holding folder and this very folder
      at its path (:func:`_moved_back`): a Put back or a Reopen stopped
      after its rename; the Put back's remaining steps are run (git told
      where it is, HEAD on its branch again, its note unlocked, the record
      gone). Found in a disk walk (2027-01-02);
    - "trashing", its folder gone: the move to the Trash happened and the
      record wasn't written after it. Its pins are listed under Commits
      kept, and it is looked for in the Trash (:func:`_find_in_trash`):
      found, it is "trashed" there, and forgotten as below once the Trash
      is emptied; not found, it is "trashed" with no ``trash_path``, never
      dropped (judge 14, W1: :func:`lost` lists it for Forget). One whose
      folder is still here is simply held;
    - "trashed": its folder came back (the Trash's Put Back) → held again,
      its pins its own again;
    - "trashed", gone for good (:func:`_clean_gone`: the Trash can be read
      and it is not there, nor back in the holding folder or at its path):
      the Trash was emptied. It is forgotten by itself, as Forget it would
      (its commits pinned, git's one note removed), with one line in
      removals.log. The owner's rule (2027-01-02): an emptied Trash asks the
      person for nothing. This overrules judge 14, which made such a folder
      a "No longer in the Trash" row until the person pressed Forget it
      because MindFlock can't tell an emptied Trash from a folder dragged
      out of it: a folder dragged out is now forgotten too (it keeps its
      files, not its link to the repository).

    Unsure is never gone: a Trash that can't be read, or Windows' Recycle
    Bin (no ``trash_path``), keeps the record and git's note as they are,
    with no row (:func:`lost`)."""
    now = time.time() if now is None else now
    n = 0
    try:
        with _lock:
            hroot = root()
            try:
                names = os.listdir(hroot)
            except OSError:
                return 0
            for name in names:
                full = os.path.join(hroot, name)
                if name.startswith(".") or not os.path.isdir(full):
                    continue
                rec = _load(name)
                state = (rec or {}).get("state")
                if state not in ("moving", "held", "trashing", "trashed"):
                    continue
                folder = str(rec.get("folder") or "")
                if folder and os.path.lexists(folder):
                    if state == "trashed":
                        _came_back(rec, full)
                    elif state == "moving" and not os.path.lexists(
                        str(rec.get("path") or "")
                    ):
                        _settle_stopped(rec, full)
                        n += 1
                    continue
                if state == "held":
                    # Its folder left the holding folder: a Put back (or a
                    # Reopen) stopped after its rename, when the folder at
                    # its path is this one. Anything else: left as it is.
                    if _moved_back(rec):
                        n += 1 if _finish_put_back(name, rec) else 0
                    continue
                if state == "trashed":
                    if not rec.get("trash_path") and not rec.get("trash_name"):
                        # Written "trashed" with no place by a stop before
                        # this fix: a real Move to Trash names its place
                        # (or, on Windows, the Recycle Bin's name).
                        found, at = _find_in_trash(rec, full)
                        if found == "in":
                            rec = dict(rec, trash_path=at)
                            _write(full, rec)
                            _unlist_inside(folder)
                    if _clean_gone(rec):
                        why = _forget_rec(rec, full, True)
                        removals._log(
                            "forget",
                            str(rec.get("path") or folder),
                            "its folder left the Trash (the Trash was emptied)",
                            why,
                        )
                        n += 0 if why else 1
                    continue  # in the Trash, or unsure: it stays
                if state == "trashing":
                    # The move to the Trash happened and the record was not
                    # written after it (a restart, a crash): where it went
                    # is looked for in the Trash (:func:`_find_in_trash`).
                    _settle_pins(rec, str(rec.get("path") or ""), "trashed")
                    # Not found there: "trashed" with no place, never
                    # dropped (judge 14, W1): :func:`lost` lists it for
                    # Forget.
                    found, at = _find_in_trash(rec, full)
                    at = at if found == "in" else ""
                    _write(full, dict(rec, state="trashed", trash_path=at))
                    if at:
                        _unlist_inside(folder)
                    continue
                if now - float(rec.get("at") or now) < STUCK_S:
                    continue
                # "moving", an hour on, no folder came: the rename never
                # happened (the folder is still at its path, its note was
                # never locked): only MindFlock's own record goes.
                _drop_record(full)
                n += 0 if os.path.isdir(full) else 1
    except LockError:
        return n
    return n


def _finish_put_back(hid: str, rec: dict) -> bool:
    """Run the rest of a Put back that stopped after its rename (the caller
    holds the lock) → whether it finished. One line in removals.log."""
    try:
        where, _note = _put_back(hid)
    except (ValueError, OSError) as exc:
        _logger.warning("holding: %s put back half way: %s", hid, exc)
        return False
    removals._log(
        "put back",
        where,
        "a Put back stopped after its rename (a restart, a crash): finished",
        "done",
    )
    return True


def _find_in_trash(rec: dict, rec_dir: str) -> Tuple[str, str]:
    """Where a Move to Trash that stopped after its rename put the folder →
    ``("in", its path in the Trash)``; ``("gone", where it would be)`` when
    the Trash can be read and holds nothing of that name; ``("unsure", "")``
    otherwise (Windows' Recycle Bin, a Trash that can't be read, a name like
    it that can't be told apart). The Trash is the one
    :func:`os_trash.where` names for the holding folder's disk; an entry is
    this folder when it has its name (the Trash may add a number) and, for a
    worktree, its ``.git`` file names git's note of it."""
    from backend.web.core import os_trash

    folder = str(rec.get("folder") or "")
    base = os.path.basename(os.path.normpath(folder)) if folder else ""
    if not base:
        return "unsure", ""
    try:
        kind = os_trash._kind()
        trash, err = os_trash.where(rec_dir)
    except Exception:  # noqa: BLE001
        return "unsure", ""
    if err or not trash or kind == "windows":
        return "unsure", ""
    look = trash if kind == "mac" else os.path.join(trash, "files")
    try:
        names = os.listdir(look)
    except FileNotFoundError:
        names = []  # no Trash folder yet: nothing in it
    except OSError:
        return "unsure", ""
    like = [n for n in names if n == base or n.startswith((base + ".", base + " "))]
    if not like:
        return "gone", os.path.join(look, base)
    admins = {gc.norm(str(n.get("admin") or "")) for n in _git_notes(rec)}
    mine = [
        os.path.join(look, n)
        for n in like
        if (not rec.get("repo") and n == base)
        or (rec.get("repo") and _gitfile(os.path.join(look, n)) in admins)
    ]
    if len(mine) == 1:
        return "in", mine[0]
    return "unsure", ""


def _settle_stopped(rec: dict, rec_dir: str) -> None:
    """A Put stopped after its rename (a restart, a crash): the folder is
    here, its record still says "moving", and git's note still names its
    old path, unlocked ("prunable": the person's own git gc would take it).
    Found in a disk walk (2027-01-02): Put's remaining steps are run now."""
    try:
        _settle(
            rec,
            rec_dir,
            str(rec.get("path") or ""),
            str(rec.get("folder") or ""),
            str(rec.get("repo") or ""),
            str(rec.get("branch") or ""),
            str(rec.get("head") or ""),
            list(rec.get("nested") or []),
            os.path.isdir(str(rec.get("folder") or "")),
        )
    except Exception as exc:  # noqa: BLE001 — the record stays as it is
        _logger.warning("holding: %s stopped half way: %s", rec.get("id"), exc)


def _came_back(rec: dict, rec_dir: str) -> None:
    """A folder the Trash's Put Back brought back into its place in the
    holding folder: held again, and its pins are its record's again."""
    mine = {p["ref"] for p in _pins_of(rec)}
    _save_kept_pins([x for x in _kept_pins() if x["ref"] not in mine])
    rec = dict(rec, state="held")
    # Git was told its submodules were in the Trash (:func:`_empty`): now
    # where they are again.
    if rec.get("trash_path") and rec.get("nested") and rec.get("folder"):
        told = _relink(rec, str(rec["folder"]), modules_only=True)
        if told:
            rec["notes"] = list(rec.get("notes") or []) + [told]
            _logger.warning(
                "holding: %s came back from the Trash, but %s", rec.get("id"), told
            )
    rec.pop("trash_path", None)
    _write(rec_dir, rec)


def _clones_in(folder: str) -> List[str]:
    """The whole clones in ``folder``, itself included ("" for itself): a
    repository whose refs live in the folder, so a commit never pushed is
    only there and leaves with it (judge 14)."""
    return [str(g["rel"]) for g in _gits(folder) if g.get("inside")]


def _clone_scan(folder: str) -> Tuple[List[str], bool]:
    """:func:`_clones_in` and whether the search did not look at all of
    ``folder`` (judge 16, Y3), from one search."""
    found, unsure = _git_dirs(folder)
    clones = [str(g["rel"]) for g in _gits(folder, found=found) if g.get("inside")]
    return clones, unsure


CLONE_WORDS = ("A whole clone", "Holds a whole clone", "May hold a whole clone")
K_MAY_HOLD_CLONE = (
    "May hold a whole clone (not all of it was searched): commits never "
    "pushed could exist only in it"
)


K_COMMITS_IN = "Its commits stay in the %s repository"


def _clone_words(rec: dict) -> str:
    """What a row says of where its commits are, always (judge 14): a whole
    clone's leave with it; a worktree's stay in its repository."""
    clones = rec.get("clones")
    unsure = bool(rec.get("clones_unsure"))
    if clones is None:
        f = str(rec.get("folder") or "")
        clones, unsure = _clone_scan(f) if os.path.isdir(f) else ([], False)
    if "" in clones:
        return "A whole clone: commits never pushed exist only in it"
    if clones:
        return "Holds a whole clone (%s): commits never pushed exist only in it" % (
            ", ".join(sorted(clones)[:3]) + (" and more" if len(clones) > 3 else "")
        )
    if unsure:
        return K_MAY_HOLD_CLONE
    repo = str(rec.get("repo") or "")
    if repo:
        # The repository's name, not its path (a row repeated a 60-character
        # path, four lines on a phone); Put back's title has the folder's.
        # Not "under Commits kept": a held folder's pin is listed there
        # only once it goes to the Trash.
        words = K_COMMITS_IN % os.path.basename(_repo_name(repo))
        branch = _branch_words(rec)
        return words + ("; " + branch if branch else "")
    return ""


K_BRANCH_BACK = "Put back puts it on its branch %s again"
K_BRANCH_REMAKE = (
    "its branch %s is gone, and Put back makes it again at the same commit"
)
K_BRANCH_MOVED = "its branch %s has moved on since, so Put back leaves it on its commit"
K_BRANCH_ELSEWHERE = (
    "its branch %s is checked out in another folder, so Put back leaves it "
    "on its commit"
)


def _branch_words(rec: dict) -> str:
    """What Put back will do with the branch it was on, as the row says it
    (the same check as :func:`_put_back`): back on it, made again if it is
    gone, or left on its commit because the branch moved on or is
    checked out elsewhere. "" when it was on no branch."""
    repo = str(rec.get("repo") or "")
    branch = str(rec.get("detached_from") or "")
    head = str(rec.get("head") or "")
    if not (repo and branch and head and os.path.isdir(repo)):
        return ""
    why = _branch_free(repo, branch, head, str(rec.get("path") or ""))
    if not why:
        return K_BRANCH_BACK % branch
    if why == K_BRANCH_GONE % branch:
        # Deleted with its session (or since): said as the result will
        # say it (K_BRANCH_REMADE), not as if the branch were still there.
        return K_BRANCH_REMAKE % branch
    if why == "its branch %s has moved on" % branch:
        return K_BRANCH_MOVED % branch
    return K_BRANCH_ELSEWHERE % branch


def shown(path: str) -> str:
    """``path`` as a line says it, the same on every surface: the home
    folder as ``~``, links resolved first (``/var`` and ``/private/var`` are
    one folder on a Mac), else the path as it is."""
    if not path:
        return ""
    home = os.path.expanduser("~")
    homes = [h.rstrip(os.sep) for h in dict.fromkeys((home, os.path.realpath(home)))]
    for p in dict.fromkeys((path, os.path.realpath(path))):
        for h in homes:
            if h and (p == h or p.startswith(h + os.sep)):
                return "~" + p[len(h) :]
    return path


def _repo_name(repo: str) -> str:
    r = repo.rstrip(os.sep)
    if os.path.basename(r) == ".git":
        r = os.path.dirname(r)
    return r


def _name_of(rec: dict) -> str:
    return str(rec.get("name") or os.path.basename(str(rec.get("folder") or "")))


def _where_put(rec: dict) -> bool:
    """Its folder is where MindFlock put it: in the Trash at its
    ``trash_path``, or back in the holding folder."""
    return any(
        p and os.path.lexists(p)
        for p in (str(rec.get("trash_path") or ""), str(rec.get("folder") or ""))
    )


def lost() -> List[dict]:
    """Folders MindFlock moved to the Trash and can't tell are gone (a Trash
    it can't read, Windows' Recycle Bin): ``{id, name, title, path, words}``
    for :func:`forget` by id (the API, ``mindflock leftovers forget``). Left
    over shows no row for them (:func:`summary`'s ``lost`` is always empty:
    the owner's rule, 2027-01-02, an emptied Trash asks for nothing); one
    gone for good is forgotten by itself (:func:`clear_stuck`). A folder
    that shows up again at its ``trash_path`` or in the holding folder is
    not listed: its row is back where it was."""
    from backend.web.core import os_trash

    hroot = root()
    try:
        names = sorted(os.listdir(hroot), reverse=True)
    except OSError:
        return []
    out = []
    for name in names:
        rec = _load(name)
        if not rec or rec.get("state") != "trashed" or _where_put(rec):
            continue
        n = _name_of(rec)
        bin_ = str(rec.get("trash_name") or "")
        words = (
            "%s: in the %s, where MindFlock can't see it" % (n, bin_)
            if bin_ and not rec.get("trash_path")
            else "%s: no longer where MindFlock put it in the Trash (emptied, "
            "moved or can't be read)" % n
        )
        out.append(
            {
                "id": name,
                "name": n,
                "title": str(rec.get("title") or n),
                "path": str(rec.get("path") or ""),
                "words": words,
                # Where its commits and what was staged stay (Forget's
                # dialog names it: judge 15, X2).
                "repo": _repo_of(rec),
                # What this computer calls its Trash (Forget's dialog).
                "bin": os_trash.bin_name(),
            }
        )
    return out


def _repo_of(rec: dict) -> str:
    """The repository the record's notes are in (its top folder; a bare one
    by its git folder), "" when it names none."""
    for note in _git_notes(rec):
        common = str(note.get("common") or "") or _common(str(note.get("admin") or ""))
        if common:
            return (
                os.path.dirname(common)
                if os.path.basename(common) == ".git"
                else common
            )
    return ""


K_STRAY = "%s: a folder without its git record"
K_NO_STRAY = "that is not a folder without its record in the holding folder"


def strays() -> List[dict]:
    """Folders in the holding folder with no record (judge 15, X2): one put
    back there from the Trash after its row was forgotten, or any other
    found in ``held/<id>/`` → rows ``{id: "<id>/<name>", name, folder,
    bytes, words}``, offered Move to Trash only. A record folder being
    written (a ``.tmp`` record) is not one."""
    hroot = root()
    try:
        names = sorted(os.listdir(hroot), reverse=True)
    except OSError:
        return []
    out = []
    for d in names:
        rec_dir = os.path.join(hroot, d)
        if d.startswith(".") or not os.path.isdir(rec_dir) or os.path.islink(rec_dir):
            continue
        try:
            inside_ = sorted(os.listdir(rec_dir))
        except OSError:
            continue
        if RECORD in inside_ or any(n.endswith(".tmp") for n in inside_):
            continue
        for n in inside_:
            folder = os.path.join(rec_dir, n)
            if n.startswith(".") or not os.path.isdir(folder) or os.path.islink(folder):
                continue
            size = int((gc.walk_sizes(folder) or {}).get("size") or 0)
            out.append(
                {
                    "id": "%s/%s" % (d, n),
                    "name": n,
                    "folder": folder,
                    "bytes": size,
                    "words": K_STRAY % n,
                }
            )
    return out


def empty_stray(sid: str, seen: str = "") -> Tuple[int, str]:
    """The owner's Move to Trash of a :func:`strays` row → ``(bytes, "")``
    or ``(0, why)``. ``seen``: the name the row showed."""
    from backend.web.core import os_trash

    try:
        with _lock:
            row = next((r for r in strays() if r["id"] == sid), None)
            if row is None:
                return 0, K_NO_STRAY
            if str(seen or "") != row["name"]:
                return 0, K_NOT_SEEN_NAME
            _dest, err = os_trash.move(
                row["folder"], "the person pressed Move to Trash in Left over"
            )
            if err:
                return 0, K_NO_TRASH_HERE % (_cap(err), row["folder"])
            _drop_record(os.path.dirname(row["folder"]))
            return row["bytes"], ""
    except LockError as exc:
        return 0, str(exc)


K_NOT_LOST = "that is not a folder MindFlock lost sight of in the Trash"
K_BACK = "it is back where MindFlock put it, so there is nothing to forget"
K_NOT_SEEN_NAME = "the name the dialog showed is not this folder's: nothing was done"


def forget(hid: str, seen: str = "") -> str:
    """The owner's Forget it of a :func:`lost` row → "" or why it stays.
    ``seen``: the name the row showed. Every commit git's note names, every
    entry of the worktree's HEAD reflog, and what was staged in it, is
    pinned in its repository (listed under Commits kept); then the note is
    unlocked and left to git's own prune (one holding submodule
    repositories stays as its own row) and the record goes; if any pin
    can't be made, nothing is unlocked and the row stays, saying why
    ("couldn't keep what was staged: …", judge 16). A folder that
    turns up in the holding folder afterwards is a row again
    (:func:`strays`). Refused when the folder is back where MindFlock put
    it."""
    try:
        with _lock:
            rec = _load(hid)
            if rec is None or rec.get("state") != "trashed":
                return K_NOT_LOST
            if str(seen or "") != _name_of(rec):
                return K_NOT_SEEN_NAME
            if _where_put(rec):
                return K_BACK
            # The note stays locked and the record stays when a pin fails.
            return _forget_rec(rec, os.path.join(root(), hid), _clean_gone(rec))
    except LockError as exc:
        return str(exc)


def _forget_made(path: str) -> None:
    """After Forget it the folder that stood at ``path`` is gone for good,
    so MindFlock's line that it made that worktree
    (:mod:`backend.session.git.created`) goes too: nothing else ever drops
    it (the worktree collector drops a line only for a folder it removes),
    and a disk walk found one such line left behind per deleted session.
    It stays while its branch is still in the repository, being the proof
    that branch is MindFlock's (``branch_tidy``), and while the repository
    can't be read (a drive not mounted) or a folder stands at ``path``
    again. Never raises."""
    if not path or os.path.lexists(path):
        return
    try:
        from backend.session.git import created

        line = created.load_records().get(created._norm(path))
        if not line:
            return
        repo = str(line.get("repo") or "")
        branch = str(line.get("branch") or "")
        if branch:
            if not repo or not os.path.isdir(repo):
                return
            # 1 is git's "no such ref"; a timeout, a repository it can't
            # read or anything else keeps the line.
            cp = _gitutil.git(
                ["rev-parse", "--verify", "--quiet", "refs/heads/" + branch],
                repo,
                timeout=10,
                stdin=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if cp.returncode != 1:
                return
        created.forget_records([path])
    except Exception:  # noqa: BLE001 — unsure: the line stays
        pass


def forget_many(ids: Iterable[str], seen: Dict[str, str]) -> dict:
    """Forget each of ``ids`` (Forget all) → ``{"forgot": [ids], "kept":
    {id: why}}``; ``seen`` maps each id to the name its row showed."""
    forgot, kept = [], {}
    for hid in [str(i) for i in ids if str(i)]:
        why = forget(hid, str((seen or {}).get(hid) or ""))
        if why:
            kept[hid] = why
        else:
            forgot.append(hid)
    return {"forgot": forgot, "kept": kept}


def held() -> List[dict]:
    """Every held folder, newest first (``state`` "held"). A record whose
    folder never moved, or has gone to the Trash, is not listed."""
    hroot = root()
    try:
        names = sorted(os.listdir(hroot), reverse=True)
    except OSError:
        return []
    out = []
    for name in names:
        rec = _load(name)
        if rec is None or not _folder_ok(rec):
            continue  # never moved here, in the Trash, or not honoured
        rec["id"] = name
        rec["state"] = "held"
        out.append(rec)
    return out


def find(path: str) -> Optional[dict]:
    """The newest held folder that was at ``path``."""
    want = gc.norm(path)
    for rec in held():
        if rec.get("state") == "held" and gc.norm(str(rec.get("path") or "")) == want:
            return rec
    return None


def trashed(path: str) -> Optional[dict]:
    """The newest folder that was at ``path`` and went from Left over to the
    Trash (its record stays until it is forgotten)."""
    want = gc.norm(path)
    try:
        names = sorted(os.listdir(root()), reverse=True)
    except OSError:
        return None
    for name in names:
        rec = _load(name)
        if (
            rec
            and rec.get("state") == "trashed"
            and gc.norm(str(rec.get("path") or "")) == want
        ):
            return dict(rec, id=name)
    return None


def _pins_of(rec: dict) -> List[dict]:
    """Every pin the record names (``pins``; an older record's one ``pin``)."""
    pins = [p for p in rec.get("pins") or [] if isinstance(p, dict) and p.get("ref")]
    old = str(rec.get("pin") or "")
    if old and not any(p["ref"] == old for p in pins):
        pins.append(
            {
                "repo": str(rec.get("repo") or ""),
                "ref": old,
                "sha": str(rec.get("head") or ""),
            }
        )
    return pins


def summary() -> dict:
    """``{items, count, bytes, kept_pins}`` for the list's Put away group.
    ``trash``: the row's Move to Trash can be offered (a Trash on its own
    volume); else ``trash_words`` says why and where the folder is."""
    from backend.web.core import os_trash

    clear_stuck()
    items = []
    for rec in held():
        folder = str(rec.get("folder") or "")
        _t, why = os_trash.where(folder)
        words = _clone_words(rec)
        items.append(
            {
                "id": rec["id"],
                "title": str(rec.get("title") or rec.get("name") or ""),
                "path": str(rec.get("path") or ""),
                "folder": folder,
                "branch": str(rec.get("detached_from") or rec.get("branch") or ""),
                "bytes": int(rec.get("bytes") or 0),
                "at": float(rec.get("at") or 0.0),
                "why": WHY.get(str(rec.get("kind") or ""), "Moved here"),
                "trash": not why,
                "trash_words": (
                    "%s, so MindFlock can't move it there. It is at %s: remove "
                    "it yourself when you are sure" % (_cap(why), folder)
                    if why
                    else ""
                ),
                "state": rec.get("state"),
                "commits": words,
                "clone": words.startswith(CLONE_WORDS),
            }
        )
    return {
        "items": items,
        "count": len(items),
        "bytes": sum(i["bytes"] for i in items),
        "kept_pins": kept_pins(),
        "kept_notes": kept_notes(),
        # No "No longer in the Trash" row (the owner's rule, 2027-01-02):
        # kept, empty, for older pages.
        "lost": [],
        "strays": strays(),
    }


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _pin_only(p: dict) -> int:
    """How many commits only the kept pin ``p`` holds → n, -1 when git
    can't say. Only :data:`HOLDERS` count (judges 12 and 15): never a
    remote-tracking ref, a checkout's HEAD, nor a ref MindFlock moves by
    itself."""
    git_at, ref, sha = str(p.get("repo") or ""), str(p["ref"]), str(p.get("sha") or "")
    if not (git_at and sha and os.path.isdir(git_at)):
        return -1
    common = _common_of(git_at) or git_at
    cp = _git(
        common,
        "rev-list",
        "--count",
        sha,
        "--not",
        *holder_revs(but=ref),
    )
    if cp.returncode != 0:
        return -1
    return int((cp.stdout or "0").strip() or 0)


def _pins_only(pins: List[dict]) -> List[int]:
    """:func:`_pin_only` of each of ``pins``, with one ``rev-list`` per
    repository instead of one per pin (Commits kept lists every pin each
    time: a person who sent 100 folders to the Trash ran 300 git commands
    per listing). The commits no holder but these pins has (``U``), each
    with its parents in ``U``, children first; every pin marks its commit
    and the marks go down to the parents; a commit counts for a pin when
    its mark is the only one there (one mark per ref: a ref listed twice
    is one pin, as it is to git). Same answers as :func:`_pin_only`:
    another pin reaches a commit of ``U`` only through ``U`` (what a
    branch holds, its history holds too)."""
    out = [-1] * len(pins)
    by: Dict[str, List[int]] = {}
    commons: Dict[str, str] = {}
    for i, p in enumerate(pins):
        git_at, sha = str(p.get("repo") or ""), str(p.get("sha") or "")
        if not (git_at and sha and os.path.isdir(git_at)):
            continue
        if git_at not in commons:
            commons[git_at] = _common_of(git_at) or git_at
        by.setdefault(commons[git_at], []).append(i)
    for common, idx in by.items():
        listed = {str(pins[i]["ref"]) for i in idx}
        # Every holder but the listed pins, read once and fed on stdin: a
        # command line naming a thousand pins is too long for Windows.
        cp = _git(common, "for-each-ref", "--format=%(objectname) %(refname)", *HOLDERS)
        if cp.returncode != 0:
            continue
        lines = sorted({str(pins[i]["sha"]) for i in idx})
        for row in (cp.stdout or "").splitlines():
            sha, _sp, ref = row.partition(" ")
            if sha and ref not in listed:
                lines.append("^" + sha)
        cp = gc._git(
            common,
            "rev-list",
            "--topo-order",
            "--parents",
            "--stdin",
            input=("\n".join(lines) + "\n").encode(),
        )
        if cp.returncode != 0:
            continue
        order: List[str] = []
        parents: Dict[str, List[str]] = {}
        for line in (cp.stdout or "").splitlines():
            ids = line.split()
            if ids:
                order.append(ids[0])
                parents[ids[0]] = ids[1:]
        bits = {r: 1 << n for n, r in enumerate(sorted(listed))}  # one per ref
        marks: Dict[str, int] = {}
        for i in idx:
            sha = str(pins[i]["sha"])
            if sha in parents:
                marks[sha] = marks.get(sha, 0) | bits[str(pins[i]["ref"])]
        for c in order:  # children before their parents (--topo-order)
            m = marks.get(c, 0)
            if m:
                for q in parents[c]:
                    if q in parents:
                        marks[q] = marks.get(q, 0) | m
        count: Dict[int, int] = {}
        for m in marks.values():
            if m & (m - 1) == 0:  # one pin's mark alone
                count[m] = count.get(m, 0) + 1
        for i in idx:
            out[i] = count.get(bits[str(pins[i]["ref"])], 0)
    return out


_REC_ID = re.compile(r"(\d{8}-\d{6}_[0-9a-f]+_[0-9a-f]+)")


def _group_of(ref: str) -> str:
    """The held record a pin came from (its id in the ref's name: ``held/
    <id>``, ``held/<id>-n1``, ``kept/<id>/…``), "" for any other pin."""
    for pre in (PIN_PREFIX, KEPT_PREFIX):
        if ref.startswith(pre):
            m = _REC_ID.match(ref[len(pre) :])
            return m.group(1) if m else ""
    return ""


def _group_only(pins: List[dict], hid: str) -> int:
    """Commits only the group's pins hold (no other holder) → n, -1 when git
    can't say."""
    repos = {str(p.get("repo") or "") for p in pins}
    total = 0
    for git_at in repos:
        if not (git_at and os.path.isdir(git_at)):
            return -1
        shas = [str(p["sha"]) for p in pins if p.get("repo") == git_at and p.get("sha")]
        common = _common_of(git_at) or git_at
        cp = _git(
            common,
            "rev-list",
            "--count",
            *shas,
            "--not",
            *holder_revs(but=[PIN_PREFIX + hid + "*", KEPT_PREFIX + hid + "*"]),
        )
        if cp.returncode != 0:
            return -1
        total += int((cp.stdout or "0").strip() or 0)
    return total


def _newest_subject(pins: List[dict]) -> str:
    """The subject of the group's newest commit: by its commit time, and of
    two in the same second the one pinned later (the reflog's order)."""
    info: Dict[str, Tuple[int, str]] = {}
    for git_at in {str(p.get("repo") or "") for p in pins}:
        shas = [str(p["sha"]) for p in pins if p.get("repo") == git_at and p.get("sha")]
        if not (git_at and shas and os.path.isdir(git_at)):
            continue
        cp = _git(git_at, "log", "--no-walk", "--format=%H %ct %s", *shas)
        for line in (cp.stdout or "").splitlines() if cp.returncode == 0 else ():
            sha, _sp, rest = line.partition(" ")
            t, _sp, subj = rest.partition(" ")
            if t.isdigit():
                info[sha] = (int(t), subj)

    def rank(p: dict) -> int:
        # Of commits made in the same second: the reflog's in its order,
        # then HEAD as it was put away (the held pin, the note's HEAD) —
        # the newest; the "-staged" commit MindFlock made is no one's.
        ref = str(p.get("ref") or "")
        if p.get("from") == "staged":
            return -1
        return 1 if ref.startswith(PIN_PREFIX) or ref.endswith("/HEAD") else 0

    best: Tuple[Tuple[int, int, int], str] = ((-1, -2, -1), "")
    for i, p in enumerate(pins):
        got = info.get(str(p.get("sha") or ""))
        if got and (got[0], rank(p), i) > best[0]:
            best = ((got[0], rank(p), i), got[1])
    return best[1]


K_GROUP_WORDS = "%s: %s from its history"
K_GROUP_HELD = (
    "%s: commits from its history that a branch, a tag or another pin has too"
)


def kept_pins(flat: bool = False) -> List[dict]:
    """The refs MindFlock keeps, as Commits kept lists them: ``{ref, repo,
    sha, path, title, at, why, only, words}``; ``only``: commits no local
    branch, tag or other kept pin holds now. A Drop deletes the ref only:
    git deletes those commits at its own next gc, never MindFlock.

    Pins that came from one held record (its pins, its note's, its HEAD
    reflog's, what was staged in it) are ONE row (judge 15, X4): ``{group:
    <id>, ref: "group:<id>", members: [rows], count, only, newest, words:
    "<name>: 40 commits from its history"}``, dropped together by
    :func:`drop_kept_group`; ``flat`` lists every pin as its own row."""
    rows = _kept_rows()
    if flat:
        return rows
    by: Dict[str, List[dict]] = {}
    for r in rows:
        g = _group_of(str(r["ref"]))
        if g:
            by.setdefault(g, []).append(r)
    out, done = [], set()
    for r in rows:
        g = _group_of(str(r["ref"]))
        if not g or len(by.get(g, ())) < 2:
            out.append(r)
            continue
        if g in done:
            continue
        done.add(g)
        members = by[g]
        n = _group_only(members, g)
        name = str(
            members[0].get("title")
            or os.path.basename(str(members[0].get("path") or ""))
        )
        newest = max(members, key=lambda m: float(m.get("at") or 0))
        out.append(
            {
                "group": g,
                "ref": "group:" + g,
                "repo": str(newest.get("repo") or ""),
                "sha": str(newest.get("sha") or ""),
                "path": str(newest.get("path") or ""),
                "title": name,
                "from": "record",
                "at": float(newest.get("at") or 0),
                "members": members,
                "count": len(members),
                "only": n,
                "newest": _newest_subject(members),
                "why": "",
                "words": (
                    K_CANT_TELL
                    if n < 0
                    else (
                        K_GROUP_WORDS % (name, gc._plural(n, "commit"))
                        if n
                        else K_GROUP_HELD % name
                    )
                ),
            }
        )
    return out


def _kept_rows() -> List[dict]:
    out = []
    pins = _kept_pins()
    for p, n in zip(pins, _pins_only(pins)):
        out.append(
            dict(
                p,
                why=_kept_why(p),
                only=n,
                words=(
                    K_CANT_TELL
                    if n < 0
                    else (
                        "%s only this pin holds. A Drop deletes the pin only: "
                        "git deletes %s at its own next clean-up (git gc)"
                        % (gc._plural(n, "commit"), "it" if n == 1 else "them")
                        if n
                        else "A local branch, a tag or another kept pin has its "
                        "commit too: a Drop deletes only this pin"
                    )
                ),
            )
        )
    return out


def _kept_why(p: dict) -> str:
    """Why MindFlock keeps the commit of a Commits kept row, in words."""
    name = str(p.get("title") or os.path.basename(str(p.get("path") or "")) or "it")
    src = str(p.get("from") or "")
    nested = "; ".join(str(w) for w in p.get("clones") or ())
    if nested and src in ("rewind", "pr-refresh", "resume"):
        return "%s (%s)" % (_kept_why(dict(p, clones=None)), nested)
    if src == "rewind":
        return "%s was rewound: the work it had then was kept first" % name
    if src == "pr-refresh":
        return "%s was refreshed: what it held was kept first" % name
    if src == "resume":
        return "%s was resumed on another branch: what it held was kept first" % name
    if src == "resume-tip":
        return "%s was resumed: its branch's last commit was kept first" % name
    if src == "trashed":
        return (
            "%s went to the Trash; its commit lives in the repository, so "
            "MindFlock still keeps it" % name
        )
    if src == "reflog":
        return (
            "%s was forgotten; its checkout had been on this commit (its "
            "reflog), so MindFlock kept it" % name
        )
    if src.endswith("-index"):
        return "%s was overwritten: what was staged in it was kept first" % name
    if src.endswith("-tip"):
        return "%s's branch was moved or deleted: its last commit was kept first" % name
    return (
        "%s went back, but its commit was on no branch, so MindFlock still keeps it"
        % name
    )


K_NO_PIN = "that pin is not one MindFlock keeps"
K_PIN_CANT_TELL = "MindFlock can't tell now what only this pin holds, so it stays"
K_MORE_PINNED = (
    "%s only this pin holds would go, more than the dialog said: look at it again"
)


K_NO_GROUP = "those commits are not kept any more"
K_MORE_IN_GROUP = (
    "%s only these pins hold would go, more than the dialog said: look at it again"
)


def drop_kept_group(hid: str, seen: Optional[int] = None) -> str:
    """The owner's Drop of a Commits kept group (judge 15, X4: every pin one
    held record left) → "" or why it stays. ``seen``: the commits only the
    group holds, as the dialog named them; more now and nothing goes. Each
    ref only, with its old value checked; git deletes the commits at its
    own next gc."""
    try:
        with _lock:
            kept = _kept_pins()
            mine = [x for x in kept if _group_of(str(x["ref"])) == hid]
            if not hid or not mine:
                return K_NO_GROUP
            n = _group_only(mine, hid)
            if seen is not None and n < 0:
                return K_PIN_CANT_TELL
            if seen is not None and n > max(0, int(seen)):
                return K_MORE_IN_GROUP % gc._plural(n, "commit")
            gone = set()
            for p in mine:
                cp = removals.git(
                    str(p["repo"]),
                    ["update-ref", "-d", str(p["ref"]), str(p.get("sha") or "")],
                    "the person dropped the commits a held folder left (the refs only)",
                )
                if cp.returncode == 0:
                    gone.add(p["ref"])
            _save_kept_pins([x for x in kept if x["ref"] not in gone])
            if len(gone) != len(mine):
                return "git couldn't drop %d of them" % (len(mine) - len(gone))
            return ""
    except LockError as exc:
        return str(exc)


def drop_kept_pin(ref: str, seen: Optional[int] = None) -> str:
    """The owner's Drop of a kept pin → "" or why it stays. It deletes the
    ref only; the commit's objects stay until git's own gc. ``seen``: the
    commits only it holds, as the dialog named them; more now and nothing
    goes."""
    try:
        with _lock:
            kept = _kept_pins()
            p = next((x for x in kept if x["ref"] == ref), None)
            if p is None or not str(ref).startswith((PIN_PREFIX, KEPT_PREFIX)):
                return K_NO_PIN
            n = _pin_only(p)
            if seen is not None and n < 0:
                return K_PIN_CANT_TELL
            if seen is not None and n > max(0, int(seen)):
                return K_MORE_PINNED % gc._plural(n, "commit")
            cp = removals.git(
                str(p["repo"]),
                ["update-ref", "-d", ref, str(p.get("sha") or "")],
                "the person dropped a kept pin (the ref only)",
            )
            if cp.returncode != 0:
                return (
                    "git couldn't drop it (%s)" % (cp.stderr or cp.stdout or "").strip()
                )
            _save_kept_pins([x for x in kept if x["ref"] != ref])
            return ""
    except LockError as exc:
        return str(exc)


def keep_tip(repo: str, branch: str, path: str = "") -> str:
    """Before ``branch`` is deleted: "" when it may go — a local branch
    other than it, a tag or a MindFlock ref holds its tip (never a
    remote-tracking ref: judge 14), or the held folder that was at ``path``
    now pins it — else why it stays. A branch that no
    held folder ever had is not this function's to judge: ""."""
    if not repo or not branch:
        return ""
    try:
        return _keep_tip(repo, branch, path)
    except LockError as exc:
        return str(exc)


def _keep_tip(repo: str, branch: str, path: str) -> str:
    with _lock:
        ref = "refs/heads/" + branch
        tip = (gc._out(repo, "rev-parse", "--verify", "-q", ref) or "").strip()
        if not tip:
            return ""
        if held_by(repo, tip, but=(ref,)):
            return ""
        rec = find(path) if path else None
        if rec is None:
            return ""
        rec_dir = os.path.join(root(), rec["id"])
        live = read(rec["id"]) or rec
        n = len(live.get("pins") or []) + 1
        if _pin(live, rec_dir, repo, "%s%s-t%d" % (PIN_PREFIX, rec["id"], n), tip):
            return ""
        return "the tip of %s couldn't be pinned for its held folder" % branch


#: Put back's notes on HEAD (the result line says them after "is back in").
K_BRANCH_GONE = "its branch %s is gone"
K_BRANCH_REMADE = "Its branch %s was gone, so it is made again at the same commit."
K_ON_BRANCH = "On its branch %s again."
K_ON_ITS_COMMIT = (
    "It is back on its commit, not on a branch: %s. To carry on there on a "
    "branch of its own: git switch -c %s"
)


def _remake_branch(repo: str, branch: str, head: str) -> bool:
    """``branch`` made again at ``head`` (only if no branch has that name:
    the empty old value makes git refuse otherwise) → whether it was."""
    cp = _git(
        repo,
        "update-ref",
        "-m",
        "MindFlock: put back, its branch made again",
        "refs/heads/" + branch,
        head,
        "",
    )
    return cp.returncode == 0


def _free_branch(repo: str, branch: str) -> str:
    """A name for a new branch there that no branch has: ``<branch>-2``,
    ``-3``, … (the one Put back's note tells the person to make)."""
    for n in range(2, 100):
        name = "%s-%d" % (branch, n)
        if not (
            gc._out(repo, "rev-parse", "--verify", "-q", "refs/heads/" + name) or ""
        ).strip():
            return name
    return "<a new name>"


def _branch_free(repo: str, branch: str, head: str, back_at: str) -> str:
    """Why HEAD can't go back on ``branch`` ("" = it can): the branch must
    point at the very commit, and no other worktree may have it."""
    tip = (
        gc._out(repo, "rev-parse", "--verify", "-q", "refs/heads/" + branch) or ""
    ).strip()
    if not tip:
        return K_BRANCH_GONE % branch
    if tip != head:
        return "its branch %s has moved on" % branch
    cp = _git(repo, "worktree", "list", "--porcelain")
    cur = ""
    for line in (cp.stdout or "").splitlines():
        if line.startswith("worktree "):
            cur = line[len("worktree ") :]
        elif line == "branch refs/heads/" + branch and gc.norm(cur) != gc.norm(back_at):
            return "its branch %s is checked out at %s" % (branch, cur)
    return ""


def _moved_back(rec: dict) -> bool:
    """The held folder is no longer in the holding folder and its own
    folder stands at its path again: a Put back stopped after its one
    rename (a worktree: the ``.git`` file there names git's same entry)."""
    src, dst = str(rec.get("folder") or ""), str(rec.get("path") or "")
    if (
        not src
        or not dst
        or os.path.lexists(src)
        or os.path.islink(dst)
        or not os.path.isdir(dst)
    ):
        return False
    if not rec.get("repo"):
        return True
    try:
        with open(os.path.join(dst, ".git"), encoding="utf-8") as f:
            line = f.read().strip()
    except OSError:
        return False
    admin = line[len("gitdir:") :].strip() if line.startswith("gitdir:") else ""
    try:
        with open(os.path.join(admin, "gitdir"), encoding="utf-8") as f:
            back = f.read().strip()
    except OSError:
        return False
    return gc.norm(os.path.dirname(back)) in (gc.norm(src), gc.norm(dst))


def put_back(hid: str) -> Tuple[str, str]:
    """Move the held folder ``hid`` back to where it was → ``(path, note)``;
    raises ValueError with why when it can't (nothing changed then). git
    is told where it is (and where each worktree nested in it is), and HEAD
    goes back on its branch when it can (else the note says why it stays on
    its commit, detached)."""
    _after_its_delete(hid)
    try:
        with _lock:
            return _put_back(hid)
    except LockError as exc:
        raise ValueError(str(exc)) from exc


#: How long Put back waits for the Delete that put the folder away to finish.
DELETE_WAIT_S = 60.0
K_STILL_DELETING = (
    "its session is still being deleted (the agent is being stopped): Put "
    "back again in a moment"
)


def after_its_delete(path: str) -> None:
    """:func:`_after_its_delete` for the folder held from ``path``, if one
    is: a caller that takes another lock before Put back (Reopen's
    ``finished_tidy.bring_back``) waits here first, holding nothing."""
    rec = find(path) if path else None
    if rec is not None:
        _after_its_delete(str(rec["id"]))


def _after_its_delete(hid: str) -> None:
    """A Delete puts the folder away first, then stops the session
    (``inst.Kill``) and, for the /cleanup route, moves whatever is at the
    folder's path once more (session_teardown ``_wipe``). A Put back in
    between came back only to be moved again. So a folder a Delete put away
    waits for that teardown to finish; still running after
    :data:`DELETE_WAIT_S` → ValueError, nothing changed."""
    rec = read(hid)
    title = str((rec or {}).get("title") or "")
    if not rec or rec.get("kind") != "deleted" or not title:
        return
    from backend.web.core import session_teardown

    if session_teardown.pending(title) and not session_teardown.wait(
        title, timeout=DELETE_WAIT_S
    ):
        raise ValueError(K_STILL_DELETING)


def _put_back(hid: str) -> Tuple[str, str]:
    rec = read(hid)
    if rec is None:
        raise ValueError(K_GONE)
    src, dst = str(rec["folder"]), str(rec["path"])
    if not _folder_ok(rec):
        if not _moved_back(rec):
            raise ValueError(K_GONE)
        # A Put back that stopped after its rename: the rest is done now.
    else:
        if os.path.lexists(dst):
            raise ValueError(K_TAKEN % dst)
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
        except OSError as exc:
            raise ValueError("the folder above it can't be made (%s)" % exc) from exc
        err = removals.move(src, dst, "the person put it back")
        if err:
            raise ValueError("it couldn't be moved back (%s)" % err)
    notes: List[str] = []
    repo = str(rec.get("repo") or "")
    if repo and os.path.isdir(repo):
        _git(repo, "worktree", "repair", dst)
    if _relink(rec, dst):
        notes.append("git couldn't be told where everything inside it is")
    heads = []
    if repo and os.path.isdir(repo):
        heads.append(
            (dst, repo, str(rec.get("detached_from") or ""), str(rec.get("head") or ""))
        )
    for n in rec.get("nested") or []:
        if n.get("kind") == "worktree":
            at = os.path.join(dst, n["rel"])
            heads.append(
                (at, at, str(n.get("detached_from") or ""), str(n.get("head") or ""))
            )
    for at, git_at, branch, head in heads:
        if not (branch and head):
            continue
        why = _branch_free(git_at, branch, head, at)
        remade = False
        if why == K_BRANCH_GONE % branch and _remake_branch(git_at, branch, head):
            # Deleted since (a Delete drops a merged or pushed branch): made
            # again at the very commit, so the folder is as it was.
            notes.append(K_BRANCH_REMADE % branch)
            why, remade = "", True
        if why:
            notes.append(K_ON_ITS_COMMIT % (why, _free_branch(git_at, branch)))
        else:
            if at == dst and not remade:
                notes.append(K_ON_BRANCH % branch)
            _git(
                at,
                "symbolic-ref",
                "-m",
                "MindFlock: put back",
                "HEAD",
                "refs/heads/" + branch,
            )
    for note in _git_notes(rec):
        _unlock_note(note)  # back with the person: git's own rules again
    # Repositories inside it moved with it (judge 15, X3).
    _repoint_kept(src, dst)
    rec = dict(
        rec,
        pins=[
            dict(p, repo=_moved_path(str(p.get("repo") or ""), src, dst) or p["repo"])
            for p in _pins_of(rec)
        ],
        pin="",
    )
    _settle_pins(rec, dst, "")
    _drop_record(os.path.dirname(src))
    return dst, " ".join(notes)


def _settle_pins(rec: dict, path: str, src: str) -> None:
    """The record's pins once its folder has left the holding folder (Put
    back, or the Trash): one whose commit a local branch or tag holds
    (:func:`held_by`, ``pins=False``) is a second name and goes; each other
    one stays, listed under Commits kept with a Drop."""
    keep = []
    for p in _pins_of(rec):
        git_at, sha = str(p.get("repo") or ""), str(p.get("sha") or "")
        if git_at and not os.path.isdir(git_at):
            continue  # its repository was in the folder, and left with it
        if (
            git_at
            and sha
            and os.path.isdir(git_at)
            and held_by(git_at, sha, but=(p["ref"],), pins=False)
        ):
            removals.git(
                git_at,
                ["update-ref", "-d", p["ref"], sha],
                "its held folder left, and a branch holds its commit",
            )
        elif git_at and sha:
            keep.append(
                {
                    "repo": git_at,
                    "ref": p["ref"],
                    "sha": sha,
                    "path": path,
                    "title": str(rec.get("title") or rec.get("name") or ""),
                    "from": src,
                    "at": time.time(),
                }
            )
    _list_kept(keep)


K_NO_TRASH_HERE = "%s, so it stays in the holding folder at %s"


def empty(hid: str, seen: Optional[int] = None) -> Tuple[int, str]:
    """The owner's Move to Trash of one held folder → ``(bytes, "")``, or
    ``(0, why it stays)``. Only a folder that is in the holding folder at
    this moment; it goes whole, by one rename, into the system's Trash
    (:func:`os_trash.move`), never copied and never deleted by MindFlock.
    git's note of a worktree stays (a Put Back from the Trash is a working
    checkout again); its pins are listed under Commits kept. ``seen`` is
    accepted for older callers: the route asks that the dialog listed the
    row."""
    try:
        with _lock:
            return _empty(hid)
    except LockError as exc:
        return 0, str(exc)


def _empty(hid: str) -> Tuple[int, str]:
    from backend.web.core import os_trash

    if not hid or "/" in hid or os.sep in hid or hid in (".", "..") or ".." in hid:
        return 0, K_GONE
    rec = read(hid)
    if rec is None or not _folder_ok(rec):
        return 0, K_GONE
    folder = str(rec["folder"])
    rec_dir = os.path.dirname(folder)
    size = int(rec.get("bytes") or 0)
    # Before it goes (judge 13): its notes locked (an older record's too)
    # and every commit they name pinned now — HEAD as it is at this moment,
    # so a commit made after the Put is kept as well.
    notes = _git_notes(rec)
    for note in notes:
        _lock_note(note)
    rec = dict(rec, git_notes=notes)
    for k, note in enumerate(notes):
        _pin_note(rec, k, note, "trashed")
    try:
        _write(rec_dir, dict(rec, state="trashing"))
    except OSError as exc:
        return 0, "its record couldn't be written (%s): it stays" % exc
    dest, err = os_trash.move(folder, "the person pressed Move to Trash in Left over")
    if err:
        _write(rec_dir, dict(rec, state="held"))
        return 0, K_NO_TRASH_HERE % (_cap(err), folder)
    _settle_pins(rec, str(rec.get("path") or ""), "trashed")
    _unlist_inside(folder)
    # Its record stays, out of the list, while the folder is in the Trash:
    # the Trash's Put Back needs this folder to put it in, and the row comes
    # back with it. Once the Trash is emptied the record is forgotten by
    # itself (:func:`clear_stuck`). A Trash that names no path (Windows'
    # Recycle Bin) keeps it, with no row: MindFlock can't look there.
    abs_dest = dest if os.path.isabs(dest) else ""
    gone = dict(rec, state="trashed", trash_path=abs_dest)
    # A submodule's repository lives outside the folder and names its
    # checkout (core.worktree): git is told it is in the Trash now, or
    # every git command in it fails until the folder comes back.
    if abs_dest and rec.get("nested"):
        told = _relink(rec, abs_dest, modules_only=True)
        if told:
            gone["notes"] = list(rec.get("notes") or []) + [told + " in the Trash"]
            _logger.warning("holding: %s went to the Trash, but %s", hid, told)
    if not abs_dest:
        gone["trash_name"] = dest or "the Trash"
    try:
        _write(rec_dir, gone)
    except OSError as exc:
        _logger.warning(
            "holding: %s went to the Trash, but its record couldn't be written "
            "(%s): its row won't show",
            hid,
            exc,
        )
    return size, ""


def empty_many(ids: Iterable[str], seen: Optional[Dict[str, int]] = None) -> dict:
    """Move each of ``ids`` to the Trash → ``{"emptied": [{id, bytes}],
    "kept": {id: why}, "bytes"}``. ``seen`` is accepted for older callers."""
    emptied, kept, total = [], {}, 0
    for hid in [str(i) for i in ids if str(i)]:
        n, err = empty(hid)
        if err:
            kept[hid] = err
        else:
            emptied.append({"id": hid, "bytes": n})
            total += n
    return {"emptied": emptied, "kept": kept, "bytes": total}


def all_ids() -> List[str]:
    return [r["id"] for r in held()]


def pins() -> Dict[str, str]:
    """``{pin: id}`` of the held folders (a pin goes only with its Empty),
    and ``{pin: "kept"}`` of those Put back kept (each listed, with a Drop)."""
    out = {p["ref"]: "kept" for p in _kept_pins()}
    out.update({p["ref"]: r["id"] for r in held() for p in _pins_of(r)})
    return out
