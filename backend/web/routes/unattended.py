"""Unattended runs that didn't succeed (``core.unattended``; docs/web-api.md
"Unattended runs").

* ``GET /api/unattended`` → ``{"items": [Item], "device"}``: the open items,
  newest first. ``?cleared=1`` keeps the cleared ones too (they say so in
  ``state``); ``?mine=1`` only those that happened on THIS device — what a
  linked device polls to tell its person (``core.unattended.scan_remote``).
* ``POST /api/unattended/{key}/dismiss`` → ``{"item"}``: the person has seen
  it; it leaves the bell, Decisions and the phone (404 when not open). Another
  device's item (``<device>::<key>``) is dismissed on that device too, so one
  Dismiss is enough everywhere.
* ``POST /api/unattended/{key}/run`` → 202 ``{"item", "started"}``: Run it
  now — a missed or refused schedule's template (a new session) or saved
  route (a new flight), started as the person's own; the item clears. 409
  ``{"error", "detail"}`` when the item has nothing to run (a route's stop:
  Retry it), or the start was refused (its own words).

A guest link gets 403. Routes only translate HTTP into core calls.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import guests as _guests
from backend.web.core import unattended as _un

router = APIRouter()


def _refuse_guest(request: Request) -> Optional[JSONResponse]:
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    return None


@router.get("/api/unattended")
def unattended_list(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    q = request.query_params
    items = _un.items(
        include_cleared=q.get("cleared") in ("1", "true"),
        mine=q.get("mine") in ("1", "true"),
    )
    return JSONResponse({"items": items, "device": _un.this_device()})


@router.post("/api/unattended/{key:path}/dismiss")
async def unattended_dismiss(key: str, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    item = await _un.dismiss(key)
    if item is None:
        return JSONResponse({"error": "nothing open called %s" % key}, status_code=404)
    return JSONResponse({"item": item})


@router.post("/api/unattended/{key:path}/run")
async def unattended_run(key: str, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    item = await asyncio.to_thread(_un.get, key)
    if item is None:
        return JSONResponse({"error": "no such item: %s" % key}, status_code=404)
    action = item.get("action") or {}
    kind = action.get("kind")
    if kind == "run_template":
        from backend.web.core import template_schedule

        status, body = await template_schedule.run_template(
            str(action.get("template") or "")
        )
        if not 200 <= status < 300:
            return JSONResponse(
                {
                    "error": str(body.get("error") or "refused"),
                    "detail": str(body.get("detail") or body.get("error") or ""),
                },
                status_code=409 if status != 404 else 404,
            )
        started = str(body.get("title") or "")
    elif kind == "run_plan":
        from backend.web.core import flight_driver
        from backend.web.core import flights

        try:
            flight = await flight_driver.start(
                {"plan_id": str(action.get("plan_id") or ""), "by": "user"}
            )
        except flights.FlightError as err:
            return JSONResponse(
                {"error": err.error, "detail": err.detail or err.error},
                status_code=409 if err.status != 404 else 404,
            )
        except Exception as err:  # noqa: BLE001 — a refusal in words, not a 500
            return JSONResponse(
                {"error": "start_failed", "detail": str(err) or type(err).__name__},
                status_code=409,
            )
        started = str((flight or {}).get("session") or "")
    else:
        return JSONResponse(
            {
                "error": "nothing_to_run",
                "detail": "This one isn't a schedule to run again — open it and Retry its stop",
            },
            status_code=409,
        )
    cleared = await asyncio.to_thread(_un.clear, key, "ran")
    return JSONResponse({"item": cleared or item, "started": started}, status_code=202)
