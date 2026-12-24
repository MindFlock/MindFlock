"""Every session's listening ports at once (``core.session_ports.fleet``;
docs/web-api.md, *Detected ports*).

* ``GET /api/ports`` → ``{"supported": bool, "source": "proc|lsof|netstat|",
  "at": epoch of the reading or null, "ttl": 30, "sessions": {title:
  [{"port", "loopback", "proc"}]}}`` — this server's own sessions that have
  at least one listening TCP port, lowest port first. The reading is taken
  on demand and reused for 30 s, so polling it is cheap; the web UI polls
  only while its window is visible, and nothing else scans for it.

Not on a guest link's allow-list (core.guests): it names every session, and
a guest sees ports only on the rows its link shows. Routes only translate
HTTP into core calls.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from backend.web.core import session_ports as _session_ports
from backend.web.routes import _server

router = APIRouter()


def _own_titles() -> list:
    try:
        return [str(t) for t in _server().ENGINE.instances.keys() if t]
    except Exception:  # noqa: BLE001
        return []


@router.get("/api/ports")
async def get_ports() -> JSONResponse:
    titles = _own_titles()
    res = await asyncio.to_thread(_session_ports.fleet, titles)
    return JSONResponse(res)
