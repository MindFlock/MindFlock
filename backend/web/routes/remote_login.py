"""Sign in another of your computers' accounts from here (core.remote_login).

The computer you sit at (the person here only — ``auth.privileged``: never
relayed by another MindFlock, never a paired phone):

* ``POST /api/remote-login`` ``{"device", "agent", "label"}`` → the new
  sign-in (``ref``, ``name``, ``label``, ``state``…); an older computer
  answers 409 ``{"older": true, "error": "Open mac-mini's settings…"}``.
* ``GET /api/remote-login/{ref}`` → its state (``text`` once it is over).
* ``POST /api/remote-login/{ref}/close`` → ends it there.
* ``WS /api/remote-login/{ref}/terminal`` → its terminal (the same wire as
  every terminal: bytes out, keystrokes in, ``{"type": "resize"}``).

The computer that holds the account (only one of the person's own
computers — ``remote_login.member_caller``: the fleet key as the bearer,
from a live member, over a link that says so; the sign-in's id in the
``X-MindFlock-Sign-In`` header):

* ``POST /api/remote-login/host`` ``{"agent", "label", "nonce"}``,
* ``GET /api/remote-login/host/state``, ``POST /api/remote-login/host/close``,
* ``WS /api/remote-login/host/terminal``.

Routes only translate HTTP into core calls; nothing here logs a request.
"""

from __future__ import annotations

from fastapi import APIRouter, Request, WebSocket
from fastapi.responses import JSONResponse

from backend.web.core import auth as _auth
from backend.web.core import phone_gate as _phone_gate
from backend.web.core import remote_login as _rl

router = APIRouter()

_HERE_ONLY = "Only the person at this computer can open a sign-in on another one."


async def _person_here(scope) -> bool:
    try:
        if _phone_gate.is_phone(scope):
            return False
        return bool(await _auth.privileged(scope))
    except Exception:  # noqa: BLE001 — refuse rather than 500
        return False


def _not_yours() -> JSONResponse:
    return JSONResponse({"error": _rl.NOT_YOURS}, status_code=403)


async def _json(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return {}
    return body if isinstance(body, dict) else {}


# --------------------------------------------------------------------------- #
# The computer that holds the account
# --------------------------------------------------------------------------- #
def _host_login(scope):
    caller = _rl.member_caller(scope)
    if not caller:
        return "", None
    return caller, _rl.get(_rl._header(scope, _rl.HEADER), caller)


@router.post(_rl.HOST_START)
async def host_start(request: Request) -> JSONResponse:
    caller = _rl.member_caller(request.scope)
    if not caller:
        return _not_yours()
    out, status = await _rl.host_start(caller, await _json(request))
    return JSONResponse(out, status_code=status)


@router.get(_rl.HOST_STATE)
async def host_state(request: Request) -> JSONResponse:
    caller, rec = _host_login(request.scope)
    if not caller:
        return _not_yours()
    if rec is None:
        return JSONResponse({"error": "no such sign-in"}, status_code=404)
    return JSONResponse(_rl.public(rec))


@router.post(_rl.HOST_CLOSE)
async def host_close(request: Request) -> JSONResponse:
    caller, rec = _host_login(request.scope)
    if not caller:
        return _not_yours()
    if rec is None:
        return JSONResponse({"error": "no such sign-in"}, status_code=404)
    return JSONResponse(await _rl.host_close(rec))


@router.websocket(_rl.HOST_TERMINAL)
async def host_terminal(ws: WebSocket) -> None:
    caller, rec = _host_login(ws.scope)
    if not caller or rec is None:
        await ws.close(code=4403)  # before accept: the handshake is refused
        return
    await ws.accept()
    await _rl.host_terminal(ws, rec)


# --------------------------------------------------------------------------- #
# The computer you sit at
# --------------------------------------------------------------------------- #
@router.post("/api/remote-login")
async def start(request: Request) -> JSONResponse:
    if not await _person_here(request.scope):
        return JSONResponse({"error": _HERE_ONLY}, status_code=403)
    body = await _json(request)
    out, status = await _rl.start(
        str(body.get("device") or "").strip().lower(),
        str(body.get("agent") or "").strip().lower(),
        body.get("label"),
    )
    return JSONResponse(out, status_code=status)


@router.get("/api/remote-login/{ref}")
async def state(ref: str, request: Request) -> JSONResponse:
    if not await _person_here(request.scope):
        return JSONResponse({"error": _HERE_ONLY}, status_code=403)
    f = _rl.near_get(ref)
    if f is None:
        return JSONResponse({"error": "no such sign-in"}, status_code=404)
    return JSONResponse(await _rl.near_state(f))


@router.post("/api/remote-login/{ref}/close")
async def close(ref: str, request: Request) -> JSONResponse:
    if not await _person_here(request.scope):
        return JSONResponse({"error": _HERE_ONLY}, status_code=403)
    f = _rl.near_get(ref)
    if f is None:
        return JSONResponse({"error": "no such sign-in"}, status_code=404)
    return JSONResponse(await _rl.near_close(f))


@router.websocket("/api/remote-login/{ref}/terminal")
async def terminal(ws: WebSocket, ref: str) -> None:
    await ws.accept()
    if not await _person_here(ws.scope):
        await ws.close(code=4403)
        return
    f = _rl.near_get(ref)
    if f is None:
        await ws.close(code=4404)
        return
    await _rl.near_terminal(ws, f)
