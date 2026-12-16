"""Whether the machine's CPU is in DISTRESS: the gauge's second line.

Incident 2026-12-14 (an 8-core laptop, WSL): two agent shell commands had
run for ~20 minutes — a ``grep -r`` over the whole home folder (~450 GB of
worktrees) and a ``find /`` that also walked the Windows drive over 9p. Load
average read 34 and processes waited for a CPU 79% of the time; every agent
crawled. The memory gauge read "8.1 / 25.4 GB" and looked calm: nothing on
screen said the machine was choking. This module is that missing reading;
:mod:`backend.web.core.long_commands` finds the commands behind it.

**The signal.** ``/proc/pressure/cpu`` (PSI): the ``some`` line's ``avg10`` /
``avg60`` are the share of the last 10 s / 60 s in which at least one
runnable task waited for a CPU. It is the direct measure of "too much to
run"; load average is not (on Linux it also counts tasks blocked on I/O —
a ``find`` over 9p sits in uninterruptible sleep and raises the load with
no CPU use at all). So:

* With PSI: ``busy`` at ``some avg60`` ≥ :data:`PSI_BUSY` (40 %),
  ``overloaded`` at ≥ :data:`PSI_OVERLOADED` (70 %; the incident read 79).
  ``avg60`` is the level (it is already a one-minute average, so a 15-second
  build burst moves it ~20 points, not 100); ``avg10`` is only reported.
* Without PSI (macOS, an old kernel, a kernel booted without it) the load
  average over the core count stands in: ``busy`` at 2 runnable jobs per
  core, ``overloaded`` at 4 (the incident: 34 on 8 = 4.25). Where
  ``os.getloadavg`` is missing too (native Windows) the level is
  ``unknown`` and nothing is shown.

**Use percentage** (``util``): ``/proc/stat`` deltas; without it (macOS,
native Windows) psutil's CPU times, delta to delta (the first reading only
primes: no sleep off ``/proc``).

**Hysteresis stepping down**, as for memory: once raised, the level only
drops when the reading clears a recovery line a margin below the entry one
(:data:`PSI_BUSY_RECOVER`, :data:`PSI_OVERLOADED_RECOVER`, and the load
ones), so a box hovering at a line does not flap the gauge's colour.

**What it is for.** The sidebar gauge reads it ("CPU busy: 34 jobs on 8
cores"); :mod:`backend.web.core.launch_gate` uses ``overloaded`` only to
keep automatic agent starts at the full stagger (never to hold them: CPU
starvation slows everything but kills nothing, unlike memory, and a held
start does not make a runaway command finish sooner — stopping it does).

``jobs`` in the words is the one-minute load average, rounded: what
``uptime`` calls load, in a word a person reads without the manual.

Stdlib only at import (psutil is imported lazily, for ``util`` off
``/proc``); never raises. ``MINDFLOCK_CPU_GUARD=0`` turns it off
(``unknown``); ``MINDFLOCK_CPU_PROC_ROOT`` reads a fake ``/proc``.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Dict, List, Optional, Tuple

__all__ = [
    "LEVELS",
    "snapshot",
    "level",
    "describe",
    "words",
    "classify",
    "read_psi",
    "read_loadavg",
    "cores",
]

LEVELS = ("ok", "busy", "overloaded")
_RANK = {"ok": 0, "busy": 1, "overloaded": 2}

#: PSI ``some avg60`` (percent) entry lines, and the lines a raised level
#: must clear to step down.
PSI_BUSY = 40.0
PSI_OVERLOADED = 70.0
PSI_BUSY_RECOVER = 25.0
PSI_OVERLOADED_RECOVER = 55.0

#: Runnable jobs per core (1-minute load average / cores), used only where
#: PSI cannot be read.
LOAD_BUSY = 2.0
LOAD_OVERLOADED = 4.0
LOAD_BUSY_RECOVER = 1.5
LOAD_OVERLOADED_RECOVER = 3.0

#: Readings are cached this long (the gauge poll, the launch gate and the
#: long-command watch all ask).
_CACHE_SECONDS = 2.0

#: Where the readings come from. ``MINDFLOCK_CPU_PROC_ROOT`` points a server
#: at a fake tree (``pressure/cpu`` + ``loadavg``): how a preview shows the
#: busy and overloaded colours on a calm machine. Then ``os.getloadavg`` is
#: never asked.
PROC_ROOT = os.environ.get("MINDFLOCK_CPU_PROC_ROOT", "").strip() or "/proc"

_LOCK = threading.Lock()
_STATE: Dict[str, object] = {"level": "ok", "at": 0.0, "snap": None}


def _enabled() -> bool:
    return os.environ.get("MINDFLOCK_CPU_GUARD", "1") != "0"


# --------------------------------------------------------------------------- #
# readers
# --------------------------------------------------------------------------- #
def read_psi(proc_root: str = PROC_ROOT) -> Optional[Dict[str, float]]:
    """``{"some_avg10", "some_avg60", "some_avg300"}`` (percent) from
    ``<proc_root>/pressure/cpu``, or None (missing, unreadable, malformed).
    A ``full`` line (kernels from 5.13 print one for CPU, always ~0 outside
    cgroups) is ignored."""
    out: Dict[str, float] = {}
    try:
        with open(
            os.path.join(proc_root, "pressure", "cpu"),
            encoding="ascii",
            errors="replace",
        ) as fh:
            for line in fh:
                parts = line.split()
                if not parts or parts[0] != "some":
                    continue
                for field in parts[1:]:
                    k, _, v = field.partition("=")
                    if k in ("avg10", "avg60", "avg300"):
                        out["some_" + k] = float(v)
    except (OSError, ValueError):
        return None
    if "some_avg60" not in out:
        return None
    return out


def read_loadavg(proc_root: str = PROC_ROOT) -> Optional[Tuple[float, float, float]]:
    """The 1/5/15-minute load averages: ``<proc_root>/loadavg``, else
    ``os.getloadavg()`` (macOS, the BSDs), else None (native Windows)."""
    try:
        with open(os.path.join(proc_root, "loadavg"), encoding="ascii") as fh:
            parts = fh.read().split()
        return float(parts[0]), float(parts[1]), float(parts[2])
    except (OSError, ValueError, IndexError):
        pass
    if proc_root != "/proc":
        return None  # a fake root: never the real machine's numbers
    getter = getattr(os, "getloadavg", None)
    if getter is None:
        return None
    try:
        a, b, c = getter()
        return float(a), float(b), float(c)
    except OSError:
        return None


_STAT_PREV: Dict[str, Tuple[float, float]] = {}


def _read_stat(proc_root: str) -> Optional[Tuple[float, float]]:
    """(busy, total) CPU ticks since boot from ``/proc/stat``'s first line."""
    try:
        with open(os.path.join(proc_root, "stat"), encoding="ascii") as fh:
            parts = fh.readline().split()
    except OSError:
        return None
    if not parts or parts[0] != "cpu":
        return None
    try:
        nums = [float(x) for x in parts[1:9]]
    except ValueError:
        return None
    if len(nums) < 4:
        return None
    idle = nums[3] + (nums[4] if len(nums) > 4 else 0.0)  # idle + iowait
    total = sum(nums)
    return total - idle, total


