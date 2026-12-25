"""A changed file's facts: ``GET /api/instances/{title}/diff/facts``.

The Diff tab's "also changed by billing-export" and "3 files import it"
(SPEC §5.4, OD-82). The work is :func:`backend.web.core.file_facts.facts`;
this route only reads the session, runs it off the event loop and, for a
guest link, drops the names of sessions the link does not reach.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import file_facts as _file_facts
from backend.web.core import guests as _guests
from backend.web.routes import _server

router = APIRouter()


@router.get("/api/instances/{title}/diff/facts")
async def diff_facts(title: str, request: Request) -> JSONResponse:
    srv = _server()
    if not srv.git_available():
        return srv._no_git_response()
    inst, wt, err = srv._wt_or_409(title)
    if err is not None:
        return err
    try:
        out = await asyncio.to_thread(_file_facts.facts, inst, wt)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": str(e)}, status_code=500)
    guest = _guests.scope_guest(request)
    if guest is not None:
        out = _file_facts.for_guest(out, _guests.reach(guest))
    return JSONResponse(out)
