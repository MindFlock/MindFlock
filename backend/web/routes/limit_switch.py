"""The Ask-me answer for a switch at a usage limit (core.limit_switch).

* ``POST /api/limit-switch/{batch}/{op}`` ``{titles?}`` → ``{ok, titles}``:
  ``op`` is ``yes`` (the sessions continue on the account the card named)
  or ``no`` (they wait for the reset). ``titles`` narrows the answer to the
  sessions the card showed; without it every open session of the batch is
  answered. **404** when the batch has no open session with those names
  (answered elsewhere, or over); **400** for another op; **503** ``busy``
  when the answer could not be saved (nothing recorded, the card stays:
  answer again). The decision card
  (``GET /api/decisions``) posts here. A guest link gets 403, and so does
  a request over the device link (``remote.from_remote``, as the placement
  routes refuse it): the person at THIS device answers for its accounts.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import guests as _guests
from backend.web.core import limit_switch as _limit_switch

router = APIRouter()


@router.post("/api/limit-switch/{batch_id}/{op}")
async def limit_switch_answer(batch_id: str, op: str, request: Request) -> JSONResponse:
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    from backend.web.core import remote as _remote

    if _remote.from_remote(request):
        return JSONResponse(
            {"error": "answer this on the device it runs on", "code": "remote"},
            status_code=403,
        )
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001 — an empty body answers every open one
        payload = {}
    titles = payload.get("titles") if isinstance(payload, dict) else None
    if titles is not None and (
        not isinstance(titles, list) or not all(isinstance(t, str) for t in titles)
    ):
        return JSONResponse(
            {"error": "titles must be a list of names"}, status_code=400
        )
    try:
        out = await asyncio.to_thread(_limit_switch.answer, batch_id, op, titles)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except _limit_switch.TryAgain as err:
        return JSONResponse({"error": str(err), "code": "busy"}, status_code=503)
    except KeyError:
        return JSONResponse(
            {
                "error": "That question is no longer waiting: it was answered, "
                "or the limit is over",
                "code": "gone",
            },
            status_code=404,
        )
    return JSONResponse(out)
