"""A move a person asked for, kept by the server until the session's next
pause, and "Never move this one" (core.move_wait; SPEC §13.1.1, T-188).

* ``POST /api/instances/{title}/move-to`` — ``{device, label?, from?,
  unchecked_ok?}``: keep a move to ``device`` until the session's next
  pause → 202 ``{"move": row}`` (the row's ``move``: ``{pinned, wait}``).
  409 ``{code: "pinned"}`` for a pinned session; the device's own refusal
  (``no_device``, ``same_device``, …) otherwise.
* ``POST /api/instances/{title}/move-to/cancel`` → 200 ``{"move": row}``; 409
  ``{code: "too_late"}`` once the session here is closing.
* ``POST /api/instances/{title}/move-to/anyway`` — the person here says Move
  anyway to what the server couldn't check → 200 ``{"move": row}``.
* ``POST /api/instances/{title}/never-move`` — ``{pinned: bool}`` → 200
  ``{"move": row}``.
* ``GET  /api/placement/waiting`` → ``{"waits": {title: wait}}``.
* ``GET  /api/placement/come-back`` → ``{mode, ok, ok_for, moves}`` (T-110:
  Coming back, and the sessions the ladder moved away that may come back);
  ``PUT`` ``{mode: "auto" | "ask" | "never"}`` → the same.

All of it is for this device's own UI and agents (never a guest link, never
over the device link). ``unchecked_ok`` counts only from the person here.

Background (off under pytest): core.move_wait.loop, which starts each kept
move at its session's pause.
"""

from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from backend.web.core import auth as _auth
from backend.web.core import move_wait as _move_wait
from backend.web.core.send_session import Refusal
from backend.web.routes import placement_moves as _moves


@contextlib.asynccontextmanager
async def _lifespan(_app):
    from backend.web.core import restart as _restart

    task = None
    if not _restart._under_pytest():
        task = asyncio.create_task(_move_wait.loop())
    try:
        yield
    finally:
        if task is not None:
            task.cancel()


router = APIRouter(lifespan=_lifespan)


def _answer(fn, *args, status: int = 200, **kw) -> JSONResponse:
    try:
        got = fn(*args, **kw)
    except Refusal as r:
        return JSONResponse(r.body(), status_code=r.status)
    return JSONResponse({"move": got}, status_code=status)


@router.post("/api/instances/{title}/move-to")
async def post_move(title: str, request: Request) -> JSONResponse:
    refused = await _moves._start_refusal(request)
    if refused is not None:
        return refused
    body = await _moves._body(request)
    ok_anyway = body.get("unchecked_ok") is True and await _moves._person_here(request)
    return await asyncio.to_thread(
        _answer,
        _move_wait.request,
        title,
        str(body.get("device") or "").strip(),
        label=str(body.get("label") or "")[:80],
        by=str(body.get("from") or "")[:40],
        unchecked_ok=ok_anyway,
        status=202,
    )


@router.post("/api/instances/{title}/move-to/cancel")
async def post_move_cancel(title: str, request: Request) -> JSONResponse:
    refused = _moves._refusal(request)
    if refused is not None:
        return refused
    # On the loop: a move under way is stopped by cancelling its task.
    return _answer(_move_wait.cancel, title)


@router.post("/api/instances/{title}/move-to/anyway")
async def post_move_anyway(title: str, request: Request) -> JSONResponse:
    refused = _moves._refusal(request)
    if refused is not None:
        return refused
    if not await _moves._person_here(request):
        return JSONResponse(
            {
                "error": "only the person at this computer can say Move anyway",
                "code": "not_here",
            },
            status_code=403,
        )
    return _answer(_move_wait.anyway, title)


@router.post("/api/instances/{title}/never-move")
async def post_pin(title: str, request: Request) -> JSONResponse:
    refused = _moves._refusal(request)
    if refused is not None:
        return refused
    body = await _moves._body(request)
    return _answer(_move_wait.set_pin, title, body.get("pinned", True) is not False)


@router.get("/api/placement/waiting")
async def get_waiting() -> JSONResponse:
    return JSONResponse({"waits": await asyncio.to_thread(_move_wait.waits)})


@router.get("/api/placement/come-back")
async def get_come_back() -> JSONResponse:
    return JSONResponse(await asyncio.to_thread(_move_wait.come_back_state))


@router.put("/api/placement/come-back")
async def put_come_back(
    request: Request, allowed: bool = Depends(_auth.configure_allowed)
) -> JSONResponse:
    refused = _moves._refusal(request)
    if refused is not None:
        return refused
    if not allowed:
        return _auth.configure_refused()
    body = await _moves._body(request)
    try:
        await asyncio.to_thread(_move_wait.set_come_back, str(body.get("mode") or ""))
    except Refusal as r:
        return JSONResponse(r.body(), status_code=r.status)
    return JSONResponse(await asyncio.to_thread(_move_wait.come_back_state))
