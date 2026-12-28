"""Sending to a session: the engine behind the top box's and the work box's
sends (``core.prompt_router``; docs/web-api.md "Sending to a session"). The
paths keep their 0.x ``/api/router`` names (the CLI, the phone and saved
links call them); the window they once served is gone (T-056).

* ``GET /api/router`` → ``{"items": [line, …], "ask_first"}``: the history
  (oldest first, the last 200) and the "Always ask before sending" switch.
* ``POST /api/router/route`` ``{text}`` → the pick, nothing sent:
  ``{"target", "new", "confidence", "reason", "choices", "how", "text",
  "repo"?}``. ``repo`` (a low-confidence or new pick only) is where a new
  session would start: ``core.repo_guess``'s guess.
* ``POST /api/router/send`` ``{text, target? | new: true, repo_path?, how?,
  reason?, confidence?, corrects?, start_anyway?}`` → ``{"item", "result"}``.
  A target gets the text through ``POST /api/instances/{title}/send``
  (``dialog_safe``: a session showing a dialog or the usage-limit menu gets
  it queued, never typed over); ``new`` starts a session through ``POST
  /api/instances`` (the same launch gate: 409 ``memory_confirm`` until
  resent with ``start_anyway``). ``corrects: <id>`` marks that line wrong.
  A send that fails is recorded with its error and answered with the
  instance route's own status.
* ``POST /api/router/settings`` ``{ask_first}`` → the state.
* ``DELETE /api/router`` → the state, history emptied.

403 for a guest link. Routes only translate HTTP into core calls.
"""

from __future__ import annotations

import asyncio
import json
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import auth as _auth
from backend.web.core import guests as _guests
from backend.web.core import prompt_router as _router
from backend.web.core import repo_guess as _repo_guess
from backend.web.core import session_create as _session_create
from backend.web.routes import _server

router = APIRouter()


def _refuse_guest(request: Request) -> Optional[JSONResponse]:
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    return None


def _bad(msg: str) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=400)


def _session_rows(request) -> list:
    """``GET /api/instances``'s rows as it serves them. Blocking;
    module-level so tests replace it."""
    resp = _server().list_instances(request)
    try:
        rows = json.loads(resp.body)
    except Exception:  # noqa: BLE001 — the listing always answers a JSON list
        rows = []
    return rows if isinstance(rows, list) else []


def _route(text: str, rows: list) -> dict:
    """:func:`core.prompt_router.route` by names and shared words. The top
    box, New and the work box ask at every pause in typing, so no agent is
    started to decide. Module-level so tests replace it."""
    return _router.route(text, rows, _router.words_only)


def _guess(text: str) -> Optional[dict]:
    """Where a new session for ``text`` would run (``repo_guess.guess_now``),
    or None. Module-level so tests replace it."""
    try:
        g = _repo_guess.guess_now(text)
    except Exception:  # noqa: BLE001 — the dialog still starts in General
        return None
    if not isinstance(g, dict):
        return None
    out = {k: g.get(k) for k in ("kind", "path", "name", "why")}
    # Whether the guess is sure (the project is named in the text): only a
    # sure guess beats the project you are in (core.work_place).
    out["confident"] = g.get("confident") is True
    return out


def _text(payload) -> str:
    return str((payload or {}).get("text") or "").strip()[: _router.TEXT_MAX]


@router.get("/api/router")
async def router_state(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    return JSONResponse(await asyncio.to_thread(_router.state))


@router.post("/api/router/route")
async def router_route(payload: dict, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    text = _text(payload)
    if not text:
        return _bad("empty message")
    rows = await asyncio.to_thread(_session_rows, request)
    out = await asyncio.to_thread(_route, text, rows)
    if out.get("new") or out.get("confidence") != "high":
        guess = await asyncio.to_thread(_guess, out.get("text") or text)
        if guess is not None:
            out["repo"] = guess
    return JSONResponse(out)


async def _send_to(title: str, text: str, request: Request):
    """``POST /api/instances/{title}/send`` in process → ``(status, body)``."""
    resp = await _server().instance_send(
        title, {"text": text, "dialog_safe": True}, request
    )
    try:
        body = json.loads(resp.body)
    except Exception:  # noqa: BLE001
        body = {}
    return resp.status_code, body if isinstance(body, dict) else {}


async def _start_new(text: str, repo_path: str, start_anyway: bool, request: Request):
    """``POST /api/instances`` in process → ``(status, body)``: a session
    named from the task, in ``repo_path`` (else the guess the New dialog
    pre-selects), the text as its first prompt."""
    base = _session_create.title_from_prompt(text) or "untitled"
    title = await asyncio.to_thread(_session_create.free_title, base)
    payload = {"title": title, "prompt": text}
    if repo_path:
        payload["repo_path"] = repo_path
    else:
        payload["guess_place"] = True
    if start_anyway:
        payload["start_anyway"] = True
    resp = await _session_create.create_requested(
        payload, person=_auth.request_person(request)
    )
    try:
        body = json.loads(resp.body)
    except Exception:  # noqa: BLE001
        body = {}
    body = body if isinstance(body, dict) else {}
    body.setdefault("title", title)
    return resp.status_code, body


@router.post("/api/router/send")
async def router_send(payload: dict, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    payload = payload or {}
    text = _text(payload)
    if not text:
        return _bad("empty message")
    target = str(payload.get("target") or "").strip()
    new = payload.get("new") is True
    if bool(target) == new:
        return _bad("give a target or new: true")
    if new:
        status, body = await _start_new(
            text,
            str(payload.get("repo_path") or "").strip(),
            payload.get("start_anyway") is True,
            request,
        )
        target = str(body.get("title") or "")
    else:
        status, body = await _send_to(target, text, request)
    ok = status < 300
    entry = {
        "text": text,
        "target": target,
        "new": new,
        "how": str(payload.get("how") or "picked")[:20],
        "reason": str(payload.get("reason") or "")[:200],
        "confidence": str(payload.get("confidence") or "")[:10],
        "corrects": str(payload.get("corrects") or "")[:40],
        "repo": str(payload.get("repo_path") or "")[:1000] if new else "",
    }
    if ok:
        entry["status"] = (
            "started" if new else ("queued" if body.get("queued") else "sent")
        )
    else:
        entry["status"] = "failed"
        entry["error"] = str(body.get("error") or "HTTP %d" % status)[:300]
    if not ok and body.get("memory_confirm"):
        # Nothing happened yet: the caller asks "Start anyway?" and resends.
        return JSONResponse({"result": body}, status_code=status)
    item = await asyncio.to_thread(_router.record, entry)
    return JSONResponse(
        {"item": item, "result": body}, status_code=200 if ok else status
    )


@router.post("/api/router/settings")
async def router_settings(payload: dict, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    if not isinstance((payload or {}).get("ask_first"), bool):
        return _bad("ask_first must be true or false")
    return JSONResponse(
        await asyncio.to_thread(_router.set_ask_first, payload["ask_first"])
    )


@router.delete("/api/router")
async def router_clear(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    return JSONResponse(await asyncio.to_thread(_router.clear))
