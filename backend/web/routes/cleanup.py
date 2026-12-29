"""Disk cleanup: the worktree garbage collector's routes
(``core.worktree_gc_driver``; docs/web-api.md, *Disk cleanup*).

* ``GET /api/cleanup`` — the last report (``?refresh=1`` starts a fresh scan;
  ``fetch=0``: without refreshing the base branches first, ``size=0``:
  cached sizes only).
* ``POST /api/cleanup/collect`` — remove every provably safe item now.
* ``GET /api/cleanup/inspect?id=`` — a look inside one folder whose files
  can't be checked (counts, newest change, top-level entries, files that
  look like work, what git can still tell); on request, never in a scan.
* ``POST /api/cleanup/remove`` — remove one item; one that holds work needs
  ``confirm`` and has its work saved first; one whose files can't be
  checked needs ``even_unchecked`` (deleted for good) unless its look
  inside found nothing that could be lost.
* ``POST /api/cleanup/settings`` — ``cleanup.mode`` / ``cleanup.after_days``.
* ``POST /api/cleanup/dismiss`` — "ignore this one" (``{id, undo?}``): the
  item is neither offered nor collected until its state changes.

Everything that removes, configures or looks inside a folder is owner-only,
like the update routes.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import worktree_gc_driver as _driver
from backend.web.routes import _server

router = APIRouter()


async def _owner(request: Request) -> bool:
    try:
        from backend.web.core import auth as _auth

        return bool(await _auth.privileged(request.scope))
    except Exception:  # noqa: BLE001 — fail closed
        return False


def _refused() -> JSONResponse:
    return JSONResponse(
        {"error": "disk cleanup can only be run by this computer's owner"},
        status_code=403,
    )


@router.get("/api/cleanup")
async def get_cleanup(refresh: int = 0, fetch: int = 1, size: int = 1) -> JSONResponse:
    rep = await asyncio.to_thread(
        _driver.report,
        _server(),
        refresh=bool(refresh),
        fetch=bool(fetch),
        measure=bool(size),
    )
    return JSONResponse(rep)


@router.post("/api/cleanup/collect")
async def post_cleanup_collect(request: Request) -> JSONResponse:
    if not await _owner(request):
        return _refused()
    srv = _server()
    res = await asyncio.to_thread(_driver.collect_now, srv)
    return JSONResponse({"ok": True, **res})


@router.get("/api/cleanup/inspect")
async def get_cleanup_inspect(request: Request, id: str = "") -> JSONResponse:
    if not await _owner(request):
        return _refused()
    if not id:
        return JSONResponse({"error": "id is required"}, status_code=400)
    res = await asyncio.to_thread(_driver.inspect_item, _server(), id)
    if res.get("missing"):
        return JSONResponse(res, status_code=404)
    return JSONResponse(res, status_code=200 if res.get("ok") else 422)


@router.post("/api/cleanup/remove")
async def post_cleanup_remove(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    if not await _owner(request):
        return _refused()
    body = payload if isinstance(payload, dict) else {}
    item_id = str(body.get("id") or "")
    if not item_id:
        return JSONResponse({"error": "id is required"}, status_code=400)
    res = await asyncio.to_thread(
        _driver.remove_item,
        _server(),
        item_id,
        confirm=bool(body.get("confirm")),
        even_unchecked=body.get("even_unchecked") is True,
    )
    if res.get("missing"):
        return JSONResponse(res, status_code=404)
    if res.get("needs_confirm"):
        return JSONResponse(res, status_code=409)
    return JSONResponse(res, status_code=200 if res.get("ok") else 422)


@router.post("/api/cleanup/settings")
async def post_cleanup_settings(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    if not await _owner(request):
        return _refused()
    body = payload if isinstance(payload, dict) else {}
    from backend.config.settings import SettingsUnreadable, UNREADABLE_HINT

    try:
        out = await asyncio.to_thread(
            _driver.set_settings, body.get("mode"), body.get("after_days")
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except SettingsUnreadable:
        return JSONResponse({"error": UNREADABLE_HINT}, status_code=409)
    return JSONResponse(out)


@router.post("/api/cleanup/dismiss")
async def post_cleanup_dismiss(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Disk cleanup's "ignore this one": ``{id, undo?}`` — the item stops
    being offered or collected until it changes (keyed by a fingerprint of
    its state, core.worktree_gc_driver.dismiss). 404 when the id isn't in
    the last report."""
    if not await _owner(request):
        return _refused()
    body = payload if isinstance(payload, dict) else {}
    item_id = str(body.get("id") or "")
    if not item_id:
        return JSONResponse({"error": "id is required"}, status_code=400)
    res = await asyncio.to_thread(_driver.dismiss, item_id, undo=bool(body.get("undo")))
    if res.get("missing"):
        return JSONResponse(res, status_code=404)
    return JSONResponse(res)


# Finished work's folders (core.finished_tidy_driver): the one offer for what
# was there before this version, its list, Clear it and Not now.


@router.get("/api/cleanup/finished")
async def get_cleanup_finished(refresh: int = 0) -> JSONResponse:
    from backend.web.core import finished_tidy_driver as _tidy

    res = await asyncio.to_thread(_tidy.status, _server(), refresh=bool(refresh))
    return JSONResponse(res)


@router.post("/api/cleanup/finished/clear")
async def post_cleanup_finished_clear(request: Request) -> JSONResponse:
    if not await _owner(request):
        return _refused()
    from backend.web.core import finished_tidy_driver as _tidy

    return JSONResponse(await asyncio.to_thread(_tidy.clear_backlog, _server()))


@router.post("/api/cleanup/finished/not-now")
async def post_cleanup_finished_not_now(request: Request) -> JSONResponse:
    if not await _owner(request):
        return _refused()
    from backend.web.core import finished_tidy_driver as _tidy

    return JSONResponse(await asyncio.to_thread(_tidy.not_now))
