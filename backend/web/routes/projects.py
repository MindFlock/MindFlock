"""The first run's "Which project?" step (``core.project_pick``; docs/web-api.md).

* ``GET /api/repos/recent`` → ``{"repos": [suggestion + {branch, changed_at,
  github}], "home", "git"}``: the ``/api/repos/suggest`` folders, the git
  repos most recently changed first; ``git`` says whether git is installed
  (without it sessions run in the folder itself).
* ``POST /api/repos/clone`` ``{url, path}`` → **201** one such entry for the
  new clone. **400** ``{error}`` for a URL git would not take, no path or a
  clone that failed (git's own words); **409** when ``path`` already holds
  something; owner only (``auth.may_configure``, 403).

Routes only translate HTTP into core calls.
"""

from __future__ import annotations

import asyncio
import os

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import auth as _auth
from backend.web.core import git_ops as _git_ops
from backend.web.core import project_pick as _pick
from backend.web.core.repo_picker import suggest_repos
from backend.web.routes import _server

router = APIRouter()


@router.get("/api/repos/recent")
async def repos_recent() -> JSONResponse:
    def _gather() -> list:
        srv = _server()
        found = suggest_repos(recent_paths=srv._recent_repo_paths(), cwd=os.getcwd())
        return _pick.with_activity(found)

    return JSONResponse(
        {
            "repos": await asyncio.to_thread(_gather),
            # Resolved like the repo paths are (suggest_repos), so the step
            # can write them from ~.
            "home": os.path.realpath(os.path.expanduser("~")),
            "git": _git_ops.git_available(),
        }
    )


@router.post("/api/repos/clone")
async def repos_clone(request: Request) -> JSONResponse:
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 — a bad body is a 400 below
        body = {}
    body = body if isinstance(body, dict) else {}
    try:
        made = await asyncio.to_thread(
            _pick.clone, str(body.get("url") or ""), str(body.get("path") or "")
        )
    except _pick.CloneError as err:
        return JSONResponse({"error": str(err)}, status_code=err.status)
    return JSONResponse(made, status_code=201)
