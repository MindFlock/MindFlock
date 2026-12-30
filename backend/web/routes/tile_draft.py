"""The words in a tile's agent input box (``core.tile_draft``; wave 1.36).

* ``GET  /api/instances/{title}/box`` → ``{"text": str | null}``: what the
  agent's input box holds, typed and not sent. The tile asks only after the
  person's own keys there, one request at a time.
* ``POST /api/instances/{title}/box/take`` ``{text}`` → ``{"taken": bool,
  "why"}``: take exactly those words back out of the box ("Move it there"),
  only when it is safe; ``why`` says in plain words why they were left.
* ``POST /api/instances/{title}/box/put`` ``{text}`` → ``{"put": bool}``:
  type words back into the box, no Enter.
* ``POST /api/instances/{title}/box/undo`` ``{text, sent_to, sent_at}`` →
  ``{"put": bool, "plan", "words"}``: Undo of a move out of this box. The
  words leave ``sent_to`` the way Move it… takes them (still in its queue:
  taken out; its agent on them: told to disregard them; already acted: 409
  ``{"acted": true, "error"}``, nothing changed) and go back in this box.

A session on another computer (``<device>::<title>``) is answered there (the
device proxy); a computer on an older MindFlock answers 404 and its tile
gets no hint. 403 for a guest link; typing into a box someone else drives
is that route's 409. Nothing here logs the words.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import guests as _guests
from backend.web.core import prompt_router as _prompt_router
from backend.web.core import tile_draft as _tile_draft

router = APIRouter()


def _server():
    from backend.web import server

    return server


def _refuse_guest(request: Request) -> Optional[JSONResponse]:
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    return None


def _text(payload) -> str:
    return str((payload or {}).get("text") or "").strip()[: _tile_draft.TEXT_MAX]


@router.get("/api/instances/{title}/box")
async def box_read(title: str, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    inst, err = _server()._inst_or_404(title)
    if err is not None:
        return err
    text = await asyncio.to_thread(_tile_draft.read, title, inst)
    return JSONResponse({"text": text}, headers={"Cache-Control": "no-store"})


@router.post("/api/instances/{title}/box/take")
async def box_take(title: str, payload: dict, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    inst, err = _server()._inst_or_404(title)
    if err is not None:
        return err
    text = _text(payload)
    if not text:
        return JSONResponse({"error": "give text"}, status_code=400)
    driven = _server()._driven_elsewhere(request, title, payload)
    if driven is not None:
        return driven
    taken, why = await asyncio.to_thread(_tile_draft.take, title, inst, text)
    return JSONResponse({"taken": taken, "why": why})


@router.post("/api/instances/{title}/box/put")
async def box_put(title: str, payload: dict, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    _inst, err = _server()._inst_or_404(title)
    if err is not None:
        return err
    text = _text(payload)
    if not text:
        return JSONResponse({"error": "give text"}, status_code=400)
    driven = _server()._driven_elsewhere(request, title, payload)
    if driven is not None:
        return driven
    put = await asyncio.to_thread(_tile_draft.put, title, text)
    return JSONResponse({"put": put})


@router.post("/api/instances/{title}/box/undo")
async def box_undo(title: str, payload: dict, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    _inst, err = _server()._inst_or_404(title)
    if err is not None:
        return err
    payload = payload or {}
    text = _text(payload)
    to = str(payload.get("sent_to") or "").strip()
    if not text or not to or to == title:
        return JSONResponse({"error": "give text and sent_to"}, status_code=400)
    try:
        sent_at = float(payload.get("sent_at") or 0)
    except (TypeError, ValueError):
        sent_at = 0.0
    from backend.web.routes import router as _router_routes

    want = " ".join(text.split())
    plan = ""
    if "::" not in to:
        for item in await asyncio.to_thread(_router_routes._queued_items, to):
            if " ".join(str(item.get("text") or "").split()) == want and item.get("id"):
                await asyncio.to_thread(
                    _router_routes._unqueue_item, to, str(item["id"])
                )
                plan = "unqueued"
                break
    if not plan:
        rows = await asyncio.to_thread(_router_routes._session_rows, request)
        row = next(
            (r for r in rows if isinstance(r, dict) and r.get("title") == to), None
        )
        plan = _prompt_router.move_plan(row, sent_at)
        if plan == "acted":
            return JSONResponse(
                {
                    "acted": True,
                    "plan": plan,
                    "error": "%s already acted on it, so it stays there. Nothing "
                    "was put back." % to,
                },
                status_code=409,
            )
        if plan == "tell":
            status, body = await _router_routes._send_to(
                to, _prompt_router.disregard_words(text), request
            )
            if status >= 300 or body.get("unconfirmed"):
                plan = "tell_failed"
    put = await asyncio.to_thread(_tile_draft.put, title, text)
    name = to.split("::", 1)[-1]
    words = {
        "unqueued": "Taken back from %s: it never reached it." % name,
        "tell": "Taken back: %s was told to disregard it." % name,
        "tell_failed": "Taken back, but %s may not have seen the note to "
        "disregard it: check it." % name,
    }.get(plan, "Taken back.")
    words += " Back in this box." if put else " Couldn't put it back in this box."
    return JSONResponse({"put": put, "plan": plan, "words": words})