def _psutil_times() -> Optional[Tuple[float, float]]:
    """(busy, total) CPU seconds since boot from ``psutil.cpu_times()`` —
    macOS, native Windows — or None. Idle (and iowait where there is one)
    is not busy, as in :func:`_read_stat`. Tests replace it."""
    try:
        import psutil

        t = psutil.cpu_times()
    except Exception:  # noqa: BLE001 - no reading
        return None
    fields = getattr(t, "_fields", ())
    try:
        total = sum(float(getattr(t, f)) for f in fields)
        idle = float(getattr(t, "idle", 0.0)) + float(getattr(t, "iowait", 0.0))
    except (TypeError, ValueError):
        return None
    if total <= 0:
        return None
    return total - idle, total


def _util_psutil() -> Optional[int]:
    """:func:`read_util` without ``/proc/stat``: the delta between this
    reading and the last. The first one only primes (None) — never a sleep
    here: the snapshot can be read on the event loop."""
    now = _psutil_times()
    if now is None:
        return None
    prev = _STAT_PREV.get(_PSUTIL_KEY)
    _STAT_PREV[_PSUTIL_KEY] = now
    if prev is None:
        return None
    dt = now[1] - prev[1]
    if dt <= 0:
        return None
    return max(0, min(100, int(round(100.0 * (now[0] - prev[0]) / dt))))


