"""This machine's live headroom, in the shape the fair-share scheduler
publishes (docs/placement.md "The seam with fair-share").

The fair-share scheduler (``backend.web.core.fair_share``) owns ONE machine:
CPU pressure, free memory, the measured cost per session, demote/boost and
admission. It exposes ``fair_share.headroom()``::

    {"cpu": {"level", "free_cores"},
     "memory": {"free_mb", "reserve_mb"},
     "room_for": n | None,
     "heavy": [{"title", "cpu_pct", "rss_mb", "background", "turn_idle"}],
     "at": epoch}

Placement never re-measures what fair-share measures: :func:`headroom`
returns fair-share's reading when that function exists, and only falls back
to the two gauges already on main (:mod:`backend.cpu_pressure`,
:mod:`backend.memory_pressure`) plus the launch gate's ``room`` when it does
not (an older build, or fair-share not merged yet). ``source`` says which.

Never raises; every number may be ``None`` (unknown).
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, Optional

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
    return {
        "cpu": {
            "level": level,
            "free_cores": _num(cpu.get("free_cores")),
        },
        "memory": {
            "free_mb": _num(mem.get("free_mb")),
            "reserve_mb": _num(mem.get("reserve_mb")) or 0.0,
        },
        "room_for": (
            int(room)
            if isinstance(room, (int, float)) and not isinstance(room, bool)
            else None
        ),
        "heavy": heavy,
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
    try:
        from backend import cpu_pressure

        snap = cpu_pressure.snapshot()
        level = _CPU_FOLD.get(str(snap.get("level") or ""), "unknown")
        cores = int(snap.get("cores") or 0)
        load = snap.get("load") or None
        util = snap.get("util")
        if cores and isinstance(util, (int, float)):
            free_cores = round(max(0.0, cores * (100.0 - float(util)) / 100.0), 1)
        elif cores and load:
            free_cores = round(max(0.0, cores - float(load[0])), 1)
    except Exception:  # noqa: BLE001
        pass
    free_mb: Optional[float] = None
    try:
        from backend import memory_pressure

        m = memory_pressure.snapshot()
        avail = m.get("available")
        if avail is not None:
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
            "cpu": {"level": level, "free_cores": free_cores},
            "memory": {"free_mb": free_mb, "reserve_mb": 0},
            "room_for": room,
            "heavy": [],
            "at": now,
        }
    )
    out["source"] = "gauges"
    return out


def headroom() -> dict:
    """This machine's headroom now (fair-share's when it has one). Never
    raises."""
    got = _from_fair_share()
    if got is not None:
        return got
    try:
        return _from_gauges()
    except Exception:  # noqa: BLE001
        return normalize({"source": "none"})
