"""The "Couldn't do" list (``core.couldnt_do``; docs/web-api.md "Couldn't
do").

* ``GET /api/couldnt-do`` → ``{"items": [Item + newer_models], "counts":
  {unclear, no_check, model_limit, unsorted}, "open"}``; ``?all=1`` keeps
  done and dropped items too. ``newer_models`` is the agent's models offered
  now that the item was not made or last tried with (best first).
* ``GET /api/couldnt-do/draft?session=<title>`` → ``{task, what_went_wrong,
  program, model, repo}``: what the "Couldn't do this…" dialog starts from
  (the session's task, and its last reply or the error its turn ended on).
* ``POST /api/couldnt-do`` ``{task?, what_went_wrong?, reason?, session?}``
  → **201** ``{"item"}``. With a local ``session`` the program, model and
  repo are read from it, and its task when none is given.
* ``PATCH /api/couldnt-do/{id}`` ``{task?, what_went_wrong?, reason?,
  state?}`` → ``{"item"}``.
* ``POST /api/couldnt-do/{id}/drop`` / ``/done`` → ``{"item"}``.
* ``POST /api/couldnt-do/{id}/try`` ``{session, model?}`` → ``{"item"}``: a
  Try again session was started.

400 ``{"error"}`` for a bad body, 404 for an unknown id, 403 for a guest
link. Routes only translate HTTP into core calls.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import couldnt_do as _cd
from backend.web.core import guests as _guests
from backend.web.routes import _server

router = APIRouter()

#: The last reply kept for the dialog's "what went wrong" (its tail).
_REPLY_CHARS = 1500
#: What a PATCH may change.
_PATCHABLE = ("task", "what_went_wrong", "reason", "state")


def _refuse_guest(request: Request) -> Optional[JSONResponse]:
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    return None


def _bad(msg: str) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=400)


def _gone(item_id: str) -> JSONResponse:
    return JSONResponse({"error": "no such item: %s" % item_id}, status_code=404)


def _with_newer(item: dict, cache: dict) -> dict:
    prog = item.get("program") or ""
    if prog not in cache:
        cache[prog] = _cd.models_for(prog)
    item["newer_models"] = _cd.newer_models(item, cache[prog])
    return item


def _local_inst(title: str):
    if not title or "::" in title:
        return None
    return _server().ENGINE.instances.get(title)


def _last_reply(inst, title: str) -> str:
    """The session's newest assistant message (a tail), "" when it has none."""
    try:
        kind, text, *_ = _server()._agent_output(inst, title, "last_reply")
    except Exception:  # noqa: BLE001
        return ""
    if kind != "last_reply":
        return ""  # a screen dump is not a reply
    text = str(text or "").strip()
    if len(text) > _REPLY_CHARS:
        text = "… " + text[-_REPLY_CHARS:]
    return text


def _halt_reason(title: str) -> str:
    """The error the session's last turn ended on (its row's
    ``turn_failure``), "" when none."""
    try:
        from backend.web.core import events as _events

        for row in _events.sessions_snapshot():
            if row.get("title") == title:
                tf = row.get("turn_failure")
                if isinstance(tf, dict):
                    return str(tf.get("message") or tf.get("error") or "")
                return ""
    except Exception:  # noqa: BLE001
        pass
    return ""


@router.get("/api/couldnt-do")
def couldnt_do_list(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    every = (request.query_params.get("all") or "") in ("1", "true", "yes")
    items = _cd.list_items(include_closed=every)
    cache: dict = {}
    out = [_with_newer(i, cache) for i in items]
    opened = [i for i in out if i.get("state") == "open"]
    return JSONResponse(
        {"items": out, "counts": _cd.reason_counts(opened), "open": len(opened)}
    )


@router.get("/api/couldnt-do/draft")
async def couldnt_do_draft(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    title = request.query_params.get("session") or ""
    inst = _local_inst(title)
    if inst is None:
        return JSONResponse(
            {"error": "no session named %s here" % title}, status_code=404
        )
    facts = _cd.session_facts(inst)
    wrong = _halt_reason(title) or await asyncio.to_thread(_last_reply, inst, title)
    return JSONResponse(dict(facts, what_went_wrong=wrong))


@router.post("/api/couldnt-do")
def couldnt_do_add(request: Request, payload: Optional[dict] = None) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    body = payload if isinstance(payload, dict) else {}
    for k in ("task", "what_went_wrong", "reason", "session"):
        if body.get(k) is not None and not isinstance(body.get(k), str):
            return _bad("%s must be a string" % k)
    session = body.get("session") or ""
    facts = _cd.session_facts(_local_inst(session))
    try:
        item = _cd.add(
            task=body.get("task") or facts["task"],
            what_went_wrong=body.get("what_went_wrong") or "",
            reason=body.get("reason") or "",
            session=session,
            repo=facts["repo"],
            program=facts["program"],
            model=facts["model"],
            models_offered=_cd.models_for(facts["program"]),
            source="person",
        )
    except _cd.CouldntDoError as err:
        return _bad(str(err))
    return JSONResponse({"item": _with_newer(item, {})}, status_code=201)


@router.patch("/api/couldnt-do/{item_id}")
def couldnt_do_patch(
    item_id: str, request: Request, payload: Optional[dict] = None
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
        item = _cd.update(item_id, **body)
    except _cd.NotFound:
        return _gone(item_id)
    except (_cd.CouldntDoError, TypeError) as err:
        return _bad(str(err))
    return JSONResponse({"item": _with_newer(item, {})})


def _state_route(item_id: str, request: Request, fn) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    try:
        item = fn(item_id)
    except _cd.NotFound:
        return _gone(item_id)
    return JSONResponse({"item": _with_newer(item, {})})


@router.post("/api/couldnt-do/{item_id}/drop")
def couldnt_do_drop(item_id: str, request: Request) -> JSONResponse:
    return _state_route(item_id, request, _cd.drop)


@router.post("/api/couldnt-do/{item_id}/done")
def couldnt_do_done(item_id: str, request: Request) -> JSONResponse:
    return _state_route(item_id, request, _cd.mark_done)


@router.post("/api/couldnt-do/{item_id}/try")
def couldnt_do_try(
    item_id: str, request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    body = payload if isinstance(payload, dict) else {}
    session, model = body.get("session"), body.get("model") or ""
    if (
        not isinstance(session, str)
        or not session.strip()
        or not isinstance(model, str)
    ):
        return _bad("session (the new session's title) is required; model is a string")
    item = _cd.get(item_id)
    if item is None:
        return _gone(item_id)
    inst = _local_inst(session)
    program = _cd.session_facts(inst)["program"] if inst is not None else ""
    program = program or item.get("program") or ""
    if not model and inst is not None:
        model = str(getattr(inst, "ProfileModel", "") or "")
    try:
        item = _cd.record_try(
            item_id,
            session=session,
            model=model,
            models_offered=_cd.models_for(program),
        )
    except _cd.NotFound:
        return _gone(item_id)
    except _cd.CouldntDoError as err:
        return _bad(str(err))
    return JSONResponse({"item": _with_newer(item, {})})
