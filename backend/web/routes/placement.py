"""Placement across your devices: the ``/api/placement`` routes and the
session handoff route (docs/placement.md; docs/web-api.md "Placement").

* ``GET  /api/placement/capabilities`` — THIS device's capability report
  (what the others fetch; names only, never a secret).
* ``GET  /api/placement/devices`` — this device's report plus every other
  device's last one, how fresh, how fast the link is; ``auto`` (on/off) and
  ``active`` (Auto is offered: on AND more than one device answering).
* ``POST /api/placement/refresh`` — fetch the others' reports now.
* ``POST /api/placement/decide`` — ``{prompt, repo_path | repo, general,
  program, spawned, placement_hints}`` → the decision (device, the one
  sentence, every candidate). Read-only: decides, starts nothing.
* ``GET/PUT /api/placement/settings`` — placement.json (Auto, moving,
  "sitting here", label, tags, per-repo pins and hints). PUT: owner only.
* ``GET  /api/placement/log`` — the decision log, newest first.
* ``GET  /api/placement/takes`` — the open "Can <device> take sessions…?"
  questions and every device's switches; ``POST /api/placement/takes/{device}``
  ``{answer: yes|no}`` answers one (owner only).

Moving running sessions has its own routes (routes/placement_moves.py).
Background (off under pytest): the report exchange.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Optional

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from backend.web.core import auth as _auth
from backend.web.core import placement as _placement
from backend.web.core import placement_caps as _caps
from backend.web.core import placement_exchange as _exchange
from backend.web.core import placement_log as _log
from backend.web.core import placement_store as _store


@contextlib.asynccontextmanager
async def _lifespan(_app):
    from backend.web.core import restart as _restart

    tasks = []
    from backend.web.core import placement_apply as _apply

    _apply.set_loop(asyncio.get_running_loop())
    if not _restart._under_pytest():
        tasks.append(asyncio.create_task(_exchange.loop()))
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()


router = APIRouter(lifespan=_lifespan)


@router.get("/api/placement/capabilities")
async def get_capabilities(fresh: bool = False) -> JSONResponse:
    return JSONResponse(await asyncio.to_thread(_caps.collect, fresh=bool(fresh)))


def _devices_body() -> dict:
    here = _caps.collect()
    peers = []
    for key, e in sorted(_exchange.peers().items()):
        peers.append(
            {
                "device": key,
                "host": e.get("host") or key,
                "ok": bool(e.get("ok")),
                "stale": bool(e.get("stale")),
                "supported": bool(e.get("supported", True)),
                "rtt_ms": e.get("rtt_ms"),
                "error": e.get("error") or "",
                "fetched_at": e.get("fetched_at"),
                "offline_since": e.get("offline_since") or 0,
                "report": e.get("report"),
            }
        )
    cands = [{"here": True}] + [
        {"here": False, "stale": p["stale"], "supported": p["supported"]} for p in peers
    ]
    store = _store.load()
    return {
        "self": here,
        "peers": peers,
        "auto": store.get("auto"),
        "auto_move": store.get("auto_move"),
        "active": store.get("auto") != "off" and _placement.reachable_count(cands) >= 2,
    }


@router.get("/api/placement/devices")
async def get_devices() -> JSONResponse:
    return JSONResponse(await asyncio.to_thread(_devices_body))


@router.post("/api/placement/refresh")
async def post_refresh() -> JSONResponse:
    await _exchange.refresh_all()
    return JSONResponse(await asyncio.to_thread(_devices_body))


@router.post("/api/placement/decide")
async def post_decide(payload: Optional[dict] = None) -> JSONResponse:
    body = dict(payload or {})

    def _go() -> dict:
        cands = _placement.candidates()
        active = (
            _store.load().get("auto") != "off"
            and _placement.reachable_count(cands) >= 2
        )
        needs = _placement.task_for(body, cands)
        d = _placement.decide(needs, cands)
        d["active"] = active
        return d

    d = await asyncio.to_thread(_go)
    # ``resolve``: also find the repo's checkout ON the picked device (the
    # agents' spawn_session(device="auto") starts it there itself).
    if body.get("resolve") and not d.get("here") and not d.get("blocked"):
        from backend.web.core import placement_apply as _apply

        needs = d.get("needs") or {}
        dev = _apply._device(str(d.get("device") or ""))
        if dev is not None and needs.get("repo") and not needs.get("general"):
            d["target_repo_path"] = await _apply._target_path(dev, needs["repo"])
    return JSONResponse(d)


@router.get("/api/placement/settings")
async def get_settings() -> JSONResponse:
    return JSONResponse(await asyncio.to_thread(_store.load))


@router.get("/api/placement/movable-agents")
async def get_movable_agents() -> JSONResponse:
    """Which agent CLIs a session can move between devices BY ITSELF (an
    automatic move, an accepted proposal, Move it back with no question):
    the ones whose prompt box MindFlock can read, so text typed and not sent
    is never lost (``BaseProvider.reads_input_box``). Every other CLI moves
    only by hand, after the person says Move anyway. → ``{by_itself: [name],
    by_hand: [name]}`` (provider names, sorted)."""
    from backend import providers as _providers

    by_itself, by_hand = [], []
    for p in _providers.all_providers():
        try:
            (by_itself if p.reads_input_box() else by_hand).append(str(p.name))
        except Exception:  # noqa: BLE001
            by_hand.append(str(getattr(p, "name", "") or "?"))
    return JSONResponse({"by_itself": sorted(by_itself), "by_hand": sorted(by_hand)})


@router.put("/api/placement/settings")
async def put_settings(
    payload: Optional[dict] = None, allowed: bool = Depends(_auth.configure_allowed)
) -> JSONResponse:
    if not allowed:
        return _auth.configure_refused()
    if not isinstance(payload, dict):
        return JSONResponse({"error": "a JSON object is required"}, status_code=400)
    saved = await asyncio.to_thread(_store.update, payload)
    return JSONResponse(saved)


@router.get("/api/placement/takes")
async def get_takes() -> JSONResponse:
    def _go() -> dict:
        return {
            "asks": _placement.takes_asks(),
            "targets": _store.load().get("targets") or {},
        }

    return JSONResponse(await asyncio.to_thread(_go))


@router.post("/api/placement/takes/{device}")
async def post_takes(
    device: str,
    payload: Optional[dict] = None,
    allowed: bool = Depends(_auth.configure_allowed),
) -> JSONResponse:
    if not allowed:
        return _auth.configure_refused()
    answer = str((payload or {}).get("answer") or "")
    try:
        got = await asyncio.to_thread(_placement.answer_takes, device, answer)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except KeyError:
        return JSONResponse(
            {"error": "MindFlock never asked about that computer", "code": "unknown"},
            status_code=404,
        )
    return JSONResponse(got)


@router.get("/api/placement/repo-key")
async def get_repo_key(path: str = "") -> JSONResponse:
    """The repo key of a folder of this device (what a pin is keyed by)."""
    return JSONResponse(
        {"path": path, "key": await asyncio.to_thread(_store.repo_key_for_path, path)}
    )


@router.get("/api/placement/log")
async def get_log(limit: int = 100, session: str = "") -> JSONResponse:
    return JSONResponse({"rows": await asyncio.to_thread(_log.rows, limit, session)})
