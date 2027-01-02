"""One small git runner shared by the engine, the config layer and the server.

Stdlib + subprocess only, and imports nothing from ``backend`` — ``config/``
and ``session/`` sit below ``web/``, so the timeout-safe runner lives here
rather than on top of ``backend.web.core.proc.run_capped`` (whose semantics it
mirrors: a hung or missing git is a *failed* result, never an exception).

* :func:`git` — ``git [-C cwd] <args>`` → ``CompletedProcess``. A timeout is
  returncode 124 and a git that cannot be launched is 127, the reason in
  ``stderr``; nothing raises unless ``check=True``.
* :func:`git_out` — stripped stdout, or ``""`` on any failure.
* :func:`parse_worktree_list` / :func:`worktree_list` /
  :func:`worktree_for_branch` — ``git worktree list --porcelain``.
* :func:`ref_exists` — does ``ref`` name a commit in ``repo``.
* :func:`untrusted_guard` — the ``-c`` options and env every git MindFlock
  runs in a folder that ARRIVED from elsewhere (the transfer inbox) takes:
  no implicit bare repository (a planted ``HEAD``/``objects``/``refs``/
  ``config`` is not a repository), no fsmonitor, no hooks, and discovery
  never climbs above the inbox. :func:`git` applies it by itself.
* :func:`is_home_or_parent` / :func:`in_home_repo` / :func:`untracked_arg` —
  keep background probes from walking the whole home folder.

Output is read as bytes and decoded UTF-8 with ``replace`` (no newline
translation), so a stray non-UTF-8 byte in a path or commit message never
raises ``UnicodeDecodeError`` out of a probe.
"""

from __future__ import annotations

import os
import signal
import subprocess
from typing import Dict, List, Mapping, Optional, Sequence

from backend import compat

_IS_WINDOWS = os.name == "nt"

__all__ = [
    "TIMEOUT_RC",
    "LAUNCH_RC",
    "GitResult",
    "git",
    "git_out",
    "parse_worktree_list",
    "worktree_list",
    "worktree_for_branch",
    "ref_exists",
    "UNTRUSTED_CONFIG",
    "untrusted_root",
    "untrusted_guard",
    "guarded",
    "is_home_or_parent",
    "in_home_repo",
    "untracked_arg",
]

#: ``-c`` pairs for git in a received folder (see :func:`untrusted_guard`).
#: Command-line config outranks the repository's own ``config``, and
#: ``safe.bareRepository`` is honoured only from protected (command-line,
#: global, system) config — exactly where this puts it.
UNTRUSTED_CONFIG = (
    ("safe.bareRepository", "explicit"),
    ("core.fsmonitor", "false"),
    ("core.hooksPath", os.devnull),
)


def untrusted_root() -> str:
    """``<mindflock home>/inbox`` (real path), or ``""`` when the home can't
    be resolved. Lazy: this module imports nothing from ``backend`` at load."""
    try:
        from backend.config import config as _config

        return os.path.realpath(os.path.join(_config.GetConfigDir(), "inbox"))
    except Exception:  # noqa: BLE001 — no home, no inbox to guard
        return ""


def untrusted_guard(cwd: Optional[str]):
    """``(pre_args, env)`` for a git run in ``cwd``: when ``cwd`` is inside
    the transfer inbox, ``-c`` options (:data:`UNTRUSTED_CONFIG`) to put
    BEFORE the subcommand and ``GIT_CEILING_DIRECTORIES`` = the inbox, so
    a plain-files folder there never discovers a repository above it;
    else ``([], {})``. Never raises."""
    if not cwd:
        return [], {}
    base = untrusted_root()
    if not base:
        return [], {}
    try:
        real = os.path.realpath(cwd)
    except (OSError, ValueError):
        return [], {}
    if real != base and not real.startswith(base + os.sep):
        return [], {}
    pre: List[str] = []
    for key, val in UNTRUSTED_CONFIG:
        pre += ["-c", "%s=%s" % (key, val)]
    return pre, {"GIT_CEILING_DIRECTORIES": base}


def guarded(argv: Sequence[str], env: Optional[Mapping[str, str]] = None):
    """``(argv, env)`` for a ready-made ``["git", …, "-C", cwd, …]`` command:
    unchanged outside the inbox; inside it :func:`untrusted_guard`'s
    options go in front of ``-C`` and its env over ``env`` (``None`` =
    ``os.environ``). For call sites that run ``subprocess`` themselves."""
    argv = list(argv)
    try:
        i = argv.index("-C")
        cwd = argv[i + 1]
    except (ValueError, IndexError):
        return argv, env
    if not argv or argv[0] != "git":
        return argv, env
    pre, extra = untrusted_guard(cwd)
    if not pre:
        return argv, env
    full = dict(os.environ if env is None else env)
    full.update(extra)
    return argv[:i] + pre + argv[i:], full


