"""MindFlock's own memory: the routes of ``core.self_watch`` (docs/web-api.md,
*MindFlock's own memory*).

* ``GET /api/self/memory`` — the watch's last reading (taken now when it is
  older than two ticks, or never ran): ``{"on", "total_mb", "distress",
  "own_mb", "agents_mb", "components": [{"id", "kind", "name", "label",
  "pid", "pids", "count", "children", "rss_mb", "pss_mb", "cpu_pct",
  "age_s", "budget_mb", "state", "why", "growth_mb", "restartable",
  "ceiling_mb"?, and for a shared server "busy", "in_flight", "abandoned",
  "calls", "sessions"}] (biggest first), "asks", "events", "at"}``.
* ``POST /api/self/restart/{component}`` — "Restart it" (a shared server,
  e.g. ``shared:aws``; with a call in flight too: the person chose it).
  → ``{"ok", "restarted", "event"}``; 404 unknown, 409 not restartable
  here (the server itself is ``POST /api/server/restart``), 502 the bridge
  did not do it.
* ``POST /api/self/leave/{component}`` — "Leave it alone": no needs-you item
  about it until it grows by half again. → ``{"ok": true}``; 404 unknown.

The switch is the setting ``general.self_watch``. Not on a guest link's
allow-list (it names sessions and processes). Routes only translate HTTP into
core calls.
"""

from __future__ import annotations

import asyncio
import time

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from backend.web.core import self_watch as _self_watch
from backend.web.routes import _server

router = APIRouter()


@router.get("/api/self/memory")
async def get_self_memory() -> JSONResponse:
    st = _self_watch.snapshot()
    if time.time() - float(st.get("at") or 0) > 2 * _self_watch.TICK_SECONDS:
        st = await asyncio.to_thread(_self_watch.tick, _server())
    return JSONResponse(st)


@router.post("/api/self/restart/{component:path}")
async def post_self_restart(component: str) -> JSONResponse:
    code, body = await asyncio.to_thread(_self_watch.restart, component)
    return JSONResponse(body, status_code=code)


@router.post("/api/self/leave/{component:path}")
async def post_self_leave(component: str) -> JSONResponse:
    code, body = _self_watch.leave(component)
    return JSONResponse(body, status_code=code)
