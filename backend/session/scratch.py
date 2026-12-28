"""MindFlock's own scratch files in a work tree, written safely.

MindFlock writes a few files of its own into every work tree
(:data:`backend.workspace_setup.WORKSPACE_ARTIFACTS`: the launcher, the seed
prompt, the first-launch marker …). A tree whose code nobody here vouched for
(someone else's pull request) can commit an entry under one of those names:
a LINK makes a plain write land on its target (``.mindflock_started`` linked
to ``~/.bashrc`` and truncated by the launcher's ``: >``), a FOLDER makes the
write fail. So such an entry is taken away before MindFlock writes
(:func:`clear`), and :func:`write` never writes through a link.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional

_logger = logging.getLogger(__name__)


def _names():
    from backend.workspace_setup import WORKSPACE_ARTIFACTS

    return [a for a in WORKSPACE_ARTIFACTS if a.startswith(".mindflock_")]


def _take_away(path: str, folder_ok: bool) -> None:
    if os.path.islink(path):
        os.unlink(path)
    elif os.path.isdir(path):
        if not folder_ok:
            shutil.rmtree(path)
    elif os.path.lexists(path) and not os.path.isfile(path):
        os.unlink(path)  # a fifo, a socket …


def clear(directory) -> None:
    """Take away every entry under one of MindFlock's scratch names in
    ``directory`` that is not what MindFlock writes there: a link, or a
    folder where a file goes. Best-effort, never raises."""
    if not directory or not os.path.isdir(directory):
        return
    for name in _names():
        folder = name.endswith("/")
        path = os.path.join(str(directory), name.rstrip("/"))
        try:
            _take_away(path, folder)
        except OSError as err:
            _logger.warning("scratch: couldn't clear %s (%s)", path, err)


def open_append(
    path, *, binary: bool = False, encoding: str = "utf-8", perm: int = 0o644
):
    """Open ``path`` (one of MindFlock's files in a tree: a log, a status
    file) for appending, creating it: what stands there and is not a regular
    file (a link, a folder, a fifo) is taken away first, and the open never
    follows a link (``O_NOFOLLOW``), so a link that appears in between makes
    it fail instead of writing to its target. On Windows, which has no
    ``O_NOFOLLOW``, the opened file must be the one the path names
    (same file id as ``lstat``, not a link). The result is a file object,
    text unless ``binary``. Raises ``OSError`` on failure."""
    import stat

    p = str(path)
    _take_away(p, False)
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    flags |= getattr(os, "O_NONBLOCK", 0)  # a fifo can't hang the open
    fd = os.open(p, flags, perm)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError("%s is not a regular file" % p)
        if not getattr(os, "O_NOFOLLOW", 0):
            lst = os.lstat(p)
            if stat.S_ISLNK(lst.st_mode) or (lst.st_ino, lst.st_dev) != (
                st.st_ino,
                st.st_dev,
            ):
                raise OSError("%s changed while it was opened" % p)
        if hasattr(os, "set_blocking"):
            os.set_blocking(fd, True)
        if binary:
            return os.fdopen(fd, "ab")
        return os.fdopen(fd, "a", encoding=encoding, newline="")
    except BaseException:
        os.close(fd)
        raise


def write(path, text: str, mode: Optional[int] = None) -> None:
    """Write ``text`` to ``path`` (one of MindFlock's scratch files): what
    stands there and is not a regular file is replaced, never written
    through; written to a fresh temporary file in the same folder and moved
    into place. Raises on failure."""
    path = Path(path)
    _take_away(str(path), False)
    fd, tmp = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