def is_home_or_parent(path: str) -> bool:
    """Whether ``path`` is the user's home folder or a folder above it, so
    that walking it walks all of home. On macOS such a walk enters
    ``~/Library``, and every child process that does so raises its own
    "would like to access data from other apps" prompt. Compared by file
    identity (symlinks, a case-insensitive disk). Never raises."""
    try:
        st = os.stat(path)
        cur = os.path.realpath(os.path.expanduser("~"))
    except (OSError, ValueError, TypeError):
        return False
    while True:
        try:
            if os.path.samestat(st, os.stat(cur)):
                return True
        except OSError:
            pass
        parent = os.path.dirname(cur)
        if parent == cur:
            return False
        cur = parent


def in_home_repo(path: str) -> bool:
    """Whether the git checkout ``path`` belongs to is rooted at the home
    folder or above it (``~/.git``). Looking for untracked files there reads
    all of home, so background probes look at tracked files only. A linked
    worktree of such a repo has its own root and is not affected. A few
    ``stat`` calls, no git. Never raises."""
    if not path:
        return False
    try:
        cur = os.path.realpath(path)
    except (OSError, ValueError):
        return False
    while not os.path.exists(os.path.join(cur, ".git")):
        parent = os.path.dirname(cur)
        if parent == cur:
            return False
        cur = parent
    return is_home_or_parent(cur)


def untracked_arg(path: str) -> str:
    """``git status``'s ``--untracked-files=all`` for a background probe of
    ``path``, or ``=no`` in a repo rooted at home (:func:`in_home_repo`)."""
    return "--untracked-files=" + ("no" if in_home_repo(path) else "all")


#: Returncode of a git killed at its timeout (coreutils ``timeout``'s code).
TIMEOUT_RC = 124
#: Returncode of a git that could not be launched (missing binary, bad cwd).
LAUNCH_RC = 127


class GitResult(subprocess.CompletedProcess):
    """A ``CompletedProcess`` that also says WHY git produced no real exit:
    ``timed_out`` (killed at the timeout) or ``not_run`` (could not be
    launched), so a caller can keep its own wording for those cases instead
    of guessing from the returncode."""

    timed_out = False
    not_run = False


def _decode(v, text: bool):
    if v is None:
        return "" if text else b""
    if text and isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    return v


def git(
    args: Sequence[str],
    cwd: Optional[str] = None,
    *,
    timeout: float,
    check: bool = False,
    env: Optional[Mapping[str, str]] = None,
    text: bool = True,
    input: Optional[bytes] = None,
    stdin=None,
    stderr=subprocess.PIPE,
    new_session: bool = False,
) -> GitResult:
    """Run ``git -C <cwd> <args>`` (plain ``git <args>`` when ``cwd`` is None).

    ``env`` entries are laid over ``os.environ`` (``None`` inherits it as is).
    ``text`` decodes stdout/stderr to ``str``; ``stderr`` may be
    ``subprocess.DEVNULL``; ``stdin`` defaults to the parent's (pass
    ``subprocess.DEVNULL`` to keep git off a terminal); ``input`` feeds bytes
    on stdin. ``new_session`` starts git in its own process group and, on a
    timeout, kills the whole group (a fetch's ssh, a pull's rebase) instead
    of git alone.

    Never hangs past ``timeout`` and never raises unless ``check`` is true:
    a timeout is returncode :data:`TIMEOUT_RC` and a launch failure
    :data:`LAUNCH_RC`, the reason in ``stderr`` (and ``timed_out`` /
    ``not_run`` set on the :class:`GitResult`). With ``check`` any non-zero
    returncode raises ``subprocess.CalledProcessError``.
    """
    pre, guard_env = untrusted_guard(cwd)
    argv = ["git", *pre, "-C", cwd, *args] if cwd is not None else ["git", *args]
    full_env = None
    if env is not None or guard_env:
        full_env = dict(os.environ)
        full_env.update(env or {})
        full_env.update(guard_env)
    kw: Dict[str, object] = {"stdout": subprocess.PIPE, "stderr": stderr}
    if input is not None:
        kw["input"] = input
    elif stdin is not None:
        kw["stdin"] = stdin
    if full_env is not None:
        kw["env"] = full_env
    timed_out = not_run = False
    try:
        if new_session:
            cp = _run_group(argv, timeout, kw)
        else:
            cp = subprocess.run(argv, timeout=timeout, **kw)
        rc = cp.returncode
        out = _decode(cp.stdout, text)
        err = _decode(getattr(cp, "stderr", None), text)
    except subprocess.TimeoutExpired as exc:
        rc, timed_out = TIMEOUT_RC, True
        out = _decode(exc.output, text)
        note = "timed out after %gs: %s" % (timeout, " ".join(argv))
        err = note if text else note.encode("utf-8")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        # ValueError: an argument with a NUL byte can't be passed to exec.
        rc, not_run = LAUNCH_RC, True
        out = _decode(None, text)
        err = str(exc) if text else str(exc).encode("utf-8")
    res = GitResult(argv, rc, stdout=out, stderr=err)
    res.timed_out, res.not_run = timed_out, not_run
    if check and rc != 0:
        raise subprocess.CalledProcessError(rc, argv, output=out, stderr=err)
    return res


