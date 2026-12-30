"""Start right's own route (``core.start_right``; docs/web-ui.md "Home ›
Start right").

* ``GET /api/start-right/proof/{session}`` → the page the Start right route's
  last stop wrote in that session's worktree (``.mindflock_proof/index.html``),
  served sandboxed: an agent wrote it, so it gets no scripts, no same-origin
  rights and nothing from outside (``Content-Security-Policy: sandbox``,
  pictures as ``data:`` only). 404 when the session or the page is not
  there, 403 for a guest link.

The offer, the interview and the notes are presses on a Home leg
(``POST /api/home/leg`` acts just / full / answer / skip / yes →
``POST /api/dispatch/{batch}/{piece}/start``).
"""

from __future__ import annotations

import asyncio
import os

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from backend.web.core import guests as _guests
from backend.web.core import start_right as _sr

router = APIRouter()

#: The page may be large (pictures inline); past this it is refused.
PROOF_MAX = 32 * 1024 * 1024

_CSP = (
    "sandbox; default-src 'none'; img-src data:; media-src data:; "
    "style-src 'unsafe-inline'; font-src data:"
)


def _row(title: str) -> dict:
    """The session row by title (module-level: tests replace it)."""
    return _sr.session_row(title)


@router.get("/api/start-right/proof/{session}")
async def start_right_proof(session: str, request: Request):
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    row = await asyncio.to_thread(_row, session)
    path = _sr.proof_path(_sr.folder_of(row)) if row else ""
    if not path:
        return JSONResponse(
            {"error": "no page that shows it working yet"}, status_code=404
        )
    try:
        if os.path.getsize(path) > PROOF_MAX:
            return JSONResponse({"error": "the page is too large"}, status_code=413)
        with open(path, "rb") as fh:
            body = fh.read()
    except OSError:
        return JSONResponse(
            {"error": "no page that shows it working yet"}, status_code=404
        )
    return HTMLResponse(
        body,
        headers={
            "Content-Security-Policy": _CSP,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
        },
    )
