"""Free disk space where MindFlock keeps its work, for this computer's
headroom report (``placement_headroom.headroom()["disk"]``)::

    {"free_mb": 35840.0, "total_mb": 233472.0, "level": "ok", "where": "this disk"}

What it reads: the disk under the worktrees root and the one under the
MindFlock home; when they are different volumes, the one with less free
space. Inside WSL ``/`` is a virtual disk that can say 1 TB free while the
Windows drive holding it is nearly full, so there it also reads that drive
(``/mnt/c``, or the drive the hourly look below finds the disk file on) and
reports whichever is smaller. ``where`` names the one that limits:
``"this disk"`` or ``"Windows drive C:"``. No ``/mnt/c``, or it does not
answer: the Linux number alone. It never starts PowerShell.

Inside WSL the Linux disk is one file on Windows (the distribution's
``ext4.vhdx``) that only grows: files freed inside Linux give Windows nothing
back until the file is compacted. Once an hour, in its own thread, this reads
that file's size (where it is: ``reg.exe query`` of the distribution's
``BasePath``, never PowerShell) and how much Linux uses; when the file holds
:data:`HELD_MIN_MB` or more it no longer uses, the reading says how much
(``held_mb``, else None). MindFlock never compacts it.

A read never blocks its caller: each path is read in a daemon thread that
gets :data:`READ_TIMEOUT` seconds, and a mount that hangs (a network share,
a stuck drvfs) is left alone until it answers instead of piling up threads.
:func:`reading` hands out the last reading at once and refreshes it in the
background every :data:`CACHE_TTL` seconds.

Levels: ``low`` under :data:`LOW_MB`, ``critical`` under
:data:`CRITICAL_MB`, ``unknown`` when nothing could be read; leaving a level
takes :data:`SLACK_MB` more than entering it, so a disk at the edge does not
flicker. Never raises.
"""

from __future__ import annotations

import os
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

#: Under this much free space (MB) the disk reads ``low``.
LOW_MB = 10 * 1024
#: Under this much free space (MB) it reads ``critical``.
CRITICAL_MB = 2 * 1024
#: How far above a line (MB) the disk must climb to leave that level.
SLACK_MB = {"low": 1024, "critical": 512}

DISK_LEVELS = ("ok", "low", "critical", "unknown")

#: What ``where`` may say. A peer's text outside this set is dropped.
THIS_DISK = "this disk"
_WHERE_RE = re.compile(r"^(this disk|Windows drive [A-Z]:)$")

#: How long one path's read may take before it counts as not answering.
READ_TIMEOUT = 2.0
#: How long a reading is handed out before a fresh one is taken.
CACHE_TTL = 45.0
#: How long the first caller waits for the very first reading.
FIRST_WAIT = 0.5

#: Where WSL mounts the Windows drive that holds its virtual disk.
WSL_WINDOWS_DRIVE = "/mnt/c"

#: How often (s) WSL's disk file is measured, and from how much unused
#: space (MB) it is worth saying.
VHDX_TTL = 3600.0
HELD_MIN_MB = 20 * 1024
#: Where Windows keeps each WSL distribution (``BasePath`` per key).
LXSS_KEY = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Lxss"

#: Anything above this (MB, about 1 EB) is not a real disk.
_MAX_MB = 1024.0**4


def unknown() -> Dict[str, Any]:
    return {
        "free_mb": None,
        "total_mb": None,
        "level": "unknown",
        "where": "",
        "held_mb": None,
    }


# ---- levels ------------------------------------------------------------------


def classify(free_mb: Optional[float], prev: str = "ok") -> str:
    """The level for ``free_mb`` free, given the level it had (``prev``):
    entering a level is at its line, leaving it takes the slack above it."""
    if free_mb is None:
        return "unknown"
    crit_line = CRITICAL_MB + (SLACK_MB["critical"] if prev == "critical" else 0)
    if free_mb < crit_line:
        return "critical"
    low_line = LOW_MB + (SLACK_MB["low"] if prev in ("low", "critical") else 0)
    if free_mb < low_line:
        return "low"
    return "ok"


