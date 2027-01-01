"""General sessions: an agent that is not tied to any repository.

A General session ("Ask or do anything on this computer") runs its agent CLI
in a neutral folder MindFlock owns: ``<config dir>/general/<session>`` (the
config dir is ``~/.mindflock``, or ``$MINDFLOCK_HOME``). There is no git, no
worktree and no branch; the engine runs it IN PLACE (``Instance.InPlace``), so
the no-op :class:`~backend.session.instance._InPlaceWorktree` owns the folder
and Kill / Pause / Resume never delete it.

ONE FOLDER PER SESSION, not one shared scratch folder, because several CLIs
key their conversation by the working folder: ``claude --continue`` (and
``agy --continue``, ``aider --restore-chat-history``…) resume the newest
conversation started in the cwd. In one shared folder every General session's
restart would resume whichever General chat spoke last. A folder per session
also keeps two sessions' downloads and notes apart, and makes "this folder
belongs to that session" a plain path comparison.

The folder outlives its session on purpose (a closed session can be reopened,
and whatever the agent saved there is the person's), and
:func:`SweepGeneralFolders` removes it once it is EMPTY, no session uses it
and it has been left alone for the grace period. THE SWEEP NEVER REMOVES A FOLDER A LIVE
SESSION RUNS IN: every session in the engine's state — running, paused or
still being created — counts as live, whatever its age.
"""

from __future__ import annotations

import os
import re
import time
from typing import Iterable, List, Optional

#: The folder under the config dir that holds every General session's folder.
GENERAL_DIR_NAME = "general"

#: How long an orphaned General folder (no session runs in it) is kept before
#: the sweep removes it: long enough to reopen a closed session and find its
#: files, short enough that a week of one-off questions does not pile up.
DEFAULT_GRACE_SECONDS = 3 * 24 * 3600

_SLUG_RE = re.compile(r"[^A-Za-z0-9._-]+")


def GeneralRoot() -> str:
    """``<config dir>/general`` (not created here)."""
    from backend.config.config import GetConfigDir

    return os.path.join(GetConfigDir(), GENERAL_DIR_NAME)


def FolderSlug(title: str) -> str:
    """One safe path segment for ``title``: letters, digits, ``._-``; never
    empty, never ``.`` / ``..``, at most 60 characters."""
    slug = _SLUG_RE.sub("-", title or "").strip("-.")[:60].strip("-.")
    return slug or "session"


def IsGeneralFolder(path: str, root: Optional[str] = None) -> bool:
    """Whether ``path`` is a session folder directly under the General root."""
    if not path:
        return False
    try:
        base = os.path.realpath(root or GeneralRoot())
    except OSError:
        return False
    real = os.path.realpath(path)
    return os.path.dirname(real) == base and real != base


def NewGeneralFolder(title: str, root: Optional[str] = None) -> str:
    """Create and return a fresh folder for the General session ``title``:
    ``<root>/<slug>``, or ``<slug>-2``, ``-3``… when that name is taken (a
    closed namesake's folder waiting for the sweep is never reused: its files
    are someone else's conversation). Raises ``OSError``."""
    root = root or GeneralRoot()
    os.makedirs(root, mode=0o700, exist_ok=True)
    slug = FolderSlug(title)
    for n in range(1, 1000):
        name = slug if n == 1 else "{}-{}".format(slug, n)
        path = os.path.join(root, name)
        try:
            os.mkdir(path, 0o700)
        except FileExistsError:
            continue
        return path
    raise OSError("no free General folder name for {!r}".format(title))


def _last_touched(path: str) -> float:
    """The newest mtime of ``path`` and its direct entries (a cheap "when was
    this folder last used": the agent writing a file bumps one of them)."""
    newest = 0.0
    try:
        newest = os.lstat(path).st_mtime
        with os.scandir(path) as it:
            for entry in it:
                try:
                    newest = max(newest, entry.stat(follow_symlinks=False).st_mtime)
                except OSError:
                    continue
    except OSError:
        pass
    return newest


def LiveGeneralFolders(paths: Iterable[str]) -> set:
    """The real paths among ``paths`` (every live session's folder)."""
    out = set()
    for p in paths:
        if p:
            try:
                out.add(os.path.realpath(p))
            except (OSError, ValueError):
                continue
    return out


def SweepGeneralFolders(
    live_paths: Iterable[str],
    now: Optional[float] = None,
    grace_seconds: float = DEFAULT_GRACE_SECONDS,
    root: Optional[str] = None,
    dry_run: bool = False,
) -> List[str]:
    """Remove the EMPTY General folders no live session uses and nobody
    touched for ``grace_seconds`` (``rmdir``: one with anything in it is the
    person's, and no git can say what it holds); return the folders removed
    (or, with ``dry_run``, the ones that would be).

    ``live_paths`` are the folders of EVERY session the engine holds, in any
    status (the caller passes them all; a General session's ``Path`` is its
    folder). A folder that is, or lies inside, one of them is kept no matter
    how old it is — that is the guard this function exists to keep. Only
    direct children of ``root`` are considered; symlinks are never followed
    or removed through.
    """
    root = root or GeneralRoot()
    if not os.path.isdir(root):
        return []
    now = time.time() if now is None else now
    live = LiveGeneralFolders(live_paths)
    removed: List[str] = []
    usage = None  # the processes, read once for the sweep (finished_tidy)
    try:
        entries = sorted(os.scandir(root), key=lambda e: e.name)
    except OSError:
        return []
    for entry in entries:
        if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
            continue
        real = os.path.realpath(entry.path)
        if any(lp == real or lp.startswith(real + os.sep) for lp in live):
            continue
        if now - _last_touched(entry.path) < grace_seconds:
            continue
        try:
            if os.listdir(entry.path):
                continue  # what is in it is the person's: never by itself
        except OSError:
            continue
        if not dry_run:
            from backend.web.core import finished_tidy, removals

            why = "an empty General folder no session uses"
            try:
                usage = usage or finished_tidy.usage_now()
            except Exception:  # noqa: BLE001 — can't tell: may_go keeps it
                pass
            ok = finished_tidy.may_go(entry.path, usage, root=root)
            if ok or removals.away(ok, why):
                continue
        removed.append(entry.path)
    return removed


__all__ = [
    "DEFAULT_GRACE_SECONDS",
    "FolderSlug",
    "GENERAL_DIR_NAME",
    "GeneralRoot",
    "IsGeneralFolder",
    "LiveGeneralFolders",
    "NewGeneralFolder",
    "SweepGeneralFolders",
]