def _run_group(argv, timeout, kw) -> subprocess.CompletedProcess:
    """``subprocess.run`` in a new session whose timeout kills the GROUP."""
    data = kw.pop("input", None)
    if data is not None:
        kw["stdin"] = subprocess.PIPE
    proc = subprocess.Popen(argv, **compat.detached_kwargs(), **kw)
    try:
        out, err = proc.communicate(input=data, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        try:
            compat.kill_group(proc.pid, getattr(signal, "SIGKILL", 9))
        except (OSError, AttributeError):
            proc.kill()
        proc.communicate()
        raise subprocess.TimeoutExpired(argv, timeout) from exc
    return subprocess.CompletedProcess(argv, proc.returncode, out, err)


def git_out(
    args: Sequence[str],
    cwd: Optional[str] = None,
    *,
    timeout: float,
    env: Optional[Mapping[str, str]] = None,
    stdin=None,
) -> str:
    """Stripped stdout of :func:`git`, or ``""`` on a non-zero exit, a
    timeout or a missing git. stderr is discarded."""
    cp = git(
        args,
        cwd,
        timeout=timeout,
        env=env,
        stdin=stdin,
        stderr=subprocess.DEVNULL,
    )
    return cp.stdout.strip() if cp.returncode == 0 else ""


def parse_worktree_list(text: str) -> List[Dict[str, object]]:
    """``git worktree list --porcelain`` → one dict per worktree.

    Each record has ``path`` (the ``worktree`` line), and as present
    ``head`` (sha), ``branch`` (the FULL ref, ``refs/heads/x``) and the flags
    ``bare`` / ``detached`` / ``locked`` / ``prunable`` (``True``, or the
    reason text when git gave one). A record starts at each ``worktree``
    line, so a missing blank separator is tolerated; attribute lines before
    the first ``worktree`` line are ignored.
    """
    out: List[Dict[str, object]] = []
    cur: Optional[Dict[str, object]] = None
    for line in text.splitlines():
        if not line:
            continue
        key, _, value = line.partition(" ")
        if key == "worktree":
            if _IS_WINDOWS and value:
                # Git for Windows prints C:/…; callers compare OS paths.
                value = os.path.normpath(value)
            cur = {"path": value}
            out.append(cur)
        elif cur is None:
            continue
        elif key == "HEAD":
            cur["head"] = value
        elif key == "branch":
            cur["branch"] = value
        elif key in ("bare", "detached", "locked", "prunable"):
            cur[key] = value or True
    return out


def worktree_list(
    repo: str, *, timeout: float = 60, env: Optional[Mapping[str, str]] = None
) -> Optional[List[Dict[str, object]]]:
    """:func:`parse_worktree_list` of ``repo``'s worktrees, or ``None`` when
    git could not answer (not a repo, timeout, git missing) — never an empty
    list for a failure."""
    cp = git(
        ["worktree", "list", "--porcelain"],
        repo,
        timeout=timeout,
        env=env,
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if cp.returncode != 0:
        return None
    return parse_worktree_list(cp.stdout)


def worktree_for_branch(
    repo: str, branch: str, *, timeout: float = 60, env=None
) -> str:
    """Path of the worktree of ``repo`` that has local ``branch`` checked
    out, or ``""`` (none, or git could not answer)."""
    ref = "refs/heads/" + branch
    for wt in worktree_list(repo, timeout=timeout, env=env) or ():
        if wt.get("branch") == ref:
            return str(wt["path"])
    return ""


def ref_exists(repo: str, ref: str, *, timeout: float = 30, env=None) -> bool:
    """Whether ``ref`` resolves to a commit in ``repo``
    (``git rev-parse --verify --quiet <ref>^{commit}``). A ref that starts
    with ``-`` is never looked up (it would parse as an option)."""
    if not ref or ref.startswith("-"):
        return False
    cp = git(
        ["rev-parse", "--verify", "--quiet", ref + "^{commit}"],
        repo,
        timeout=timeout,
        env=env,
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return cp.returncode == 0
