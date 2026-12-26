"""The app notify channel: pushes to the MindFlock iPhone app (T-153).

A third channel beside the browser's and ntfy's. The sending is
:mod:`backend.web.core.push_sender`; this addon gives it the server's
lifespan (the proving timer starts with the server, never under pytest
unless a test asks, and stops with it) and the two routes Settings uses:

* ``GET /api/mobile/push`` → ``{on, relay_set, relay_problem, phones:
  [{phone_id, name, push, held, version_message, last_ok_at,
  last_problem}]}``: ``on`` the setting, ``relay_set`` whether a usable relay
  address is known (both: the switch is on), ``relay_problem`` one sentence
  when the address set is refused, ``last_problem`` one plain sentence or
  ``""``. No key, token, uid or push address.
* ``POST /api/mobile/push/test`` ``{phone_id}`` → ``{ok, result, problem}``:
  one harmless notification to that phone, waited for; one per phone every
  10 seconds (429 with ``Retry-After``); 409 while off, with no relay, or
  for a phone with no push keys; 404 for an unknown phone.

Both are for the person at the computer only: a browser's own fetch with
this computer's sign-in, never a bearer call (the iPhone app, the CLI, an
agent's tools), a paired phone, a guest or a request relayed by another
MindFlock (the rule of managing paired phones).
"""

from __future__ import annotations

import asyncio
import math
import os
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import push_pairs, push_sender

from .base import Addon, AppContext

#: Set to 1 to start the proving timer under pytest (a test that asks).
ENV_TIMER = "MINDFLOCK_PUSH_TIMER"

_REFUSED = "only the person at this computer can see or test phone notifications"


def _person_here(request: Request) -> bool:
    """The person at the computer: what managing paired phones requires
    (``server._phone_manager``), and never a phone or a guest."""
    try:
        from backend.web import server as _server
        from backend.web.core import auth as _auth
        from backend.web.core import guests as _guests
        from backend.web.core import phone_gate as _phone_gate

        scope = request.scope
        if _phone_gate.is_phone(scope) or _guests.scope_guest(scope) is not None:
            return False
        if not _server._phone_link_person(scope):
            return False
        return bool(_auth.may_see_own_token(scope, open_gate=True))
    except Exception:  # noqa: BLE001 - refuse on doubt
        return False


def _timer_wanted() -> bool:
    from backend.config import home_guard

    return not home_guard.under_pytest() or os.environ.get(ENV_TIMER) == "1"


class NotifyAppAddon(Addon):
    id = "notify_app"
    label = "Notifications to the MindFlock app"

    def __init__(self, ctx: Optional[AppContext] = None) -> None:
        super().__init__(ctx)
        self._router = self._build_router()
        self._started = False

    @property
    def router(self) -> APIRouter:
        return self._router

    async def on_startup(self, ctx: AppContext) -> None:
        if _timer_wanted() and not self._started:
            push_sender.sender().start()
            self._started = True

    async def on_shutdown(self, ctx: AppContext) -> None:
        if self._started:
            self._started = False
            await asyncio.to_thread(push_sender.sender().stop, 1.0)

    def _build_router(self) -> APIRouter:
        router = APIRouter()

        @router.get("/api/mobile/push")
        async def push_status(request: Request) -> JSONResponse:
            """Settings' view of the app channel (see the module docs)."""
            if not _person_here(request):
                return JSONResponse({"error": _REFUSED}, status_code=403)
            doc = await asyncio.to_thread(push_sender.sender().status)
            return JSONResponse(doc, headers={"Cache-Control": "no-store"})

        @router.post("/api/mobile/push/test")
        async def push_test(request: Request) -> JSONResponse:
            """One harmless notification to one phone (see the module docs)."""
            if not _person_here(request):
                return JSONResponse({"error": _REFUSED}, status_code=403)
            try:
                body = await request.json()
            except Exception:  # noqa: BLE001
                body = None
            pid = body.get("phone_id") if isinstance(body, dict) else None
            if not isinstance(pid, str) or not pid or len(pid) > 128:
                return JSONResponse({"error": "send {phone_id}"}, status_code=400)
            from backend.web.core import mobile_access as _ma

            if pid not in {str(p.get("id")) for p in _ma.list_phones()}:
                return JSONResponse({"error": "no such phone"}, status_code=404)
            s = push_sender.sender()
            on, address, problem = push_sender.SWITCH.read(fresh=True)
            if not on:
                return JSONResponse(
                    {"error": "Notifications to the app are off on this computer."},
                    status_code=409,
                )
            if not address:
                return JSONResponse(
                    {
                        "error": problem
                        or "No push relay address is set on this computer."
                    },
                    status_code=409,
                )
            if not push_pairs.has_push(pid):
                return JSONResponse({"error": push_sender.NO_KEYS}, status_code=409)
            wait = s.may_test(pid)
            if wait > 0:
                secs = max(1, math.ceil(wait))
                return JSONResponse(
                    {"error": "One test every 10 seconds; try again in %d s." % secs},
                    status_code=429,
                    headers={"Retry-After": str(secs)},
                )
            a = await asyncio.to_thread(s.test, pid)
            if a is None:
                return JSONResponse(
                    {
                        "ok": False,
                        "result": "busy",
                        "problem": "This phone has too many notifications on the "
                        "way; try again in a moment.",
                    }
                )
            problem_code = push_sender._problem_of(a) or ""
            sentence = ""
            if a.result is push_sender.Result.OFF:
                sentence = "Notifications to the app are off on this computer."
            elif a.result is push_sender.Result.NO_PUSH:
                sentence = push_sender.NO_KEYS
            elif a.result is not push_sender.Result.SENT:
                sentence = push_sender.PROBLEMS.get(
                    a.code if a.code in push_sender.PROBLEMS else problem_code,
                    push_sender.PROBLEMS["failed"],
                )
            return JSONResponse(
                {
                    "ok": a.result is push_sender.Result.SENT,
                    "result": a.result.value,
                    "problem": sentence,
                }
            )

        return router
