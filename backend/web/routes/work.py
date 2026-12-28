"""The work box's four destinations (SPEC §8.2; the frontend's
``components/work/WorkBox.tsx``).

* ``POST /api/work/destinations`` ``{text, place?}`` → where a typed task
  can go, nothing sent::

      {"text", "lines", "match", "others", "preselect", "ask_first",
       "idea": {"auto", "rule"}, "agent", "repo"?}

  ``match`` is the session already on it (``core.prompt_router.route``, the
  Router's own pick: a name, then the small model, then word overlap) or
  null: ``{title, agent, how, why, confidence, activity, limited_until}``.
  ``why`` is the line the box shows under "Send to <title>": "You named
  it", "Picked by a small model" or "Matched on its task's words".
  ``limited_until`` (epoch, 0 = not) is when a session stopped at its
  account limit runs again, so the box can ask "flaky-ci waits until 3:40
  pm — send anyway?" before it sends.

  ``others`` is "Wrong one? ▾": every session the task may go to, the
  router's other choices first, the match left out (same fields, no
  ``how``/``why``).

  ``preselect`` is which destination Enter does: ``"send"`` when a session
  matches with confidence in the top box (``place: "top"``, the default),
  else ``"new"``; New (``place: "new"``) always starts a new session, and
  "Always ask before sending" (``ask_first``) never pre-selects a send.

  ``idea`` is the live Ideas rule: ``rule`` is "Starts by itself when Claude
  is under 50%" with the switch on (the 5-hour limit from the Ideas
  settings), else "Kept in Your list until you start it".

  ``agent`` is the agent a new session starts with (the default one).
  ``lines`` counts the non-empty lines (several lines pasted: the box offers
  "Add as N ideas?"). ``repo`` (no confident match) is where a new session
  would start: the project the task names, else the project you are in
  (``here``: the title of the session in focus), else, when the guess has
  no clue, the likely project (your only one, or clearly the last used),
  else ``core.repo_guess``'s guess (``core.work_place.new_repo``).

  ``schedule`` is where "Schedule it…" runs: ``{"repo": {kind, path, name,
  why} | null, "folders": [{path, name}]}``. ``repo`` is the project the
  task names, else the project you are in, else the likely project; null
  when none of these (no project, or several equally likely), and then the
  box asks for the folder on the spot from ``folders``
  (``core.work_place.schedule_repo``).

400 for an empty text, 403 for a guest link. The actions themselves go
through the endpoints that already do them: ``POST /api/router/send``,
``POST /api/ideas``, ``POST /api/templates``. Routes only translate HTTP
into core calls.
"""

from __future__ import annotations

import asyncio
from typing import List, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import guests as _guests
from backend.web.core import idea_backlog as _ib
from backend.web.core import prompt_router as _router
from backend.web.core import work_place as _place
from backend.web.routes import router as _router_routes

router = APIRouter()

#: Sessions listed under "Wrong one? ▾".
OTHERS_MAX = 12
PLACES = ("top", "new")

#: The detail line under "Send to <title>", by how the router picked it.
WHY = {
    "name": "You named it",
    "model": "Picked by a small model",
    "words": "Matched on its task's words",
}
IDEA_WAITS = "Kept in Your list until you start it"
IDEA_AUTO = "Starts by itself when Claude is under %d%%"


def _refuse_guest(request: Request) -> Optional[JSONResponse]:
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    return None


# Module-level so tests replace them: the Router's own session listing, pick
# and repo guess, reused as they are.
def _session_rows(request) -> list:
    return _router_routes._session_rows(request)


def _route(text: str, rows: list) -> dict:
    return _router_routes._route(text, rows)


def _guess(text: str) -> Optional[dict]:
    return _router_routes._guess(text)


def _projects() -> list:
    return _place.known_projects()


def _likely(rows: list, projects: list) -> Optional[dict]:
    return _place.likely_place(rows, projects)


def _default_agent() -> str:
    """The agent a new session starts with when nothing else is picked."""
    from backend.config.program import resolve_default_program

    try:
        return _agent({"program": resolve_default_program()})
    except Exception:  # noqa: BLE001 — the box still offers a new session
        return ""


def _ask_first() -> bool:
    return _router.state().get("ask_first") is True


def _idea_settings() -> dict:
    return _ib.get_settings()


