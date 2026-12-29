"""What a Delete would lose with its branch, asked before the press.

* ``GET /api/delete-check?titles=a,b`` → ``{"sessions": [{"title", "branch",
  "commits", "unsure"?}], "commits": total}``: only the sessions whose
  branch holds commits that are nowhere else (core.branch_keep). The
  confirm says the number and offers "Also delete its branch (2 commits are
  nowhere else)"; without that tick the server keeps the branch anyway.
* ``?closed=<entry id>,…``: the same for Recently closed entries
  (``{"id", "title", "branch", "commits"}`` in ``closed``). Deleting one
  from disk never removes its branch; the question says it stays, and why.

Reads only (a few ``git rev-list`` per session).
"""

from __future__ import annotations

import asyncio
from typing import List

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter()

#: At most this many sessions in one check (the bulk bar's limit is lower).
MAX_TITLES = 100


def check(titles: List[str]) -> dict:
    from backend.web import server as srv
    from backend.web.core import branch_keep as _keep

    out = []
    total = 0
    for title in titles:
        risk = _keep.at_risk(srv.ENGINE.instances.get(title))
        if risk is None:
            continue
        row = {"title": title, **risk}
        out.append(row)
        total += int(risk.get("commits") or 0)
    return {"sessions": out, "commits": total}


def check_closed(ids: List[str]) -> List[dict]:
    """The Recently closed entries ``ids`` whose branch holds commits that
    are nowhere else, as ``{"id", "title", "branch", "commits"}``."""
    from backend.web import server as srv
    from backend.web.core import branch_keep as _keep

    want = set(ids)
    out = []
    for e in srv._load_recently_closed():
        if e.get("id") not in want or e.get("in_place"):
            continue
        wt = ((e.get("data") or {}).get("worktree")) or {}
        if wt.get("is_existing_branch"):
            continue
        branch = str(wt.get("branch_name") or e.get("branch") or "")
        n = _keep.only_here(str(wt.get("repo_path") or ""), branch)
        if n:
            out.append(
                {
                    "id": e["id"],
                    "title": e.get("title") or "",
                    "branch": branch,
                    "commits": n,
                }
            )
    return out


def _names(request: Request, key: str) -> List[str]:
    raw = str(request.query_params.get(key) or "")
    return [t for t in dict.fromkeys(x.strip() for x in raw.split(",")) if t]


@router.get("/api/delete-check")
async def delete_check(request: Request) -> JSONResponse:
    titles, closed = _names(request, "titles"), _names(request, "closed")
    if not (titles or closed) or len(titles) + len(closed) > MAX_TITLES:
        return JSONResponse(
            {"error": "name 1 to %d sessions in titles or closed" % MAX_TITLES},
            status_code=400,
        )

    def both() -> dict:
        out = check(titles) if titles else {"sessions": [], "commits": 0}
        if closed:
            out["closed"] = check_closed(closed)
        return out

    return JSONResponse(await asyncio.to_thread(both))


@router.get("/api/instances/{title}/delete-check")
async def delete_check_one(title: str) -> JSONResponse:
    """The same check for one session, at its own path: what a session on
    another computer is asked through the proxy (``/api/instances/
    <device>::<title>/delete-check`` reaches this route there), so the
    selection bar's one Delete question can name a branch there that holds
    commits nowhere else. A MindFlock from before this route answers 404;
    the question then names that session as one it could not check."""
    return JSONResponse(await asyncio.to_thread(check, [title]))
