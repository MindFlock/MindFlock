"""The first start (``core.first_start``; docs/web-api.md "First start").

* ``GET /api/first-start`` → ``{due, agent: {name, label, state, install},
  project: {path, name, kept, commits, files} | null, git}``; ``{due:
  false}`` alone once anything was ever started.
* ``POST /api/first-start/project`` ``{path}`` → the same body: ``path`` (a git
  folder) is where Home starts the first session.
* ``POST /api/first-start/scratch`` → the same body plus ``made``: a new git
  project in the home folder, kept as that place.
* ``POST /api/first-start/commit`` ``{path}`` → the same body: a repo with no
  commits gets its files saved as its first commit.

Every POST is owner only (``auth.may_configure``, 403) and answers ``{error}``
with 400 / 409 / 500 when refused. Routes only translate HTTP into core calls.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import auth as _auth
from backend.web.core import first_start as _fs

router = APIRouter()


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 — a bad body reads as empty
        body = {}
    return body if isinstance(body, dict) else {}


async def _run(fn, *args) -> JSONResponse:
    try:
        return JSONResponse(await asyncio.to_thread(fn, *args))
    except _fs.FirstStartError as err:
        return JSONResponse({"error": str(err)}, status_code=err.status)


@router.get("/api/first-start")
async def first_start() -> JSONResponse:
    return JSONResponse(await asyncio.to_thread(_fs.facts))


@router.post("/api/first-start/project")
async def first_start_project(request: Request) -> JSONResponse:
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    return await _run(_fs.keep, str((await _body(request)).get("path") or ""))


@router.post("/api/first-start/scratch")
async def first_start_scratch(request: Request) -> JSONResponse:
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    return await _run(_fs.scratch)


@router.post("/api/first-start/commit")
async def first_start_commit(request: Request) -> JSONResponse:
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    return await _run(_fs.first_commit, str((await _body(request)).get("path") or ""))
