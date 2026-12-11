"""Detected listening ports per session (``core.session_ports``;
docs/web-api.md, *Detected ports*).

* ``POST /api/session-ports/visible`` — ``{"titles": [...]}``: the sessions
  this client is showing right now. Only those are scanned (in the
  background, at most every few seconds); their rows' ``listening`` field
  carries what was found on the next ``GET /api/instances``. Answers
  ``{"supported": bool, "watching": n}`` — the ports themselves ride the
  rows, so a guest's row filter applies to them as to everything else.

Titles that are not this server's own sessions are ignored (another device's
rows are that device's to scan).
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from backend.web.core import session_ports as _session_ports
from backend.web.routes import _server

router = APIRouter()

#: At most this many titles per call are taken.
MAX_TITLES = 200


@router.post("/api/session-ports/visible")
def post_visible(payload: Optional[dict] = None) -> JSONResponse:
    raw = (payload or {}).get("titles")
    titles = [str(t) for t in raw[:MAX_TITLES]] if isinstance(raw, list) else []
    try:
        own = set(_server().ENGINE.instances.keys())
    except Exception:  # noqa: BLE001
        own = set()
    titles = [t for t in titles if t in own]
    supported = _session_ports.enabled() and _session_ports.supported()
    watching = _session_ports.watch(titles) if supported and titles else 0
    return JSONResponse({"supported": supported, "watching": watching})
