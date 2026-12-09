"""Rolling backups of ``state.json``, and the way back from a corrupt one.

What already existed (``backend/config/state.py``, unchanged): every save is
atomic (``_write_file`` → temp file + ``os.replace``) under the cross-process
``state.json.lock`` flock; a document from a NEWER MindFlock is moved aside as
``state.json.newer-<ts>`` (downgrade notice in the UI); an unparseable one is
moved aside as ``state.json.corrupt-<ts>`` — and then the engine starts EMPTY:
every session row gone, with nothing to fall back to.

This module adds the fallback:

* :func:`snapshot` keeps a ring of earlier good copies in
  ``<config dir>/backups/state.json.<YYYYmmdd-HHMMSS>``: at most one per
  :data:`EVERY_S` (hourly), :data:`KEEP` kept, and only a copy that parses
  (a corrupt file is never rotated over a good backup). The server calls it at
  boot and from a background loop; the engine's save path can call
  :func:`before_save` too (see that docstring for the exact line).
* :func:`recover` runs at server boot, BEFORE the engine reads the file: when
  ``state.json`` does not parse it is quarantined under the same
  ``state.json.corrupt-<ts>`` name ``state.py`` uses, the newest good backup is
  copied into place, the log says so, and :func:`notice` holds what happened
  until :func:`announce` (after the event bus is up) puts it on the To-do list
  as a needs-you item. A newer-schema file is not corruption: that stays the
  downgrade path's job.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from typing import List, Optional

from backend import log

#: Backups kept.
KEEP = 5
#: The newest backup must be at least this old before another is taken.
EVERY_S = 3600.0
#: How often the server's loop checks (cheap: one stat, a copy when due).
LOOP_S = 600.0

DIR_NAME = "backups"
PREFIX = "state.json."

_notice: Optional[dict] = None


def _err(fmt: str, *args) -> None:
    if log.ErrorLog is not None:
        try:
            log.ErrorLog.Printf(fmt, *args)
        except Exception:  # noqa: BLE001
            pass


def _info(fmt: str, *args) -> None:
    if log.InfoLog is not None:
        try:
            log.InfoLog.Printf(fmt, *args)
        except Exception:  # noqa: BLE001
            pass


def state_path() -> Optional[Path]:
    try:
        from backend.config.config import GetConfigDir
        from backend.config.state import StateFileName

        return Path(GetConfigDir()) / StateFileName
    except Exception:  # noqa: BLE001
        return None


def backup_dir(path: Path) -> Path:
    return path.parent / DIR_NAME


def is_good(data: bytes) -> bool:
    """Whether ``data`` is a state document this or a newer build can read: a
    JSON object. (``State.from_bytes`` is not used: it rejects a newer schema,
    which is a downgrade, not corruption.)"""
    try:
        obj = json.loads(data)
    except (ValueError, UnicodeDecodeError):
        return False
    return isinstance(obj, dict)


def backups(path: Path) -> List[Path]:
    """This state file's backups, newest first."""
    d = backup_dir(path)
    try:
        found = [
            p
            for p in d.iterdir()
            if p.name.startswith(PREFIX) and not p.name.endswith(".tmp")
        ]
    except OSError:
        return []
    return sorted(found, key=lambda p: p.name, reverse=True)


def _stamp(now: float) -> str:
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(now))


def _copy_atomic(src_bytes: bytes, dst: Path, mode: int = 0o644) -> None:
    if not dst.parent.is_dir():
        # The ring's directory takes the config dir's own permission bits.
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(dst.parent, dst.parent.parent.stat().st_mode & 0o777)
        except OSError:
            pass
    tmp = dst.with_name(dst.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "wb") as f:
        f.write(src_bytes)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, dst)


def snapshot(
    path: Optional[Path] = None,
    now: Optional[float] = None,
    keep: int = KEEP,
    every_s: float = EVERY_S,
) -> Optional[Path]:
    """Copy the current state file into the ring when the newest backup is at
    least ``every_s`` old and the file parses → the new backup, else None.
    Prunes the ring to ``keep``. Never raises."""
    path = path or state_path()
    if path is None:
        return None
    now = time.time() if now is None else now
    try:
        ring = backups(path)
        if ring:
            try:
                if now - ring[0].stat().st_mtime < every_s:
                    return None
            except OSError:
                pass
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return None
        if not is_good(data):
            return None
        if ring:
            try:
                if ring[0].read_bytes() == data:
                    # Nothing changed: refresh the stamp instead of a duplicate.
                    os.utime(ring[0], (now, now))
                    return None
            except OSError:
                pass
        mode = 0o644
        try:
            mode = path.stat().st_mode & 0o777
        except OSError:
            pass
        dst = backup_dir(path) / (PREFIX + _stamp(now))
        _copy_atomic(data, dst, mode)
        os.utime(dst, (now, now))
        for old in backups(path)[keep:]:
            try:
                old.unlink()
            except OSError:
                pass
        return dst
    except Exception as err:  # noqa: BLE001
        _err("state backup failed: %v", err)
        return None


