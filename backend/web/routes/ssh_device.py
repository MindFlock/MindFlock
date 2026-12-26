"""Add a device over SSH: the ``/api/devices/ssh`` routes.

Settings → Your devices → **Add over SSH** and ``mindflock devices add-ssh``
(:mod:`backend.web.core.ssh_device`, docs/devices.md "Add a device over
SSH"). Every route is the owner's own business on this computer: never
another MindFlock relaying, never through the device tunnel, and it needs
``auth.may_configure`` — the same refusal Reach my devices from anywhere
uses. There is no MCP tool and no agent path to any of it.

Nothing runs on the other computer without an explicit POST naming the step:
``/plan`` is the dry run (every command, nothing run); ``/{id}/step`` with
``{"step": "install" | "start"}`` needs ``"confirm": true`` — the button that
says what will run there sends it.

The routes are mounted under ``/api/devices/ssh`` — a fixed first segment,
so they never collide with ``/api/devices/{device}/…``: the forwarding and
connect routes take a device KEY, and ``ssh`` is refused as one below.
"""

from __future__ import annotations

import contextlib
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import auth as _auth
from backend.web.core import remote as _remote
from backend.web.core import ssh_device as _ssh


@contextlib.asynccontextmanager
async def _lifespan(_app):
    """Boot: adopt the forwards a previous server left running (or start the
    ones that died); stop: tear every forward down. Off under pytest — the
    store there is whatever the test points it at, driven by the test."""
    from backend.web.core import restart as _restart

    if not _restart._under_pytest():
        try:
            _ssh.boot()
        except Exception:  # noqa: BLE001 — never blocks the server's start
            pass
    try:
        yield
    finally:
        try:
            await _ssh.shutdown()
        except Exception:  # noqa: BLE001
            pass


router = APIRouter(lifespan=_lifespan)

#: Steps that change something on the other computer: refused without
#: ``confirm: true`` (the button that names what runs there).
_CHANGES_REMOTE = {"install", "start"}


async def _refusal(request: Request) -> Optional[JSONResponse]:
    if _remote.from_remote(request) or _auth.tunneled(request.scope):
        return JSONResponse(
            {"error": "this can only be changed on the computer itself"},
            status_code=403,
        )
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    return None


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = None
    return body if isinstance(body, dict) else {}


def _bad(err: Exception, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": str(err)}, status_code=status)


@router.get("/api/devices/ssh")
async def ssh_devices(request: Request) -> JSONResponse:
    """``{ssh, devices: [...]}``: every device added over SSH with its steps,
    state and forward. No token is ever in it."""
    refused = await _refusal(request)
    if refused is not None:
        return refused
    return JSONResponse(_ssh.status())


@router.post("/api/devices/ssh/plan")
async def ssh_plan(request: Request) -> JSONResponse:
    """The dry run: ``{target, steps: [{name, what, changes_remote, command,
    script}]}``. Nothing runs."""
    refused = await _refusal(request)
    if refused is not None:
        return refused
    body = await _body(request)
    try:
        sp = _ssh.parse_port(body.get("ssh_port"), None, "the SSH port")
        rp = _ssh.parse_port(
            body.get("remote_port"), _ssh.DEFAULT_REMOTE_PORT, "the MindFlock port"
        )
        how = "background" if body.get("start_how") == "background" else "service"
        return JSONResponse(
            _ssh.plan(
                body.get("target"), sp, rp or _ssh.DEFAULT_REMOTE_PORT, start_how=how
            )
        )
    except _ssh.TargetError as err:
        return _bad(err)


@router.post("/api/devices/ssh")
async def ssh_add(request: Request) -> JSONResponse:
    """Add ``{target, ssh_port?, remote_port?}`` and run the read-only probe.
    The answer is the record with ``probe`` running; poll ``GET``."""
    refused = await _refusal(request)
    if refused is not None:
        return refused
    body = await _body(request)
    if not _ssh.ssh_binary():
        return JSONResponse(
            {
                "error": "ssh isn't installed on this computer — install OpenSSH's client first",
                "code": "no_ssh",
            },
            status_code=409,
        )
    try:
        rec = _ssh.add(
            body.get("target"), body.get("ssh_port"), body.get("remote_port")
        )
    except _ssh.TargetError as err:
        return _bad(err)
    try:
        rec = _ssh.start_step(rec["id"], "probe")
    except _ssh.Busy:
        rec = _ssh.get(rec["id"])
    return JSONResponse(rec)


@router.get("/api/devices/ssh/{dev_id}")
async def ssh_one(dev_id: str, request: Request) -> JSONResponse:
    refused = await _refusal(request)
    if refused is not None:
        return refused
    try:
        return JSONResponse(_ssh.get(dev_id))
    except _ssh.NotFound:
        return JSONResponse({"error": "no such computer"}, status_code=404)


@router.post("/api/devices/ssh/{dev_id}/step")
async def ssh_step(dev_id: str, request: Request) -> JSONResponse:
    """Run one step ``{step, confirm?}`` in the background (409 while
    another runs; 428 ``needs_confirm`` for install/start without
    ``confirm: true``)."""
    refused = await _refusal(request)
    if refused is not None:
        return refused
    body = await _body(request)
    step = str(body.get("step") or "")
    if step not in _ssh.STEPS:
        return JSONResponse({"error": "unknown step"}, status_code=400)
    if step in _CHANGES_REMOTE and body.get("confirm") is not True:
        return JSONResponse(
            {
                "error": "this runs a command on the other computer — confirm it first",
                "code": "needs_confirm",
            },
            status_code=428,
        )
    try:
        return JSONResponse(_ssh.start_step(dev_id, step))
    except _ssh.NotFound:
        return JSONResponse({"error": "no such computer"}, status_code=404)
    except _ssh.Busy:
        return JSONResponse(
            {"error": "a step is already running for it", "code": "busy"},
            status_code=409,
        )


@router.post("/api/devices/ssh/{dev_id}/remove")
async def ssh_remove(dev_id: str, request: Request) -> JSONResponse:
    """Stop the forward and unpair; ``{stop_server: true}`` also stops the
    server this flow started there. Never uninstalls anything there."""
    refused = await _refusal(request)
    if refused is not None:
        return refused
    body = await _body(request)
    try:
        return JSONResponse(
            await _ssh.remove(dev_id, stop_server=body.get("stop_server") is True)
        )
    except _ssh.NotFound:
        return JSONResponse({"error": "no such computer"}, status_code=404)