def idea_rule(settings: dict) -> dict:
    """``{"auto", "rule"}``: what saving an idea will do, said the way the
    Ideas switch reads right now."""
    s = settings if isinstance(settings, dict) else {}
    auto = s.get("auto") is True
    if not auto:
        return {"auto": False, "rule": IDEA_WAITS}
    try:
        limit = int(s.get("session_limit"))
    except (TypeError, ValueError):
        limit = int(_ib.DEFAULT_SETTINGS["session_limit"])
    return {"auto": True, "rule": IDEA_AUTO % limit}


def _limited_until(row: dict) -> float:
    q = row.get("queue")
    try:
        return float((q or {}).get("limited_until") or 0) if isinstance(q, dict) else 0
    except (TypeError, ValueError):
        return 0.0


def _agent(row: dict) -> str:
    prog = str(row.get("program") or "").strip().split(" ")[0]
    return prog.replace("\\", "/").rsplit("/", 1)[-1]


def session_fields(row: dict) -> dict:
    """What the box draws for one session: its name, its agent's logo, and
    whether it is stopped at its account limit."""
    return {
        "title": str(row.get("title") or ""),
        "agent": _agent(row),
        "activity": str(row.get("activity") or ""),
        "limited_until": _limited_until(row),
    }


def destinations(
    text: str,
    rows: list,
    routed: dict,
    *,
    place: str = "top",
    ask_first: bool = False,
    idea_settings: Optional[dict] = None,
) -> dict:
    """The answer, from the router's pick (pure; the route adds ``repo``)."""
    live = _router.candidates(rows)
    by_title = {str(r.get("title") or ""): r for r in live}
    target = routed.get("target")
    match = None
    if target and target in by_title:
        how = str(routed.get("how") or "")
        match = dict(
            session_fields(by_title[target]),
            how=how,
            # A session that waits on you or is mid-turn is offered, never
            # pre-selected, and the line says why (prompt_router.busy_words).
            # This row sends to it, so not "so this starts a new session".
            why=(
                str(routed.get("reason") or "").replace(_router.SO_NEW, "")
                if routed.get("busy")
                else WHY.get(how, "")
            ),
            confidence=str(routed.get("confidence") or "low"),
        )
    first: List[str] = [str(c) for c in routed.get("choices") or [] if c in by_title]
    order = first + [t for t in by_title if t not in first]
    others = [session_fields(by_title[t]) for t in order if t != target][:OTHERS_MAX]
    sure = bool(match) and match["confidence"] == "high"
    preselect = "send" if (place == "top" and sure and not ask_first) else "new"
    return {
        "text": str(routed.get("text") or text),
        "lines": sum(1 for ln in text.splitlines() if ln.strip()),
        "match": match,
        "others": others,
        "preselect": preselect,
        "ask_first": ask_first,
        "idea": idea_rule(idea_settings or {}),
    }


@router.post("/api/work/destinations")
async def work_destinations(payload: dict, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    payload = payload or {}
    text = str(payload.get("text") or "").strip()[: _router.TEXT_MAX]
    if not text:
        return JSONResponse({"error": "empty task"}, status_code=400)
    place = str(payload.get("place") or "top")
    if place not in PLACES:
        return JSONResponse(
            {"error": "place is top or new", "field": "place"}, status_code=400
        )
    rows = await asyncio.to_thread(_session_rows, request)
    routed = await asyncio.to_thread(_route, text, rows)
    ask_first = await asyncio.to_thread(_ask_first)
    settings = await asyncio.to_thread(_idea_settings)
    agent = await asyncio.to_thread(_default_agent)
    out = destinations(
        text,
        rows,
        routed,
        place=place,
        ask_first=ask_first,
        idea_settings=settings,
    )
    out["agent"] = agent
    here = _place.project_of(str(payload.get("here") or ""), rows)
    guess = await asyncio.to_thread(_guess, out["text"])
    projects = await asyncio.to_thread(_projects)
    likely = None if here else await asyncio.to_thread(_likely, rows, projects)
    if not out["match"] or out["match"]["confidence"] != "high":
        repo = _place.new_repo(guess, here, likely)
        if repo is not None:
            out["repo"] = repo
    out["schedule"] = {
        "repo": _place.schedule_repo(guess, here, projects, likely),
        "folders": projects,
    }
    return JSONResponse(out)
