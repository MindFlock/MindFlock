"""The danger list's routes (core.danger_list, core.auto_answer).

* ``GET /api/danger-list`` → ``{list, default, built_in}``: the list in
  force, the default (for Settings' reset) and the built-in group ids.
* ``PUT /api/danger-list`` body: the list (``{auto_yes?, groups?,
  mcp_verbs?}``; a key left out keeps its default) or ``{"reset": true}``
  → ``{list}``; 400 ``{error}`` when it can't be saved. A person only: an
  agent, a guest link or an answer-only phone is 403.
* ``GET /api/danger-list/answered?session=<title>`` → ``{counts: {title:
  n}, session?, items?: [{at, what, words}]}``: what MindFlock answered Yes
  by itself, a count per session and one session's lines, newest first.
  GET only.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import auto_answer as _auto_answer
from backend.web.core import danger_list as _danger_list
from backend.web.core import guests as _guests
from backend.web.core import home_agent as _home_agent
from backend.web.core import phone_gate as _phone_gate

router = APIRouter()


def _person_only(request: Request) -> Optional[JSONResponse]:
    if _guests.scope_guest(request.scope) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    if _phone_gate.is_answer_only(request.scope):
        return JSONResponse(
            {"error": _phone_gate.ANSWER_ONLY_REFUSAL, "code": "answer_only"},
            status_code=403,
        )
    if _home_agent.from_agent(request.scope):
        return JSONResponse(
            {
                "error": "Only a person can change the danger list.",
                "code": "person_only",
            },
            status_code=403,
        )
    return None


@router.get("/api/danger-list")
async def get_danger_list() -> JSONResponse:
    data = await asyncio.to_thread(_danger_list.load)
    return JSONResponse(
        {
            "list": data,
            "default": _danger_list.default(),
            "built_in": list(_danger_list.BUILT_IN),
        }
    )


@router.put("/api/danger-list")
async def put_danger_list(request: Request) -> JSONResponse:
    refused = _person_only(request)
    if refused is not None:
        return refused
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "send the list as JSON"}, status_code=400)
    if isinstance(body, dict) and body.get("reset") is True:
        body = None
    data, err = await asyncio.to_thread(_danger_list.save, body)
    if err:
        return JSONResponse({"error": err}, status_code=400)
    return JSONResponse({"list": data})


@router.get("/api/danger-list/answered")
async def get_answered(session: str = "") -> JSONResponse:
    got = await asyncio.to_thread(_auto_answer.answered, session.strip())
    return JSONResponse(got)
