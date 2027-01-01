"""Git probes the MCP server runs locally, in the folders the
``/api/instances`` rows report (the server and the agents share a machine).
All read only but :func:`merge_branch`, which ``kill_session(mode="tidy",
merge=true)`` runs in the CALLER's own folder (what its agent would type).

Every helper returns ``None`` when the folder cannot be inspected (missing,
not a repo, git absent, timeout) so callers can tell "clean/none" from
"don't know" — the delete guard treats "don't know" as "refuse unless forced".
"""

from __future__ import annotations

import os
import subprocess
from typing import Callable, List, Optional
from backend import gitutil as _gitutil

__all__ = [
    "git",
    "head_sha",
    "is_dirty",
    "canonical_repo_root",
    "branch_exists",
    "commits_between",
    "default_branch",
    "branch_ref",
    "fetch_branch",
    "set_runner",
    "status_lines",
    "merge_branch",
]

_GIT_TIMEOUT_S = 20
#: The best-effort ``git fetch`` before a separate spawn never waits longer.
_FETCH_TIMEOUT_S = 10

#: subprocess.run stand-in (tests swap it to count or fail calls).
_RUN: Callable[..., subprocess.CompletedProcess] = subprocess.run


def set_runner(run: Optional[Callable[..., subprocess.CompletedProcess]]) -> None:
    """Swap the subprocess runner (``None`` restores :func:`subprocess.run`)."""
    global _RUN
    _RUN = run or subprocess.run


