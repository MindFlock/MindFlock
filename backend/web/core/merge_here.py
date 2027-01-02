"""Merge into the default branch on this computer (newcomer walk, N1).

A project with no remote can't ship past commit: there is nowhere to push
and no pull request to open (``core.remote_gap``). Its work still has a way
to be finished, the one a person would take by hand: merge the session's
branch into ``main`` in the project's own checkout. This module does that,
the way ``git merge`` would, and says what happened in words:

* a fast-forward when ``main`` has not moved since the session forked, else
  a merge commit ("Merge <branch> into main");
* REFUSED, before anything is touched, when the checkout has uncommitted
  changes in a file the branch also changed (the merge would mix them, or
  stop on them), when the session itself still has uncommitted changes
  (they would be left behind), when a merge or rebase is already under way
  there, or when ``main`` is checked out nowhere on this computer;
* on a conflict the merge is aborted, so the checkout is as it was, and the
  files are named.

Uncommitted changes in OTHER files of the checkout stay where they are:
git itself keeps them through a fast-forward and a clean merge.

After a merge the session's work is in its base, so
``work_open_driver.merged_here`` notes it on its next pass: it counts as
merged for Done, as a pull request merged on the forge would.

    offer(worktree, base)              → {"ok", "base", "checkout", "why"}
    merge(worktree, branch, base)      → {"result", "how", "says", "files", "head"}
    merge_session(title)               → merge(...) + {"base", "branch"}, for
                                         an open session (the route, the run)

Everything is plain ``git`` in a subprocess, blocking, and never raises.
"""

from __future__ import annotations

import os
import re
import subprocess
from typing import Dict, List

from backend import gitutil

__all__ = ["offer", "merge", "merge_session", "checkout_of", "collisions", "SAYS"]

_TIMEOUT_S = 120
#: Never an editor or a prompt: the server has no terminal.
_ENV = {"GIT_EDITOR": "true", "GIT_MERGE_AUTOEDIT": "no", "GIT_TERMINAL_PROMPT": "0"}

#: What a merge says, the same words on the card, the menu and the toast.
SAYS = "Merged into %s on this computer"


def _git(path: str, *args: str, timeout: int = _TIMEOUT_S):
    try:
        return gitutil.git(
            list(args),
            path,
            timeout=timeout,
            env=_ENV,
            stdin=subprocess.DEVNULL,
        )
    except Exception:  # noqa: BLE001
        return None


def _ok(cp) -> bool:
    return cp is not None and not cp.timed_out and not cp.not_run and cp.returncode == 0


def _out(cp) -> str:
    return str(cp.stdout or "").strip() if cp is not None else ""


def _err(cp) -> str:
    if cp is None:
        return "git could not run"
    text = "%s\n%s" % (cp.stderr or "", cp.stdout or "")
    return re.sub(r"\s+", " ", text).strip()[:400]


