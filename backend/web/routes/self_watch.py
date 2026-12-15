"""MindFlock's own memory: the routes of ``core.self_watch`` (docs/web-api.md,
*MindFlock's own memory*).

* ``GET /api/self/memory`` — the watch's last reading (MEASURED now when it
  is older than two ticks or never ran — a read never restarts, caps or asks
  anything): ``{"on", "total_mb", "distress", "own_mb", "agents_mb",
  "components": [{"id", "kind", "name", "label", "pid", "pids", "count",
  "children", "mb", "rss_mb", "swap_mb", "pss_mb", "cpu_pct", "age_s",
  "budget_mb", "state", "why", "growth_mb", "restartable", "throttled",
  "ceiling_mb"?, "scope"?, and for a shared server "busy", "in_flight",
  "abandoned", "calls", "sessions", "started_at"}] (biggest first), "asks",
  "events", "at", "tick_ms"}``.
* ``POST /api/self/restart/{component}`` — "Restart it" (a shared server,
  e.g. ``shared:aws``; with a call in flight too: the person chose it).
  → ``{"ok", "restarted", "event"}``; 404 unknown, 409 not restartable
  here (the server itself is ``POST /api/server/restart``), 502 the bridge
  did not do it.
* ``POST /api/self/leave/{component}`` — "Leave it alone": no restart and no
  needs-you item about it until it grows by half again. → ``{"ok": true}``.
* ``POST /api/self/allow/{component}`` — "Allow it" (a shared server that
  settles above its allowance): its own budget becomes that size plus
  headroom, never below its kind's default. → ``{"ok", "budget_mb"}``; 409
  when no item about it waits.
* ``POST /api/self/keep/{component}`` — "Keep restarting it".
* ``POST /api/self/budget/{component}`` — ``{"mb": int}``, "Change the
  allowance": that server's own budget. 400 not a finite number, or
  outside 64 MB … 1 TB.

The switch is the setting ``general.self_watch``. The owner's only: on no
guest link's allow-list (core.guests), not relayed by the device forwarder
(core.remote ``_FWD_ALLOWED``), and every change needs ``auth.may_configure``
(refused when another MindFlock relays it). Routes only translate HTTP into
core calls.
"""

from __future__ import annotations

import asyncio
import time
from typing import Optional

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from backend.web.core import auth as _auth
from backend.web.core import self_watch as _self_watch
from backend.web.routes import _server

router = APIRouter()


@router.get("/api/self/memory")
async def get_self_memory() -> JSONResponse:
    st = _self_watch.snapshot()
    if time.time() - float(st.get("at") or 0) > 2 * _self_watch.TICK_SECONDS:
        st = await asyncio.to_thread(_measure)
    return JSONResponse(st)


def _measure() -> dict:
    return _self_watch.measure(_server())


async def _answer(fn, *args) -> JSONResponse:
    code, body = await asyncio.to_thread(fn, *args)
    return JSONResponse(body, status_code=code)


@router.post("/api/self/restart/{component:path}")
async def post_self_restart(
    component: str, allowed: bool = Depends(_auth.configure_allowed)
) -> JSONResponse:
    if not allowed:
        return _auth.configure_refused()
    return await _answer(_self_watch.restart, component)


@router.post("/api/self/leave/{component:path}")
async def post_self_leave(
    component: str, allowed: bool = Depends(_auth.configure_allowed)
) -> JSONResponse:
    if not allowed:
        return _auth.configure_refused()
    return await _answer(_self_watch.leave, component)


@router.post("/api/self/allow/{component:path}")
async def post_self_allow(
    component: str, allowed: bool = Depends(_auth.configure_allowed)
) -> JSONResponse:
    if not allowed:
        return _auth.configure_refused()
    return await _answer(_self_watch.allow, component)


@router.post("/api/self/keep/{component:path}")
async def post_self_keep(
    component: str, allowed: bool = Depends(_auth.configure_allowed)
) -> JSONResponse:
    if not allowed:
        return _auth.configure_refused()
    return await _answer(_self_watch.keep_restarting, component)


@router.post("/api/self/budget/{component:path}")
async def post_self_budget(
    component: str,
    payload: Optional[dict] = Body(default=None),
    allowed: bool = Depends(_auth.configure_allowed),
) -> JSONResponse:
    if not allowed:
        return _auth.configure_refused()
    return await _answer(_self_watch.set_budget, component, (payload or {}).get("mb"))
