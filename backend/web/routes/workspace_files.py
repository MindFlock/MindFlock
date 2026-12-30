"""The file view's routes: read, list and search a session's workspace, and
one small hand edit (``core.workspace_files``; docs/web-api.md "Workspace
files").

* ``GET /api/instances/{title}/file?path=`` → ``{path, text, lines, sha,
  size, lang, eol, binary, too_big}``; 400 ``{error}`` for a path that is
  not a file of the worktree (absolute, ``..``, ``.git``, a link out).
* ``GET /api/instances/{title}/files`` → ``{files, more}``: tracked and
  untracked files, not ignored ones.
* ``GET /api/instances/{title}/search?q=&regex=0&case=0`` → ``{hits:
  [{path, line, col, text}], files, more, error}``.
* ``POST /api/instances/{title}/file/edit`` ``{path, start, end, text,
  sha}`` → ``{path, sha, start, end, lines, told}``: lines ``start``..
  ``end`` replaced by ``text``; 409 ``{error, stale: true}`` when the file
  changed since ``sha`` was read (nothing written). ``told`` is
  ``"next prompt"``: the agent reads one line about the edit with its next
  prompt (``core.hand_edits``). A guest link cannot edit; nor can a shared
  (peer) folder.

Every route reads the worktree only — no agent CLI is asked anything, so
all 44 are served the same way.
"""

from __future__ import annotations

import asyncio
from typing import Any, Tuple

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import hand_edits as _hand_edits
from backend.web.core import workspace_files as _files
from backend.web.routes import _server

router = APIRouter()


def _worktree(title: str) -> Tuple[Any, str, Any]:
    """``(inst, worktree, error_response)``."""
    srv = _server()
    inst, err = srv._inst_or_404(title)
    if err is not None:
        return None, "", err
    try:
        wt = inst.GetWorktreePath() or ""
    except Exception:  # noqa: BLE001
        wt = ""
    if not wt:
        return inst, "", JSONResponse({"error": "workspace not ready"}, status_code=409)
    return inst, wt, None


def _bad(err: Exception, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": str(err)}, status_code=status)


@router.get("/api/instances/{title}/file")
async def workspace_file(title: str, path: str = "") -> JSONResponse:
    _inst, wt, err = _worktree(title)
    if err is not None:
        return err
    try:
        doc = await asyncio.to_thread(_files.read, wt, path)
    except (ValueError, OSError) as bad:
        return _bad(bad)
    return JSONResponse(doc)


@router.get("/api/instances/{title}/files")
async def workspace_file_list(title: str) -> JSONResponse:
    _inst, wt, err = _worktree(title)
    if err is not None:
        return err
    try:
        doc = await asyncio.to_thread(_files.list_files, wt)
    except (ValueError, OSError) as bad:
        return _bad(bad)
    return JSONResponse(doc)


@router.get("/api/instances/{title}/search")
async def workspace_search(
    title: str, q: str = "", regex: int = 0, case: int = 0
) -> JSONResponse:
    _inst, wt, err = _worktree(title)
    if err is not None:
        return err
    try:
        doc = await asyncio.to_thread(
            _files.search, wt, q, regex=bool(regex), case=bool(case)
        )
    except (ValueError, OSError) as bad:
        return _bad(bad)
    return JSONResponse(doc)


@router.post("/api/instances/{title}/file/edit")
async def workspace_file_edit(title: str, request: Request) -> JSONResponse:
    srv = _server()
    inst, wt, err = _worktree(title)
    if err is not None:
        return err
    peer_err = srv._peer_guard.refusal(inst, "editing a file")
    if peer_err is not None:
        return peer_err
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = None
    if not isinstance(body, dict):
        return _bad(ValueError("a JSON body is required"))
    try:
        done = await asyncio.to_thread(
            _files.edit_lines,
            wt,
            body.get("path"),
            body.get("start"),
            body.get("end"),
            body.get("text"),
            body.get("sha"),
        )
    except _files.Stale as stale:
        return JSONResponse({"error": str(stale), "stale": True}, status_code=409)
    except (ValueError, OSError, UnicodeDecodeError) as bad:
        return _bad(bad)
    # The Diff tab follows the worktree by itself (lib/diffLive): the edit is
    # on screen within a second, with no event of its own.
    _hand_edits.note(title, done["path"], done["start"], done["end"])
    return JSONResponse(dict(done, told="next prompt"))
