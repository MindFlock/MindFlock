"""Flock mode: ``POST /api/instances/{title}/flock`` — every prompt to the
session asks for MindFlock workers.

* ``POST /api/instances/{title}/flock {on: bool}`` → ``{flock: bool}``.
  Turning it on writes the session's ``.flock`` file holding the current
  request text (``core.flock_mode``) and, for a CLI whose prompt hook injects
  context (Claude), re-pins the activity hooks so a session launched by an
  older build gets the hook that prints it — Claude Code hot-reloads the file,
  no relaunch. Off removes the file. 400 without a boolean ``on``, 404 unknown
  session. A guest link is refused by the gate (``flock`` is not a guest
  session write).

Another of your devices flips it too: the browser POSTs
``/api/instances/<device>::<title>/flock`` to the server it looks at, whose
proxy (core.remote) relays it here like any per-session write — the flag is
written HERE, on the device that runs the session, and the proxy re-reads
this device's rows before answering so the row's ``flock`` is already right
on the next listing. The relay rides the same permission as a relayed
``/send`` (this device's ``remote_control`` on, the caller holding its token
or fleet key). A ``<device>::<title>`` reaching this route unrelayed (the
proxy never mounted, or a device too old to name) is 409: the flag is never
written for a session this device does not run.

The row's ``flock`` field (``GET /api/instances``) is how clients read it;
there is no event — the rows poll. Routes only translate HTTP into core
calls; the registry lookup and the providers are read through the server
module at call time, so tests that patch ``server._x`` reach them.
"""

from __future__ import annotations

import asyncio
import threading

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.session import tmux
from backend.web.core import flock_mode as _flock_mode
from backend.web.core import remote as _remote
from backend.web.routes import _server

router = APIRouter()


def _set(inst, title: str, on: bool) -> bool:
    """Write the flag (the one thing the answer waits for). The hook re-pin
    is enrichment and can take a moment (it rewrites the worktree's Claude
    settings), so it runs after the answer — the control must flip the
    instant it is clicked, and the flag is what the hook reads at fire time
    anyway."""
    name = tmux.to_mindflock_tmux_name(title)
    state = _flock_mode.set_on(name, on)
    if on:
        threading.Thread(
            target=_repin_hooks, args=(inst, name), name="flock-repin", daemon=True
        ).start()
    return state


def _repin_hooks(inst, name: str) -> None:
    try:
        prov = _server().providers.resolve(getattr(inst, "Program", "") or "")
        if prov.voice_prompt_hook():
            wt = inst.GetWorktreePath() or ""
            if wt:
                prov.install_activity_hooks(wt, name)
    except Exception:  # noqa: BLE001 — the flag is set; hooks are enrichment
        pass


@router.post("/api/instances/{title}/flock")
async def flock_set(title: str, request: Request) -> JSONResponse:
    """Turn Flock mode on or off: ``{"on": bool}`` → ``{"flock": bool}``."""
    if _remote.is_remote_title(title):
        return JSONResponse(
            {"error": "Flock mode is set on the computer that runs the session"},
            status_code=409,
        )
    inst, err = _server()._inst_or_404(title)
    if err is not None:
        return err
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001 — not JSON: a bad body, not a 422
        payload = None
    on = payload.get("on") if isinstance(payload, dict) else None
    if not isinstance(on, bool):
        return JSONResponse({"error": "on must be true or false"}, status_code=400)
    try:
        state = await asyncio.to_thread(_set, inst, title, on)
    except OSError as oerr:
        return JSONResponse(
            {"error": "could not write the flock flag: %s" % oerr}, status_code=500
        )
    return JSONResponse({"flock": state})
