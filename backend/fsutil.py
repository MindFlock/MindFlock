"""Small file-store helpers: atomic writes and forgiving JSON reads.

Stdlib only and imports nothing from ``backend``, so every layer (config,
session, providers, web, ticket_ingestion) can use it without an import cycle.
``backend/mcp`` is a standalone stdlib-only server and keeps its own copies.

Writes go to a temp file in the target's directory, are fsynced, then
``os.replace``d over the target: a reader (or a crash) sees the old file or
the new one, never a truncated one. The temp file is removed on any error.

:func:`stat_sig` is the one signature a read cache keys a file on: it never
matches while the file could still be rewritten without its stat changing.
"""

from __future__ import annotations

import itertools
import json
import os
import tempfile
import time
from typing import Any, Optional, Tuple, Union

PathLike = Union[str, "os.PathLike[str]"]


def atomic_write_bytes(
    path: PathLike,
    data: bytes,
    *,
    mode: Optional[int] = None,
    prefix: Optional[str] = None,
    suffix: str = ".tmp",
) -> None:
    """Atomically replace ``path`` with ``data``; creates the parent dir.

    The new file is mode 0600 (``mkstemp``'s) unless ``mode`` is given, which
    is applied exactly (not umask-masked) before any data is written.
    ``prefix`` defaults to ``.<basename>.``. Raises on failure.
    """
    path = os.fspath(path)
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    if prefix is None:
        prefix = "." + os.path.basename(path) + "."
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=prefix, suffix=suffix)
    try:
        if mode is not None:
            os.chmod(tmp, mode)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    sweep_stale_temps(directory, prefix, suffix, keep=path)


#: A temp file a killed save left goes after this long (a live save takes
#: milliseconds; a clock that jumped back keeps everything "in the future").
STALE_TEMP_S = 86400.0
#: Each (folder, prefix) is swept at most this often per process.
SWEEP_EVERY_S = 3600.0
_swept: dict = {}
#: Characters of mkstemp's random part.
_RAND = set("abcdefghijklmnopqrstuvwxyz0123456789_")


def sweep_stale_temps(
    directory: PathLike,
    prefix: str,
    suffix: str,
    *,
    keep: Optional[PathLike] = None,
    now: Optional[float] = None,
    force: bool = False,
) -> list:
    """Remove the temp files a killed save of this store left in
    ``directory``: names of exactly ``prefix`` + mkstemp's 8 random
    characters + ``suffix``, plain files (never a link or a folder), owned by
    this user, older than :data:`STALE_TEMP_S` and not in the future; never
    ``keep`` (the target). Nothing when ``suffix`` is empty (a name could
    then be the store itself) or under ``MINDFLOCK_TEMP_SWEEP=0``. At most
    every :data:`SWEEP_EVERY_S` per folder and prefix unless ``force``.
    → the paths removed. Never raises."""
    import time

    removed: list = []
    try:
        if not prefix or not suffix:
            return removed
        if os.environ.get("MINDFLOCK_TEMP_SWEEP", "").strip().lower() in (
            "0",
            "off",
            "false",
        ):
            return removed
        directory = os.fspath(directory)
        now = time.time() if now is None else now
        key = (os.path.realpath(directory), prefix, suffix)
        if not force and now - _swept.get(key, 0.0) < SWEEP_EVERY_S:
            return removed
        _swept[key] = now
        target = os.path.realpath(os.fspath(keep)) if keep else ""
        uid = os.getuid() if hasattr(os, "getuid") else None
        size = len(prefix) + 8 + len(suffix)
        for name in os.listdir(directory):
            if (
                len(name) != size
                or not name.startswith(prefix)
                or not name.endswith(suffix)
            ):
                continue
            if not set(name[len(prefix) : len(prefix) + 8]) <= _RAND:
                continue
            full = os.path.join(directory, name)
            if target and os.path.realpath(full) == target:
                continue
            try:
                st = os.lstat(full)
            except OSError:
                continue
            import stat as _stat

            if not _stat.S_ISREG(st.st_mode) or (uid is not None and st.st_uid != uid):
                continue
            age = now - st.st_mtime
            if age < STALE_TEMP_S or st.st_mtime > now + 60:
                continue
            try:
                os.unlink(full)
                removed.append(full)
            except OSError:
                continue
    except Exception:  # noqa: BLE001 — a save never fails on its sweep
        return removed
    return removed


def atomic_write_text(
    path: PathLike,
    text: str,
    *,
    mode: Optional[int] = None,
    prefix: Optional[str] = None,
    suffix: str = ".tmp",
    encoding: str = "utf-8",
) -> None:
    """:func:`atomic_write_bytes` for text (no newline translation)."""
    atomic_write_bytes(
        path, text.encode(encoding), mode=mode, prefix=prefix, suffix=suffix
    )


def atomic_write_json(
    path: PathLike,
    obj: Any,
    *,
    indent: Optional[int] = 2,
    mode: Optional[int] = None,
    newline: bool = True,
    prefix: Optional[str] = None,
    suffix: str = ".tmp",
    **dumps_kwargs: Any,
) -> None:
    """Atomically write ``obj`` as JSON (UTF-8, ``ensure_ascii=False`` unless
    overridden, plus a trailing newline unless ``newline=False``). Extra
    keyword arguments go to :func:`json.dumps` (e.g. ``sort_keys=True``)."""
    dumps_kwargs.setdefault("ensure_ascii", False)
    text = json.dumps(obj, indent=indent, **dumps_kwargs)
    if newline:
        text += "\n"
    atomic_write_text(path, text, mode=mode, prefix=prefix, suffix=suffix)


