"""Per-session memory: ``GET /api/memory`` and ``GET /api/memory/history``.

* ``GET /api/memory`` → ``{"system": {"total_mb", "available_mb",
  "swap_total_mb", "swap_used_mb", "psi_some_avg10", "psi_full_avg10",
  "level"}, "sessions": [{"title", "mb", "peak_mb", "agent_mb", "mcp_mb",
  "other_mb", "procs", "at"}] (biggest first), "others": [{"pid", "name",
  "cmd", "mb"}] (the top processes in no session's tree), "at", "tick_ms",
  "tick_cpu_ms"}`` — the sampler's last reading (``core.memory_watch``),
  taken on demand when it is older than two ticks.
* ``GET /api/memory/history?minutes=60`` → ``{"samples": [{"at", "system",
  "sessions": {title: mb}, "others"}]}``, oldest first, from
  ``<config dir>/logs/memory.jsonl`` (and its rotated ``.1``). ``minutes``
  is clamped to 1..10080 (a week); 400 when it is not a number.

Not on a guest link's allow-list (core.guests): the readings name every
session and other processes' command lines. Another of your devices reads
both through its ``fwd`` relay (core.remote ``_FWD_ALLOWED_GAUGES``) to show
this device's memory beside its own; a relayed request gets the outside
processes without their ``cmd`` (a command line can carry a token) — the
name, pid and size are what that view shows. Routes only translate HTTP into
core calls.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import memory_watch as _memory_watch
from backend.web.core import remote as _remote
from backend.web.routes import _server

router = APIRouter()

_MAX_MINUTES = 7 * 24 * 60


def _without_cmds(others) -> list:
    """The outside processes minus their command lines (a relayed read)."""
    if not isinstance(others, list):
        return []
    return [
        {k: v for k, v in o.items() if k != "cmd"} if isinstance(o, dict) else o
        for o in others
    ]


@router.get("/api/memory")
async def get_memory(request: Request) -> JSONResponse:
    snap = await asyncio.to_thread(_memory_watch.snapshot, _server())
    if _remote.from_remote(request) and isinstance(snap, dict):
        snap = dict(snap, others=_without_cmds(snap.get("others")))
    return JSONResponse(snap)


@router.get("/api/memory/history")
async def get_memory_history(
    request: Request, minutes: Optional[str] = None
) -> JSONResponse:
    try:
        mins = 60.0 if minutes in (None, "") else float(minutes)
    except (TypeError, ValueError):
        return JSONResponse({"error": "minutes must be a number"}, status_code=400)
    if mins != mins:  # NaN
        return JSONResponse({"error": "minutes must be a number"}, status_code=400)
    mins = min(float(_MAX_MINUTES), max(1.0, mins))
    samples = await asyncio.to_thread(_memory_watch.history, mins)
    if _remote.from_remote(request) and isinstance(samples, list):
        samples = [
            (
                dict(s, others=_without_cmds(s.get("others")))
                if isinstance(s, dict) and "others" in s
                else s
            )
            for s in samples
        ]
    return JSONResponse({"samples": samples})
