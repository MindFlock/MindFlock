"""MindFlock's own background git runs no hook.

Git runs ``post-index-change`` whenever a command refreshes the index
(``status``, ``diff``, ``add``, ``reset`` ...) and ``reference-transaction``
whenever one moves a ref (``fetch``, ``branch``, ``update-ref`` ...). In a
repository whose ``core.hooksPath`` names a tracked folder (``.githooks``, an
older ``.husky``) those scripts belong to whatever branch is checked out, and
showing a session's state is no reason to run them. MindFlock asks git such
things from many modules, so the switch sits where every git process starts:
:func:`install` wraps :class:`subprocess.Popen` (``subprocess.run`` and
asyncio's subprocesses go through it) and gives those commands
``core.hooksPath`` = the null device through ``GIT_CONFIG_COUNT``. Their argv
stays as written. (Git older than 2.31 doesn't read that variable.)

The commands people install hooks for (:data:`HOOK_CMDS`: ``commit``,
``push``, ``checkout`` ...) keep them, and so does everything an agent or a
person runs in a terminal.
"""

from __future__ import annotations

import os
import subprocess
from typing import Mapping, Optional

#: Commands with hooks people install on purpose.
HOOK_CMDS = frozenset(
    {"commit", "push", "checkout", "switch", "worktree", "clone", "merge", "pull"}
    | {"rebase", "am", "cherry-pick", "revert", "lfs", "hook"}
)
#: Commands that report where the hooks are: they must see the real setting.
_ASKS = frozenset({"config", "rev-parse", "var"})
#: Global options that take a separate value.
_VALUED = frozenset(
    {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"}
    | {"--super-prefix", "--exec-path"}
)


def quiet(argv) -> bool:
    """Whether ``argv`` is a git command whose hooks are nobody's business."""
    if not isinstance(argv, (list, tuple)) or not argv:
        return False
    try:
        words = [os.fsdecode(a) for a in argv]
    except TypeError:
        return False
    if os.path.basename(words[0]).lower() not in ("git", "git.exe"):
        return False
    i = 1
    while i < len(words) and words[i].startswith("-"):
        i += 2 if words[i] in _VALUED else 1
    if i >= len(words):
        return False
    if words[i] == "worktree":  # only ``add`` checks files out
        return words[i + 1 : i + 2] != ["add"]
    return words[i] not in HOOK_CMDS | _ASKS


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


def install() -> None:
    """Wrap :class:`subprocess.Popen` once for this process."""
    start = subprocess.Popen.__init__
    if getattr(start, "_mf_git_quiet", False):
        return

    def __init__(self, args, *rest, **kw):
        # ``env`` is the 10th parameter after ``args``; nobody passes it by place.
        if len(rest) < 10 and not kw.get("shell") and quiet(args):
            kw["env"] = no_hooks_env(kw.get("env"))
        start(self, args, *rest, **kw)

    __init__._mf_git_quiet = True
    subprocess.Popen.__init__ = __init__