#: :data:`_STAT_PREV`'s key for the psutil reading.
_PSUTIL_KEY = ":psutil"


def read_util(proc_root: str = PROC_ROOT, *, sleep=time.sleep) -> Optional[int]:
    """Whole-machine CPU use in percent since the last reading (the first
    reading takes its own short sample). Where there is no ``/proc/stat``
    (macOS, native Windows) psutil's CPU times stand in, the first reading
    priming them (None); a fake ``proc_root`` never reads the real
    machine."""
    now = _read_stat(proc_root)
    if now is None:
        return _util_psutil() if proc_root == "/proc" else None
    prev = _STAT_PREV.get(proc_root)
    if prev is None or now[1] <= prev[1]:
        sleep(0.15)
        later = _read_stat(proc_root)
        if later is None:
            return None
        prev, now = now, later
    _STAT_PREV[proc_root] = now
    dt = now[1] - prev[1]
    if dt <= 0:
        return None
    return max(0, min(100, int(round(100.0 * (now[0] - prev[0]) / dt))))


def cores() -> int:
    """The CPUs this process may run on (the affinity mask where there is
    one: a container's or WSL's limit), at least 1."""
    try:
        return max(1, len(os.sched_getaffinity(0)))  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        return max(1, os.cpu_count() or 1)


# --------------------------------------------------------------------------- #
# the rule
# --------------------------------------------------------------------------- #
def classify(
    prev: str,
    psi: Optional[Dict[str, float]],
    load: Optional[Tuple[float, float, float]],
    ncores: int,
) -> Tuple[str, str, List[str]]:
    """``(level, source, why)`` from one reading. ``prev`` is the level
    before (for the recovery lines); ``source`` is ``"psi"``, ``"load"`` or
    ``""`` (nothing to read: level ``"unknown"``)."""
    rank = _RANK.get(prev, 0)
    if psi is not None:
        v = float(psi.get("some_avg60") or 0.0)
        over = PSI_OVERLOADED_RECOVER if rank >= 2 else PSI_OVERLOADED
        busy = PSI_BUSY_RECOVER if rank >= 1 else PSI_BUSY
        lvl = "overloaded" if v >= over else "busy" if v >= busy else "ok"
        why = []
        if lvl != "ok":
            why.append(
                "processes waited for a CPU %d%% of the last minute" % int(round(v))
            )
        return lvl, "psi", why
    if load is not None:
        per = load[0] / float(max(1, ncores))
        over = LOAD_OVERLOADED_RECOVER if rank >= 2 else LOAD_OVERLOADED
        busy = LOAD_BUSY_RECOVER if rank >= 1 else LOAD_BUSY
        lvl = "overloaded" if per >= over else "busy" if per >= busy else "ok"
        why = []
        if lvl != "ok":
            why.append(
                "%s jobs want a CPU on %d cores (%.1f per core)"
                % (_jobs(load[0]), ncores, per)
            )
        return lvl, "load", why
    return "unknown", "", []


def _jobs(load1: float) -> str:
    """The load as a count a person reads: "34", "2", "0.4"."""
    if load1 >= 9.5:
        return "%d" % int(round(load1))
    text = "%.1f" % max(0.0, load1)
    return text[:-2] if text.endswith(".0") and text != "0.0" else text


