"""Delete keeps a branch whose commits are nowhere else (judge 10 daily 5).

SPEC's command table: Delete "removes the session and its copy of the
project. The branch stays unless you tick it". A Delete used to remove the
branch whatever it held, so a commit that was never merged or pushed was
lost without a word. Now:

* :func:`at_risk` counts the commits a session's branch would take with it:
  the ones on no other branch, remote branch or tag (``git rev-list B --not
  <every other ref>``), and none when a base branch already has its content
  (a squash or rebase merge: core.worktree_gc ``merged_into``).
* The teardown (core.session_teardown) asks it right before the branch would
  go, and keeps such a branch unless the Delete carried the explicit word
  (``delete_branch``). So the server is safe by default, whatever asked for
  the Delete (the web, the phone, the CLI, an agent).
* ``GET /api/instances/delete-check?titles=a,b`` (routes/delete_check) lets a
  confirm say the number before the press, and offer the tick.

A branch MindFlock never made (a session started on an existing branch) and
a session working in place never lose their branch anyway: no risk is
reported for them. When git cannot tell, the branch is kept (``None``
commits with ``unsure``): a kept branch costs a ``git branch -D``; a lost one
costs the work.
"""

from __future__ import annotations

import os
import subprocess
from typing import Any, Optional
from backend import gitutil as _gitutil

#: Each git call's limit. A teardown waits for it; a confirm too.
GIT_TIMEOUT = 15.0


def _git(repo: str, *args: str) -> Optional[str]:
    try:
        cp = subprocess.run(
            _gitutil.pin_argv(["git", "-C", repo, *args]),
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return cp.stdout if cp.returncode == 0 else None


def only_here(repo: str, branch: str, base_hint: str = "") -> Optional[int]:
    """How many commits on ``branch`` (in ``repo``) are on no other branch,
    remote branch or tag: 0 also when a base branch has its content already.
    None when git cannot tell (no such branch, a broken repository)."""
    if not repo or not branch or branch.startswith("-") or not os.path.isdir(repo):
        return None
    ref = "refs/heads/" + branch
    if _git(repo, "rev-parse", "--verify", "--quiet", ref + "^{commit}") is None:
        return None
    out = _git(
        repo,
        "rev-list",
        "--count",
        ref,
        "--not",
        "--exclude=" + branch,
        "--branches",
        "--remotes",
        "--tags",
    )
    try:
        n = int((out or "").strip())
    except ValueError:
        return None
    if n <= 0:
        return 0
    try:
        from backend.web.core import worktree_gc as _gc

        bases = [b for b in _gc.base_refs(repo, base_hint) if b != ref]
        if bases and _gc.merged_into(repo, ref, bases):
            return 0
    except Exception:  # noqa: BLE001 — unsure keeps: the count stands
        pass
    return n


def _worktree(inst: Any) -> Any:
    try:
        return inst.GetGitWorktree()
    except Exception:  # noqa: BLE001
        return getattr(inst, "_git_worktree", None)


def at_risk(inst: Any) -> Optional[dict]:
    """What a Delete of ``inst`` would lose with its branch: ``{"branch",
    "commits"}`` (``commits`` None and ``unsure`` True when git cannot
    tell), or None when the branch would not go (in place, a branch it did
    not make) or holds nothing that is not somewhere else."""
    if inst is None or getattr(inst, "InPlace", False):
        return None
    wt = _worktree(inst)
    if wt is None or getattr(wt, "isExistingBranch", False):
        return None
    branch = str(getattr(wt, "branchName", "") or getattr(inst, "Branch", "") or "")
    repo = str(getattr(wt, "repoPath", "") or "")
    if not branch or not repo:
        return None
    if not os.path.isdir(repo):
        return None
    hint = str(getattr(inst, "BaseBranch", "") or "")
    n = only_here(repo, branch, hint)
    loose = loose_here(inst, repo, branch)
    if n is None:
        # The branch is not there (already gone): nothing to keep.
        if _git(repo, "rev-parse", "--verify", "--quiet", "refs/heads/" + branch):
            return {"branch": branch, "commits": None, "unsure": True}
        n = 0
    if n == 0 and not loose:
        return None
    out: dict = {"branch": branch, "commits": n + loose}
    if loose:
        # Commits made off the branch in its folder: a Delete names each
        # (branch-loose-1a2b3c4), with the tick or without (judge 12).
        out.update(branch_commits=n, loose=loose)
    return out


def loose_here(inst: Any, repo: str, branch: str) -> int:
    """How many commits the session's folder made off its branch that no
    branch has (finished_tidy.loose_commits): a Delete keeps each under its
    own name, so the confirm's count says them. 0 when unknown."""
    wt = _worktree(inst)
    path = str(getattr(wt, "worktreePath", "") or getattr(inst, "Path", "") or "")
    if not path or not os.path.isdir(path):
        return 0
    try:
        from backend.web.core import finished_tidy as _tidy

        return len(_tidy.loose_commits(path, repo, branch) or [])
    except Exception:  # noqa: BLE001
        return 0


def holds_branch(risk: Optional[dict]) -> bool:
    """Whether :func:`at_risk`'s answer says the branch itself holds work
    (or can't tell): only then does a Delete without the tick keep it."""
    if not risk:
        return False
    n = risk.get("branch_commits", risk.get("commits"))
    return n is None or bool(n) or bool(risk.get("unsure"))


def keep_on_kill(inst: Any) -> None:
    """Make ``inst``'s ``Kill`` leave its branch (the worktree still goes)."""
    wt = _worktree(inst)
    if wt is not None:
        wt.keepBranch = True


def commits_text(n: Optional[int]) -> str:
    """ "2 commits are nowhere else" — the confirm's words for the tick."""
    if n is None:
        return "its commits may be nowhere else"
    return "%d commit%s %s nowhere else" % (
        n,
        "" if n == 1 else "s",
        "is" if n == 1 else "are",
    )