def before_save(path: Optional[Path] = None) -> None:
    """For the engine's save path: call right BEFORE ``state.json`` is
    overwritten, so the ring holds the previous good version (still at most
    one copy per hour). The hook ``backend/config/state.py`` needs, in
    ``SaveState``, inside ``with state_file_lock():`` before ``_write_file``::

        from backend.web.core import state_backup
        state_backup.before_save(Path(state_path))
    """
    snapshot(path)


def newest_good(path: Path) -> Optional[Path]:
    for p in backups(path):
        try:
            if is_good(p.read_bytes()):
                return p
        except OSError:
            continue
    return None


def recover(path: Optional[Path] = None, now: Optional[float] = None) -> Optional[dict]:
    """At boot, before the engine loads: a ``state.json`` that does not parse
    is quarantined and the newest good backup put in its place → the notice
    (also kept for :func:`notice`), or None when the file is fine or missing.
    With no good backup the corrupt file is left for ``LoadState``, which
    quarantines it and starts empty as before."""
    global _notice
    path = path or state_path()
    if path is None:
        return None
    now = time.time() if now is None else now
    try:
        from backend.config.state import state_file_lock
    except Exception:  # noqa: BLE001
        state_file_lock = None  # type: ignore[assignment]
    try:
        # The engine's cross-process lock guards the real state file only.
        own = state_file_lock is not None and path == state_path()
        lock = state_file_lock() if own else _NullLock()
        with lock:
            try:
                data = path.read_bytes()
            except FileNotFoundError:
                return None
            if is_good(data):
                return None
            good = newest_good(path)
            if good is None:
                _err(
                    "state file %v does not parse and there is no good backup in %v",
                    str(path),
                    str(backup_dir(path)),
                )
                return None
            quarantine = path.with_name(path.name + ".corrupt-" + _stamp(now))
            os.replace(path, quarantine)
            shutil.copyfile(good, path)
    except Exception as err:  # noqa: BLE001
        _err("state recovery failed: %v", err)
        return None
    saved_at = good.stat().st_mtime
    _notice = {
        "quarantined": str(quarantine),
        "restored_from": str(good),
        "backup_time": saved_at,
        "at": now,
    }
    _err(
        "state file did not parse: moved it to %v and restored the backup from %v (%v). "
        "Sessions created or changed after that backup are not in the list.",
        str(quarantine),
        time.strftime("%Y-%m-%d %H:%M", time.localtime(saved_at)),
        str(good),
    )
    return dict(_notice)


class _NullLock:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def notice() -> Optional[dict]:
    return dict(_notice) if _notice else None


def notice_text(n: dict) -> str:
    when = time.strftime(
        "%Y-%m-%d %H:%M", time.localtime(float(n.get("backup_time") or 0))
    )
    return (
        "MindFlock's session list (state.json) was damaged, so it was restored from "
        "the backup of %s. Sessions created or changed after that may be missing "
        "from the list (their worktrees and tmux sessions are untouched). The "
        "damaged file is kept at %s." % (when, n.get("quarantined") or "?")
    )


def announce() -> bool:
    """Put a pending recovery notice on the To-do list (needs you, high) →
    whether one was added. Called once after the server's bus is up."""
    global _notice
    n = _notice
    if not n:
        return False
    try:
        from backend.web.addons.todo import store

        item = store.clean_new(
            {
                "text": "Session list restored from a backup — check for missing sessions",
                "details": notice_text(n),
                "kind": "needs_you",
                "priority": "high",
                "key": "state-restored:%d" % int(n.get("at") or 0),
            }
        )
        store.add_items([item])
    except Exception as err:  # noqa: BLE001
        _err("couldn't add the state-restore to-do: %v", err)
        return False
    _notice = None
    return True


async def run_loop() -> None:
    """Registered by the lifespan: take the hourly backup when it is due."""
    import asyncio

    while True:
        try:
            await asyncio.to_thread(snapshot)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(LOOP_S)
