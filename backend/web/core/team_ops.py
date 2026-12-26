"""A team is one thing (SPEC §5.2.2, OD-91, T-180): a lead and its workers
read and act as one unit.

A *team* is a session (the lead) and its direct workers: every session whose
``Parent`` is the lead. Four routes act on it, each built on the one way the
app already does that thing to a single session:

* ``GET  /api/instances/{lead}/team`` — each worker's state (the table's,
  ``backend/words.py state_of``: the same id the sidebar's icon shows), the
  last thing it reported, its changed files; then **the team's changes** in
  one list, a file two members changed marked with both names. ``?light=1``
  leaves the files out (no git), for the close question.
* ``POST /api/instances/{lead}/team/pause`` — every member that is working
  pauses **at the end of its turn** (``core.unattended.pause_at_turn_end``,
  the Running by itself page's Pause): its turn finishes, then the agent
  stops; its work and branch stay. A member that is not working is left as
  it is (it spends nothing).
* ``POST /api/instances/{lead}/team/resume`` — Resume team: a pause still
  waiting for a turn's end is called off, and every paused member starts
  again (``core.unattended.start_row`` / the session's own Resume).
* ``POST /api/instances/{lead}/team/close`` — the lead and its workers close
  together (``core.session_end.end_sessions``, ``wipe=False``: worktrees and
  branches stay, uncommitted files stay in their folders, all of them land
  in Recently closed with one write), so one Undo on the page reopens every
  one of them.

**Left alone, and said so.** A worker this computer cannot act on as part of
the team is never touched and is named with why: one on another computer
(its Undo could not come back here), one being moved between computers
(``core.input_hold``), one in the middle of an account switch
(``core.limit_switch.in_flight``). The answers carry them as ``left: [{title,
why}]`` so the page can say "worker-api is on mac-mini, so it is left alone".

**Who may.** These are the owner's acts. A guest link never reaches them
(``core.guests``: ``team`` is not in ``SESSION_WRITE_OK``, and the routes
refuse a guest scope themselves), and an answer-only phone is
deny-by-default (``core.phone_gate``): neither gets anything new.

The words follow ``docs/vocabulary.md``: "computer", never "device".
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, Iterable, List, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend import words as _words

router = APIRouter()

#: The state ids a member is in as far as Pause team is concerned.
_WORKING = "working"


def _server():
    from backend.web import server as srv

    return srv


# --------------------------------------------------------------------------- #
# Who is in the team
# --------------------------------------------------------------------------- #
def _local_rows() -> List[dict]:
    try:
        from backend.web.core import events

        return events.sessions_snapshot()
    except Exception:  # noqa: BLE001
        return []


def _remote_rows() -> List[dict]:
    try:
        from backend.web.core import remote

        return list(remote.merged_instances())
    except Exception:  # noqa: BLE001
        return []


def _moving_why(title: str) -> str:
    try:
        from backend.web.core import input_hold

        return str(input_hold.reason(title) or "")
    except Exception:  # noqa: BLE001
        return ""


def _switching(title: str) -> bool:
    try:
        from backend.web.core import limit_switch

        return bool(limit_switch.in_flight(title))
    except Exception:  # noqa: BLE001
        return False


def _remote_parent_is(row: dict, lead: str) -> bool:
    """A row from another computer whose parent is ``lead`` here: its own
    computer's sessions are namespaced as ``<its computer>::<title>``
    (core.remote ``_namespace_refs``), so a parent on THIS computer reads
    ``<this computer>::<lead>`` (or ``lead`` from an older peer)."""
    parent = str(row.get("parent") or "")
    if not parent:
        return False
    if parent == lead:
        return True
    head, sep, tail = parent.rpartition("::")
    return bool(sep) and tail == lead and head != str(row.get("device") or "")


def members(
    lead: str,
    rows: Optional[Iterable[dict]] = None,
    remote_rows: Optional[Iterable[dict]] = None,
    instances: Optional[Dict[str, Any]] = None,
    moving_why=None,
    switching=None,
) -> dict:
    """``{"lead", "workers": [titles], "left": [{title, why, computer?}]}``:
    the lead's direct workers this computer acts on, and the ones it leaves
    alone, each with why. Membership is the engine's (``Parent``), the rows
    only add what a worker is doing. Pure but for its defaults."""
    moving_why = moving_why or _moving_why
    switching = switching or _switching
    if instances is None:
        try:
            instances = dict(_server().ENGINE.instances)
        except Exception:  # noqa: BLE001
            instances = {}
    rows = list(_local_rows() if rows is None else rows)
    remote_rows = list(_remote_rows() if remote_rows is None else remote_rows)
    titles = sorted(
        t
        for t, inst in instances.items()
        if t != lead and (getattr(inst, "Parent", "") or "") == lead
    )
    workers: List[str] = []
    left: List[dict] = []
    for t in titles:
        why = moving_why(t)
        if why:
            left.append({"title": t, "why": "is %s, so it is left alone" % why})
            continue
        if switching(t):
            left.append(
                {"title": t, "why": "is switching accounts, so it is left alone"}
            )
            continue
        workers.append(t)
    for r in remote_rows:
        t = str(r.get("title") or "")
        if not t or not _remote_parent_is(r, lead):
            continue
        where = str(r.get("device_label") or r.get("device") or "another computer")
        left.append(
            {
                "title": t,
                "why": "is on %s, so it is left alone" % where,
                "computer": where,
            }
        )
    return {"lead": lead, "workers": workers, "left": left}


def _row_of(title: str, rows: Iterable[dict]) -> dict:
    return next((r for r in rows if r.get("title") == title), {}) or {}


def _report(row: dict) -> Optional[dict]:
    r = row.get("last_report")
    if not isinstance(r, dict) or not str(r.get("status") or "").strip():
        return None
    return {
        "status": str(r.get("status") or "").strip().lower(),
        "summary": str(r.get("summary") or ""),
        "ts": r.get("ts") or 0,
    }


def _state(row: dict) -> str:
    try:
        return _words.state_of(row) if row else "idle"
    except Exception:  # noqa: BLE001
        return "idle"


# --------------------------------------------------------------------------- #
# The team's changes
# --------------------------------------------------------------------------- #
def _files_of(title: str, instances: Dict[str, Any]) -> List[dict]:
    """What ``title`` changed against its fork point (core.overlap's memoised
    read, shared with the Diff tab's cache). Never raises; may run git."""
    inst = instances.get(title)
    if inst is None:
        return []
    try:
        wt = inst.GetWorktreePath()
    except Exception:  # noqa: BLE001
        return []
    if not wt:
        return []
    try:
        from backend.web.core import overlap

        got = overlap.changed(inst, wt)
    except Exception:  # noqa: BLE001
        return []
    if not got:
        return []
    _repo, paths, counts = got
    return [
        {
            "path": p,
            "added": int((counts.get(p) or (0, 0))[0]),
            "removed": int((counts.get(p) or (0, 0))[1]),
        }
        for p in sorted(paths)
    ]


def changes(files_by: Dict[str, List[dict]], order: List[str]) -> List[dict]:
    """The team's changes in one list: ``[{path, by: [titles], added,
    removed}]``, every file once, ``by`` in team order (the lead first). A
    file with two or more names in ``by`` is one two members changed. Pure."""
    out: Dict[str, dict] = {}
    for t in order:
        for f in files_by.get(t) or []:
            p = str(f.get("path") or "")
            if not p:
                continue
            e = out.setdefault(p, {"path": p, "by": [], "added": 0, "removed": 0})
            if t not in e["by"]:
                e["by"].append(t)
            e["added"] += int(f.get("added") or 0)
            e["removed"] += int(f.get("removed") or 0)
    # Shared files first (they are the ones to look at), then by path.
    return sorted(
        out.values(),
        key=lambda e: (-len(e["by"]) if len(e["by"]) > 1 else 0, e["path"]),
    )


def changed_by_words(by: List[str]) -> str:
    """ "changed by worker-ui and worker-api" (SPEC §5.2.2)."""
    if len(by) < 2:
        return ""
    names = by[:-1]
    return "changed by " + ", ".join(names) + " and " + by[-1]


def _pausing(titles: Iterable[str]) -> List[str]:
    """Which of ``titles`` wait for their turn's end to pause."""
    try:
        from backend.web.core import unattended

        stops = unattended.load_stops()
    except Exception:  # noqa: BLE001
        return []
    return [t for t in titles if (stops.get("agent:%s" % t) or {}).get("pending")]


def view(lead: str, light: bool = False) -> dict:
    """The Team tab's whole answer (see the module doc). Blocking (it may run
    git for a session whose files moved): call it off the event loop."""
    srv = _server()
    try:
        instances = dict(srv.ENGINE.instances)
    except Exception:  # noqa: BLE001
        instances = {}
    rows = _local_rows()
    team = members(lead, rows=rows, instances=instances)
    order = [lead] + team["workers"]
    files_by: Dict[str, List[dict]] = {}
    if not light:
        for t in order:
            files_by[t] = _files_of(t, instances)
    workers = []
    for t in team["workers"]:
        row = _row_of(t, rows)
        workers.append(
            {
                "title": t,
                "state": _state(row),
                "report": _report(row),
                "files": files_by.get(t, []),
                "paused": row.get("status") == "paused",
            }
        )
    listed = changes(files_by, order) if not light else []
    for e in listed:
        e["shared"] = len(e["by"]) > 1
    lead_row = _row_of(lead, rows)
    return {
        "lead": lead,
        "lead_state": _state(lead_row),
        "workers": workers,
        "left": team["left"],
        "changes": listed,
        "pausing": _pausing(order),
        "paused": [t for t in order if _row_of(t, rows).get("status") == "paused"],
    }


# --------------------------------------------------------------------------- #
# Acting on it
# --------------------------------------------------------------------------- #
async def pause(lead: str) -> dict:
    """Pause team: every member working now pauses at the end of its turn.
    → ``{"pausing": [...], "left": [...], "not_working": [...], "failed":
    [{title, why}]}``."""
    from backend.web.core import unattended

    rows = await asyncio.to_thread(_local_rows)
    team = await asyncio.to_thread(members, lead, rows)
    out: dict = {"pausing": [], "left": team["left"], "not_working": [], "failed": []}
    for t in [lead] + team["workers"]:
        row = _row_of(t, rows)
        if _state(row) != _WORKING or row.get("status") == "paused":
            out["not_working"].append(t)
            continue
        try:
            await unattended.pause_at_turn_end(t)
            out["pausing"].append(t)
        except Exception as err:  # noqa: BLE001 — the rest still pause
            out["failed"].append({"title": t, "why": str(err) or type(err).__name__})
    return out


def _resp_ok(resp: Any) -> bool:
    return 200 <= int(getattr(resp, "status_code", 200)) < 300


def _resp_why(resp: Any) -> str:
    try:
        import json

        body = json.loads(bytes(resp.body).decode("utf-8"))
        return str(body.get("error") or body.get("detail") or "")
    except Exception:  # noqa: BLE001
        return ""


async def resume(lead: str, resume_one) -> dict:
    """Resume team: a pause still waiting for a turn's end is called off, and
    every paused member starts again. ``resume_one(title)`` is the session's
    own Resume (the route passes the request through, so a low-memory confirm
    still applies). → ``{"resumed": [...], "kept_going": [...], "left": [...],
    "failed": [{title, why}]}``."""
    from backend.web.core import unattended

    rows = await asyncio.to_thread(_local_rows)
    team = await asyncio.to_thread(members, lead, rows)
    stops = await asyncio.to_thread(unattended.load_stops)
    out: dict = {"resumed": [], "kept_going": [], "left": team["left"], "failed": []}
    for t in [lead] + team["workers"]:
        rid = "agent:%s" % t
        entry = stops.get(rid) or {}
        paused = _row_of(t, rows).get("status") == "paused"
        try:
            if entry.get("pending") and not paused:
                await asyncio.to_thread(unattended.unmark_stopped, rid)
                out["kept_going"].append(t)
            elif paused and entry:
                await unattended.start_row(rid, resume=resume_one)
                out["resumed"].append(t)
            elif paused:
                resp = await resume_one(t)
                if not _resp_ok(resp):
                    raise RuntimeError(_resp_why(resp) or "%s didn't start again" % t)
                out["resumed"].append(t)
        except unattended.RunError as err:
            out["failed"].append({"title": t, "why": err.detail})
        except Exception as err:  # noqa: BLE001 — the rest still resume
            out["failed"].append({"title": t, "why": str(err) or type(err).__name__})
    return out


def close(lead: str, engine: Any = None) -> dict:
    """Close the lead and its workers together, keeping every worktree:
    ``end_sessions(wipe=False)``'s answer (``ended``, ``in_use``, ``failed``)
    plus ``team`` (the titles asked) and ``left``. Blocking: call it off the
    event loop."""
    from backend.web.core import session_end

    if engine is None:
        engine = _server().ENGINE
    team = members(lead, instances=dict(engine.instances))
    titles = [lead] + team["workers"]
    out = session_end.end_sessions(engine, titles, wipe=False, wait=False)
    out["team"] = titles
    out["left"] = team["left"]
    return out


# --------------------------------------------------------------------------- #
# The routes
# --------------------------------------------------------------------------- #
def _guest_refusal(request: Request) -> Optional[JSONResponse]:
    try:
        from backend.web.core import guests

        if guests.scope_guest(request) is not None:
            return JSONResponse(
                {"error": "not for a guest link", "code": "guest"}, status_code=403
            )
    except Exception:  # noqa: BLE001
        pass
    return None


def _lead_or_404(title: str) -> Optional[JSONResponse]:
    if title in _server().ENGINE.instances:
        return None
    return JSONResponse({"error": "no session called %s" % title}, status_code=404)


@router.get("/api/instances/{title}/team")
async def team_view(title: str, request: Request) -> JSONResponse:
    missing = _lead_or_404(title)
    if missing is not None:
        return missing
    light = request.query_params.get("light") in ("1", "true")
    return JSONResponse(await asyncio.to_thread(view, title, light))


@router.post("/api/instances/{title}/team/pause")
async def team_pause(title: str, request: Request) -> JSONResponse:
    refused = _guest_refusal(request) or _lead_or_404(title)
    if refused is not None:
        return refused
    return JSONResponse(await pause(title))


@router.post("/api/instances/{title}/team/resume")
async def team_resume(title: str, request: Request) -> JSONResponse:
    refused = _guest_refusal(request) or _lead_or_404(title)
    if refused is not None:
        return refused
    srv = _server()
    return JSONResponse(await resume(title, lambda t: srv.instance_resume(t, request)))


@router.post("/api/instances/{title}/team/close")
async def team_close(title: str, request: Request) -> JSONResponse:
    refused = _guest_refusal(request) or _lead_or_404(title)
    if refused is not None:
        return refused
    srv = _server()
    # The lead moving between computers: wait for it, as its own Close does.
    moving = srv._moving_refusal(title)
    if moving is not None:
        return moving
    out = await asyncio.to_thread(close, title)
    return JSONResponse({"ok": True, **out})
