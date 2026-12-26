"""The iPhone app's own calls to the computer (T-153; docs/web-api.md "Phone app").

* ``POST /api/mobile/cards/answer`` ``{id, kind, answer: "yes"|"no", note?}``:
  answers a card from a notification, exactly as the desktop's Yes or No
  does (core.card_answer). 200 ``{ok, outcome}``; 400 ``note_required``,
  ``not_plain`` or ``bad_request``; 404 ``gone``; 409 ``kind``; 403
  ``answer_only`` (and a refused step's own status, with ``step``).
* ``GET /api/mobile/summary``: one small JSON for widgets and Siri
  (core.phone_summary), under 4 KB.
* ``POST /api/mobile/follow`` ``{session, on: true|false}``: follow a
  session as a Live Activity on this phone (core.phone_follow). ``on``:
  200 ``{ok, activity_id}``; 404 ``not_found``; 409 ``too_many`` (8 at
  once), ``no_push``, ``push_off``, ``no_start_address``; 429
  ``rate_limited``; 502 ``relay``. ``off``: 200 ``{ok}``.

All three answer only a paired phone's own sign-in (the gate's phone branch sets
``state.phone``): not the owner's token (an agent's bearer, a browser), not
a guest link, not a call forwarded from another computer (it arrives on the
devices' key), not one of a card's own in-process steps. Anyone else: 403
``not_a_phone``. An answer-only phone may make all three (core.phone_gate's
allow-list): following only watches a session.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import card_answer as _card_answer
from backend.web.core import guests as _guests
from backend.web.core import phone_follow as _phone_follow
from backend.web.core import phone_gate as _phone_gate
from backend.web.core import phone_summary as _phone_summary

router = APIRouter()

#: What a caller that is not a paired phone is told.
NOT_A_PHONE = "Only a paired phone's own sign-in makes this call."


def _refuse_non_phone(request: Request):
    scope = request.scope
    if (
        not _phone_gate.is_phone(scope)
        or _guests.scope_guest(request) is not None
        or scope.get(_phone_gate.CARD_STEP_SCOPE_KEY) is True
    ):
        return JSONResponse(
            {"error": NOT_A_PHONE, "code": "not_a_phone"}, status_code=403
        )
    return None


def _bad(error: str) -> JSONResponse:
    return JSONResponse({"error": error, "code": "bad_request"}, status_code=400)


@router.post("/api/mobile/cards/answer")
async def mobile_card_answer(request: Request) -> JSONResponse:
    refused = _refuse_non_phone(request)
    if refused is not None:
        return refused
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = None
    if not isinstance(body, dict):
        return _bad("expected an object")
    aid, kind, said = body.get("id"), body.get("kind"), body.get("answer")
    if not isinstance(aid, str) or not aid.strip():
        return _bad("id is required")
    if kind not in _card_answer.RELAY_KINDS:
        return _bad("kind must be one of the relay's card kinds")
    if said not in ("yes", "no"):
        return _bad('answer must be "yes" or "no"')
    status, out = await _card_answer.answer(
        request, aid.strip(), kind, said, body.get("note")
    )
    headers = None
    if status == 503:
        headers = {"Retry-After": str(_card_answer.BUSY_RETRY)}
    return JSONResponse(out, status_code=status, headers=headers)


@router.get("/api/mobile/summary")
async def mobile_summary(request: Request) -> JSONResponse:
    refused = _refuse_non_phone(request)
    if refused is not None:
        return refused
    return JSONResponse(await asyncio.to_thread(_phone_summary.summary))


@router.post("/api/mobile/follow")
async def mobile_follow(request: Request) -> JSONResponse:
    refused = _refuse_non_phone(request)
    if refused is not None:
        return refused
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = None
    if not isinstance(body, dict):
        return _bad("expected an object")
    session, on = body.get("session"), body.get("on")
    if not isinstance(session, str) or not session.strip() or len(session) > 200:
        return _bad("session is required")
    if not isinstance(on, bool):
        return _bad("on must be true or false")
    pid = str(request.scope["state"]["phone"])
    status, out, retry = await asyncio.to_thread(
        _phone_follow.follow, pid, session.strip(), on
    )
    headers = {"Retry-After": str(int(retry))} if retry else None
    return JSONResponse(out, status_code=status, headers=headers)