def git(folder: str, *args: str) -> Optional[str]:
    """``git -C folder <args>`` stdout (stripped), or None on any failure."""
    if not folder or not os.path.isdir(folder):
        return None
    try:
        cp = _RUN(
            _gitutil.pin_argv(["git", "-C", folder, *args]),
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if cp.returncode != 0:
        return None
    return (cp.stdout or "").strip()


def head_sha(folder: str) -> Optional[str]:
    """Full sha of ``HEAD`` in ``folder`` (None when not inspectable)."""
    out = git(folder, "rev-parse", "--verify", "HEAD")
    return out or None


def is_dirty(folder: str) -> Optional[bool]:
    """True when the worktree has uncommitted changes (staged, unstaged or
    untracked-but-not-ignored); None when not inspectable."""
    out = git(folder, "status", "--porcelain")
    if out is None:
        return None
    return bool(out)


def canonical_repo_root(folder: str) -> Optional[str]:
    """The main checkout a (possibly linked) worktree belongs to: the parent
    of ``--git-common-dir``. For a plain checkout that is the checkout itself.
    None when ``folder`` is not in a git repo or the repo is bare/odd."""
    common = git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if not common:
        return None
    common = os.path.normpath(common)
    if os.path.basename(common) != ".git":
        return None  # bare repo / separate git dir: no checkout to point at
    return os.path.dirname(common)


def branch_exists(folder: str, branch: str) -> Optional[bool]:
    """Whether local branch ``branch`` exists in ``folder``'s repository; None
    when that can't be told (not a repo, git absent, odd name)."""
    if not folder or not os.path.isdir(folder) or not branch or branch.startswith("-"):
        return None
    try:
        cp = _RUN(
            [
                "git",
                "-C",
                folder,
                "show-ref",
                "--verify",
                "--quiet",
                "refs/heads/" + branch,
            ],
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if cp.returncode == 0:
        return True
    if cp.returncode == 1:
        return False
    return None


def commits_between(
    folder: str, base: str, tip: str = "HEAD", limit: int = 20
) -> Optional[List[str]]:
    """``git log --oneline base..tip`` in ``folder`` (newest first, at most
    ``limit`` lines); None when it can't be computed (e.g. ``base`` unknown to
    this repository)."""
    out = git(
        folder,
        "log",
        "--oneline",
        "--no-decorate",
        "-n",
        str(int(limit)),
        "%s..%s" % (base, tip),
        "--",
    )
    if out is None:
        return None
    return [line for line in out.splitlines() if line.strip()]


def _ref_exists(folder: str, ref: str) -> bool:
    return (
        git(folder, "rev-parse", "--verify", "--quiet", ref + "^{commit}") is not None
    )


def default_branch(folder: str) -> Optional[str]:
    """The repository's default branch: what ``refs/remotes/origin/HEAD``
    points at, else ``main`` or ``master`` when that branch exists (locally,
    or as ``origin/<name>``). None when none can be found. Mirrors
    ``backend.web.core.landing.default_branch`` minus its last resort (the
    checked-out branch, which is exactly what a separate spawn must avoid)."""
    ref = git(folder, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if ref:
        name = ref.split("/", 1)[1] if ref.startswith("origin/") else ref
        if name and not name.startswith("-"):
            return name
    for name in ("main", "master"):
        if _ref_exists(folder, "refs/heads/" + name) or _ref_exists(
            folder, "refs/remotes/origin/" + name
        ):
            return name
    return None


def branch_ref(folder: str, branch: str) -> Optional[str]:
    """``origin/<branch>`` when that remote-tracking ref exists, else the local
    ``<branch>`` when it exists; None when neither does."""
    if not branch or branch.startswith("-"):
        return None
    if _ref_exists(folder, "refs/remotes/origin/" + branch):
        return "origin/" + branch
    if _ref_exists(folder, "refs/heads/" + branch):
        return branch
    return None


def fetch_branch(folder: str, branch: str, timeout: float = _FETCH_TIMEOUT_S) -> bool:
    """Best-effort ``git fetch origin <branch>`` (bounded, never prompts for
    credentials). True when it succeeded; every failure — no ``origin``, no
    network, a timeout — is False and otherwise ignored."""
    if not folder or not os.path.isdir(folder) or not branch or branch.startswith("-"):
        return False
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    try:
        cp = _RUN(
            _gitutil.pin_argv(
                ["git", "-C", folder, "fetch", "--quiet", "--no-tags", "origin", branch]
            ),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=_gitutil.safe_env(env),
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return cp.returncode == 0


def status_lines(folder: str, limit: int = 8) -> Optional[List[str]]:
    """``git status --porcelain`` lines (``?? notes.log``, `` M a.py``), at
    most ``limit``; None when not inspectable."""
    out = git(folder, "status", "--porcelain", "--untracked-files=normal")
    if out is None:
        return None
    return [line for line in out.splitlines() if line.strip()][:limit]


def merge_branch(folder: str, branch: str) -> Optional[str]:
    """Merge ``branch`` into ``folder``'s checked-out branch (``git merge
    --no-edit``). None when merged; else why not, in words — a conflict is
    aborted first, so the folder is left as it was."""
    if not folder or not os.path.isdir(folder):
        return "your folder is not here"
    if is_dirty(folder):
        return "your folder has uncommitted changes: commit them first"
    # The one rule (judge 18, A2-1): the folder as it is, kept before the
    # merge writes the branch's files (an ignored file in their way too).
    try:
        from backend.web.core import holding
    except Exception as err:  # noqa: BLE001 — no keep, no merge
        return (
            "your folder couldn't be kept before the merge (%s): nothing changed" % err
        )
    target = (
        git(folder, "rev-parse", "--verify", "--quiet", branch + "^{commit}") or ""
    ).strip()
    if not target:
        return "there is no branch %s to merge: nothing changed" % branch
    kept = holding.keep_rewrite(folder, "merge", os.path.basename(folder), [target])
    if kept["why"]:
        return (
            "your folder couldn't be kept before the merge (%s): nothing changed"
            % kept["why"]
        )
    try:
        cp = _RUN(
            # Exactly the commit kept against (judge 19, B4): a commit made
            # on the branch meanwhile is not merged unkept.
            [
                "git",
                "-C",
                folder,
                "merge",
                "--no-edit",
                "--quiet",
                "-m",
                "Merge branch '%s'" % branch,
                target,
            ],
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_S * 3,
        )
    except (OSError, subprocess.SubprocessError) as err:
        return "git merge did not run: %s" % err
    if cp.returncode == 0:
        return None
    clash = git(folder, "diff", "--name-only", "--diff-filter=U") or ""
    git(folder, "merge", "--abort")
    # Left as it was only once the tree is what the keep holds.
    newer: dict = {}
    _put, still = holding.put_back_kept(folder, str(kept["ref"]), [target], newer)
    after = (
        "; the merge was aborted, but %s %s not as before (the copies from "
        "before are kept under Commits kept, %s)"
        % (", ".join(still[:5]), "is" if len(still) == 1 else "are", kept["ref"])
        if still
        else ""
    )
    saved = holding.newer_words(newer, "merge")
    if saved:
        after += "; " + saved
    if clash:
        return "merge conflict in %s: merge it by hand%s" % (
            ", ".join(clash.split()),
            after,
        )
    return "git merge failed: %s%s" % (
        (cp.stderr or cp.stdout or "").strip()[:300],
        after,
    )
