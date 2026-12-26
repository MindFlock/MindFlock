"""While you were away (core.away; SPEC §6.4.1, T-183).

* ``GET /api/away`` → ``{away: false}``, or after an absence ``{away: true,
  id, start, end, back, finished, stopped, need, running}``: the four numbers,
  each ``{count, rows}`` (need: ``{count, oldest}``), the same on every
  window and phone.
* ``POST /api/away/here`` → ``{ok, ended}``: the person's own input on a
  window or a phone (a key, a click, a tap, a scroll). The web and the phone
  page send it, throttled; nothing an agent, a schedule or a poll does
  sends it. ``ended``: the absence this input ended, or null.

A guest link gets 403: a guest is not the person.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import away as _away
from backend.web.core import guests as _guests

router = APIRouter()


def _refuse_guest(request: Request) -> Optional[JSONResponse]:
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    return None


@router.get("/api/away")
async def away_numbers(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    return JSONResponse(await asyncio.to_thread(_away.current))


@router.post("/api/away/here")
async def away_here(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    ended = await asyncio.to_thread(_away.note_input)
    return JSONResponse({"ok": True, "ended": ended})
