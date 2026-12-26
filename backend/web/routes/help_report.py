"""Report a problem routes (:mod:`backend.web.core.diagnostics`; SPEC §5.7,
docs/web-api.md "Report a problem").

* ``GET /api/help/report`` — ``{log: {text, lines, removed}, versions,
  repo}``: what the dialog's two attach boxes would add, already cleaned.
* ``POST /api/help/report/compose`` — ``{what, log?, versions?,
  screenshot?}`` → ``{title, body, url, full, removed, screenshot_name}``:
  the exact report. The dialog shows ``body`` before it opens ``url``.
* ``POST /api/help/report/save`` — ``{what, log?, versions?, screenshot?:
  <base64 PNG>}`` → ``{path, screenshot}``: the report written to a file on
  this machine (no network, or the person chose it).
* ``POST /api/help/report/screenshot`` — ``{png: <base64>, name}`` →
  ``{path}``: the window's picture saved for the person to drag into the
  issue (a link cannot carry a picture).

Nothing here sends anything off this machine. Only the owner, on this
device: a guest link and a request another MindFlock relayed are refused.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import diagnostics as _diag

router = APIRouter()

#: The biggest screenshot taken (a 4K window as PNG fits well inside).
MAX_PNG = 20 * 1024 * 1024


def _refusal(request: Optional[Request]) -> Optional[JSONResponse]:
    if request is None:
        return None
    from backend.web.core import guests as _guests
    from backend.web.core import remote as _remote

    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "a problem is reported by the owner, not from a guest invite"},
            status_code=403,
        )
    if _remote.from_remote(request):
        return JSONResponse(
            {"error": "report a problem from the computer you are on"}, status_code=403
        )
    return None


async def _json(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 — empty or not JSON
        return {}
    return body if isinstance(body, dict) else {}


def _png(value) -> bytes:
    """A base64 PNG (a ``data:`` URL or bare), or b"" for none."""
    s = str(value or "")
    if not s:
        return b""
    if s.startswith("data:"):
        s = s.split(",", 1)[-1]
    if len(s) > MAX_PNG * 4 // 3 + 4:
        raise _diag.ReportError("The screenshot is too big to save.")
    try:
        return base64.b64decode(s, validate=True)
    except (binascii.Error, ValueError):
        raise _diag.ReportError("The screenshot could not be read.")


def _compose(body: dict) -> dict:
    shot = _diag.screenshot_name() if body.get("screenshot") else ""
    out = _diag.compose(
        body.get("what"),
        attach_log=body.get("log") is not False,
        attach_versions=body.get("versions") is not False,
        screenshot_name=shot,
    )
    out["screenshot_name"] = shot
    return out


@router.get("/api/help/report")
async def report_get(request: Request) -> JSONResponse:
    no = _refusal(request)
    if no is not None:
        return no
    log = await asyncio.to_thread(_diag.log_tail)
    vers = await asyncio.to_thread(_diag.versions)
    return JSONResponse({"log": log, "versions": vers, "repo": _diag._feedback.REPO})


@router.post("/api/help/report/compose")
async def report_compose(request: Request) -> JSONResponse:
    no = _refusal(request)
    if no is not None:
        return no
    body = await _json(request)
    try:
        out = await asyncio.to_thread(_compose, body)
    except _diag.ReportError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    return JSONResponse(out)


@router.post("/api/help/report/save")
async def report_save(request: Request) -> JSONResponse:
    no = _refusal(request)
    if no is not None:
        return no
    body = await _json(request)
    try:
        png = _png(body.get("screenshot"))
        rep = await asyncio.to_thread(_compose, {**body, "screenshot": bool(png)})
        out = await asyncio.to_thread(
            lambda: _diag.save(rep["title"], rep["full"], screenshot=png)
        )
    except _diag.ReportError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except OSError as err:
        return JSONResponse(
            {"error": "couldn't write the file: %s" % err.strerror}, status_code=500
        )
    return JSONResponse(out)


@router.post("/api/help/report/screenshot")
async def report_screenshot(request: Request) -> JSONResponse:
    no = _refusal(request)
    if no is not None:
        return no
    body = await _json(request)
    try:
        png = _png(body.get("png"))
        if not png:
            raise _diag.ReportError("There is no screenshot to save.")
        out = await asyncio.to_thread(
            lambda: _diag.save_screenshot(png, str(body.get("name") or ""))
        )
    except _diag.ReportError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except OSError as err:
        return JSONResponse(
            {"error": "couldn't write the file: %s" % err.strerror}, status_code=500
        )
    return JSONResponse(out)