def _sha(path: str, ref: str) -> str:
    cp = _git(path, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
    return _out(cp) if _ok(cp) else ""


def _is_ancestor(path: str, a: str, b: str) -> bool:
    cp = _git(path, "merge-base", "--is-ancestor", a, b)
    return cp is not None and cp.returncode == 0


def _identity() -> List[str]:
    """The person's ``-c user.name=… -c user.email=…`` for the merge commit,
    or ``[]``: the repo's own git config decides."""
    try:
        from backend.web.core import person as _person

        return list(_person.git_identity_args())
    except Exception:  # noqa: BLE001
        return []


def checkout_of(worktree: str, base: str) -> str:
    """The worktree of this repository that has ``base`` checked out (the
    project's own checkout), or ""."""
    rows = gitutil.worktree_list(worktree, env=_ENV) or []
    want = "refs/heads/" + base
    for r in rows:
        if (
            r.get("branch") == want
            and not r.get("bare")
            and os.path.isdir(str(r.get("path") or ""))
        ):
            return str(r["path"])
    return ""


def _dirty_paths(path: str) -> List[str]:
    """Every path with an uncommitted change (tracked or new), relative."""
    cp = _git(path, "status", "--porcelain", "-z", "--untracked-files=all")
    if not _ok(cp):
        return []
    out: List[str] = []
    parts = str(cp.stdout or "").split("\0")
    i = 0
    while i < len(parts):
        rec = parts[i]
        i += 1
        if len(rec) < 4:
            continue
        out.append(rec[3:])
        if rec[0] in "RC":  # a rename's second path follows
            if i < len(parts) and parts[i]:
                out.append(parts[i])
            i += 1
    return out


def _tracked_dirty(path: str) -> bool:
    cp = _git(path, "status", "--porcelain", "--untracked-files=no")
    return _ok(cp) and bool(_out(cp))


def collisions(checkout: str, base_sha: str, head: str) -> List[str]:
    """The files the checkout has uncommitted changes in that the branch
    also changed since it left ``base``."""
    dirty = set(_dirty_paths(checkout))
    if not dirty:
        return []
    cp = _git(checkout, "diff", "--name-only", "%s...%s" % (base_sha, head))
    changed = set(_out(cp).splitlines()) if _ok(cp) else set()
    return sorted(dirty & changed)


def _busy(checkout: str) -> str:
    """ "a merge" / "a rebase" / "a cherry-pick" under way there, or ""."""
    cp = _git(checkout, "rev-parse", "--git-dir")
    gd = _out(cp) if _ok(cp) else ""
    if gd and not os.path.isabs(gd):
        gd = os.path.join(checkout, gd)
    for name, what in (
        ("MERGE_HEAD", "a merge"),
        ("rebase-merge", "a rebase"),
        ("rebase-apply", "a rebase"),
        ("CHERRY_PICK_HEAD", "a cherry-pick"),
        ("REVERT_HEAD", "a revert"),
    ):
        if gd and os.path.exists(os.path.join(gd, name)):
            return what
    return ""


def offer(worktree: str, base: str) -> Dict[str, object]:
    """Whether "Merge into <base> here" can be pressed for the session at
    ``worktree`` → ``{"ok", "base", "checkout", "why"}``; ``why`` says what
    stops it in a person's words. Reads only."""
    res: Dict[str, object] = {"ok": False, "base": base, "checkout": "", "why": ""}
    if not worktree or not os.path.isdir(worktree) or not base:
        res["why"] = "its folder is gone"
        return res
    head = _sha(worktree, "HEAD")
    base_sha = _sha(worktree, base)
    if not head or not base_sha:
        res["why"] = "%s is not a branch here" % base
        return res
    if _is_ancestor(worktree, head, base_sha):
        res["why"] = "Already in %s" % base
        return res
    checkout = checkout_of(worktree, base)
    res["checkout"] = checkout
    if not checkout:
        res["why"] = "%s is not checked out anywhere on this computer" % base
        return res
    if os.path.realpath(checkout) == os.path.realpath(worktree):
        res["why"] = "it works on %s itself" % base
        return res
    res["ok"] = True
    return res


def merge(worktree: str, branch: str, base: str) -> Dict[str, object]:
    """Merge the session at ``worktree`` (its ``branch``) into ``base`` in
    the project's checkout → ``{"result", "how", "says", "files", "head"}``.

    ``result``: ``merged`` (``how``: ``fast_forward`` | ``merge_commit``),
    ``up_to_date``, ``refused`` (nothing touched; ``says`` why, ``files``
    the colliding ones), ``conflict`` (aborted, the checkout as it was;
    ``files``), ``error`` (git's own words in ``says``)."""
    res: Dict[str, object] = {
        "result": "error",
        "how": "",
        "says": "",
        "files": [],
        "head": "",
    }
    o = offer(worktree, base)
    if not o["ok"]:
        why = str(o["why"])
        res["result"] = "up_to_date" if why.startswith("Already in") else "refused"
        res["says"] = why
        return res
    checkout = str(o["checkout"])
    name = branch or "this session"
    if _tracked_dirty(worktree):
        res["result"] = "refused"
        res["says"] = (
            "%s has uncommitted changes: commit them first, or they stay behind" % name
        )
        return res
    busy = _busy(checkout)
    if busy:
        res["result"] = "refused"
        res["says"] = "%s is under way in %s: finish it first" % (busy, base)
        return res
    head = _sha(worktree, "HEAD")
    base_sha = _sha(checkout, "HEAD")
    hit = collisions(checkout, base_sha, head)
    if hit:
        res["result"] = "refused"
        res["files"] = hit
        res["says"] = "Uncommitted changes in %s touch the same files: %s" % (
            base,
            ", ".join(hit[:5])
            + (" and %d more" % (len(hit) - 5) if len(hit) > 5 else ""),
        )
        return res
    if _is_ancestor(checkout, base_sha, head):
        cp = _git(checkout, "merge", "--ff-only", "--quiet", head)
        how = "fast_forward"
    else:
        msg = "Merge %s into %s" % (name, base)
        cp = _git(
            checkout, *_identity(), "merge", "--no-ff", "--no-edit", "-m", msg, head
        )
        how = "merge_commit"
    if _ok(cp):
        res.update(
            result="merged", how=how, says=SAYS % base, head=_sha(checkout, "HEAD")
        )
        return res
    conflicted = _conflicted(checkout)
    if conflicted:
        _git(checkout, "merge", "--abort")
        res.update(
            result="conflict",
            files=conflicted,
            says="It conflicts with %s in %s: nothing was changed"
            % (
                base,
                ", ".join(conflicted[:5])
                + (" and more" if len(conflicted) > 5 else ""),
            ),
        )
        return res
    if _sha(checkout, "HEAD") != base_sha:  # a hook that failed after moving it
        res.update(
            result="merged", how=how, says=SAYS % base, head=_sha(checkout, "HEAD")
        )
        return res
    res["says"] = _err(cp)
    return res


def _conflicted(path: str) -> List[str]:
    cp = _git(path, "diff", "--name-only", "--diff-filter=U")
    return sorted(set(_out(cp).splitlines())) if _ok(cp) else []


#: A project that has a remote ships through it (push, pull request): a merge
#: here would leave main on this computer ahead of the one everyone shares.
HAS_REMOTE = "%s has a remote: ship it with a pull request"


def merge_session(title: str) -> Dict[str, object]:
    """:func:`merge` for the open session ``title``: its folder, its branch,
    its base → the result plus ``base`` and ``branch``. Only for a project
    with no remote (:data:`HAS_REMOTE`). A merge makes the session's work
    count as merged now (``work_open_driver.merged_here`` looks at once).
    Blocking; never raises."""
    res: Dict[str, object] = {
        "result": "refused",
        "how": "",
        "says": "",
        "files": [],
        "head": "",
        "base": "",
        "branch": "",
    }
    try:
        from backend.web import server as _srv
        from backend.web.core import carry as _carry

        inst = _srv.ENGINE.instances.get(title)
        wt = inst.GetWorktreePath() if inst is not None else ""
        if not wt or not os.path.isdir(wt):
            res["says"] = "its folder is gone"
            return res
        base = str(_srv._session_base_branch(inst) or "")
        branch = str(_srv._current_branch(wt) or "")
        res.update(base=base, branch=branch)
        if _carry.has_remote(wt) is not False:
            res["says"] = HAS_REMOTE % (branch or "this session")
            return res
        res.update(merge(wt, branch, base))
    except Exception as exc:  # noqa: BLE001 — a press is answered, never a 500
        res.update(result="error", says=str(exc)[:300])
        return res
    if res["result"] == "merged":
        from backend.web.core import work_open_driver as _wod

        _wod.merged_here(title)
    return res
