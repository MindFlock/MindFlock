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
* ``POST /api/leftovers/remove`` — the Left over list's Remove (``{ids}``):
  closed sessions' folders, each judged again, moved whole into the
  holding folder (``core/holding.py``).
* ``POST /api/leftovers/put-back`` — ``{ids}`` of held folders: each moves
  back to its own path.
* ``POST /api/leftovers/empty`` — ``{ids, seen}`` or ``{all: true, seen}``:
  Move to Trash — each held folder the dialog listed (``seen``) goes whole
  into the system's Trash by one rename; MindFlock deletes nothing.
* ``POST /api/leftovers/drop-pin`` — ``{ref, seen}``: drop a kept pin (the
  ref only); ``seen`` is what the dialog said only it holds, and more now
  refuses. ``{group, seen}``: every pin one held record left, one Drop
  (judge 15).
* ``POST /api/leftovers/drop-note`` — ``{note, seen}``: drop a worktree note
  kept for its submodules' history (judge 13); ``seen`` is the name the
  dialog named.
* ``POST /api/leftovers/forget`` — ``{ids, seen: {id: name}}`` (Forget it,
  one row) or ``{all: true, seen}`` (Forget all): a folder MindFlock moved
  to the Trash and no longer sees there (judge 14). Its commits and what
  was staged in it are pinned first (Commits kept), then git's note is
  left to git's own prune (judge 15).