# ---- reading one path, never hanging ----------------------------------------


# The system calls, one name each (tests stand in for them here).
def _sys_statvfs(path: str) -> Any:
    return os.statvfs(path)


def _sys_stat(path: str) -> Any:
    return os.stat(path)


def _isdir(path: str) -> bool:
    return os.path.isdir(path)


_lock = threading.Lock()
#: path -> the thread still reading it (a hung mount stays here until it answers).
_pending: Dict[str, threading.Thread] = {}


def _statvfs(path: str) -> Optional[Tuple[float, float, int]]:
    """(free MB, total MB, device id) of the filesystem holding ``path``
    (or its nearest parent that exists). Runs in :func:`read_path`'s thread:
    even the existence check may hang on a stuck mount."""
    path = _existing(path)
    st = _sys_statvfs(path)
    frsize = st.f_frsize or st.f_bsize
    free = st.f_bavail * frsize / (1024 * 1024)
    total = st.f_blocks * frsize / (1024 * 1024)
    try:
        dev = _sys_stat(path).st_dev
    except OSError:
        dev = -1
    if total <= 0:
        return None
    return float(free), float(total), int(dev)


def read_path(
    path: str, timeout: float = READ_TIMEOUT
) -> Optional[Tuple[float, float, int]]:
    """``_statvfs(path)`` in a daemon thread, at most ``timeout`` seconds.
    None when it fails, is unreadable, or does not answer in time; a path
    whose last read never came back is not read again until it does."""
    with _lock:
        hung = _pending.get(path)
        if hung is not None and hung.is_alive():
            return None
    box: List[Any] = []

    def run() -> None:
        try:
            box.append(_statvfs(path))
        except Exception:  # noqa: BLE001 — unreadable / gone / not mounted
            box.append(None)
        finally:
            with _lock:
                if _pending.get(path) is threading.current_thread():
                    _pending.pop(path, None)

    t = threading.Thread(target=run, name="disk-space-read", daemon=True)
    with _lock:
        _pending[path] = t
    t.start()
    t.join(timeout)
    return box[0] if box else None


# ---- what to read -------------------------------------------------------------


def _work_paths() -> List[str]:
    """The worktrees root and the MindFlock home (whichever exist)."""
    out: List[str] = []
    try:
        from backend.web.core import worktree_gc

        for fn in (worktree_gc.worktrees_root, worktree_gc.config_dir):
            try:
                p = fn()
            except Exception:  # noqa: BLE001
                continue
            if p:
                out.append(p)
    except Exception:  # noqa: BLE001
        pass
    return out


def _existing(path: str) -> str:
    """``path`` or its nearest parent that exists (a worktrees root not made
    yet still sits on a disk)."""
    p = os.path.abspath(os.path.expanduser(path))
    for _ in range(64):
        if _isdir(p):
            return p
        up = os.path.dirname(p)
        if up == p:
            break
        p = up
    return p


def _is_wsl() -> bool:
    try:
        from backend import osenv

        return osenv.is_wsl()
    except Exception:  # noqa: BLE001
        return False


def read_now(
    paths: Optional[List[str]] = None,
    *,
    wsl: Optional[bool] = None,
    windows_drive: str = WSL_WINDOWS_DRIVE,
    prev: str = "ok",
    timeout: float = READ_TIMEOUT,
) -> Dict[str, Any]:
    """One reading now (it may wait up to ``timeout`` per path; call it off
    the event loop). The tightest of the work paths' disks and, inside WSL,
    the Windows drive holding the virtual disk."""
    if paths is None:
        paths = _work_paths()
    if wsl is None:
        wsl = _is_wsl()
    found: List[Tuple[float, float, str]] = []
    seen_dev = set()
    for p in paths:
        got = read_path(p, timeout)
        if got is None:
            continue
        free, total, dev = got
        if dev != -1 and dev in seen_dev:
            continue
        seen_dev.add(dev)
        found.append((free, total, THIS_DISK))
    if wsl and found:
        got = read_path(windows_drive, timeout)
        # An unmounted /mnt/c is a plain folder on the Linux disk: same
        # device, nothing new to say.
        if got is not None and (got[2] == -1 or got[2] not in seen_dev):
            letter = os.path.basename(windows_drive.rstrip("/")).upper()[:1] or "C"
            found.append((got[0], got[1], "Windows drive " + letter + ":"))
    if not found:
        return unknown()
    free, total, where = min(found, key=lambda f: f[0])
    return {
        "free_mb": round(free),
        "total_mb": round(total),
        "level": classify(free, prev),
        "where": where,
        "held_mb": None,
    }