def words(snap: Optional[dict]) -> str:
    """The gauge's line: ``"CPU busy: 34 jobs on 8 cores"`` /
    ``"CPU overloaded: …"``, ``"CPU 2.1 jobs on 8 cores"`` when ok, ``""``
    when unknown. The frontend has its own copy (usage/cpuModel.ts)."""
    if not snap or snap.get("level") not in LEVELS:
        return ""
    load = snap.get("load") or []
    n = int(snap.get("cores") or 0)
    tail = ""
    if load and n:
        j = _jobs(float(load[0]))
        tail = "%s job%s on %d core%s" % (
            j,
            "" if j == "1" else "s",
            n,
            "" if n == 1 else "s",
        )
    lvl = snap["level"]
    if lvl == "ok":
        return ("CPU " + tail) if tail else "CPU ok"
    return "CPU %s%s" % (lvl, (": " + tail) if tail else "")


def describe(snap: Optional[dict] = None) -> str:
    """One line for a log or a refusal: ``"CPU is overloaded: processes
    waited for a CPU 79% of the last minute"``. Empty when ok/unknown."""
    snap = snap if snap is not None else snapshot()
    lvl = snap.get("level")
    if lvl not in ("busy", "overloaded"):
        return ""
    why = [w for w in snap.get("why") or [] if w]
    return "CPU is %s%s" % (lvl, (": " + "; ".join(why)) if why else "")


def snapshot(*, fresh: bool = False, proc_root: Optional[str] = None) -> dict:
    """The current reading::

        {"level": "ok"|"busy"|"overloaded"|"unknown",
         "source": "psi"|"load"|"",
         "psi": {"some_avg10", "some_avg60", "some_avg300"} | None,
         "load": [1 min, 5 min, 15 min] | None, "cores": int,
         "per_core": load / cores | None,
         "why": [plain words], "words": the gauge's line, "at": epoch}

    Cached for :data:`_CACHE_SECONDS` (``fresh`` or a ``proc_root`` skips
    the cache; a ``proc_root`` reading also leaves the module's own level
    alone). Never raises."""
    now = time.time()
    own = proc_root is None
    root = PROC_ROOT if own else str(proc_root)
    with _LOCK:
        cached = _STATE.get("snap")
        if (
            own
            and not fresh
            and isinstance(cached, dict)
            and now - float(_STATE["at"]) < _CACHE_SECONDS  # type: ignore[arg-type]
        ):
            return dict(cached)
        try:
            if not _enabled():
                snap: dict = {"level": "unknown", "at": now}
            else:
                psi = read_psi(root)
                load = read_loadavg(root)
                n = cores()
                prev = str(_STATE.get("level") or "ok") if own else "ok"
                lvl, source, why = classify(prev, psi, load, n)
                snap = {
                    "level": lvl,
                    "source": source,
                    "psi": psi,
                    "load": [round(x, 2) for x in load] if load else None,
                    "cores": n,
                    "per_core": round(load[0] / n, 2) if load else None,
                    "util": read_util(root),
                    "why": why,
                    "at": now,
                }
                snap["words"] = words(snap)
        except Exception:  # noqa: BLE001 — a gauge never fails its caller
            snap = {"level": "unknown", "at": now}
        if own:
            if snap.get("level") in LEVELS:
                _STATE["level"] = snap["level"]
            _STATE["snap"] = snap
            _STATE["at"] = now
        return dict(snap)


def level(*, fresh: bool = False) -> str:
    """``"ok"`` / ``"busy"`` / ``"overloaded"`` / ``"unknown"``."""
    return str(snapshot(fresh=fresh).get("level") or "unknown")


def _reset_for_tests() -> None:
    with _LOCK:
        _STATE.update({"level": "ok", "at": 0.0, "snap": None})
    _STAT_PREV.clear()
