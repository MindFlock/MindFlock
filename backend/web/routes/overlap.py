"""Two sessions, one file: the order (core.overlap, T-178).

* ``POST /api/overlap/order`` ``{first, second}`` → ``{ok, order: {first,
  second, paths, at}}``: ``first`` goes first. Nothing is merged; when
  ``first``'s PR is merged, ``second`` gets one message to rebase and redo
  its change on top. The files are the ones the two change NOW, as the
  server computed them for the overlap card, never the caller's.
  **404** ``{code: "gone"}`` when the two no longer change a file in common
  (one landed or reverted it). The overlap card's Yes and its "Or: … goes
  first" post here, through ``POST /api/decisions/{id}/{op}``.

A guest link gets 403.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import guests as _guests
from backend.web.core import overlap as _overlap

router = APIRouter()


@router.post(_overlap.ORDER_PATH)
async def overlap_order(request: Request) -> JSONResponse:
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    if not isinstance(body, dict):
        return JSONResponse({"error": "expected an object"}, status_code=400)
    first, second = body.get("first"), body.get("second")
    if not isinstance(first, str) or not isinstance(second, str):
        return JSONResponse({"error": "first and second are names"}, status_code=400)
    entry = await asyncio.to_thread(_overlap.order, first, second)
    if entry is None:
        return JSONResponse(
            {
                "error": "These two no longer change a file in common",
                "code": "gone",
            },
            status_code=404,
        )
    return JSONResponse({"ok": True, "order": entry})


# The rebase message goes the moment a first session's PR merges (off under
# pytest: a test that wants it calls ``watch()``).
try:
    from backend.web.core import restart as _restart

    if not _restart._under_pytest():
        _overlap.watch()
except Exception:  # noqa: BLE001
    pass