# ---- WSL's disk file ------------------------------------------------------------


def parse_lxss(text: str) -> Dict[str, str]:
    """``reg.exe query <Lxss> /s`` → {distribution name: BasePath}."""
    out: Dict[str, str] = {}
    name = base = ""

    def flush() -> None:
        if name and base:
            out[name] = base

    for line in (text or "").splitlines():
        if line.startswith("HKEY_"):
            flush()
            name = base = ""
            continue
        parts = line.strip().split(None, 2)
        if len(parts) == 3 and parts[1] == "REG_SZ":
            if parts[0] == "DistributionName":
                name = parts[2].strip()
            elif parts[0] == "BasePath":
                base = parts[2].strip()
    flush()
    return out


def windows_to_wsl(path: str) -> str:
    """``C:\\Users\\me\\x`` (or ``\\\\?\\C:\\…``) → ``/mnt/c/Users/me/x``;
    "" for anything else."""
    p = (path or "").strip()
    if p.startswith("\\\\?\\"):
        p = p[4:]
    m = re.match(r"^([A-Za-z]):[\\/]?(.*)$", p)
    if not m:
        return ""
    rest = m.group(2).replace("\\", "/").strip("/")
    return "/mnt/" + m.group(1).lower() + ("/" + rest if rest else "")