* ``POST /api/leftovers/stray-trash`` — ``{id, seen}``: Move to Trash of a
  folder in the holding folder with no record (judge 15).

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
async def post_cleanup_collect(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    if not await _owner(request):
        return _refused()
    srv = _server()
    via = "cli" if isinstance(payload, dict) and payload.get("via") == "cli" else "app"
    res = await asyncio.to_thread(_driver.collect_now, srv, via=via)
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
        via="cli" if body.get("via") == "cli" else "app",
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


@router.post("/api/leftovers/remove")
async def post_leftovers_remove(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """The Left over list's Remove: ``{"ids": [...]}`` (one row, or every
    row for "Remove all that are safe"). Each closed session's folder is
    judged again now and goes only through the door that loses nothing
    (core.finished_tidy_driver.remove_ready) → ``{"removed": [{id, title,
    bytes}], "kept": {id: why}, "bytes"}``. Owner-only."""
    if not await _owner(request):
        return _refused()
    body = payload if isinstance(payload, dict) else {}
    ids = body.get("ids")
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
        return JSONResponse({"error": "ids must be a list of ids"}, status_code=400)
    from backend.web.core import finished_tidy_driver as _tidy

    return JSONResponse(await asyncio.to_thread(_tidy.remove_ready, _server(), ids))


def _ids(payload) -> Optional[list]:
    body = payload if isinstance(payload, dict) else {}
    ids = body.get("ids")
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
        return None
    return ids


@router.post("/api/leftovers/put-back")
async def post_leftovers_put_back(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Put back held folders: ``{"ids": [...]}`` → ``{"back": [{id, path,
    note, title}], "kept": {id: why}}`` (core.finished_tidy_driver.put_back).
    Owner-only."""
    if not await _owner(request):
        return _refused()
    ids = _ids(payload)
    if ids is None:
        return JSONResponse({"error": "ids must be a list of ids"}, status_code=400)
    from backend.web.core import finished_tidy_driver as _tidy

    return JSONResponse(await asyncio.to_thread(_tidy.put_back, _server(), ids))


@router.post("/api/leftovers/empty")
async def post_leftovers_empty(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Move held folders to the Trash: ``{"ids": [...]}`` or ``{"all": true}``,
    with ``seen`` → ``{"emptied": [{id, bytes}], "kept": {id: why}, "bytes"}``.
    Each goes whole into the system's Trash by one rename (core.holding.empty,
    core.os_trash); MindFlock deletes nothing. **409** ``{"error": "in use",
    "others": [names], "in_use": {id: [names]}}`` — nothing moves — while a
    program works inside one of them (:func:`in_use`), until the body says
    ``"anyway": true`` (the card's "Move anyway"). Owner-only."""
    if not await _owner(request):
        return _refused()
    from backend.web.core import finished_tidy_driver as _tidy
    from backend.web.core import holding as _holding

    body = payload if isinstance(payload, dict) else {}
    # ``seen``: {id: n} of the rows the person's dialog listed (n is not
    # read). Required: only those rows move, so an old page, a script or a
    # typo moves nothing no dialog showed.
    raw = body.get("seen")
    if not isinstance(raw, dict):
        return JSONResponse(
            {"error": "seen must list the rows the dialog showed"}, status_code=400
        )
    seen = {}
    for k, v in raw.items():
        if isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool):
            seen[k] = v
    if body.get("all") is True:
        ids = [i for i in await asyncio.to_thread(_holding.all_ids) if i in seen]
    else:
        ids = _ids(payload)
        if ids is None:
            return JSONResponse(
                {"error": "ids must be a list of ids, or all: true"}, status_code=400
            )
    shown = [i for i in ids if i in seen]
    if body.get("anyway") is not True:

        def folders():
            return {i: str((_holding.read(i) or {}).get("folder") or "") for i in shown}

        busy = await asyncio.to_thread(lambda: in_use(folders()))
        if busy is not None:
            return busy
    res = await asyncio.to_thread(_tidy.empty, _server(), shown, seen)
    for i in ids:
        if i not in seen:
            res.setdefault("kept", {})[i] = K_NOT_SHOWN
    return JSONResponse(res)


K_NOT_SHOWN = "the dialog didn't list it: look at it again"


def in_use(folders: dict) -> Optional[JSONResponse]:
    """The **409** of a Move to Trash while programs work inside the folders
    ``{id: folder}`` (judge 17, Z2): one look for all of them
    (:func:`session_reap.cwd_users`, at most a second) → ``{"error": "in
    use", "others": [names], "in_use": {id: [names]}}``; None when nothing
    is there, or when the look couldn't run (nothing is promised then).
    MindFlock never signals them: the folder moves under them only on the
    person's "Move anyway"."""
    from backend.web.core import session_reap

    want = {i: f for i, f in folders.items() if f}
    found, _looked = session_reap.cwd_users(want.values())
    by_id = {
        i: sorted({r["command"] for r in found.get(f) or ()}) for i, f in want.items()
    }
    by_id = {i: n for i, n in by_id.items() if n}
    if not by_id:
        return None
    names = sorted({n for ns in by_id.values() for n in ns})
    return JSONResponse(
        {"error": "in use", "others": names, "in_use": by_id}, status_code=409
    )


@router.post("/api/leftovers/drop-pin")
async def post_leftovers_drop_pin(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Drop a pin Put back kept: ``{"ref": "refs/mindflock/held/…", "seen":
    n}`` → ``{"ok": true}`` or ``{"ok": false, "error": why}`` (409). The
    commits only it holds go with it, so ``seen`` (the count the dialog
    named) is required. Owner-only."""
    if not await _owner(request):
        return _refused()
    body = payload if isinstance(payload, dict) else {}
    ref, seen = body.get("ref"), body.get("seen")
    group = body.get("group")
    if group is not None and (not isinstance(group, str) or not group):
        return JSONResponse({"error": "group must be a group's id"}, status_code=400)
    if group is None and (not isinstance(ref, str) or not ref):
        return JSONResponse({"error": "ref must be a pin's ref"}, status_code=400)
    if not isinstance(seen, int) or isinstance(seen, bool) or seen < 0:
        return JSONResponse(
            {"error": "seen must be the commits the dialog named"}, status_code=400
        )
    from backend.web.core import holding as _holding

    if group is not None:
        # One Drop for every pin one held record left (judge 15, X4).
        why = await asyncio.to_thread(_holding.drop_kept_group, group, seen)
    else:
        why = await asyncio.to_thread(_holding.drop_kept_pin, ref, seen)
    if why:
        return JSONResponse({"ok": False, "error": why}, status_code=409)
    return JSONResponse({"ok": True})


@router.post("/api/leftovers/drop-note")
async def post_leftovers_drop_note(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Drop a worktree note kept for its submodules' history: ``{"note":
    <its admin folder>, "seen": <the name the dialog named>}`` → ``{"ok":
    true}`` or ``{"ok": false, "error": why}`` (409). It unlocks the note and
    git removes it, the submodules' repositories with it. Owner-only."""
    if not await _owner(request):
        return _refused()
    body = payload if isinstance(payload, dict) else {}
    note, seen = body.get("note"), body.get("seen")
    if not isinstance(note, str) or not note:
        return JSONResponse({"error": "note must be a kept note"}, status_code=400)
    if not isinstance(seen, str) or not seen:
        return JSONResponse(
            {"error": "seen must be the name the dialog named"}, status_code=400
        )
    from backend.web.core import holding as _holding

    why = await asyncio.to_thread(_holding.drop_kept_note, note, seen)
    if why:
        return JSONResponse({"ok": False, "error": why}, status_code=409)
    return JSONResponse({"ok": True})


@router.post("/api/leftovers/stray-trash")
async def post_leftovers_stray_trash(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Move to Trash of a folder in the holding folder with no record
    (judge 15, X2: "a folder without its git record"): ``{"id": "<id>/<name>",
    "seen": <the name its row showed>}`` → ``{"ok": true, "bytes"}`` or
    ``{"ok": false, "error"}`` (409), or the 409 of :func:`in_use` until
    ``"anyway": true``. Owner-only."""
    if not await _owner(request):
        return _refused()
    body = payload if isinstance(payload, dict) else {}
    sid, seen = body.get("id"), body.get("seen")
    if not isinstance(sid, str) or not sid or not isinstance(seen, str):
        return JSONResponse(
            {"error": "id and seen (the name its row showed) are needed"},
            status_code=400,
        )
    from backend.web.core import holding as _holding

    if body.get("anyway") is not True:

        def folder():
            row = next((r for r in _holding.strays() if r["id"] == sid), None)
            return {sid: str(row["folder"]) if row else ""}

        busy = await asyncio.to_thread(lambda: in_use(folder()))
        if busy is not None:
            return busy
    n, why = await asyncio.to_thread(_holding.empty_stray, sid, seen)
    if why:
        return JSONResponse({"ok": False, "error": why}, status_code=409)
    return JSONResponse({"ok": True, "bytes": n})


@router.post("/api/leftovers/forget")
async def post_leftovers_forget(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Forget it / Forget all on "No longer in the Trash": ``{"ids": [...],
    "seen": {id: <the name its row showed>}}`` or ``{"all": true, "seen":
    {...}}`` (every row listed now; one whose name isn't in ``seen`` stays)
    → ``{"ok": true, "forgot": [ids], "kept": {id: why}}``. For each: every
    commit git's note names, every entry of its HEAD reflog and what was
    staged in it is pinned (Commits kept), then the note is unlocked and left
    to git's own prune, and the row goes (judge 15, X2). A folder back where
    MindFlock put it is refused (it is a row again). Owner-only."""
    if not await _owner(request):
        return _refused()
    body = payload if isinstance(payload, dict) else {}
    seen = body.get("seen")
    if not isinstance(seen, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in seen.items()
    ):
        return JSONResponse(
            {"error": "seen must map each id to the name its row showed"},
            status_code=400,
        )
    from backend.web.core import holding as _holding

    if body.get("all") is True:
        ids = [r["id"] for r in await asyncio.to_thread(_holding.lost)]
    else:
        ids = body.get("ids")
        if (
            not isinstance(ids, list)
            or not ids
            or not all(isinstance(i, str) and i for i in ids)
        ):
            return JSONResponse(
                {"error": "ids must be the rows to forget"}, status_code=400
            )
    res = await asyncio.to_thread(_holding.forget_many, ids, seen)
    return JSONResponse({"ok": True, **res})


@router.post("/api/cleanup/finished/not-now")
async def post_cleanup_finished_not_now(request: Request) -> JSONResponse:
    if not await _owner(request):
        return _refused()
    from backend.web.core import finished_tidy_driver as _tidy

    return JSONResponse(await asyncio.to_thread(_tidy.not_now))
