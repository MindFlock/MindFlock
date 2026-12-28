"""The idea backlog (``core.idea_backlog``; docs/web-api.md "Ideas").

* ``GET /api/ideas`` → ``{"ideas": [Idea + session_open], "settings",
  "status_line", "ready", "rule", "running", "usage": {five_hour, weekly},
  "auto_kept"}``. ``status_line`` is the picker's own reason, right now;
  ``auto_kept``: the switch is on only because the backlog predates 1.0.
* ``POST /api/ideas`` ``{text | texts: [str], repo?, session?, route?}`` →
  **201** ``{"ideas": [Idea]}`` (added at the bottom of the line).
* ``PATCH /api/ideas/{id}`` ``{text?, repo?, note?, status?, route?}`` →
  ``{"idea"}``; ``status``: waiting (back in line), done, dropped;
  ``route``: the route it starts on ("" = Just the agent).
* ``DELETE /api/ideas/{id}`` → ``{"ok": true}``.
* ``POST /api/ideas/reorder`` ``{ids: [id]}`` → ``{"ideas"}``: the waiting
  ideas in that order.
* ``POST /api/ideas/{id}/start`` ``{route?}`` → **202** ``{"idea",
  "session"}``: Start now (no free-cycles check; the person asked), on the
  idea's route or on ``route`` for this start only.
* ``POST /api/ideas/{id}/done`` → ``{"idea"}``.
* ``GET`` / ``PUT /api/ideas/settings`` ``{auto?, session_limit?,
  weekly_limit?, max_running?}`` → the settings.

400 ``{"error"}`` for a bad body, 404 for an unknown id, 409 when Start now
finds the idea already started, 403 for a guest link. Routes only translate
HTTP into core calls.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from backend.web.core import auth as _auth
from backend.web.core import guests as _guests
from backend.web.core import idea_backlog as _ib
from backend.web.routes import _server

router = APIRouter()

_PATCHABLE = ("text", "repo", "note", "status", "route")


def _refuse_guest(request: Request) -> Optional[JSONResponse]:
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    return None


def _bad(msg: str) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=400)


def _gone(idea_id: str) -> JSONResponse:
    return JSONResponse({"error": "no such idea: %s" % idea_id}, status_code=404)


def _open_titles() -> set:
    try:
        return set(_server().ENGINE.instances)
    except Exception:  # noqa: BLE001
        return set()


def _with_open(ideas: list) -> list:
    live = _open_titles()
    return [
        dict(i, session_open=bool(i["session"]) and i["session"] in live) for i in ideas
    ]


def _listing() -> dict:
    out = _ib.status_now()
    out["ideas"] = _with_open(_ib.list_ideas())
    out["settings"] = _ib.get_settings()
    out["auto_kept"] = _ib.auto_kept()
    return out


@router.get("/api/ideas")
async def ideas_list(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    return JSONResponse(await asyncio.to_thread(_listing))


@router.post("/api/ideas")
def ideas_add(request: Request, payload: Optional[dict] = None) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    body = payload if isinstance(payload, dict) else {}
    texts = body.get("texts")
    if texts is None:
        texts = [body.get("text")]
    if not isinstance(texts, list) or not texts:
        return _bad("text (one idea) or texts (several) is required")
    source = body.get("session") or "person"
    if not isinstance(source, str):
        return _bad("session must be a string")
    try:
        added = _ib.add_many(
            texts,
            repo=body.get("repo") or "",
            source=source,
            route=body.get("route") or "",
        )
    except _ib.IdeaError as err:
        return _bad(str(err))
    return JSONResponse({"ideas": added}, status_code=201)


@router.get("/api/ideas/settings")
def ideas_settings_get(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    return JSONResponse(_ib.get_settings())


@router.put("/api/ideas/settings")
def ideas_settings_put(
    request: Request,
    payload: Optional[dict] = None,
    allowed: bool = Depends(_auth.configure_allowed),
) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    if not allowed:  # "auto" starts agents by itself, here or elsewhere
        return _auth.configure_refused()
    try:
        return JSONResponse(_ib.put_settings(payload if payload is not None else {}))
    except _ib.IdeaError as err:
        return _bad(str(err))


@router.post("/api/ideas/reorder")
def ideas_reorder(request: Request, payload: Optional[dict] = None) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    body = payload if isinstance(payload, dict) else {}
    try:
        ideas = _ib.reorder(body.get("ids"))
    except _ib.IdeaError as err:
        return _bad(str(err))
    return JSONResponse({"ideas": _with_open(ideas)})


@router.patch("/api/ideas/{idea_id}")
def ideas_patch(
    idea_id: str, request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    body = payload if isinstance(payload, dict) else {}
    if not body:
        return _bad("nothing to change")
    unknown = sorted(k for k in body if k not in _PATCHABLE)
    if unknown:
        return _bad("can't change %s" % ", ".join(unknown))
    try:
        idea = _ib.update(idea_id, **body)
    except _ib.NotFound:
        return _gone(idea_id)
    except _ib.IdeaError as err:
        return _bad(str(err))
    return JSONResponse({"idea": idea})


@router.delete("/api/ideas/{idea_id}")
def ideas_delete(idea_id: str, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    try:
        _ib.delete(idea_id)
    except _ib.NotFound:
        return _gone(idea_id)
    return JSONResponse({"ok": True})


@router.post("/api/ideas/{idea_id}/start")
async def ideas_start(
    idea_id: str, request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    route = payload.get("route") if isinstance(payload, dict) else None
    status, body = await _ib.start_idea(idea_id, auto=False, route=route)
    return JSONResponse(body, status_code=status)


@router.post("/api/ideas/{idea_id}/done")
def ideas_done(idea_id: str, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    try:
        return JSONResponse({"idea": _ib.mark_done(idea_id)})
    except _ib.NotFound:
        return _gone(idea_id)
