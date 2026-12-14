"""Fair share of the CPU: the scheduler's routes (``core.fair_share``;
docs/web-api.md, *Fair share*).

* ``GET /api/fair-share`` — what the scheduler does now: ``{"on", "mode",
  "active", "level", "units", "slowed", "pinned", "sessions": [{"title",
  "scope", "started", "weight", "cores", "heavy", "slowed", "why",
  "full_speed"}], "at"}``.
* ``POST /api/instances/{title}/fair-share/full-speed`` — "Give it full
  speed": the session's current launch back to the default weight, and
  left alone until it ends. → ``{"title", "full_speed": true}``; **409**
  when the scheduler holds nothing of this session.
* ``POST /api/instances/{title}/fair-share/pin`` ``{"pinned": bool}`` —
  "Never slow this session down" (kept across restarts). → ``{"title",
  "pinned"}``.

* ``GET /api/scheduler/headroom`` — this machine's room for more work
  (``fair_share.headroom()``): ``{"cpu": {"level", "cores", "free_cores",
  "psi_some_avg60"}, "memory": {"level", "free_mb", "reserve_mb",
  "available_mb"}, "room_for", "session_mb", "heavy": [...], "offload":
  [...], "scheduler": {...}, "at"}``. What device placement reads.
* ``GET /api/scheduler/decisions?limit=100`` — the shared decision log
  (fair share and device placement), oldest first: ``{"decisions":
  [{"at", "source", "action", "title", "reason", ...}]}``.

The switch is the setting ``general.fair_share`` (the settings routes).
Routes only translate HTTP into core calls.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from backend.web.core import fair_share as _fair_share
from backend.web.routes import _server

router = APIRouter()


@router.get("/api/fair-share")
async def get_fair_share() -> JSONResponse:
    return JSONResponse(await asyncio.to_thread(_fair_share.status))


@router.get("/api/scheduler/headroom")
async def get_headroom() -> JSONResponse:
    return JSONResponse(await asyncio.to_thread(_fair_share.headroom))


@router.get("/api/scheduler/decisions")
async def get_decisions(limit: str = "100") -> JSONResponse:
    try:
        n = int(limit)
    except ValueError:
        return JSONResponse({"error": "limit must be a number"}, status_code=400)
    rows = await asyncio.to_thread(_fair_share.read_decisions, n)
    return JSONResponse({"decisions": rows})


@router.post("/api/instances/{title}/fair-share/full-speed")
async def post_full_speed(title: str) -> JSONResponse:
    _inst, err = _server()._inst_or_404(title)
    if err is not None:
        return err
    found = await asyncio.to_thread(_fair_share.full_speed, title)
    if not found:
        return JSONResponse(
            {
                "error": "MindFlock is not weighing this session's CPU (no running agent scope it knows)"
            },
            status_code=409,
        )
    return JSONResponse({"title": title, "full_speed": True})


@router.post("/api/instances/{title}/fair-share/pin")
async def post_pin(title: str, payload: Optional[dict] = None) -> JSONResponse:
    _inst, err = _server()._inst_or_404(title)
    if err is not None:
        return err
    pinned = (payload or {}).get("pinned", True) is not False
    try:
        got = await asyncio.to_thread(_fair_share.set_pinned, title, pinned)
    except OSError as e:
        return JSONResponse({"error": "couldn't save it: %s" % e}, status_code=500)
    return JSONResponse({"title": title, "pinned": got})