def read_json(
    path: PathLike,
    default: Any = None,
    *,
    expect: Optional[Union[type, Tuple[type, ...]]] = None,
) -> Any:
    """The parsed JSON at ``path``, or ``default`` when the file is missing,
    unreadable (``OSError``) or not valid JSON (``ValueError``). With
    ``expect``, a document that is not an instance of it also reads as
    ``default``."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return default
    if expect is not None and not isinstance(data, expect):
        return default
    return data


#: How long after its mtime a file can still be rewritten with the same
#: mtime: the filesystem's timestamp grain, with room to spare. Linux stamps
#: files from a coarse clock (a tick of 1 to 10 ms) and APFS or NTFS far
#: finer; a filesystem that keeps whole seconds (HFS+, FAT's two) needs
#: seconds. An mtime on a whole second is read as the coarse kind.
SETTLE_FINE_S = 0.1
SETTLE_WHOLE_S = 3.0
#: The largest file :func:`stat_sig` reads to tell an unsettled file's bytes.
SIG_HASH_MAX_BYTES = 4 << 20

_UNSETTLED = itertools.count(1)
#: ``(path, mtime_ns, size, inode) -> [digest, checked]``: the hash each file
#: had while it was new, so it keeps that signature once it settles (checked
#: once more then) instead of changing it with nothing changed.
_SEEN_NEW: dict = {}
_SEEN_NEW_MAX = 2048


def stat_sig(
    st: os.stat_result, path: Optional[PathLike] = None
) -> Tuple[int, int, int, Union[int, str]]:
    """``(mtime_ns, size, inode, unsettled)``: what a read cache compares to
    tell whether a file changed since it read it.

    Two writes inside one timestamp tick that keep the size (a store
    rewritten, a file edited in place) leave mtime, size and, for an edit in
    place, the inode the same, so a cache keyed on them alone keeps the
    older contents until the next write, for good if there is none. git has
    the same gap and its "racy git" rule closes it: an entry too new to tell
    apart is read again. Here, while the file is that new (see
    :data:`SETTLE_FINE_S`), ``unsettled`` is a hash of its bytes when
    ``path`` is given (a regular file up to :data:`SIG_HASH_MAX_BYTES`), so
    only the same bytes match and a hot cache is not rebuilt on every call
    for a file that did not change; else a number no other call returns, so
    nothing matches. After that it is 0, or, for a file hashed while new, the
    same hash once its bytes are checked one last time (a read cache then
    keeps what it read instead of reading it again as it settles). An mtime
    in the future counts as new.

    Take it BEFORE reading the file: a signature taken after the read can
    pair an older read with a newer file. And give no ``path`` for one taken
    after this process wrote the file: the bytes then may be another
    writer's, not the ones it keeps."""
    ino = getattr(st, "st_ino", 0) or 0
    key = None if path is None else (os.fspath(path), st.st_mtime_ns, st.st_size, ino)
    unsettled: Union[int, str] = 0
    if settled(st):
        seen = _SEEN_NEW.get(key) if key is not None else None
        if seen is not None:
            if not seen[1]:
                if _digest(st, path) != seen[0]:
                    _SEEN_NEW.pop(key, None)
                    return (st.st_mtime_ns, st.st_size, ino, 0)
                seen[1] = True  # settled: no rewrite can keep this stat now
            unsettled = seen[0]
    else:
        unsettled = _digest(st, path)
        if unsettled:
            if len(_SEEN_NEW) >= _SEEN_NEW_MAX:
                _SEEN_NEW.clear()
            _SEEN_NEW[key] = [unsettled, False]
        else:
            unsettled = next(_UNSETTLED)
    return (st.st_mtime_ns, st.st_size, ino, unsettled)


def _digest(st: os.stat_result, path: Optional[PathLike]) -> str:
    """A hash of the file's bytes, "" when it isn't to be read."""
    import hashlib
    import stat as _stat

    if path is None or st.st_size > SIG_HASH_MAX_BYTES:
        return ""
    if not _stat.S_ISREG(getattr(st, "st_mode", _stat.S_IFREG)):
        return ""
    try:
        with open(path, "rb") as fh:
            data = fh.read(SIG_HASH_MAX_BYTES + 1)
    except OSError:
        return ""
    if len(data) > SIG_HASH_MAX_BYTES:
        return ""
    return "b" + hashlib.blake2b(data, digest_size=16).hexdigest()


def settled(st: os.stat_result) -> bool:
    """Whether the file's mtime is old enough that a rewrite now would show
    in its stat (see :func:`stat_sig`). A memo kept in its own shape (one
    saved to disk, say) stores nothing read from a file that is not."""
    mtime = st.st_mtime_ns
    grain = SETTLE_WHOLE_S if mtime % 1_000_000_000 == 0 else SETTLE_FINE_S
    return time.time_ns() - mtime >= grain * 1e9


def home_reach(path: PathLike, home: Optional[PathLike] = None) -> str:
    """Whether ``path`` is the home folder (``"home"``), a folder that holds
    it or the top of the disk (``"above"``), or neither (``""``). A session
    or a new git project there would take in everything the person has: the
    first start, ``mindflock new``, ``mindflock init`` and the server's
    ``init_repo`` refuse it (the web's New: ``homeOrAbove``). Both paths are
    resolved, so ``~``, a trailing slash or a link say the same."""
    p = os.path.realpath(os.path.expanduser(os.fspath(path)))
    h = os.path.realpath(os.path.expanduser(os.fspath(home) if home else "~"))
    if p == h:
        return "home"
    if p == os.path.dirname(p) or h.startswith(p.rstrip(os.sep) + os.sep):
        return "above"
    return ""
