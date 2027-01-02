"""This machine's live headroom, in the shape the fair-share scheduler
publishes (docs/placement.md "The seam with fair-share").

The fair-share scheduler (``backend.web.core.fair_share``) owns ONE machine:
CPU pressure, free memory, the measured cost per session, demote/boost and
admission. It exposes ``fair_share.headroom()``::

    {"cpu": {"level", "free_cores", "util_pct"},
     "memory": {"free_mb", "reserve_mb", "available_mb", "level"},
     "room_for": n | None,
     "heavy": [{"title", "cpu_pct", "rss_mb", "background", "turn_idle"}],
     "at": epoch}

Placement never re-measures what fair-share measures: :func:`headroom`
returns fair-share's reading when that function exists, and only falls back
to the two gauges already on main (:mod:`backend.cpu_pressure`,
:mod:`backend.memory_pressure`) plus the launch gate's ``room`` when it does
not (an older build, or fair-share not merged yet). ``source`` says which.

``cpu.util_pct`` (the machine's CPU use, percent), ``memory.available_mb``
and ``memory.level`` (ok / low / critical / unknown) are what another
device's Placement card and Mem popover show for it ("CPU 23% · 9.1 of 16
GB free"); an older device's report lacks them (None / "unknown").

``cpu.ladder`` is the ladder's CPU level (core.cpu_level: ``ok`` / ``busy``
/ ``unknown``, T-146), next to ``memory.level``: "this computer runs short"
for CPU. It is a different rule from ``cpu.level`` (the gauge's colour), and
an older device's report reads ``unknown``.

``disk`` is the free space where MindFlock keeps its work
(:mod:`backend.web.core.disk_space`): ``{"free_mb", "total_mb", "level",
"where"}``, level ok / low / critical / unknown, ``where`` "this disk" or
"Windows drive C:" (inside WSL, when the Windows drive holding the virtual
disk is the tighter one). An older device's report has none: ``disk`` is
None there ("this MindFlock doesn't say"), never 0 or full; a disk that could
not be read is level ``unknown`` with no numbers.

Never raises; every number may be ``None`` (unknown).
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, Optional

from backend.web.core import disk_space as _disk

#: CPU levels in rising order. fair-share and cpu_pressure name the top one
#: differently ("high"/"critical" vs "overloaded"); both fold onto these.
CPU_LEVELS = ("ok", "busy", "overloaded", "unknown")
_CPU_FOLD = {
    "ok": "ok",
    "idle": "ok",
    "busy": "busy",
    "high": "overloaded",
    "critical": "overloaded",
    "overloaded": "overloaded",
}


#: The ladder's CPU levels (core.cpu_level); anything else is "unknown".
LADDER_LEVELS = ("ok", "busy", "unknown")

#: Memory levels (memory_pressure's); anything else folds to "unknown".
MEMORY_LEVELS = ("ok", "low", "critical", "unknown")


def _pct(v: Any) -> Optional[float]:
    n = _num(v)
    return None if n is None else max(0.0, min(100.0, n))


def _num(v: Any) -> Optional[float]:
    try:
        if v is None or isinstance(v, bool):
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def normalize(raw: Any) -> Dict[str, Any]:
    """Any headroom-shaped dict → the exact contract shape (unknown keys
    dropped, numbers made numbers, levels folded). Used on fair-share's
    reading here AND on a peer's report (a peer is never trusted to send
    well-formed data)."""
    raw = raw if isinstance(raw, dict) else {}
    cpu = raw.get("cpu") if isinstance(raw.get("cpu"), dict) else {}
    mem = raw.get("memory") if isinstance(raw.get("memory"), dict) else {}
    level = _CPU_FOLD.get(str(cpu.get("level") or "").lower(), "unknown")
    heavy = []
    for h in raw.get("heavy") or []:
        if not isinstance(h, dict) or not h.get("title"):
            continue
        heavy.append(
            {
                # One line, no control characters: a peer's title may end
                # up in a reason an agent reads.
                "title": re.sub(
                    r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+", " ", str(h.get("title"))
                ).strip()[:200],
                "cpu_pct": _num(h.get("cpu_pct")),
                "rss_mb": _num(h.get("rss_mb")),
                "background": bool(h.get("background")),
                "turn_idle": bool(h.get("turn_idle")),
            }
        )
        if len(heavy) >= 50:
            break
    room = raw.get("room_for")
    mem_level = (
        str(mem.get("level"))
        if str(mem.get("level") or "") in MEMORY_LEVELS
        else "unknown"
    )
    read_nothing = mem_level == "unknown" and all(
        _num(mem.get(k)) is None for k in ("free_mb", "available_mb")
    )
    if read_nothing and room in (0, 0.0) and not isinstance(room, bool):
        # fair-share writes 0 when the launch gate could not read memory
        # (no budget to count room in): that is "not known", never "full".
        # Read as full, every move a person asked for to such a computer
        # failed with "it has no room" (judge 4, daily 3), while the launch
        # gate itself never holds anything back on unknown memory.
        room = None
    return {
        "cpu": {
            "level": level,
            "free_cores": _num(cpu.get("free_cores")),
            "util_pct": _pct(cpu.get("util_pct")),
            "ladder": (
                str(cpu.get("ladder"))
                if str(cpu.get("ladder") or "") in LADDER_LEVELS
                else "unknown"
            ),
        },
        "memory": {
            "free_mb": _num(mem.get("free_mb")),
            "reserve_mb": _num(mem.get("reserve_mb")) or 0.0,
            "available_mb": _num(mem.get("available_mb")),
            "level": mem_level,
        },
        "room_for": (
            int(room)
            if isinstance(room, (int, float)) and not isinstance(room, bool)
            else None
        ),
        # Why there is no room, in that computer's plain words
        # (launch_gate.room_words): one line, said after "<computer> has no
        # room for another session"; "" while it has room or says nothing.
        "room_words": (
            re.sub(
                r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+", " ", str(raw.get("room_words"))
            ).strip()[:300]
            if room in (0, 0.0)
            and not isinstance(room, bool)
            and isinstance(raw.get("room_words"), str)
            else ""
        ),
        "heavy": heavy,
        # None: the report has no disk (an older MindFlock): "not known".
        "disk": (
            _disk.normalize(raw["disk"]) if isinstance(raw.get("disk"), dict) else None
        ),
        "at": _num(raw.get("at")) or time.time(),
        "source": str(raw.get("source") or "")[:20],
    }


def _from_fair_share() -> Optional[dict]:
    try:
        from backend.web.core import fair_share as _fs  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 — not merged yet / not on this build
        return None
    fn = getattr(_fs, "headroom", None)
    if fn is None:
        return None
    try:
        raw = fn()
    except Exception:  # noqa: BLE001 — fall back to the gauges
        return None
    if not isinstance(raw, dict):
        return None
    out = normalize(raw)
    out["source"] = "fair_share"
    return out


def _from_gauges() -> dict:
    """The fallback: cpu_pressure + memory_pressure + the launch gate."""
    now = time.time()
    level = "unknown"
    free_cores: Optional[float] = None
    util_pct: Optional[float] = None
    try:
        from backend import cpu_pressure

        snap = cpu_pressure.snapshot()
        level = _CPU_FOLD.get(str(snap.get("level") or ""), "unknown")
        cores = int(snap.get("cores") or 0)
        load = snap.get("load") or None
        util = snap.get("util")
        if isinstance(util, (int, float)):
            util_pct = float(util)
        if cores and isinstance(util, (int, float)):
            free_cores = round(max(0.0, cores * (100.0 - float(util)) / 100.0), 1)
        elif cores and load:
            free_cores = round(max(0.0, cores - float(load[0])), 1)
    except Exception:  # noqa: BLE001
        pass
    free_mb: Optional[float] = None
    avail_mb: Optional[float] = None
    mem_level = "unknown"
    try:
        from backend import memory_pressure

        m = memory_pressure.snapshot()
        mem_level = str(m.get("level") or "unknown")
        avail = m.get("available")
        if avail is not None:
            avail_mb = round(float(avail) / (1024 * 1024))
            free = float(avail)
            host = m.get("host")
            if host:
                free = min(free, memory_pressure.host_headroom(host))
            free_mb = round(free / (1024 * 1024))
    except Exception:  # noqa: BLE001
        pass
    room = None
    try:
        from backend.web.core import launch_gate

        room = launch_gate.capacity().get("room")
    except Exception:  # noqa: BLE001
        room = None
    out = normalize(
        {
            "cpu": {"level": level, "free_cores": free_cores, "util_pct": util_pct},
            "memory": {
                "free_mb": free_mb,
                "reserve_mb": 0,
                "available_mb": avail_mb,
                "level": mem_level,
            },
            "room_for": room,
            "heavy": [],
            "at": now,
        }
    )
    out["source"] = "gauges"
    return out


def headroom() -> dict:
    """This machine's headroom now (fair-share's when it has one), with the
    ladder's CPU level as ``cpu.ladder`` and its free disk space as
    ``disk``. Never raises."""
    got = _from_fair_share()
    if got is None:
        try:
            got = _from_gauges()
        except Exception:  # noqa: BLE001
            got = normalize({"source": "none"})
    try:
        from backend.web.core import cpu_level as _cpu

        got["cpu"]["ladder"] = _cpu.level()
    except Exception:  # noqa: BLE001 — the report never fails over it
        pass
    # Cached and read in a thread: a hung mount never holds the report.
    got["disk"] = _disk.reading()
    return got
