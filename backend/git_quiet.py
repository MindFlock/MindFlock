"""MindFlock's own background git runs no hook.

Git runs ``post-index-change`` whenever a command refreshes the index
(``status``, ``diff``, ``add``, ``reset`` …) and ``reference-transaction``
whenever one moves a ref (``fetch``, ``branch``, ``update-ref`` …). In a
repository whose ``core.hooksPath`` names a tracked folder (``.githooks``, an
older ``.husky``) those scripts are the checked-out branch's own, so merely
showing the state of someone else's pull request ran its code. MindFlock asks
git such things from many modules, so the switch sits where every git process
starts: :func:`install` wraps :class:`subprocess.Popen` (``subprocess.run`` and
asyncio's subprocesses go through it) and gives those commands
``core.hooksPath`` = the null device through ``GIT_CONFIG_COUNT``. Their argv
stays as written.

The commands a person's own hooks are for (:data:`HOOK_CMDS`: ``commit``,
``push``, ``checkout`` …) keep them in the person's own work. Run in someone
else's tree, or bringing one in (``merge <their branch>``), they get the same
setting (:func:`foreign`); a shell script or a terminal, which this wrapper
can't read, gets it from :data:`SHELL_PREFIX` or its caller
(:func:`backend.providers.tree_guard.no_hooks_args`).
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
from typing import Mapping, Optional

from backend import gitutil as _gitutil

#: Commands with hooks people install on purpose.
HOOK_CMDS = frozenset(
    {"commit", "push", "checkout", "switch", "worktree", "clone", "merge", "pull"}
    | {"rebase", "am", "cherry-pick", "revert", "lfs", "hook"}
)
#: Those that put another commit's files in the folder: its hooks run next.
_BRINGS = frozenset(
    {"checkout", "switch", "worktree", "merge", "rebase", "cherry-pick", "revert"}
)
#: Commands that report where the hooks are: they must see the real setting.
_ASKS = frozenset({"config", "rev-parse", "var"})
#: Global options that take a separate value.
_VALUED = frozenset(
    {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"}
    | {"--super-prefix", "--exec-path"}
)

#: ``sh`` text that switches git's hooks off for everything started after it.
SHELL_PREFIX = (
    "_mf=${GIT_CONFIG_COUNT:-0}; export GIT_CONFIG_COUNT=$((_mf+1)) "
    '"GIT_CONFIG_KEY_$_mf=core.hooksPath" "GIT_CONFIG_VALUE_$_mf=%s"; '
    % shlex.quote(os.devnull)
)


def engine_only(err: BaseException) -> bool:
    """Whether importing the trust marks failed because this install has no
    web layer (nothing marks trees there). Anything else it can fail with, a
    damaged install included, is "can't tell"."""
    return isinstance(err, ModuleNotFoundError) and err.name in (
        "backend.web",
        "backend.web.core",
        "backend.web.core.setup_trust",
    )


def no_hooks_env(env: Optional[Mapping[str, str]] = None) -> dict:
    """A copy of ``env`` (None: this process's) with git's hooks off, after
    whatever settings it already carries (the last one wins)."""
    out = dict(os.environ if env is None else env)
    try:
        n = max(0, int(out.get("GIT_CONFIG_COUNT") or 0))
    except (TypeError, ValueError):
        n = 0
    out["GIT_CONFIG_KEY_%d" % n] = "core.hooksPath"
    out["GIT_CONFIG_VALUE_%d" % n] = os.devnull
    out["GIT_CONFIG_COUNT"] = str(n + 1)
    return out


def _parse(argv) -> tuple:
    """``(program, subcommand, its arguments, the -C folders)`` of a git or
    ``gh`` command line; ``("", "", [], [])`` for anything else."""
    none = ("", "", [], [])
    if not isinstance(argv, (list, tuple)) or not argv:
        return none
    try:
        words = [os.fsdecode(a) for a in argv]
    except TypeError:
        return none
    prog = os.path.basename(words[0]).lower()
    prog = prog[:-4] if prog.endswith(".exe") else prog
    if prog not in ("git", "gh"):
        return none
    i, dirs = 1, []
    while i < len(words) and words[i].startswith("-"):
        if words[i] == "-C" and i + 1 < len(words):
            dirs.append(words[i + 1])
        i += 2 if words[i] in _VALUED else 1
    return prog, (words[i] if i < len(words) else ""), words[i + 1 :], dirs


def quiet(argv) -> bool:
    """Whether ``argv`` is a git command (or ``gh``, which runs git itself)
    whose hooks are nobody's business."""
    prog, cmd, args, _dirs = _parse(argv)
    if prog == "gh":
        return True
    if cmd == "worktree":  # only ``add`` checks files out
        return args[:1] != ["add"]
    return bool(cmd) and cmd not in HOOK_CMDS and cmd not in _ASKS


def _incoming(folder: str, cmd: str, args: list) -> list:
    """The revisions ``cmd args`` would put in ``folder``: every argument that
    may name one (an option's ``=value``, both ends of a range, ``-`` for the
    branch before, a branch only a remote has, the upstream when none is
    named). Words that name none are for the caller to skip."""
    out = []
    for arg in args:
        if arg.startswith("-") and arg != "-":
            arg = arg.partition("=")[2]
        for end in re.split(r"\.{2,3}", arg):
            if end == "-":
                end = "@{-1}"
            if not end or end.startswith("-"):
                continue
            out.append(end)
            if cmd in ("checkout", "switch", "worktree"):
                cp = subprocess.run(
                    _gitutil.pin_argv(
                        ["git", "-C", folder, "for-each-ref", "--format=%(refname)"]
                        + ["refs/remotes/*/" + end]
                    ),
                    env=_gitutil.safe_env(),
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                out += cp.stdout.split()
    if cmd in ("merge", "rebase"):
        out.append("@{upstream}")
    return out


def foreign(argv, cwd=None) -> bool:
    """Whether ``argv`` is one of :data:`HOOK_CMDS` run where its hooks could
    be someone else's scripts: in a folder nobody here vouched for, or
    bringing such a commit into one. Can't tell = yes."""
    _prog, cmd, args, dirs = _parse(argv)
    if cmd not in HOOK_CMDS or cmd == "clone":
        return False
    if cmd in ("pull", "am"):
        return True  # what it brings is not known before it ran
    try:
        from backend.web.core import setup_trust as _trust

        if _trust.editing():
            return True  # the record is this thread's to change: no look at it
    except Exception as err:  # noqa: BLE001
        return not engine_only(err)
    try:
        from backend.providers import tree_guard as _tg

        folder = os.path.join(os.fsdecode(cwd or os.getcwd()), *dirs)
        if _tg.untrusted_at(folder, fresh=True)[0]:
            return True
        if cmd not in _BRINGS:
            return False
        return any(
            _tg.is_commit(folder, rev)
            and _tg.untrusted(workdir=folder, rev=rev, fresh=True)
            for rev in _incoming(folder, cmd, args)
        )
    except Exception:  # noqa: BLE001
        return True


def install() -> None:
    """Wrap :class:`subprocess.Popen` once for this process."""
    start = subprocess.Popen.__init__
    if getattr(start, "_mf_git_quiet", False):
        return

    def __init__(self, args, *rest, **kw):
        # ``env`` is the 10th parameter after ``args``; nobody passes it by place.
        if (
            len(rest) < 10
            and not kw.get("shell")
            and (quiet(args) or foreign(args, kw.get("cwd")))
        ):
            kw["env"] = no_hooks_env(kw.get("env"))
        start(self, args, *rest, **kw)

    __init__._mf_git_quiet = True
    subprocess.Popen.__init__ = __init__
