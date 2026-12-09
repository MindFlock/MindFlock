"""Guard hooks the person configures (``core.user_guards``; docs/web-api.md,
*Guard hooks*).

* ``GET /api/user-guards`` — the hooks, each with its last run, the events,
  and the recent denials and failures.
* ``PUT /api/user-guards`` — replace the list: ``{"hooks": [{"event",
  "command", "timeout"?, "fail"?, "name"?, "enabled"?, "id"?}]}``.
* ``POST /api/user-guards/test`` — run one hook on a sample event: ``{"id"}``
  (a saved hook) or ``{"hook": {...}}`` (one not saved yet). Nothing is
  created, launched or sent.

All three are owner-only (``auth.may_configure``, as red zones and Settings
are): a hook runs a command on this machine before every create, launch or
prompt. No MCP tool reads or writes them, and nothing reads them from a
repository.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import user_guards as _guards

router = APIRouter()


async def _owner(request: Request) -> bool:
    try:
        from backend.web.core import auth as _auth

        return bool(await _auth.may_configure(request.scope))
    except Exception:  # noqa: BLE001 — fail closed
        return False


def _refused() -> JSONResponse:
    from backend.web.core import auth as _auth

    return _auth.configure_refused()


def _listing() -> dict:
    hooks = _guards.load()
    last = _guards.status()
    for h in hooks:
        h["last"] = last.get(h["id"])
    return {
        "hooks": hooks,
        "events": list(_guards.EVENTS),
        "recent": _guards.recent(),
        "defaults": {"timeout": _guards.DEFAULT_TIMEOUT, "fail": "open"},
    }


@router.get("/api/user-guards")
async def get_user_guards(request: Request) -> JSONResponse:
    if not await _owner(request):
        return _refused()
    return JSONResponse(await asyncio.to_thread(_listing))


@router.put("/api/user-guards")
async def put_user_guards(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    if not await _owner(request):
        return _refused()
    hooks, err = _guards.validate((payload or {}).get("hooks"))
    if err:
        return JSONResponse({"error": err}, status_code=400)
    try:
        await asyncio.to_thread(_guards.save, hooks)
    except OSError as e:
        return JSONResponse({"error": "could not save: %s" % e}, status_code=500)
    return JSONResponse(await asyncio.to_thread(_listing))


@router.post("/api/user-guards/test")
async def test_user_guard(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    if not await _owner(request):
        return _refused()
    p = payload or {}
    if isinstance(p.get("hook"), dict):
        hooks, err = _guards.validate([p["hook"]])
        if err:
            return JSONResponse({"error": err}, status_code=400)
        hook = hooks[0]
    else:
        hid = str(p.get("id") or "")
        hook = next((h for h in _guards.load() if h["id"] == hid), None)
        if hook is None:
            return JSONResponse({"error": "no such hook"}, status_code=404)
    return JSONResponse(await asyncio.to_thread(_guards.try_hook, hook))