def _reg_lxss(timeout: float = 10.0) -> str:
    import subprocess

    try:
        out = subprocess.run(
            ["reg.exe", "query", LXSS_KEY, "/s"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
        )
    except Exception:  # noqa: BLE001 — no interop, timed out
        return ""
    return out.stdout.decode("utf-8", errors="replace") if out.returncode == 0 else ""


def vhdx_path(reg_text: Optional[str] = None, distro: Optional[str] = None) -> str:
    """This distribution's ``ext4.vhdx`` as a Linux path, or ""."""
    bases = parse_lxss(_reg_lxss() if reg_text is None else reg_text)
    distro = os.environ.get("WSL_DISTRO_NAME", "") if distro is None else distro
    base = bases.get(distro) or (next(iter(bases.values())) if len(bases) == 1 else "")
    p = windows_to_wsl(base)
    return os.path.join(p, "ext4.vhdx") if p else ""


def held_now(path: Optional[str] = None, linux_root: str = "/") -> Optional[float]:
    """MB the disk file holds that Linux no longer uses, when that is
    :data:`HELD_MIN_MB` or more; else None. Slow (reg.exe, /mnt/c): call
    it off the request path."""
    try:
        path = vhdx_path() if path is None else path
        if not path:
            return None
        size_mb = _sys_stat(path).st_size / (1024 * 1024)
        st = _sys_statvfs(linux_root)
        frsize = st.f_frsize or st.f_bsize
        used_mb = (st.f_blocks - st.f_bfree) * frsize / (1024 * 1024)
    except Exception:  # noqa: BLE001 — not there, not readable
        return None
    held = size_mb - used_mb
    return float(round(held)) if held >= HELD_MIN_MB else None


_vhdx: Dict[str, Any] = {"held_mb": None, "at": None, "running": False, "drive": ""}


def drive_of(path: str) -> str:
    """``/mnt/d/wsl/x/ext4.vhdx`` → ``/mnt/d``; "" for anything else."""
    m = re.match(r"^(/mnt/[a-z])(/|$)", path or "")
    return m.group(1) if m else ""


def _vhdx_refresh() -> None:
    try:
        path = vhdx_path()
    except Exception:  # noqa: BLE001
        path = ""
    got = held_now(path) if path else None
    with _lock:
        _vhdx.update(
            held_mb=got, at=time.monotonic(), running=False, drive=drive_of(path)
        )


def held_mb() -> Optional[float]:
    """The last measurement of WSL's disk file (None until there is one, and
    outside WSL); a new one is taken in the background once an hour. A hung
    measurement holds only its own thread, and no second one starts."""
    if not _is_wsl():
        return None
    with _lock:
        at = _vhdx["at"]
        start = not _vhdx["running"] and (
            at is None or time.monotonic() - at > VHDX_TTL
        )
        if start:
            _vhdx["running"] = True
        got = _vhdx["held_mb"]
    if start:
        threading.Thread(
            target=_vhdx_refresh, name="disk-space-vhdx", daemon=True
        ).start()
    return got


# ---- the cached reading ---------------------------------------------------------

_cache: Dict[str, Any] = {"reading": None, "at": 0.0, "refreshing": False}


def _refresh() -> None:
    try:
        prev = (_cache["reading"] or {}).get("level") or "ok"
        # The drive that holds WSL's disk file, once the hourly look found it
        # (a distribution moved to D:); C: until then.
        got = read_now(prev=prev, windows_drive=_vhdx.get("drive") or WSL_WINDOWS_DRIVE)
    except Exception:  # noqa: BLE001
        got = unknown()
    with _lock:
        _cache.update(reading=got, at=time.monotonic(), refreshing=False)


def reading(*, wait: float = FIRST_WAIT) -> Dict[str, Any]:
    """The last reading, at once; a fresh one is taken in the background
    once it is :data:`CACHE_TTL` old. The very first call waits up to
    ``wait`` seconds for it. Never raises."""
    try:
        with _lock:
            have = _cache["reading"]
            due = have is None or time.monotonic() - _cache["at"] > CACHE_TTL
            start = due and not _cache["refreshing"]
            if start:
                _cache["refreshing"] = True
        if start:
            t = threading.Thread(target=_refresh, name="disk-space", daemon=True)
            t.start()
            if have is None and wait > 0:
                t.join(wait)
        with _lock:
            got = _cache["reading"]
        out = dict(got) if got else unknown()
        if out.get("free_mb") is not None:
            out["held_mb"] = held_mb()
        return out
    except Exception:  # noqa: BLE001
        return unknown()


# ---- a peer's disk ----------------------------------------------------------------


def _mb(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    if n != n or n < 0 or n > _MAX_MB:  # NaN, negative, absurd
        return None
    return n


def normalize(raw: Any) -> Dict[str, Any]:
    """Any disk-shaped value → the contract shape. A peer's report is not
    trusted: numbers only, in a sane range, free never above total, ``where``
    one line from the fixed set. None or junk (an older computer's report
    has no disk) reads as not known, never as 0 or full."""
    if not isinstance(raw, dict):
        return unknown()
    free = _mb(raw.get("free_mb"))
    total = _mb(raw.get("total_mb"))
    if total is not None and total <= 0:
        total = None
    if free is not None and total is not None and free > total * 1.01:
        free = total = None
    if free is None:
        return unknown()
    where = str(raw.get("where") or "")
    level = str(raw.get("level") or "")
    # The peer's level stands only where its number allows it (inside the
    # slack band); otherwise the number decides.
    if level not in ("ok", "low", "critical") or classify(free, level) != level:
        level = classify(free)
    held = _mb(raw.get("held_mb"))
    return {
        "free_mb": round(free),
        "total_mb": round(total) if total is not None else None,
        "level": level,
        "where": where if _WHERE_RE.match(where) else "",
        # Only a size worth saying (the sender's own floor), never junk.
        "held_mb": round(held) if held is not None and held >= HELD_MIN_MB else None,
    }


def _reset_for_tests() -> None:
    with _lock:
        _cache.update(reading=None, at=0.0, refreshing=False)
        _vhdx.update(held_mb=None, at=None, running=False)
        _pending.clear()
