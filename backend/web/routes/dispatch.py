"""Dispatch: one message, split into thoughts, each sent where it belongs
(SPEC §8.3; ``core.prompt_router.split`` and its batches; docs/web-api.md
"Dispatch").

* ``POST /api/dispatch`` ``{text, tickets?: [{source, id, title}], here?,
  pieces?: [{quote, to?: place, picked?}]}`` → ``{"batch"}``: the message
  split and placed. ``pieces``: the split the person saw (the top box's
  preview, sent once a line's place was changed by hand), taken as it is:
  one piece per line, in order, never split again or merged; a line with
  ``to`` goes there (``picked``: by hand), one without is placed on its own,
  and a place that cannot be is refused (400) — nothing of a message with a
  refused place is sent. ``here`` is the title of
  the session in focus: new work and schedules no project is named for run
  in its project (``core.work_place``). Without it (the phone, the
  Dispatch panel) new work the guess has no clue about runs in the likely
  project, your only one or the one clearly used last, and stays in
  General when the text plainly isn't about code. Each placed piece waits the
  grace (Settings › New work › Dispatch, 5 s by default), then goes through
  the door that already does the job: a session's ``/send`` (dialog-safe,
  queued when it is busy), a new session (``POST /api/instances``'s path), an
  idea (Your list), a schedule (a template with a timer) or a ticket's start.
  A held piece waits for a pick. ``tickets``: the Incoming items a piece may
  start (the caller already has them).
* ``POST /api/dispatch/preview`` ``{text, tickets?, here?}`` → ``{"pieces":
  [{quote, text, to, confidence, why, how, choices}]}``: the same split,
  nothing sent (the phone shows where each thought goes above Send).
* ``GET /api/dispatch`` → ``{"batches": [oldest … newest], "settings"}``;
  ``GET /api/dispatch/{batch}`` → ``{"batch"}``.
* ``POST /api/dispatch/{batch}/{piece}/undo`` → ``{"batch", "piece"}``.
  Inside the grace it reaches nobody. After it: a new session (or a
  ticket's) is stopped and removed, an idea or schedule removed, a prompt
  still in a session's queue taken out. A prompt already typed into an agent
  cannot be taken back: 409 ``{"error", "cannot_undo": true}`` saying so.
* ``POST /api/dispatch/{batch}/{piece}/move`` ``{to?: place, start_anyway?}``
  → ``{"batch", "piece"}``: the old place loses it (as Undo would; a typed
  prompt stays where it was, and the piece says so in ``kept_by``) and the
  new place gets it after the grace. No ``to``: the same place again ("Send
  it again" after an Undo, "Start anyway" after a low-memory refusal).
* ``POST /api/dispatch/{batch}/{piece}/pick`` ``{choice: 0 | 1}`` or ``{to}``
  → a held piece given one of its places (or any place).
* ``GET`` / ``POST /api/dispatch/settings`` ``{grace_s?, start_new?,
  ask_if_working?, model?}`` → the settings. ``DELETE /api/dispatch`` → clears
  the history (batches still going stay).

A dispatch never reaches further than the person who typed it: a guest link
is 403 here, an answer-only phone is 403 at the gate (``core.phone_gate``,
deny by default) and here, every piece goes through a door that checks the
caller again (``/send``, the session start, the template save's
``may_configure``), and only the person who sent a message may undo or move
its pieces. Routes translate HTTP into core calls, and run the grace timers.
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import os
import re
import threading
import time
import uuid
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from backend.web.core import auth as _auth
from backend.web.core import computer_words as _cw
from backend.web.core import guests as _guests
from backend.web.core import phone_gate as _phone_gate
from backend.web.core import message_kind as _mk
from backend.web.core import prompt_router as _pr
from backend.web.core import session_topics as _topics
from backend.web.core import start_right as _sr
from backend.web.core import route_codes as _route_codes
from backend.web.core import work_place as _work_place
from backend.web.routes import _server
from backend.web.routes import router as _router_routes
from backend import gitutil as _gitutil

router = APIRouter()

#: Tickets a message may offer, at most.
TICKETS_MAX = 50

#: The grace timers running in this process, one per batch.
_TIMERS: Dict[str, asyncio.Task] = {}
#: How often each batch's timer was asked to look again (see _run_batch).
_POKES: Dict[str, int] = {}


# --------------------------------------------------------------------------- #
# Who may
# --------------------------------------------------------------------------- #
def _refused(request: Request) -> Optional[JSONResponse]:
    """A guest link or an answer-only phone may not dispatch (the gate also
    refuses the phone; this holds even if a path slips past it)."""
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    if _phone_gate.is_answer_only(request.scope):
        return JSONResponse(
            {"error": _phone_gate.ANSWER_ONLY_REFUSAL, "code": "answer_only"},
            status_code=403,
        )
    return None


def _bad(msg: str) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=400)


def _err(err: _pr.DispatchError) -> JSONResponse:
    return JSONResponse(dict({"error": str(err)}, **err.extra), status_code=err.status)


def _person(request: Request) -> str:
    return _auth.request_person(request)


#: Who the piece being landed is for (its batch's person), for the send
#: history: a follow-up follows the same person's last send, never another's.
_WHO: contextvars.ContextVar[str] = contextvars.ContextVar("dispatch_who", default="")
#: When the person sent the piece being landed (its batch's ``at``), for the
#: send history: who Home talks to follows when people acted, never when a
#: line landed (a line held in its Undo grace or on a busy session's queue
#: lands late). 0: unknown, the landing time stands in.
_ACTED: contextvars.ContextVar[float] = contextvars.ContextVar(
    "dispatch_acted", default=0.0
)


# --------------------------------------------------------------------------- #
# The doors each piece goes through (module-level: tests replace them)
# --------------------------------------------------------------------------- #
def _session_rows(request) -> list:
    """The live rows, then the sessions closed in the last 14 days
    (:func:`_closed_rows`): finished work is still a place a follow-up goes
    to (wave 1.28)."""
    rows = _router_routes._session_rows(request)
    live = [str(r.get("title") or "") for r in rows if isinstance(r, dict)]
    return list(rows) + _closed_rows(live)


def _closed_rows(live: List[str]) -> list:
    """Recently closed entries as rows (``core.prompt_router.closed_rows``);
    [] when the store can't be read."""
    from backend.web.core import recently_closed as _rc

    try:
        out = _pr.closed_rows(
            _rc._load_recently_closed(), live=live, exists=os.path.isdir
        )
    except Exception:  # noqa: BLE001 — no store: no closed places
        return []
    for row in out:
        away = _away(row["title"], row.get("path") or "")
        if away:
            row["away"] = away
    return out


def _away(title: str, folder: str) -> Optional[dict]:
    """Where a session closed here because it moved lives now → ``{"title":
    "<device>::<title>", "where"}``, or None (``placement_handoff.
    still_away``: the other computer still lists it)."""
    from backend.web.core import placement_handoff as _ph
    from backend.web.core import remote as _remote

    try:
        m = _ph.still_away(title, folder)
        if not m or not m.get("device") or not m.get("remote_title"):
            return None
        there = _remote.join_title(str(m["device"]), str(m["remote_title"]))
        return {"title": there, "where": str(m.get("where") or m["device"])}
    except Exception:  # noqa: BLE001 — can't tell: a closed session like any
        return None


def _guess(text: str) -> Optional[dict]:
    return _router_routes._guess(text)


def _likely(rows: list) -> Optional[dict]:
    """The likely project when no ``here`` came (``core.work_place``)."""
    return _work_place.likely_place(rows)


def _projects() -> list:
    """The git projects MindFlock knows (``core.work_place``)."""
    return _work_place.known_projects()


async def _where(payload: dict, rows: list) -> dict:
    """Where new work the words name no project for runs, as ``_split``'s
    keywords: ``here``, the project of the session in focus; else (the
    phone and the Dispatch panel send no here) the likely project, your only
    one or clearly the last, instead of General; else, with several
    projects, ``projects``: such work is held, asking which (judge 10 daily
    3: "fix the typo in the README footer" started in General)."""
    here = _work_place.project_of(str(payload.get("here") or ""), rows)
    if here:
        return {"here": here}
    likely = await asyncio.to_thread(_likely, rows)
    if likely:
        return {"likely": likely}
    projects = await asyncio.to_thread(_projects)
    return {"projects": projects} if len(projects) >= 2 else {}


#: A follow-up typed within this long of a send goes where that send went,
#: unless its words say otherwise (brief w155: "a few minutes").
FOLLOW_S = 300.0


def _last_sent(
    rows: list, now: Optional[float] = None, person: Optional[str] = None
) -> Tuple[str, float, str, bool]:
    """``(title, at, text, started)`` of the session the person's last
    message went to, sent within :data:`FOLLOW_S` and still among ``rows``
    (``started``: that message started it); ``("", 0, "", False)``
    otherwise. A line marked wrong (moved, undone elsewhere) is passed over:
    its correction is the line after it. ``person``: only that person's
    lines (another person's send is never what this one follows)."""
    now = time.time() if now is None else now
    try:
        items = _pr.state()["items"]
    except Exception:  # noqa: BLE001 — no history: no follow-up
        return "", 0.0, "", False
    titles = {str(r.get("title") or "") for r in rows if isinstance(r, dict)}
    for it in reversed(items):
        at = float(it.get("at") or 0)
        if now - at > FOLLOW_S:
            break
        if person is not None and str(it.get("person") or "") != person:
            continue
        if it.get("wrong") or it.get("status") in ("failed", "undone"):
            continue
        target = str(it.get("target") or "")
        if target and target in titles:
            return target, at, str(it.get("text") or ""), bool(it.get("new"))
        if target:
            break
    return "", 0.0, "", False


#: What "lately" is for the places a clueless question offers first.
RECENT_S = 2 * 3600.0


def _recent_sent(
    rows: list, now: Optional[float] = None, person: Optional[str] = None
) -> List[str]:
    """The sessions among ``rows`` the person's messages went to in the last
    :data:`RECENT_S`, newest first, each once."""
    now = time.time() if now is None else now
    try:
        items = _pr.state()["items"]
    except Exception:  # noqa: BLE001
        return []
    titles = {str(r.get("title") or "") for r in rows if isinstance(r, dict)}
    out: List[str] = []
    for it in reversed(items):
        if now - float(it.get("at") or 0) > RECENT_S:
            break
        if person is not None and str(it.get("person") or "") != person:
            continue
        t = str(it.get("target") or "")
        if t in titles and t not in out and not it.get("wrong"):
            out.append(t)
    return out[:3]


def _focus(
    payload: dict, rows: Optional[list] = None, person: Optional[str] = None
) -> dict:
    """The session in focus, as ``core.session_topics.context`` takes it:
    ``here`` (the session on screen) when the page sent one, else the one
    the last message went to a few minutes ago (``sent_at``)."""
    here = str((payload or {}).get("here") or "").strip()
    if rows is None:
        return {"here": here}
    recent = _recent_sent(rows, person=person)
    if here:
        return {"here": here, "recent": recent}
    title, at, said, started = _last_sent(rows, person=person)
    if not title:
        return {"here": "", "recent": recent}
    return {
        "here": title,
        "sent_at": at,
        "sent_text": said,
        "sent_started": started,
        "recent": recent,
    }


#: A conversation in Home lapses to Best place after this long with nothing
#: sent to its session and nothing from it (the lead's brief: "after a
#: quiet time"; an agent's reply keeps it going).
TARGET_QUIET_S = 20 * 60.0


def _target(
    payload: dict,
    rows: list,
    person: Optional[str] = None,
    now: Optional[float] = None,
) -> dict:
    """Who Home is talking to → ``{"title", "since", "lapses_at", "how"}``,
    or ``{}`` for Best place.

    ``target`` in the payload is what Home's field shows, used as it is
    (``""``: Best place), so a line never goes to a target the person did
    not see. Without it: the newer of the person's last send or answer to a
    session (the send history) and the last one picked by hand
    (``POST /api/dispatch/target``), while that session is open and not
    quiet: something sent to it, or its agent busy or done, within
    :data:`TARGET_QUIET_S`."""
    now = time.time() if now is None else now
    live = {
        str(r.get("title") or ""): r
        for r in rows
        if isinstance(r, dict) and r.get("title") and not r.get("closed")
    }
    if isinstance(payload, dict) and "target" in payload:
        title = str(payload.get("target") or "").strip()
        return {"title": title, "how": "shown"} if title in live else {}
    title, at, how = "", 0.0, ""
    try:
        items = _pr.state()["items"]
    except Exception:  # noqa: BLE001 — no history: no target
        items = []
    # The person's last attention, by when they ACTED (the batch's send
    # time), never by when a line landed: a line held in its Undo grace or
    # on a busy session's queue lands after a later send, or after ×, and
    # keeps its own destination without moving the target.
    for it in items:
        if person is not None and str(it.get("person") or "") != person:
            continue
        if it.get("wrong") or it.get("status") in ("failed", "undone"):
            continue
        if not it.get("target"):
            continue
        when = float(it.get("acted") or it.get("at") or 0)
        if when >= at:
            title, at, how = str(it["target"]), when, "sent"
    try:
        picked = _pr.target_picked(person or "")
    except Exception:  # noqa: BLE001
        picked = None
    if picked and float(picked.get("at") or 0) >= at:
        title, at, how = str(picked.get("title") or ""), float(picked["at"]), "picked"
    row = live.get(title)
    if row is None:
        return {}
    lively = max(at, float(row.get("activity_since") or 0))
    if now - lively > TARGET_QUIET_S:
        return {}
    return {
        "title": title,
        "since": at,
        "lapses_at": lively + TARGET_QUIET_S,
        "how": how,
    }


#: A new session asked for in so many words, at the start of a piece ("new
#: session: ...", "start a new session to ...", "in a new session, ...").
#: Further in, "new session" is the work's own words ("the new session
#: button is broken"): for the session talked to.
_NEW_CUE_RE = re.compile(
    r"^\W*(?:(?:please|can\s+you|could\s+you|let'?s|and|then|also|now)\s+)*"
    r"(?:(?:in|on|with|start|open|spin\s+up|use|make|create)\s+)?"
    r"(?:a\s+|an\s+)?(?:new|another|fresh|separate)\s+session\b"
    # ... and then the work, its place or nothing ("a new session should
    # not be needed" asks for none).
    r"(?=\s*[:,\-\u2014]|\s+(?:on|in|for|to|that|which|about|please|and|with)\b|\s*$)"
    r"|^\W*(?:start|open|spin\s+up)\s+a\s+session\b",
    re.I,
)
#: Your list asked for, at the start of a piece.
_LIST_LEAD_RE = re.compile(
    r"^\W*(?:please\s+)?(?:remind\s+me\b|reminder\s*[:\-\u2014]|"
    r"don'?t\s+let\s+me\s+forget\b)"
    r"|^\W*ideas?\s*[:\-\u2014]"
    r"|^\W*every\s+(?:day|morning|evening|night|week|weekday|month|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b",
    re.I,
)
#: Why each piece went where it did while Home talks to a session, by
#: fixed names (never its words): the replay counts them. Set to a list to
#: collect; None (the default) collects nothing.
_RULES: contextvars.ContextVar = contextvars.ContextVar("target_rules", default=None)


def _rule(name: str) -> None:
    got = _RULES.get()
    if got is not None:
        got.append(name)


#: Before a session's name that is talked to ("tell refund-api ...", "open
#: refund-api", "send this to refund-api").
_TO_NAME_BEFORE_RE = re.compile(
    r"(?:^|[.;!?\n]\s*|,\s*|\b(?:and|then|also|please|now|so)\s+)"
    r"(?:tell|ask|have|get|let|ping|message|remind|nudge|open|"
    r"show(?:\s+me)?(?:\s+(?:what|how|where|why|whether|if))?|"
    r"switch\s+to|go\s+to|over\s+to|(?:send|pass|give|hand)\s+(?:this|it|that)\s+to)"
    r"\s+(?:the\s+)?@?$",
    re.I,
)
#: A name that opens a piece and is talked to: "refund-api, retry", "refund-api:
#: retry", "refund-api should retry".
_TO_NAME_OPEN_RE = re.compile(
    r"^\W*(?:(?:hey|ok|okay|so|and|also|now|then|please)\s+)*@?$", re.I
)
_TO_NAME_AFTER_RE = re.compile(
    r"^(?:\s*[,:\u2014]|\s+-\s|\s+(?:session\b|should\b|needs?\s+to\b|must\b|"
    r"can\s+you\b|could\s+you\b|will\s+need\b|has\s+to\b|please\b))",
    re.I,
)


def _talked_to(quote: str, rows: list) -> Optional[dict]:
    """The session ``quote`` talks to by its name, a clear lead off the
    session Home talks to: addressed (:func:`prompt_router.addressed`),
    after "tell" / "ask" / "open" / "send this to", or opening the piece as
    whom it is for ("refund-api, retry", "refund-api should retry"); one
    only mentioned ("the badge looks off on refund-api too") is None."""
    got = _pr.addressed(quote, rows)
    if got is not None and got.get("row") is not None:
        return got["row"]
    row, how = _pr.named_inside(quote, rows)
    if row is None or how != "name":
        return None
    low = quote.lower()
    short = _pr._name(row).split("::")[-1].lower()
    for m in re.finditer(r"(?<![\w-])%s(?![\w-])" % re.escape(short), low):
        before, after = low[: m.start()], low[m.end() :]
        if before.endswith("@") or _TO_NAME_BEFORE_RE.search(before):
            return row
        if _TO_NAME_OPEN_RE.match(before) and _TO_NAME_AFTER_RE.match(after):
            return row
    return None


def _cue_only(t: str) -> bool:
    """A piece that is only "in a new session" (its cue, no work)."""
    return not re.sub(
        r"(?i)\b(?:in|on|a|an|the|start|open|new|another|fresh|separate|session|"
        r"please|do\s+this|for\s+this)\b|[\W_]+",
        "",
        t,
    )


def _to_target(pieces: list, target: dict, rows: list, text: str = "") -> list:
    """Home's rule while it talks to a session (``target``): a piece goes to
    it unless its words leave it on a clear lead, and never anywhere else
    on less. A clear lead: another session talked to by name ("tell
    refund-api to ...", "@refund-api ...", "refund-api: ..."), a choice
    picked by hand, a new session or your list asked for at the start of
    the piece ("new session: ...", "remind me ...", "idea: ...", "every
    monday ..."), opening a named session, or a question to MindFlock
    itself (help, a command, what needs you). Another session only
    mentioned ("the badge looks off on refund-api too"), named nearly, or
    one of its files pasted is no clear lead: the line stays with the
    session talked to, without a question (the field and its Send button
    name it). A question that names no session ("why did the ci fail") is
    for the session talked to too."""
    title = str((target or {}).get("title") or "")
    if not title:
        return pieces
    new_asked = any(
        _NEW_CUE_RE.search(str(p.get("quote") or p.get("text") or ""))
        for p in pieces
        if isinstance(p, dict)
    ) or bool(_NEW_CUE_RE.search(text))
    if new_asked and len(pieces) > 1:
        # "in a new session, write ...": the cue alone is no piece of work.
        pieces = [
            p
            for p in pieces
            if not (isinstance(p, dict) and _cue_only(str(p.get("text") or "")))
        ] or pieces
    one = len(pieces) == 1
    cands = None
    out = []
    for p in pieces:
        if not isinstance(p, dict):
            out.append(p)
            continue
        # Why it stays, when it names another session that is no clear
        # lead (counted by the replay; the place is the same).
        stays = ""
        said = str(p.get("text") or "")
        quote = str(p.get("quote") or said)
        whole = text if one else quote
        look = str(p.get("look") or "")
        if look:
            named = _pr.named_inside(text, rows)[0]
            if named is not None and _pr._name(named) == look:
                _rule("opens a named session")
                out.append(p)
                continue
            p = {k: v for k, v in p.items() if k not in ("look", "look_tab")}
        ask = p.get("ask")
        if ask is not None and ask != "status":
            _rule("a question to MindFlock")
            out.append(p)
            continue
        p.pop("ask", None) if ask == "status" else None
        to = p.get("to") if isinstance(p.get("to"), dict) else None
        kind = (to or {}).get("kind")
        if p.get("how") == "picked" and (to or p.get("choices")):
            _rule("picked by hand")
            out.append(p)
            continue
        row = _talked_to(quote, rows) or (_talked_to(text, rows) if one else None)
        if row is not None:
            other = _pr._name(row)
            if other != title:
                _rule("talked to by name")
                if not (kind == "session" and to.get("title") == other):
                    p = dict(
                        p,
                        to=_pr.place_session(other),
                        confidence="high",
                        why="You named %s." % other,
                        how="name",
                        choices=[],
                    )
                out.append(p)
                continue
        else:
            named = _pr.named_inside(quote, rows)[0] or (
                _pr.named_inside(text, rows)[0] if one else None
            )
            if named is not None and _pr._name(named) != title:
                stays = "a name mentioned: the session talked to"
            elif (
                kind == "session"
                and p.get("how") == "name"
                and to.get("title") != title
            ):
                stays = "a near name: the session talked to"
        if new_asked and _NEW_CUE_RE.search(whole):
            fresh = (
                to
                if kind == "new"
                else next(
                    (c for c in p.get("choices") or [] if c.get("kind") == "new"), None
                )
            )
            if fresh is not None:
                _rule("a new session asked for")
                out.append(
                    p
                    if kind == "new"
                    else dict(
                        p,
                        to=fresh,
                        confidence="high",
                        why="You asked for a new session.",
                        how="cue",
                        choices=[],
                    )
                )
                continue
        if kind in ("remind", "schedule", "idea") and _LIST_LEAD_RE.search(whole):
            _rule("your list asked for")
            out.append(p)
            continue
        if kind in ("ticket", "repo") and p.get("how") in ("name", "cue"):
            _rule("a ticket or project named")
            out.append(p)
            continue
        if not stays and "/" in said:
            cands = _pr.candidates(rows) if cands is None else cands
            path = _pr._path_piece(said, cands)
            other = str(((path or {}).get("to") or {}).get("title") or "")
            if other and other != title:
                stays = "a file of another session: the session talked to"
        _rule(stays or "the session talked to")
        out.append(
            dict(
                p,
                to=_pr.place_session(title),
                confidence="high",
                why="Talking to %s." % _pr.place_words(_pr.place_session(title)),
                how="target",
                choices=[],
            )
        )
    return out


def _talking_here(payload: dict, target: Optional[dict]) -> dict:
    """The payload :func:`_focus` reads: the session Home talks to stands in
    for the one on screen when the page sent none."""
    if target and target.get("title") and not str(payload.get("here") or "").strip():
        return dict(payload, here=target["title"])
    return payload


def _learn(text: str, was: Optional[dict], now: Optional[dict]) -> None:
    """A place changed by hand: the words count less for the session it
    showed and more for the one picked (core.session_topics ``learn``)."""
    was, now = was or {}, now or {}
    away = str(was.get("title") or "") if was.get("kind") == "session" else ""
    to = str(now.get("title") or "") if now.get("kind") == "session" else ""
    if away != to and (away or to):
        try:
            _topics.learn(text, away, to)
        except Exception:  # noqa: BLE001 — a lesson never fails a send
            pass


def _shown(piece: dict) -> Optional[dict]:
    """Where a piece showed: its place, else its first choice."""
    return piece.get("to") or next(iter(piece.get("choices") or []), None)


def _guess_for(here: Optional[dict] = None, likely: Optional[dict] = None):
    """Where a new session runs: ``here``, the project you are in, unless the
    text names one; ``likely``: with no ``here``, the project that takes work
    the guess has no clue about (your only one, or the one clearly used
    last)."""
    if not (here or likely):
        return _guess

    def guess(t: str) -> Optional[dict]:
        return _work_place.new_repo(_guess(t), here, likely)

    return guess


def _split(
    text: str,
    rows: list,
    tickets: list,
    settings: dict,
    here: Optional[dict] = None,
    likely: Optional[dict] = None,
    projects: Optional[list] = None,
    computers: Optional[list] = None,
    target: Optional[dict] = None,
) -> list:
    """:func:`core.prompt_router.split` with the real model. Shared-file
    codes (a pasted picture) sit out the split and go back into their
    pieces (core.route_codes). ``target``: who Home is talking to
    (:func:`_target`, :func:`_to_target`)."""
    if target and "session" not in text.lower():
        # Talking to one session, new work is only ever asked for ("new
        # session: ..."): where it would run is not worked out.
        def guess(t: str) -> Optional[dict]:
            return None

    else:
        guess = _pr.with_like_work(_guess_for(here, likely), rows, projects)

    def words(t: str) -> list:
        pieces = _pr.split(
            t,
            rows,
            tickets=tickets,
            settings=settings,
            guess=guess,
            projects=projects,
            computers=computers,
        )
        if here or likely:
            pieces = _pr.hold_unclear(pieces, rows, here or likely)
        return _pr.hold_guesses(pieces, guess) if _pr.ask_first() else pieces

    pieces = _remembered(
        _alone_follows(_by_paths(_route_codes.split_keeping(text, words), rows), rows)
    )
    if not target:
        return pieces
    with _pr.line_memo():
        return _to_target(pieces, target, rows, text)


def _remembered(pieces: list) -> list:
    """A held piece whose doubt the person settled before (core.session_topics
    ``picked_before``: the same places offered, words of the same doubt) goes
    where they picked then, saying so: one question, never the same one
    twice."""
    out = []
    for p in pieces:
        choices = list(p.get("choices") or [])
        if p.get("to") is None and len(choices) >= 2:
            keys = [_topics.place_key(c) for c in choices]
            try:
                got = _topics.picked_before(str(p.get("text") or ""), keys)
            except Exception:  # noqa: BLE001 — a lost memory asks again
                got = None
            if got is not None and got["pick"] in keys:
                to = choices[keys.index(got["pick"])]
                p = dict(
                    p,
                    to=to,
                    confidence="high",
                    why="You picked %s for this before." % _pr.place_words(to),
                    how="remembered",
                    choices=[],
                )
        out.append(p)
    return out


def _learn_pick(piece: dict, place: dict) -> None:
    """A held piece picked by hand: remembered (the same doubt goes there
    next time, unasked) and learned (its words weigh more for the pick and
    less for the place offered first that was not picked; picking the first
    one teaches too)."""
    choices = list(piece.get("choices") or [])
    text = str(piece.get("text") or "")
    if piece.get("to") is not None or not choices:
        _learn(text, _shown(piece), place)
        return
    keys = [_topics.place_key(c) for c in choices]
    try:
        _topics.remember_pick(text, keys, _topics.place_key(place))
    except Exception:  # noqa: BLE001 — a lesson never fails a send
        pass
    other = next(
        (
            c
            for c in choices
            if c.get("kind") == "session" and not _pr._same_place(c, place)
        ),
        None,
    )
    _learn(text, other, place)


def _by_paths(pieces: list, rows: list) -> list:
    """A pasted path sits out the split like a picture (core.route_codes),
    so the router never read it: a piece held, or starting new work, whose
    path is a file one session changed in its checkout on its own computer
    ("/home/me/src/tinyml/requirements.txt pins an old numpy") goes to that
    session (core.prompt_router ``_path_piece``). A piece placed by a name
    or a cue stays where it is."""
    cands = None
    out = []
    for p in pieces:
        to = p.get("to")
        if to is None or (isinstance(to, dict) and to.get("kind") == "new"):
            cands = _pr.candidates(rows) if cands is None else cands
            got = _pr._path_piece(str(p.get("text") or ""), cands)
            if got is not None:
                p = dict(
                    p,
                    to=got["to"],
                    confidence="high",
                    why=got["why"],
                    how="words",
                    choices=[],
                )
        out.append(p)
    return out


def _alone_follows(pieces: list, rows: list) -> list:
    """Only a picture or a file, no words, sent right after a message to a
    session (or with one on screen): it goes there too — the person is
    showing that session something. Else it stays held for a pick."""
    here = _topics.here_now()
    if (
        len(pieces) != 1
        or pieces[0].get("to") is not None
        or pieces[0].get("why") != _route_codes.ALONE_WHY
    ):
        return pieces
    titles = {str(r.get("title") or "") for r in rows}
    if not here or here not in titles:
        # Nothing to show it to: held, but answerable in one press, the
        # sessions written to lately first (never a question with no
        # button: one quick pick).
        lately = [t for t in _topics.recent_now() if t in titles] or [
            _pr._name(r) for r in _pr._recent_first(_pr.candidates(rows))
        ]
        if not pieces[0].get("choices") and lately:
            p = dict(pieces[0], choices=[_pr.place_session(t) for t in lately[:4]])
            # Each says why it is offered (written to lately, its work).
            return [_pr._four_with_reasons(p, _pr.candidates(rows))]
        return pieces
    p = dict(pieces[0])
    p.update(
        to=_pr.place_session(here),
        confidence="high",
        why=_pr.follow_why(_topics.sent_at_now()),
        how="words",
        choices=[],
    )
    return [p]


def _split_given(
    lines: list,
    rows: list,
    settings: dict,
    here: Optional[dict] = None,
    likely: Optional[dict] = None,
    projects: Optional[list] = None,
    computers: Optional[list] = None,
) -> list:
    """:func:`core.prompt_router.split_as_given`: the person's own split
    (each line's shared-file codes stay on it, core.route_codes)."""
    guess = _pr.with_like_work(_guess_for(here, likely), rows, projects)

    def words(given: list) -> list:
        pieces = _pr.split_as_given(
            given,
            rows,
            settings=settings,
            guess=guess,
            projects=projects,
            computers=computers,
        )
        if here or likely:
            pieces = _pr.hold_unclear(pieces, rows, here or likely)
        return _pr.hold_guesses(pieces, guess) if _pr.ask_first() else pieces

    return _route_codes.given_keeping(lines, words)


# --------------------------------------------------------------------------- #
# Other computers (wave 1.35): the words say one, or a session there is it
# --------------------------------------------------------------------------- #
def _computers() -> list:
    """The computers a piece may name (core.computer_words ``computers``):
    the ones this computer can see or has linked, and this one. [] when the
    link layer can't say. Module-level: tests replace it."""
    from backend.web.core import remote as _remote

    try:
        devices = _remote.devices_json().get("devices") or []
    except Exception:  # noqa: BLE001 — no link layer: no other computers
        devices = []
    try:
        from backend.web.core import fleet as _fleet

        roster = _fleet.live_members()
    except Exception:  # noqa: BLE001 — no fleet store: the devices seen
        roster = {}
    try:
        me = _remote.self_identity()
    except Exception:  # noqa: BLE001
        me = None
    comps = _cw.computers(devices, roster, me)
    # One computer: nothing to choose between, and its own names stay words.
    return comps if any(not c.get("here") for c in comps) else []


def _with_computers(comps: list) -> dict:
    """``computers=`` for the split, only when there are other computers."""
    return {"computers": comps} if comps else {}


def _device(key: str) -> Optional[dict]:
    """The computer ``key`` as the link layer has it, when it can be driven
    now; None when it is off, asleep or not linked. Module-level: tests
    replace it."""
    from backend.web.core import remote as _remote

    try:
        dev = _remote.find_device(key)
    except Exception:  # noqa: BLE001
        return None
    return dev if dev and _remote.is_connected(dev) else None


def _git_url(path: str) -> str:
    """The fetch URL of ``path``'s ``origin`` (else its first remote), or ""."""
    import subprocess

    try:
        names = subprocess.run(
            ["git", "-C", path, "remote"],
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.split()
        if not names:
            return ""
        name = "origin" if "origin" in names else names[0]
        out = subprocess.run(
            ["git", "-C", path, "remote", "get-url", name],
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=10,
        )
        return out.stdout.strip() if out.returncode == 0 else ""
    except Exception:  # noqa: BLE001 — no git, no folder: matched by name
        return ""


#: ``(device, path here) → (path there | "", at)``: what the other computer
#: said, kept a minute (the preview asks at every pause in typing).
_THERE: Dict[Tuple[str, str], Tuple[str, float]] = {}
_THERE_S = 60.0


async def _repo_there(dev: dict, here: dict) -> Optional[str]:
    """The path on ``dev`` of the project at ``here`` (``{path, name}``):
    the checkout with the same git remote (``GET /api/repos/find``), else
    the one with the same folder name (``GET /api/repos/suggest``, the New
    window's list; an older MindFlock has no find). "" when it has none;
    None when it did not answer. Module-level: tests replace it."""
    import urllib.parse

    from backend.web.core import remote as _remote

    key = (str(dev.get("key") or ""), str(here.get("path") or ""))
    kept = _THERE.get(key)
    if kept and time.time() - kept[1] < _THERE_S:
        return kept[0]
    url = await asyncio.to_thread(_git_url, key[1]) if key[1] else ""
    found: Optional[str] = ""
    if url:
        status, body = await _remote.get_json(
            dev, "/api/repos/find?url=" + urllib.parse.quote(url, safe=""), 20.0
        )
        if status == 0:
            return None
        for m in (body or {}).get("matches") or [] if isinstance(body, dict) else []:
            if isinstance(m, dict) and m.get("path"):
                found = str(m["path"])
                break
    if not found:
        want = str(here.get("name") or os.path.basename(key[1].rstrip("/\\"))).lower()
        status, body = await _remote.get_json(dev, "/api/repos/suggest", 20.0)
        if status == 0:
            return None
        rows = body.get("suggestions") if isinstance(body, dict) else None
        for sug in rows if isinstance(rows, list) else []:
            if isinstance(sug, dict) and str(sug.get("name") or "").lower() == want:
                found = str(sug.get("path") or "")
                break
    _THERE[key] = (found or "", time.time())
    return found or ""


#: The place picker's "This computer" (``computer`` in the request).
HERE_KEY = "here"


def _onto(pieces: list, computers: list, key: str) -> list:
    """The box's place picker set (``computer`` in the request: a computer's
    key, or :data:`HERE_KEY`): every new piece starts there, a computer the
    words said included: the picker shows what the words said until the
    person picks, and a pick wins. A held piece whose words named a computer
    (offline, its project not there) becomes new work there. A session, an
    idea and anything else not new stay as placed."""
    if not key or not computers:
        return pieces
    if key == HERE_KEY or any(c.get("key") == key and c.get("here") for c in computers):
        comp = None
        here = next((c for c in computers if c.get("here")), None)
        where = {"key": (here or {}).get("key") or HERE_KEY, "label": "this computer"}
        where["here"] = True
        said = "this computer"
    else:
        comp = next((c for c in computers if c.get("key") == key), None)
        if comp is None:
            return pieces
        where = {"key": comp["key"], "label": _cw.label(comp), "here": False}
        said = _cw.label(comp)

    def there(p: dict, to: dict) -> dict:
        repo = to.get("repo_here") if to.get("device") else None
        if not repo and to.get("repo_path"):
            repo = {"path": to["repo_path"], "name": to.get("repo_name") or ""}
        if comp is None:
            return _pr.place_new(p["text"], repo or _guess(p["text"]))
        return _pr.place_on(p["text"], comp, (lambda _t: repo) if repo else _guess)

    out = []
    for p in pieces:
        to = p.get("to") or {}
        p = dict(p)
        named = (p.get("where") or {}).get("here") is False
        if to.get("kind") == "new":
            on = str(to.get("device") or "")
            if (comp is None and on) or (comp is not None and on != comp["key"]):
                p["to"] = there(p, to)
                p["why"] = "New work on %s, where the box says." % said
                p["where"] = dict(where)
        elif p.get("to") is None and named:
            new = next(
                (c for c in p.get("choices") or [] if c.get("kind") == "new"), None
            )
            if new is not None:
                p["to"] = there(p, new)
                p["why"] = "New work on %s, where the box says." % said
                p["where"] = dict(where)
                p["choices"] = []
                p.pop("ask", None)
        if comp is not None and p.get("to") is None and not p.get("where"):
            p["choices"] = [
                (
                    _pr.place_on(p["text"], comp, _guess)
                    if c.get("kind") == "new"
                    and not c.get("device")
                    and not c.get("when_back")
                    else c
                )
                for c in p.get("choices") or []
            ]
        out.append(p)
    return out


def _mark_here(pieces: list, computers: list) -> list:
    """With other computers, a session or new work on THIS one says so
    (``here: true`` on its place): every line can say where it goes."""
    if not computers:
        return pieces
    for p in pieces:
        for place in [p.get("to")] + list(p.get("choices") or []):
            if not isinstance(place, dict) or place.get("kind") not in (
                "session",
                "new",
            ):
                continue
            if place.get("device") or "::" in str(place.get("title") or ""):
                continue
            place["here"] = True
    return pieces


def not_there_words(name: str, label: str) -> str:
    """What a piece for a project the other computer has no copy of asks."""
    return "%s isn't on %s. Start it there in another folder, or here instead?" % (
        name,
        label,
    )


async def _places_there(pieces: list, computers: list) -> list:
    """New work for another computer gets the project's path THERE
    (:func:`_repo_there`); one that computer has no copy of is held:
    "shop isn't on ml-rig. Start there in another folder, or here?". A
    computer that went off since it was listed: held, "start it here, or
    when it is back?"."""
    out = []
    for p in pieces:
        to = p.get("to") or {}
        if to.get("kind") != "new" or not to.get("device") or to.get("repo_path"):
            out.append(p)
            continue
        label = str(to.get("device_label") or to["device"])
        dev = await asyncio.to_thread(_device, to["device"])
        if dev is None:
            comp = {"key": to["device"], "label": label}
            held = _pr._held(
                p["text"],
                _pr.offline_words(comp),
                p.get("how") or "name",
                [_pr.place_new(p["text"], _guess(p["text"])), dict(to, when_back=True)],
                quote=p.get("quote"),
            )
            held["where"] = p.get("where")
            out.append(held)
            continue
        here = to.get("repo_here") or {}
        if not here.get("path"):
            # No project said: that computer guesses, as its New window does.
            out.append(p)
            continue
        path = await _repo_there(dev, here)
        if path:
            to = dict(to, repo_path=path, repo_name=here.get("name") or "")
            out.append(dict(p, to=to))
            continue
        if path is None:
            out.append(p)  # it did not say: it guesses when it starts
            continue
        anywhere = {k: v for k, v in to.items() if k != "repo_here"}
        held = _pr._held(
            p["text"],
            not_there_words(str(here.get("name") or "That project"), label),
            p.get("how") or "name",
            [anywhere, _pr.place_new(p["text"], here)],
            quote=p.get("quote"),
        )
        held["where"] = p.get("where")
        out.append(held)
    return out


async def _start_there(
    to: dict, text: str, start_anyway: bool, request=None, carry=None
) -> Tuple[str, dict]:
    """New work on another computer, started once → ``(state, fields)``.
    The create goes over the link to its ``POST /api/instances`` (the route
    the New window uses for another computer) with a request id
    (core.send_session ``_create_once``): a name taken there steps to the
    next free one, and an answer that does not come is "may have started:
    look there first"; sending again asks for the same start, never a
    second. Off now: it waits (``later``) when the person said so, else it
    is held."""
    from backend.web.core import remote as _remote
    from backend.web.core import send_session as _send

    key = str(to.get("device") or "")
    label = str(to.get("device_label") or key)
    dev = await asyncio.to_thread(_device, key)
    if dev is None:
        if to.get("when_back"):
            return "later", {}
        comp = {"key": key, "label": label}
        return "held", {
            "to": None,
            "why": _pr.offline_words(comp),
            "choices": [
                _pr.place_new(text, _guess(text)),
                dict(to, when_back=True),
            ],
        }
    if request is not None:
        # Pictures and shared-file codes become files that exist there.
        from backend.web.core import paste_paths as _paste_paths

        try:
            text = (await _paste_paths.for_device(request.scope, dev, text)).text
        except _paste_paths.Failed as err:
            return "failed", {"error": "Nothing was started: " + err.message}
    elif carry:
        try:
            text = (await _carry_kept(dev, carry, "")).text
        except _paste_paths_mod().Failed as err:
            return "failed", {"error": "Nothing was started: " + err.message}
    body: dict = {"prompt": text, "from_main": True}
    if not to.get("repo_path") and (to.get("repo_here") or {}).get("path"):
        path = await _repo_there(dev, to["repo_here"])
        if path:
            to = dict(to, repo_path=path)
    if to.get("repo_path"):
        body["repo_path"] = str(to["repo_path"])
    else:
        body["guess_place"] = True
    if start_anyway:
        body["start_anyway"] = True
    asked = time.time()
    try:
        name, resp = await _send._create_once(
            dev, str(to.get("title") or "untitled"), body, "", how="dispatch"
        )
    except _send.Refusal as err:
        fields = {"error": err.message.strip()}
        if err.code in ("maybe_started", "no_answer"):
            fields["maybe_started"] = True
        if "low on memory" in err.message:
            fields["memory_confirm"] = True
        return "failed", fields
    try:
        await _remote.refresh_instances(dev["key"])
    except Exception:  # noqa: BLE001 — the mirror poll catches up
        pass
    title = _remote.join_title(dev["key"], name)
    result = {"session": title, "device": key, "device_label": label, "since": asked}
    if name != to.get("title"):
        result["renamed"] = name
    if isinstance(resp, dict) and resp.get("queued"):
        result["waiting_for_memory"] = True
    if isinstance(resp, dict) and resp.get("settled"):
        result["settled"] = True
    return "sent", {"result": result, "memory_confirm": None}


async def _send_away(
    title: str, text: str, request=None, carry=None
) -> Tuple[int, dict]:
    """Leave ``text`` on the prompt queue of the session ``<device>::<title>``,
    on the computer it lives on → ``(status, body)``. Its queue, not its
    terminal: the queue types once the agent is free, and what is typed into
    an agent still starting its first turn after a move was lost."""
    from urllib.parse import quote

    from backend.web.core import remote as _remote

    device, _, there = title.partition(_remote.NS)
    dev = _remote.find_device(device)
    if not dev:
        # ``unsent``: nothing went over the link (a dropped link below may
        # have delivered the words, and says "look there" instead).
        return 503, {"error": "%s is not answering now" % device, "unsent": True}
    pasted = None
    if request is not None:
        # A picture or a path from this computer: carried there first, its
        # path there in the words (core.paste_paths); a failed copy sends
        # nothing.
        from backend.web.core import paste_paths as _paste_paths

        try:
            pasted = await _paste_paths.for_device(request.scope, dev, text, there)
        except _paste_paths.Failed as err:
            return err.status, {"error": "Nothing was sent: " + err.message}
        text = pasted.text
    elif carry:
        try:
            pasted = await _carry_kept(dev, carry, there)
        except _paste_paths_mod().Failed as err:
            return err.status, {"error": "Nothing was sent: " + err.message}
        text = pasted.text
    status, body = await _remote.post_json(
        dev,
        "/api/instances/%s/queue" % quote(there, safe=""),
        {"text": text},
    )
    if not status:  # asleep, or the link dropped
        return 503, {"error": "%s did not answer; look there before resending" % device}
    body = body if isinstance(body, dict) else {}
    if pasted is not None and pasted.note:
        body["paste_note"] = pasted.note
    return status, body


def _paste_paths_mod():
    from backend.web.core import paste_paths as _paste_paths

    return _paste_paths


#: The scope a kept piece is carried with when its computer is back: no
#: header, no cookie, no client: it lends no credential and is no person.
#: What proved the person sent it was judged at Enter (:func:`_keep_files`).
_KEPT_SCOPE = {"type": "http", "method": "POST", "path": "/api/dispatch", "headers": []}


async def _keep_files(piece: dict, request) -> dict:
    """A piece that waits for its computer (``later``) and names files:
    what carries them once that computer answers, judged and brought here
    NOW, while the person's own request is in hand → fields for
    :func:`core.prompt_router.settle`.

    The same rule as a send now (``paste_paths.for_device``): only words
    the person's own page sent, from a caller that may lend this
    computer's credential. Shared files on a third computer are fetched
    here now; files here stay where they are. Kept on the piece: ``carry:
    {text}`` (the words with every file on this computer), never a header,
    cookie or token. A file that can't be brought fails the piece: nothing
    is kept and nothing goes. ``{}`` when there is nothing to carry."""
    pp = _paste_paths_mod()
    text = str(piece.get("text") or "")
    if request is None or not pp.wants(text, True):
        return {}
    from backend.web.core import remote as _remote

    if not pp.from_person(request) or not await _remote.may_lend_credential(
        request.scope
    ):
        return {}
    try:
        out = await pp.prepare(request.scope, text)
    except pp.Failed as err:
        return {"state": "failed", "error": "Nothing was kept to send: " + err.message}
    return {"carry": {"text": out.text}}


async def _carry_kept(dev: dict, carry: dict, session: str):
    """A kept piece's files, carried to ``dev`` now that it answers (its
    words as kept at Enter) → ``paste_paths.Outcome``."""
    text = str((carry or {}).get("text") or "")
    return await _paste_paths_mod().prepare(
        dict(_KEPT_SCOPE), text, dev=dev, session=session
    )


async def _send_session(title: str, text: str, request) -> Tuple[int, dict]:
    return await _router_routes._send_to(title, text, request)


async def _revive_send(title: str, text: str, request) -> Tuple[int, dict]:
    """A closed session's follow-up: ``POST /api/instances/{title}/revive-send``
    in process, the path Steer uses — it reopens the session from Recently
    closed (its own worktree and conversation) and leaves ``text`` on its
    prompt queue → ``(status, body)``; ``body["title"]`` is the reopened
    session's name."""
    return await _router_routes._revive_send(title, text, request)


def _is_live(title: str) -> bool:
    try:
        return title in _server().ENGINE.instances
    except Exception:  # noqa: BLE001 — no engine: nothing is live
        return False


async def _queue_to(title: str, text: str) -> Tuple[int, dict]:
    """Behind its turn or its question: on ``title``'s prompt queue."""
    return await asyncio.to_thread(_router_routes._queue_to, title, text)


async def _answer_choice(title: str, choice: str, request) -> Tuple[int, dict]:
    """The pick on ``title``'s question menu (router routes)."""
    return await _router_routes._answer_choice(title, choice, request)


async def _answer_no(title: str, note: str, request) -> Tuple[int, dict]:
    """No on ``title``'s permission, ``note`` as its why (router routes)."""
    return await _router_routes._answer_no(title, note, request)


def _named(place: dict, raw: dict) -> None:
    """The name the person gave the new session, kept on its place."""
    name = str(raw.get("name") or "").strip()[:200]
    if name:
        place.update(title=name, named=True)


async def _start_new(
    text: str, repo_path: str, start_anyway: bool, request, **chosen
) -> Tuple[int, dict]:
    return await _router_routes._start_new(
        text, repo_path, start_anyway, request, **chosen
    )


def _queue_ids(title: str) -> List[str]:
    from backend.web.core import prompt_queue as _pq

    try:
        return [str(i.get("id")) for i in _pq.list_queue(title) if i.get("id")]
    except Exception:  # noqa: BLE001 — no queue: nothing waits
        return []


def _unqueue(title: str, item_id: str) -> bool:
    """Take a prompt out of a session's queue → whether it was still there
    (not typed yet)."""
    from backend.web.core import prompt_queue as _pq

    if item_id not in _queue_ids(title):
        return False
    _pq.remove_item(title, item_id)
    try:
        _server()._emit_queue_changed(title)
    except Exception:  # noqa: BLE001 — the list redraws on its next read
        pass
    return True


async def _remove_session(title: str) -> Tuple[int, dict]:
    resp = await _server().delete_instance(title)
    return resp.status_code, _body(resp)


def _live_sessions() -> List[dict]:
    """``[{title, lineage_id, created_at}]``: this computer's sessions, each
    with its own id (``lineage_id``, set when it was made)."""
    out = []
    for title, inst in list(_server().ENGINE.instances.items()):
        created = getattr(inst, "CreatedAt", None)
        try:
            at = float(created.timestamp()) if created else 0.0
        except Exception:  # noqa: BLE001 — an odd stamp is "long ago"
            at = 0.0
        out.append(
            {
                "title": str(title),
                "lineage_id": str(getattr(inst, "LineageId", "") or ""),
                "created_at": at,
            }
        )
    return out


def _start_waiting(title: str) -> bool:
    """A start for ``title`` is still on its way: in flight (core.pending)
    or waiting in the launch queue (it survives a restart)."""
    from backend.web.core import launch_gate as _lg
    from backend.web.core import pending as _pending

    return _pending.has(title) or _lg.waiting(title) is not None


def _cancel_queued(title: str) -> bool:
    """Call back a start still waiting in the launch queue → whether it was
    there (it never starts then)."""
    from backend.web.core import launch_gate as _lg

    return _lg.cancel(title)


def _add_idea(text: str, repo: str) -> dict:
    from backend.web.core import idea_backlog as _ib

    return _ib.add(text, repo=repo)


def _add_reminder(text: str, due: str) -> dict:
    """ "remind me …": an item on the person's own list (Your list), with
    its date when the words gave one; never an agent run."""
    from backend.web.addons.todo import store as _todo

    entry = {"text": text}
    if due:
        entry["due"] = due
    added, updated = _todo.add_items([_todo.clean_new(entry)])
    return (added or updated or [{}])[0]


def _remove_reminder(todo_id: str) -> Optional[str]:
    """Take a reminder off Your list → None, or why not."""
    from backend.web.addons.todo import store as _todo

    return None if _todo.delete_item(str(todo_id)) else None


def _remove_idea(idea_id: str) -> Optional[str]:
    """Take an idea off Your list → None, or why not (it started)."""
    from backend.web.core import idea_backlog as _ib

    idea = _ib.get(idea_id)
    if idea is None:
        return None  # already gone: nothing to take back
    if idea.get("status") != "waiting":
        return "It already started as %s." % (idea.get("session") or "a session")
    _ib.delete(idea_id)
    return None


async def _add_schedule(place: dict, request) -> Tuple[bool, dict]:
    """A template with the piece's timer, saved the way ``POST
    /api/templates`` saves one (the same checks, ``may_configure`` first)."""
    from backend.web.addons import templates as _tpl
    from backend.web.core import template_schedule as _ts

    if not await _auth.may_configure(request.scope):
        return False, {"error": _auth.CONFIGURE_REFUSED}
    prompt = str(place.get("prompt") or "")
    base = prompt if len(prompt) <= 60 else prompt[:59].rstrip() + "…"
    taken = {str(t.get("name") or "").lower() for t in _tpl.list_templates()}
    name, n = base or "Scheduled task", 2
    while name.lower() in taken:
        name, n = "%s %d" % (base, n), n + 1
    body = {
        "name": name,
        "prompt": prompt,
        "repo_path": str(place.get("repo_path") or ""),
        "schedule": place.get("schedule"),
    }
    try:
        body["schedule"] = _ts.normalize_schedule(body["schedule"])
    except ValueError as err:
        return False, {"error": str(err)}
    problem = _ts.run_problem(body) if body["schedule"] else "it says no time"
    if problem:
        return False, {"error": "can't schedule it: " + problem}
    refusal = _tpl.save_refusal(body)
    if refusal is not None:
        return False, refusal
    saved = await asyncio.to_thread(_tpl.save_template, body)
    return True, {"template": saved["name"]}


async def _remove_schedule(name: str, request) -> Optional[str]:
    from backend.web.addons import templates as _tpl

    if not await _auth.may_configure(request.scope):
        return _auth.CONFIGURE_REFUSED
    await asyncio.to_thread(_tpl.delete_template, name)
    return None


async def _start_ticket(place: dict, request, **route) -> Tuple[int, dict]:
    """``route``: ``plan`` and ``extra_prompt`` for Start right's fuller way."""
    body = {"source": place.get("source"), "id": place.get("id")}
    if place.get("repo"):
        body["repo"] = place.get("repo")
    body.update({k: v for k, v in route.items() if v})
    # A start that went through Home already was sized there.
    body["way"] = "just"
    resp = await _server().ticket_force_start(body, request)
    return resp.status_code, _body(resp)


def _body(resp) -> dict:
    try:
        body = json.loads(resp.body)
    except Exception:  # noqa: BLE001
        body = {}
    return body if isinstance(body, dict) else {}


def _record(piece: dict, target: str, new: bool, status: str) -> None:
    """A line in the send history (Recently sent), as the router keeps one."""
    try:
        _pr.record(
            {
                "text": piece.get("text"),
                "target": target,
                "new": new,
                "how": "dispatch",
                "reason": piece.get("why"),
                "confidence": piece.get("confidence"),
                "status": status,
                "person": _WHO.get(),
                "acted": _ACTED.get() or None,
            }
        )
    except Exception:  # noqa: BLE001 — the history is a nicety
        pass


# --------------------------------------------------------------------------- #
# Landing and taking back
# --------------------------------------------------------------------------- #
async def _land(piece: dict, request) -> Tuple[str, dict]:
    """Send one claimed piece to its place → ``(state, fields)`` for
    :func:`core.prompt_router.settle`."""
    to = piece.get("to") or {}
    kind = to.get("kind")
    text = str(piece.get("text") or "")
    # Kept at Enter for a computer that was off (:func:`_keep_files`).
    carry = piece.get("carry") if request is None else None
    if kind == "session" and isinstance(to.get("start_of"), dict):
        # Start right: a detail for a start still waiting at its questions.
        return await _join_start(piece, request)
    if kind == "session":
        titles = [to.get("title")] + list(to.get("also") or [])
        queued: Dict[str, str] = {}
        typed: List[str] = []
        errors: List[str] = []
        reopened: Dict[str, str] = {}
        answered: List[str] = []
        waking: List[str] = []
        held: Dict[str, str] = {}
        if to.get("when_back") and "::" in str(to.get("title") or ""):
            key = str(to["title"]).split("::", 1)[0]
            if await asyncio.to_thread(_device, key) is None:
                return "later", {}
        for title in titles:
            first = title == to.get("title")
            if "::" in str(title or ""):
                # A session on another computer (wave 1.35): on its queue
                # there, typed once its agent is free. Its Undo is there.
                status, body = await _send_away(title, text, request, carry)
                there = str(title).split("::", 1)[0]
                if (
                    status == 503
                    and body.get("unsent") is True
                    and first
                    and len(titles) == 1
                    and await asyncio.to_thread(_device, there) is None
                ):
                    # Its computer went away before anything was sent: the
                    # words wait for it (``later``, Undo can take them back)
                    # and go once, when it is back (:func:`send_later`).
                    # Never failed and dropped — a sentence is never lost.
                    return "later", {
                        "to": dict(to, when_back=True, device=to.get("device") or there)
                    }
                if status >= 300:
                    there, name = title.split("::", 1)
                    errors.append(
                        body.get("error") or _pr.refused_words(name, there, status)
                    )
                    continue
                queued[title] = str(body.get("id") or "")
                _record(piece, title, False, "queued")
                continue
            if first and to.get("deny") and _is_live(title):
                # A "no, …" to its permission: its No pressed, the words
                # left as the why on its queue. A prompt that changed
                # meanwhile fails, said; nothing else is pressed.
                note = text if to.get("note") else ""
                status, body = await _answer_no(title, note, request)
                if status >= 300:
                    errors.append("%s: %s" % (title, body.get("error") or status))
                    continue
                answered.append(title)
                _record(piece, title, False, "answered")
                continue
            if first and to.get("choice") and _is_live(title):
                # A reply to its question-tool menu: the option it names is
                # picked, as the answer buttons pick it. Nothing else is
                # pressed: a menu that changed meanwhile fails, said.
                status, body = await _answer_choice(title, to["choice"], request)
                if status >= 300:
                    errors.append("%s: %s" % (title, body.get("error") or status))
                    continue
                answered.append(title)
                _record(piece, title, False, "answered")
                continue
            if first and to.get("wait") and _is_live(title):
                # Mid-turn, or waiting on you: on its queue, typed once the
                # agent is free (Undo and Move it... take it back till then).
                status, body = await _queue_to(title, text)
                if status >= 300:
                    errors.append("%s: %s" % (title, body.get("error") or status))
                    continue
                queued[title] = str(body.get("id") or "")
                _record(piece, title, False, "queued")
                continue
            away = (to.get("away") or {}).get(title)
            if away and not _is_live(title):
                # It moved: typed into it on the computer it lives on now.
                status, body = await _send_away(away, text, request)
                if status >= 300:
                    errors.append("%s: %s" % (title, body.get("error") or status))
                    continue
                typed.append(title)
                _record(piece, title, False, "sent")
                continue
            if to.get("revive") == "reopen" and not _is_live(title):
                # Closed work: reopened through Recently closed, the words
                # on its queue (it may come back under a new name).
                status, body = await _revive_send(title, text, request)
                if status >= 300:
                    errors.append("%s: %s" % (title, body.get("error") or status))
                    continue
                back = str(body.get("title") or title)
                reopened[title] = back
                ids = _queue_ids(back)
                queued[back] = ids[-1] if ids else ""
                _record(piece, back, False, "queued")
                continue
            before = set(_queue_ids(title))
            asleep = to.get("revive") == "wake" or _is_asleep(title)
            status, body = await _send_session(title, text, request)
            if status >= 300 and body.get("queued") is True:
                # Held offline after a crash: /send answers 409 but QUEUED the
                # words, and they go when it is started again. Never "it never
                # went" (a real claude took them on Start); Undo unqueues them.
                new_ids = [i for i in _queue_ids(title) if i not in before]
                queued[title] = new_ids[-1] if new_ids else ""
                held[title] = str(body.get("error") or "")
                _record(piece, title, False, "queued")
                continue
            if status >= 300:
                errors.append("%s: %s" % (title, body.get("error") or status))
                continue
            if body.get("queued"):
                new_ids = [i for i in _queue_ids(title) if i not in before]
                queued[title] = new_ids[-1] if new_ids else ""
                if asleep:
                    # It wakes for this: typed once its CLI is ready (a real
                    # claude took 40 s, step 4), "waking", never "idle".
                    waking.append(title)
            else:
                typed.append(title)
            _record(piece, title, False, "queued" if body.get("queued") else "sent")
        if not typed and not queued and not answered:
            return "failed", {"error": "; ".join(errors)}
        result = {"typed": typed, "queued": queued, "sent_at": time.time()}
        if waking:
            result["waking"] = waking
        if held:
            result["held"] = held  # title -> why it waits ("press Start …")
        if answered:
            result["answered"] = answered
        if reopened:
            result["reopened"] = reopened
        if errors:
            result["errors"] = errors
        state = "queued" if queued and not typed else "sent"
        return state, {"result": result}
    if kind == "new" and to.get("device"):
        state, fields = await _start_there(
            to, text, piece.get("start_anyway") is True, request, carry
        )
        if state == "sent":
            _record(piece, fields["result"]["session"], True, "started")
        return state, fields
    if kind in ("new", "ticket"):
        asked = time.time()
        # Start right: a feature (or a start told Plan it first) goes on the
        # route with its three notes; anything else starts as before.
        st = piece.get("start")
        full = _sr.full_way(st)
        kept = _sr.final_notes(st, text) if full else {}
        # Gone by itself with a question still open: the agent is told the
        # answers may come later (they are typed in as they come).
        late = full and isinstance(st, dict) and st.get("step") == "asking"
        # The details sent while it waited go in with it.
        whole = _sr.with_details(text, st)
        added = whole[len(text) :].strip()
        if kind == "new":
            status, body = await _start_new(
                _sr.first_prompt(whole, kept, late) if full else whole,
                str(to.get("repo_path") or ""),
                piece.get("start_anyway") is True,
                request,
                # A name the person chose (+ New's name chip), else the task's.
                **(
                    {"name": to["title"]}
                    if to.get("named")
                    else (
                        # Named from the request, not from the notes after it.
                        {"name": _router_routes._session_create.title_from_prompt(text)}
                        if full
                        else {}
                    )
                ),
                **({"plan": _sr.ROUTE_ID} if full else {}),
            )
        elif full:
            status, body = await _start_ticket(
                to,
                request,
                plan=_sr.ROUTE_ID,
                extra_prompt=_sr.first_prompt(added, kept, late).strip(),
            )
        else:
            status, body = await _start_ticket(to, request, extra_prompt=added)
        if status >= 300:
            fields = {"error": str(body.get("error") or "HTTP %d" % status)}
            if body.get("memory_confirm"):
                fields["error"] = str(
                    body.get("message") or "This computer is short of memory"
                )
                fields["memory_confirm"] = True
            await asyncio.to_thread(
                _settle_joined,
                st,
                "failed",
                error="It did not start: " + fields["error"],
            )
            return "failed", fields
        title = str(body.get("title") or body.get("session") or "")
        result = {"session": title, "since": asked}
        await asyncio.to_thread(_settle_joined, st, "sent", result={"session": title})
        if full:
            result["start_right"] = True
            try:
                await asyncio.to_thread(
                    _sr.keep_notes,
                    title,
                    str(to.get("repo_path") or to.get("repo") or ""),
                    text,
                    kept,
                )
            except Exception:  # noqa: BLE001 — the start stands without them
                pass
        if kind == "ticket" and title:
            # The ticket's session is made from the ticket: a picture that
            # came with the words waits on its queue (core.route_codes).
            codes = " ".join(c.raw for c in _route_codes.take_out(text)[1])
            if codes:
                await _queue_to(title, codes)
        lineage = str(body.get("lineage_id") or "")
        if not lineage:
            # A start that names no id (a ticket's): its session, once made,
            # is the one with this title made after we asked.
            _found, lineage = await asyncio.to_thread(_ours, result)
        if lineage:
            result["lineage_id"] = lineage
        if kind == "new":
            _record(piece, title, True, "started")
        return "sent", {"result": result, "memory_confirm": None}
    if kind == "idea":
        try:
            idea = await asyncio.to_thread(
                _add_idea, text, str(to.get("repo_path") or "")
            )
        except Exception as err:  # noqa: BLE001 — a full list says so
            return "failed", {"error": str(err)}
        return "sent", {"result": {"idea": idea.get("id")}}
    if kind == "schedule":
        ok, body = await _add_schedule(to, request)
        if not ok:
            return "failed", {"error": str(body.get("error") or "not saved")}
        return "sent", {"result": body}
    if kind == "remind":
        try:
            item = await asyncio.to_thread(
                _add_reminder, str(to.get("text") or text), str(to.get("due") or "")
            )
        except Exception as err:  # noqa: BLE001 — a full list says so
            return "failed", {"error": str(err)}
        return "sent", {"result": {"todo": item.get("id"), "due": item.get("due", "")}}
    return "failed", {"error": "no place to go"}


#: What :func:`_reverse` answers for a session still starting: Undo has
#: not won yet, it is ``stopping``.
STOPPING = "stopping"
#: A session made less than this long ago is left to finish starting before
#: it is removed (the next pass removes it).
STOP_SETTLE_S = 3.0
#: How long a stop keeps trying before it says it could not.
STOP_GIVE_UP_S = 1800.0


def _ours(res: dict) -> Tuple[Optional[str], str]:
    """The live session this piece's create made → ``(title, lineage_id)``,
    or ``(None, lineage_id)``. Matched on the create's own id
    (``lineage_id``): a rename is followed, and another session that took
    the same title is never ours. A start that named no id is matched on
    its title AND on being made after it was asked (``since``); its id is
    then pinned. With neither, nothing is ours."""
    rows = _live_sessions()
    lineage = str(res.get("lineage_id") or "")
    if lineage:
        hit = next((r for r in rows if r["lineage_id"] == lineage), None)
        return (hit["title"] if hit else None), lineage
    title = str(res.get("session") or "")
    since = res.get("since")
    if not title or since is None:
        return None, ""
    hit = next(
        (
            r
            for r in rows
            if r["title"] == title and r["created_at"] >= float(since) - 1.0
        ),
        None,
    )
    return (hit["title"], hit["lineage_id"]) if hit else (None, "")


async def _stop_created(res: dict) -> Tuple[str, str, str]:
    """Try once to stop the session a piece started → ``(outcome, why,
    lineage_id)``. ``outcome``: ``"gone"`` (removed now, never started, or
    no longer there) or ``"stopping"`` (still starting, or the remove was
    refused: try again). Never removes a session this piece did not make
    (:func:`_ours`)."""
    title, lineage = await asyncio.to_thread(_ours, res)
    if title:
        made = next(
            (r for r in await asyncio.to_thread(_live_sessions) if r["title"] == title),
            {},
        )
        if time.time() - float(made.get("created_at") or 0) < STOP_SETTLE_S:
            return STOPPING, "It is still starting.", lineage
        status, body = await _remove_session(title)
        if status < 300:
            return "gone", "", lineage
        why = str(body.get("detail") or body.get("error") or "HTTP %d" % status)
        return STOPPING, why, lineage
    named = str(res.get("session") or "")
    if named and not res.get("lineage_id") and res.get("since") is not None:
        # Not made yet: call back a start still queued, or wait for it.
        if await asyncio.to_thread(_cancel_queued, named):
            return "gone", "", lineage
        if await asyncio.to_thread(_start_waiting, named):
            return STOPPING, "It is still starting.", lineage
    return "gone", "", lineage


#: The stop sweeper: one task at a time, poked when a stop is added or a
#: session is made; ``has``: there may be stops (checked once per process).
_SWEEP: Dict[str, object] = {"task": None, "pokes": 0, "checked": False, "has": False}


async def sweep_stops(now: Optional[float] = None) -> int:
    """One pass over the sessions Undo asked to stop → how many are left.
    A stop that cannot succeed for :data:`STOP_GIVE_UP_S` says so on its
    piece (``undo_error``) instead of trying for ever."""
    left = 0
    for stop in await asyncio.to_thread(_pr.stops):
        res = stop.get("result") or {}
        try:
            outcome, why, lineage = await _stop_created(res)
        except Exception as err:  # noqa: BLE001 — try again next pass
            outcome, why, lineage = STOPPING, str(err) or type(err).__name__, ""
        if lineage and lineage != res.get("lineage_id"):
            await asyncio.to_thread(_pr.update_stop, stop["id"], lineage_id=lineage)
        if outcome == "gone":
            await asyncio.to_thread(_pr.finish_stop, stop["id"])
            continue
        at = time.time() if now is None else now
        if at - float(stop.get("at") or at) > STOP_GIVE_UP_S:
            await asyncio.to_thread(
                _pr.finish_stop,
                stop["id"],
                "%s could not be stopped: %s" % (res.get("session") or "It", why),
            )
            continue
        await asyncio.to_thread(
            _pr.update_stop,
            stop["id"],
            tries=int(stop.get("tries") or 0) + 1,
            error=why,
        )
        left += 1
    _SWEEP["has"] = left > 0
    return left


async def _sweep_loop() -> None:
    me = asyncio.current_task()
    delay = 1.0
    try:
        while True:
            seen = _SWEEP["pokes"]
            left = await sweep_stops()
            if not left and _SWEEP["pokes"] == seen:
                break
            # Sleep, but wake at once when poked (a session was just made).
            waited = 0.0
            while waited < delay and _SWEEP["pokes"] == seen:
                await asyncio.sleep(0.25)
                waited += 0.25
            delay = min(delay * 2, 15.0)
    finally:
        if _SWEEP["task"] is me:
            _SWEEP["task"] = None


def _kick_stops() -> None:
    """Make sure the sweeper runs (on the running loop)."""
    _SWEEP["has"] = True
    _SWEEP["pokes"] = int(_SWEEP["pokes"]) + 1
    task = _SWEEP["task"]
    if task is None or task.done():
        _SWEEP["task"] = asyncio.get_running_loop().create_task(_sweep_loop())


def _on_event(env: dict) -> None:
    """The bus: a session made (or a start that failed) may be one Undo is
    waiting for; the first event after a start checks the store once, so
    stops left by a restart are swept. Never raises; tiny when idle."""
    try:
        event = str(env.get("event") or "")
        if _SWEEP["checked"] and event not in (
            "session.created",
            "session.create_failed",
        ):
            return
        if not _SWEEP["checked"]:
            _SWEEP["checked"] = True
            _SWEEP["has"] = bool(_pr.stops())
        if not _SWEEP["has"]:
            return
        try:
            asyncio.get_running_loop().call_soon(_kick_stops)
        except RuntimeError:
            from backend.web.core import events as _events

            loop = getattr(_events.BUS, "_loop", None)
            if loop is not None and not loop.is_closed():
                loop.call_soon_threadsafe(_kick_stops)
    except Exception:  # noqa: BLE001 — a subscriber never breaks an emit
        pass


def _subscribe() -> None:
    from backend.web.core import events as _events

    _events.BUS.subscribe(_on_event)


_subscribe()


async def _reverse(piece: dict, request) -> Tuple[Optional[str], List[str]]:
    """Take a piece back from where it landed → ``(None, [])``, or ``(why
    not, typed)``: ``typed`` names the sessions that typed a queued prompt
    in before Undo reached it (it cannot be taken back from them). ``(
    STOPPING, [])``: a session it started is still starting; the caller
    keeps a stop (:func:`core.prompt_router.add_stop`), and the piece's
    ``result`` carries the session's id once seen."""
    to = piece.get("to") or {}
    res = piece.get("result") or {}
    kind = to.get("kind")
    if kind == "session" and res.get("joined"):
        # Start right: a detail kept on a start that has not gone yet.
        return await asyncio.to_thread(_unjoin, res), []
    if kind == "session":
        if res.get("answered"):
            return (
                "%s took it as the answer to its question: a pick can't be taken "
                "back." % ", ".join(res["answered"])
            ), []
        there = [t for t in (res.get("queued") or {}) if "::" in t]
        if there:
            return (
                "%s runs on another computer: this is in its queue there. Take it "
                "back in that session."
                % ", ".join(_pr.place_words(_pr.place_session(t)) for t in there)
            ), []
        away = [t for t in res.get("typed") or [] if t in (to.get("away") or {})]
        if away:
            return (
                "%s runs on another computer: this is in its queue there, or "
                "already read. Take it back in that session." % ", ".join(away)
            ), []
        if res.get("typed"):
            return "%s already has it." % ", ".join(res["typed"]), []
        missed = []
        for title, item in (res.get("queued") or {}).items():
            if not item or not await asyncio.to_thread(_unqueue, title, item):
                missed.append(title)
        if missed:
            return (
                "%s typed it in before Undo: a prompt typed into an agent can't "
                "be taken back. Send a correction instead." % ", ".join(missed)
            ), missed
        return None, []
    if kind == "new" and to.get("device"):
        return (
            "%s started on %s. To take it back, close it there."
            % (res.get("session") or "It", to.get("device_label") or to["device"])
        ), []
    if kind in ("new", "ticket"):
        if not res.get("session"):
            return None, []
        if not res.get("lineage_id") and res.get("since") is None:
            # Sent before Dispatch kept the create's id: a session with this
            # title may be someone else's, so it is not removed blind.
            return (
                "%s was started before Dispatch kept its id, so it is not "
                "removed blind: remove it from its row if it is the one."
                % res["session"]
            ), []
        outcome, _why, lineage = await _stop_created(res)
        if lineage:
            res["lineage_id"] = lineage  # pinned: the stop follows a rename
        if outcome == "gone":
            return None, []
        return STOPPING, []
    if kind == "idea" and res.get("idea"):
        return await asyncio.to_thread(_remove_idea, res["idea"]), []
    if kind == "remind" and res.get("todo"):
        return await asyncio.to_thread(_remove_reminder, res["todo"]), []
    if kind == "schedule" and res.get("template"):
        return await _remove_schedule(res["template"], request), []
    return None, []


async def _reverse_safely(piece: dict, request) -> Tuple[Optional[str], List[str]]:
    try:
        return await _reverse(piece, request)
    except Exception as err:  # noqa: BLE001 — said, never a stuck piece
        return "It could not be taken back: %s" % (err or type(err).__name__), []


def _is_asleep(title: str) -> bool:
    """``title`` is a sleeping agent on this computer (core.sleep)."""
    try:
        from backend.web.core import sleep as _sleep_mod

        return bool(_sleep_mod.is_sleeping(title))
    except Exception:  # noqa: BLE001 — a note, never a failed send
        return False


def _typed_now(result: dict, typed: List[str]) -> dict:
    """``result`` with the sessions in ``typed`` moved from queued to typed."""
    res = dict(result or {})
    queued = dict(res.get("queued") or {})
    for t in typed:
        queued.pop(t, None)
    res["queued"] = queued
    res["typed"] = list(res.get("typed") or []) + [
        t for t in typed if t not in (res.get("typed") or [])
    ]
    return res


def _start_right_hold(batch_id: str, piece_id: str, now=None) -> bool:
    """At the end of a feature's Undo grace: its piece keeps waiting, now as
    Start right's interview (``core.start_right``), until it is answered or
    :data:`core.start_right.INTERVIEW_WAIT_S` passes → whether it was held.
    Undo still works the whole time (the piece is still ``waiting``)."""
    now = time.time() if now is None else now
    held = {}

    def fn(p, _b):
        if p.get("state") != "waiting" or float(p.get("goes_at") or 0) > now:
            return
        st = p.get("start")
        if not _sr.opens_now(st):
            return
        _sr.open_interview(st)
        p["goes_at"] = now + _sr.INTERVIEW_WAIT_S
        held["yes"] = True

    try:
        _pr.change_piece(batch_id, piece_id, fn)
    except _pr.DispatchError:
        return False
    return bool(held)


async def _go(batch_id: str, piece_id: str, request, now=None) -> None:
    """Send one piece if its grace is over and nobody else took it."""
    if await asyncio.to_thread(_start_right_hold, batch_id, piece_id, now):
        return
    piece = await asyncio.to_thread(_pr.claim, batch_id, piece_id, now)
    if piece is None:
        return
    try:
        batch = await asyncio.to_thread(_pr.get_batch, batch_id)
    except Exception:  # noqa: BLE001 — unknown: the shared history, as before
        batch = {}
    _WHO.set(str(batch.get("person") or ""))
    _ACTED.set(float(batch.get("at") or 0))
    try:
        state, fields = await _land(piece, request)
    except Exception as err:  # noqa: BLE001 — a crash is a failed piece, said
        state, fields = "failed", {"error": str(err) or type(err).__name__}
    if state == "later":
        kept = await _keep_files(piece, request)
        state = kept.pop("state", state)
        fields.update(kept)
    if state != "failed":
        fields.setdefault("error", None)
    await asyncio.to_thread(_pr.settle, batch_id, piece_id, state, **fields)
    if state == "later":
        _kick_later()


# --------------------------------------------------------------------------- #
# Sent when the computer is back (``later`` pieces)
# --------------------------------------------------------------------------- #
#: Seconds between looks for a computer that is back.
LATER_LOOK_S = 15.0
_LATER: Dict[str, object] = {"task": None, "checked": False}


async def send_later() -> int:
    """One pass: every piece that waits for a computer now answering is
    claimed (once: :func:`core.prompt_router.claim_later`) and sent →
    how many still wait."""
    left = 0
    for batch_id, piece_id, key in await asyncio.to_thread(_pr.later):
        if not key or await asyncio.to_thread(_device, key) is None:
            left += 1
            continue
        piece = await asyncio.to_thread(_pr.claim_later, batch_id, piece_id)
        if piece is None:
            continue
        to = dict(piece.get("to") or {})
        to.pop("when_back", None)
        try:
            batch = await asyncio.to_thread(_pr.get_batch, batch_id)
        except Exception:  # noqa: BLE001
            batch = {}
        _WHO.set(str(batch.get("person") or ""))
        _ACTED.set(float(batch.get("at") or 0))
        try:
            state, fields = await _land(dict(piece, to=to), None)
        except Exception as err:  # noqa: BLE001 — said, never a stuck piece
            state, fields = "failed", {"error": str(err) or type(err).__name__}
        if state == "later":
            left += 1
        else:
            fields.setdefault("carry", None)  # gone, or said why not
            if state != "failed":
                fields.setdefault("error", None)
        await asyncio.to_thread(_pr.settle, batch_id, piece_id, state, **fields)
    return left


async def _later_loop() -> None:
    me = asyncio.current_task()
    try:
        while True:
            try:
                left = await send_later()
            except Exception:  # noqa: BLE001 — try again next look
                left = 1
            if not left:
                break
            await asyncio.sleep(LATER_LOOK_S)
    finally:
        if _LATER["task"] is me:
            _LATER["task"] = None


def _kick_later() -> None:
    """Make sure the later sender runs (on the running loop)."""
    task = _LATER["task"]
    if task is None or task.done():
        _LATER["task"] = asyncio.get_running_loop().create_task(_later_loop())


def _on_event_later(env: dict) -> None:
    """The first event after a start: pieces a restart left waiting for
    their computer are looked after again. Never raises."""
    try:
        if _LATER["checked"]:
            return
        _LATER["checked"] = True
        if not _pr.later():
            return
        try:
            asyncio.get_running_loop().call_soon(_kick_later)
        except RuntimeError:
            from backend.web.core import events as _events

            loop = getattr(_events.BUS, "_loop", None)
            if loop is not None and not loop.is_closed():
                loop.call_soon_threadsafe(_kick_later)
    except Exception:  # noqa: BLE001 — a subscriber never breaks an emit
        pass


def _subscribe_later() -> None:
    from backend.web.core import events as _events

    _events.BUS.subscribe(_on_event_later)


_subscribe_later()


def typed_from_queue(title: str) -> int:
    """The queue drain typed into ``title``: each piece still ``queued``
    there whose prompt left the queue is ``sent`` now (its Undo no longer
    offers to take it out, Home's leg stops saying "in its queue" or
    "waking") → how many. Found with a real agent: a queued piece stayed
    queued after the agent had answered it. Never raises."""
    if not title or "::" in title:
        return 0
    n = 0
    try:
        left = set(_queue_ids(title))
        for b in _pr.batches():
            for p in b.get("pieces") or []:
                if p.get("state") != "queued":
                    continue
                res = p.get("result") or {}
                item = (res.get("queued") or {}).get(title)
                if not item or item in left:
                    continue
                res = _typed_now(res, [title])
                res.pop("waking", None)
                back = "queued" if res.get("queued") else "sent"
                _pr.settle(b["id"], p["id"], back, result=res)
                n += 1
    except Exception:  # noqa: BLE001 — a subscriber never breaks an emit
        pass
    return n


def _on_prompt_sent(env: dict) -> None:
    if env.get("event") != "session.prompt_sent":
        return
    title = str(env.get("session") or "")
    threading.Thread(
        target=typed_from_queue, args=(title,), name="dispatch-typed", daemon=True
    ).start()


def _subscribe_typed() -> None:
    from backend.web.core import events as _events

    _events.BUS.subscribe(_on_prompt_sent)


_subscribe_typed()


def _later_request(request: Request) -> Request:
    """The request as a piece sent after the grace carries it: the same
    caller (its scope: who, from where), no body."""
    return Request(dict(request.scope))


#: Seconds a batch's timer sleeps at most before it looks again (a move may
#: have given a piece a new grace meanwhile).
_LOOK_S = 0.5


async def _run_batch(batch_id: str, request) -> None:
    """A batch's grace timer: send its due pieces in the order they were
    written (two thoughts for one session reach it in order), sleep until
    the next one is due, stop when none waits and nothing poked it."""
    me = asyncio.current_task()
    try:
        while True:
            seen = _POKES.get(batch_id, 0)
            try:
                batch = await asyncio.to_thread(_pr.get_batch, batch_id)
            except _pr.DispatchError:
                break
            now = time.time()
            waiting = [p for p in batch["pieces"] if p.get("state") == "waiting"]
            due = [p for p in waiting if float(p.get("goes_at") or 0) <= now]
            for p in due:
                await _go(batch_id, p["id"], request)
            if due:
                continue
            if not waiting:
                if _POKES.get(batch_id, 0) == seen:
                    break
                continue
            nxt = min(float(p.get("goes_at") or 0) for p in waiting) - now
            await asyncio.sleep(max(0.05, min(nxt, _LOOK_S)))
    finally:
        if _TIMERS.get(batch_id) is me:
            _TIMERS.pop(batch_id, None)
            _POKES.pop(batch_id, None)


def _arm(batch_id: str, request) -> None:
    """Make sure the batch's timer runs (it picks up every waiting piece,
    a moved one too). Module-level: tests replace it."""
    _POKES[batch_id] = _POKES.get(batch_id, 0) + 1
    task = _TIMERS.get(batch_id)
    if task is None or task.done():
        _TIMERS[batch_id] = asyncio.create_task(
            _run_batch(batch_id, _later_request(request))
        )


async def flush_due(request, now: Optional[float] = None) -> None:
    """Send every piece whose grace is over (each still claimed once)."""
    for batch_id, piece_id in await asyncio.to_thread(_pr.due, now):
        await _go(batch_id, piece_id, request, now)


async def _start(batch: dict, request, grace: float) -> None:
    """Send what is due now (in order), or arm the batch's timer."""
    waiting = [p for p in batch["pieces"] if p.get("state") == "waiting"]
    if not waiting:
        return
    if grace > 0:
        _arm(batch["id"], request)
        return
    for p in waiting:
        await _go(batch["id"], p["id"], request)


# --------------------------------------------------------------------------- #
# Start right: how big a start is
# --------------------------------------------------------------------------- #
def _sized(pieces: list, payload: dict) -> None:
    """Each piece that starts work on this computer (a new session, a
    ticket) carries its size (``core.start_right``) when the sender asked
    for it (``start_right: true``): rules over its words, no model. ``payload["way"]`` (``just`` / ``full``) is the person's own
    call for every start in it; ``payload["ticket"]`` a tracker's type and
    labels."""
    if payload.get("start_right") is not True:
        # Only where the page can show the offer and the interview: Home's
        # thread (its field, and a ticket started from Incoming). The top
        # box, voice and the phone's sheet start as before.
        return
    if payload.get("way") != "full" and _first_start_due():
        # A new install's first sentence just starts: the first five minutes
        # are for seeing an agent work, not for answering questions.
        return
    way = str(payload.get("way") or "auto")
    if way not in _sr.WAYS:
        way = "auto"
    hint = payload.get("ticket") if isinstance(payload.get("ticket"), dict) else None
    for p in pieces:
        # A held line picked (or moved) onto a new session later is sized
        # then, the same way (:func:`_resized`).
        p["sized"] = way
        to = p.get("to") or {}
        kind = to.get("kind")
        if kind not in ("new", "ticket") or to.get("device") or p.get("start"):
            continue
        words = str(p.get("text") or p.get("quote") or to.get("title") or "")
        if kind == "ticket":
            words = str(to.get("title") or words)
        st = _sr.fresh(words, hint if kind == "ticket" else None)
        if kind == "ticket" and hint is None:
            # A ticket is planned work: it leans to the fuller way.
            st = _sr.fresh(words, {"type": "", "labels": []})
        st["way"] = way
        p["start"] = st


def _first_start_due() -> bool:
    """Whether this is a new install that has started nothing yet."""
    try:
        from ..core import first_start as _fs

        return bool(_fs.due())
    except Exception:
        return False


def _resized(p: dict, place: dict) -> None:
    """Under the store's lock, a piece given a new place by hand (a pick out
    of "Not sure where this goes", a move): one that now starts work is
    sized as :func:`_sized` would have at Enter, when its send was sized;
    one that no longer starts work loses its start (no interview for a line
    sent to a session)."""
    starts = place.get("kind") in ("new", "ticket") and not place.get("device")
    if not starts:
        p.pop("start", None)
        return
    way = p.get("sized")
    if not way or isinstance(p.get("start"), dict):
        return
    words = str(p.get("text") or p.get("quote") or place.get("title") or "")
    if place.get("kind") == "ticket":
        words = str(place.get("title") or words)
    st = _sr.fresh(
        words, {"type": "", "labels": []} if place["kind"] == "ticket" else None
    )
    st["way"] = way if way in _sr.WAYS else "auto"
    p["start"] = st


def _to_waiting_starts(pieces: list, rows: list, person: str) -> list:
    """A start that waits at its offer, interview or notes (``core.
    start_right.is_waiting_start``) is a place for the same person's next
    words: scored by the router's own scorer (core.session_topics ``rank``)
    beside the sessions, as the session it is about to be. Sure, a line that
    was going to start new work (or was held) goes there without asking;
    likely, it is held with that start offered first. A line placed by a
    name, an @ or a cue stays where it is. Never a second session for the
    same work.

    While Home talks to a session, a line placed there only because it is
    the session talked to (``how`` "target") is no clear lead past a
    waiting start: sure, it joins the start; likely, it is held with the
    start first and the session talked to next (the owner's ruling; the
    journey failed about one run in six, whenever an earlier session had
    become the one talked to)."""
    waiting = []
    try:
        for b in _pr.batches():
            if str(b.get("person") or "") != person:
                continue
            for p in b.get("pieces") or []:
                if _sr.is_waiting_start(p):
                    waiting.append((b["id"], p))
    except Exception:  # noqa: BLE001 — no history: no waiting starts
        return pieces
    if not waiting:
        return pieces
    live = [r for r in rows if isinstance(r, dict) and r.get("title")]
    names = {str(r["title"]) for r in live}
    # A project's name says which project, not which work ("in acme-web").
    projects = {_pr._repo(r) for r in live} | {
        str((p.get("to") or {}).get("repo_name") or "") for _b, p in waiting
    }
    starts = []
    for bid, p in waiting:
        to = p.get("to") or {}
        text = str(p.get("text") or p.get("quote") or "")
        title = str(to.get("title") or "") or (
            _router_routes._session_create.title_from_prompt(text) or ""
        )
        if not title or title in names:
            continue
        place = _pr.place_session(title)
        place["start_of"] = {"batch": bid, "piece": str(p.get("id") or "")}
        starts.append(
            (
                {"title": title, "task": _no_projects(text, projects), "topics": {}},
                place,
            )
        )
    if not starts:
        return pieces

    def own(place: dict) -> dict:
        # Each detail its own token: it is kept, taken back and told by it.
        return dict(place, start_of=dict(place["start_of"], detail=uuid.uuid4().hex))

    out = []
    for piece in pieces:
        to = piece.get("to")
        targeted = (
            isinstance(to, dict)
            and to.get("kind") == "session"
            and piece.get("how") == "target"
        )
        open_ = (
            targeted
            or to is None
            or (
                isinstance(to, dict)
                and (
                    (to.get("kind") == "new" and not to.get("named"))
                    or (to.get("kind") == "session" and piece.get("how") == "words")
                )
            )
        )
        text = str(piece.get("text") or piece.get("quote") or "")
        if (
            not open_
            or not text.strip()
            or (_pr.opens_new_work(text) and _sr.size(text)["size"] == _sr.FEATURE)
        ):
            # A feature of its own is new work, not a detail of another.
            out.append(piece)
            continue
        try:
            ranked = _topics.rank(
                _no_projects(text, projects), live + [r for r, _pl in starts], here=""
            )
        except Exception:  # noqa: BLE001 — unscored: as the router placed it
            out.append(piece)
            continue
        mine = [f for f in ranked if any(f["row"] is r for r, _pl in starts)]
        best = mine[0] if mine else None
        if best is None or best["evidence"] < _topics.LIKELY_MIN:
            out.append(piece)
            continue
        place = next(pl for r, pl in starts if r is best["row"])
        title = place["title"]
        if best is ranked[0] and best["sure"]:
            out.append(
                dict(
                    piece,
                    to=own(place),
                    confidence="high",
                    how="words",
                    why=_sr.joined_words(title),
                    choices=[],
                )
            )
            continue
        if to is not None and to.get("kind") == "session" and not targeted:
            # Placed on a session by its words, and the waiting start is
            # only likely: the router's place stands.
            out.append(piece)
            continue
        others = [c for c in piece.get("choices") or [] if isinstance(c, dict)]
        if to is not None:
            others = [to] + others
        others = [c for c in others if not _pr._same_place(c, place)]
        out.append(
            dict(
                piece,
                to=None,
                confidence="low",
                why="It may be more for %s, which has not started yet." % title,
                choices=[own(place)] + others[:3],
            )
        )
    return out


def _no_projects(text: str, projects) -> str:
    """``text`` without the project names in it."""
    for name in projects or ():
        if name:
            text = re.sub(
                r"(?<![\w-])%s(?![\w-])" % re.escape(name), " ", text, flags=re.I
            )
    return text


def _join(ref: dict, text: str) -> dict:
    """Keep ``text`` on the waiting start ``ref`` → ``{"joined": True}``,
    or what it is now (``{"state", "session"}``) when it no longer waits."""
    out: dict = {}

    def fn(p, _b):
        if _sr.is_waiting_start(p):
            _sr.join_detail(p["start"], text, ref.get("detail") or "")
            out["joined"] = True
            return
        out["state"] = str(p.get("state") or "")
        out["session"] = str((p.get("result") or {}).get("session") or "")

    _pr.change_piece(ref["batch"], ref["piece"], fn)
    return out


async def _join_start(piece: dict, request) -> Tuple[str, dict]:
    """Land a detail on the start it was placed with: kept on it while it
    waits (it goes into the first prompt), sent to its session once it
    started, refused in words when it was taken back."""
    to = piece.get("to") or {}
    ref = to["start_of"]
    title = str(to.get("title") or "")
    try:
        got = await asyncio.to_thread(_join, ref, str(piece.get("text") or ""))
    except _pr.DispatchError:
        got = {"state": "undone"}
    if got.get("joined"):
        _record(piece, title, False, "queued")
        return "queued", {"result": {"queued": {}, "joined": dict(ref, title=title)}}
    if got.get("session") and got.get("state") in ("sent", "queued"):
        # It started meanwhile: the detail goes to it like any message.
        return await _land(dict(piece, to=_pr.place_session(got["session"])), request)
    if got.get("state") in ("sending", "stopping"):
        return "failed", {
            "error": "%s is starting right now: send it again in a moment." % title
        }
    return "failed", {
        "error": "%s was taken back before it started: Move this where it goes." % title
    }


def _unjoin(res: dict) -> Optional[str]:
    """Undo of a detail kept on a waiting start → None, or why not."""
    ref = res.get("joined") or {}
    said: dict = {}

    def fn(p, _b):
        st = p.get("start")
        if p.get("state") == "waiting" and isinstance(st, dict):
            said["ok"] = _sr.drop_detail(st, ref.get("detail", ""))

    try:
        _pr.change_piece(ref.get("batch", ""), ref.get("piece", ""), fn)
    except _pr.DispatchError:
        return None  # the start is gone: nothing holds the detail
    if said:
        return None
    return "%s already started with it." % (ref.get("title") or "It")


def _settle_joined(st: Optional[dict], state: str, **fields) -> None:
    """The details kept on a start, once it went (``sent``, with its
    session), failed or was taken back: each one's own piece says so."""
    keys = {
        str(d.get("key"))
        for d in (st or {}).get("details") or []
        if isinstance(d, dict) and d.get("key")
    }
    if not keys:
        return

    def fn(p, _b):
        joined = (p.get("result") or {}).get("joined") or {}
        if p.get("state") != "queued" or joined.get("detail") not in keys:
            return
        p["state"] = state
        p["goes_at"] = None
        for k, v in fields.items():
            p[k] = v

    try:
        found = [
            (b["id"], p["id"])
            for b in _pr.batches()
            for p in b.get("pieces") or []
            if ((p.get("result") or {}).get("joined") or {}).get("detail") in keys
        ]
    except Exception:  # noqa: BLE001 — no history: nothing to say
        return
    for bid, pid in found:
        try:
            _pr.change_piece(bid, pid, fn)
        except Exception:  # noqa: BLE001 — a cleared history: nothing to say
            continue


#: What a person may do to a start (``POST …/start``).
START_ACTS = ("just", "full", "answer", "skip", "yes")


def _start_act(p: dict, act: str, payload: dict, now: float) -> None:
    """One press on a start, under the store's lock (raises
    :class:`core.prompt_router.DispatchError` to refuse)."""
    if p.get("state") != "waiting":
        raise _pr.DispatchError(_pr.undo_words(p)["words"] or "It is not waiting.")
    to = p.get("to") or {}
    st = p.get("start")
    if not isinstance(st, dict):
        if act != "full" or to.get("kind") not in ("new", "ticket"):
            raise _pr.DispatchError("This one does not start work.")
        st = p["start"] = _sr.fresh(str(p.get("text") or p.get("quote") or ""))
    text = str(p.get("text") or p.get("quote") or to.get("title") or "")
    try:
        if act == "just":
            st["way"] = "just"
            p["goes_at"] = now
        elif act == "full":
            st["way"] = "full"
            if st.get("step") == "offer":
                _sr.open_interview(st)
            p["goes_at"] = now + _sr.INTERVIEW_WAIT_S
        elif act == "answer":
            _sr.answer(
                st, str(payload.get("q") or ""), str(payload.get("text") or ""), text
            )
            p["goes_at"] = now + _sr.INTERVIEW_WAIT_S
        elif act == "skip":
            if st.get("step") == "offer":
                _sr.open_interview(st)
            _sr.to_notes(st, text)
            p["goes_at"] = now + _sr.INTERVIEW_WAIT_S
        elif act == "yes":
            if st.get("step") not in ("asking", "notes"):
                raise _pr.DispatchError("There are no notes to agree to yet.")
            if st.get("step") == "asking":
                _sr.to_notes(st, text)
            p["goes_at"] = now
    except ValueError as err:
        raise _pr.DispatchError(str(err), status=400)


def _late_act(p: dict, act: str, payload: dict) -> dict:
    """Under the store's lock, on a start that went by itself with questions
    left (``core.start_right.is_late``): ``answer`` records it, ``skip``
    ends the questions → ``{session, tell, notes?, repo, text}`` for the
    caller to type ``tell`` to the running agent and keep the notes once
    they are whole. Any other press is refused (it already started)."""
    st = p["start"]
    to = p.get("to") or {}
    text = str(p.get("text") or p.get("quote") or to.get("title") or "")
    out = {
        "session": str((p.get("result") or {}).get("session") or ""),
        "repo": str(to.get("repo_path") or to.get("repo") or ""),
        "text": text,
        "tell": "",
    }
    try:
        if act == "answer":
            out["tell"] = _sr.late_answer(
                st, str(payload.get("q") or ""), str(payload.get("text") or ""), text
            )
        elif act == "skip":
            _sr.to_notes(st, text)
        else:
            raise _pr.DispatchError(
                "It already started; answer the question or skip the rest."
            )
    except ValueError as err:
        raise _pr.DispatchError(str(err), status=400)
    if st.get("step") == "notes":
        out["notes"] = st.get("notes") or {}
    return out


# --------------------------------------------------------------------------- #
# Reading a request
# --------------------------------------------------------------------------- #
def _tickets(raw) -> Optional[list]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        return None
    out = []
    for t in raw[:TICKETS_MAX]:
        if not isinstance(t, dict):
            return None
        tid = str(t.get("id") or "").strip()
        if not tid:
            continue
        out.append(
            {
                "source": str(t.get("source") or "")[:100],
                "id": tid[:100],
                "title": str(t.get("title") or "")[:300],
            }
        )
    return out


#: The most lines a message sent as split may carry (the box takes no more).
GIVEN_MAX = 200


#: A line the person saw held ("Not sure where this goes"): it stays held.
HELD = "held"


def _given_pieces(raw) -> Tuple[list, list, str]:
    """``pieces`` as the top box sends them → ``(lines, places, "")``, each
    place ``(to, picked)`` or None, or ``([], [], why)`` for a malformed
    list. A place on a line past what one message carries
    (:data:`core.prompt_router.PIECES_MAX`) is refused: it would be folded
    into the held rest and the person's pick lost."""
    bad = "pieces must be a list of {quote, to?, picked?, held?}"
    if not isinstance(raw, list) or not raw or len(raw) > GIVEN_MAX:
        return [], [], bad
    lines, places = [], []
    for item in raw:
        if not isinstance(item, dict):
            return [], [], bad
        quote = str(item.get("quote") or "").strip()
        to = item.get("to")
        if not quote or (to is not None and not isinstance(to, dict)):
            return [], [], bad
        lines.append(quote)
        if to is None and item.get("held") is True:
            places.append(HELD)
            continue
        places.append((to, bool(item.get("picked"))) if to is not None else None)
    if len(lines) > _pr.PIECES_MAX and any(
        p not in (None, HELD) for p in places[_pr.PIECES_MAX - 1 :]
    ):
        return (
            [],
            [],
            (
                "Dispatch sends %d thoughts at a time: place the rest after these go."
                % (_pr.PIECES_MAX - 1)
            ),
        )
    return lines, places, ""


def _same_spot(a: Optional[dict], b: Optional[dict]) -> bool:
    """Whether the place a line showed and the one placed again are the same
    spot: same kind, and the same session for a session."""
    if not a or not b or a.get("kind") != b.get("kind"):
        return False
    if (a.get("device") or "") != (b.get("device") or ""):
        return False  # the same work on another computer is another place
    if a.get("kind") in ("new", "schedule") and a.get("repo_path"):
        # The project the line showed is the project (judge 10 newcomer 2).
        return a.get("repo_path") == b.get("repo_path")
    return a.get("kind") != "session" or a.get("title") == b.get("title")


def _with_places(
    pieces: list, places: list, rows: list, computers: Optional[list] = None
) -> Tuple[list, str]:
    """The pieces of a message sent as split, each line that came with a
    place given it (by index: two lines that read the same keep their own)
    → ``(pieces, "")``, or ``([], why)`` for a place that cannot be. A line
    the person picked goes where they picked; one that only showed its place
    keeps it (placed afresh the same way, it keeps its richer place)."""
    out = []
    for i, piece in enumerate(pieces):
        given = places[i] if i < len(places) else None
        if given is None:
            out.append(piece)
            continue
        if given == HELD:
            # Shown held, it is never sent on a place it didn't show (what
            # changed since Enter was pressed is no reason to guess).
            if piece.get("to") is not None:
                piece = _pr._held(
                    piece["text"],
                    "Not sure where this goes.",
                    piece.get("how") or "words",
                    _pr._two([piece["to"]], list(piece.get("choices") or [])),
                    quote=piece.get("quote"),
                )
            out.append(piece)
            continue
        to, picked = given
        if not picked and _same_spot(to, piece.get("to")):
            out.append(piece)
            continue
        place, why = _place(to, piece, rows, computers)
        if place is None:
            return [], why
        if picked:
            _learn_pick(piece, place)
        out.append(
            dict(
                piece,
                to=place,
                confidence="high",
                why="You picked it." if picked else "Where it showed before Send.",
                how="picked" if picked else "preview",
                choices=[],
            )
        )
    return out, ""


def _place(
    raw, piece: dict, rows: list, computers: Optional[list] = None
) -> Tuple[Optional[dict], str]:
    """A place a person gave (move, pick) → ``(place, "")`` or ``(None,
    why)``. New work with a ``device`` runs on that computer (one of
    ``computers``, default :func:`_computers`); ``when_back`` keeps it here
    until that computer answers."""
    if not isinstance(raw, dict) or raw.get("kind") not in _pr.PLACE_KINDS:
        return None, "to must be a place: kind session, new, idea, schedule or ticket"
    kind = raw["kind"]
    text = str(piece.get("text") or "")
    if kind == "session":
        titles = {_pr._name(r) for r in _pr.candidates(rows)}
        title = str(raw.get("title") or "")
        if title not in titles:
            return None, "No session is called %s." % (title or "that")
        also = raw.get("also") if isinstance(raw.get("also"), list) else []
        also = [str(t) for t in also if str(t) in titles and str(t) != title]
        place = _pr.place_session(title, also or None)
        if "::" in title:
            row = next((r for r in _pr.candidates(rows) if _pr._name(r) == title), {})
            place["device_label"] = _pr.computer_of(row) or title.split("::")[0]
            if raw.get("when_back") is True:
                place["when_back"] = True
        # Picked by hand, a session mid-turn or waiting on you still gets
        # it on its queue, never typed into its turn or its prompt.
        wait = _pr.wait_for(title, rows)
        if wait:
            place["wait"] = wait
        # Closed, or moved to another computer: how it is reached.
        _pr._say_finished({}, place, rows)
        return place, ""
    if kind == "new" and raw.get("device"):
        key = str(raw["device"])
        comps = _computers() if computers is None else computers
        comp = next((c for c in comps if c.get("key") == key), None)
        if comp is None:
            return None, "No computer is called %s." % key
        if comp.get("here"):
            raw = {k: v for k, v in raw.items() if k not in ("device", "device_label")}
        else:
            place = _pr.place_on(text, comp, None)
            _named(place, raw)
            for k in ("repo_path", "repo_name"):
                if raw.get(k):
                    place[k] = str(raw[k])
            if isinstance(raw.get("repo_here"), dict) and not place.get("repo_path"):
                place["repo_here"] = {
                    "path": str(raw["repo_here"].get("path") or ""),
                    "name": str(raw["repo_here"].get("name") or ""),
                }
            if raw.get("when_back") is True:
                place["when_back"] = True
            return place, ""
    if kind == "new":
        place = _pr.place_new(text, _guess(text))
        _named(place, raw)
        if raw.get("repo_path"):
            place["repo_path"] = str(raw["repo_path"])
            place["repo_name"] = str(raw.get("repo_name") or "") or os.path.basename(
                place["repo_path"].rstrip("/\\")
            )
        return place, ""
    if kind == "idea":
        return _pr.place_idea(), ""
    if kind == "remind":
        due = str(raw.get("due") or "")
        return (
            _pr.place_remind(
                str(raw.get("text") or text), due, str(raw.get("when") or "")
            ),
            "",
        )
    if kind == "ticket":
        if not raw.get("source") or not raw.get("id"):
            return None, "a ticket needs its source and id"
        return _pr.place_ticket(raw), ""
    # A schedule: as the line showed it (its schedule and words), else its
    # words say when ("every Friday at 9", "friday at 3pm", "next week").
    shown = raw.get("schedule")
    cue = None
    if isinstance(shown, dict) and any(k in shown for k in ("once", "cron", "at")):
        cue = {"when": str(raw.get("when") or ""), "schedule": dict(shown)}
    cue = cue or _pr.schedule_cue(str(raw.get("when") or "")) or _pr.schedule_cue(text)
    if cue is None:
        got = _mk.when(text)
        if got and not got.get("unclear"):
            cue = got
    if cue is None:
        return None, "Say when it runs, e.g. “every Friday at 9:00”."
    prompt = str(raw.get("prompt") or "") or (
        (_pr.schedule_cue(text) or {}).get("prompt") or text
    )
    place = {"kind": "schedule", "when": cue["when"], "schedule": cue["schedule"]}
    place["prompt"] = prompt
    folder = str(raw.get("repo_path") or "") or _pr._folder_for(prompt, rows, _guess)
    if not folder:
        folder, _name = _pr._usual_folder(_pr.candidates(rows))
    if not folder:
        return None, "A schedule needs a folder to run in: give repo_path."
    place["repo_path"] = folder
    return place, ""


def _stopping_note(piece: dict) -> dict:
    """The ``stopping`` field of a piece whose session is still starting."""
    res = piece.get("result") or {}
    title = res.get("session") or "the new session"
    return {
        "place": piece.get("to"),
        "session": res.get("session") or "",
        "words": "Stopping %s: it was still starting. It is removed as soon as "
        "it appears." % title,
    }


def _mine(batch: dict, request) -> None:
    """Only the person who sent a message changes its pieces."""
    if str(batch.get("person") or "") != _person(request):
        raise _pr.DispatchError("Someone else sent this.", status=403)


def _answer(out: dict) -> JSONResponse:
    piece_id = out["piece"]["id"]
    batch = _pr.view_batch(out["batch"])
    piece = next(p for p in batch["pieces"] if p["id"] == piece_id)
    return JSONResponse({"batch": batch, "piece": piece})


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
@router.get("/api/dispatch/settings")
async def dispatch_settings_get(request: Request) -> JSONResponse:
    refused = _refused(request)
    if refused is not None:
        return refused
    return JSONResponse(await asyncio.to_thread(_pr.dispatch_settings))


@router.post("/api/dispatch/settings")
async def dispatch_settings_set(
    payload: dict,
    request: Request,
    allowed: bool = Depends(_auth.configure_allowed),
) -> JSONResponse:
    refused = _refused(request)
    if refused is not None:
        return refused
    if not allowed:
        return _auth.configure_refused()
    patch = payload if isinstance(payload, dict) else {}
    if "grace_s" in patch and (
        isinstance(patch["grace_s"], bool)
        or not isinstance(patch["grace_s"], (int, float))
        or not 0 <= patch["grace_s"] <= _pr.GRACE_MAX_S
    ):
        return _bad("grace_s must be 0 to %d seconds" % _pr.GRACE_MAX_S)
    for k in ("start_new", "ask_if_working"):
        if k in patch and not isinstance(patch[k], bool):
            return _bad("%s must be true or false" % k)
    if "model" in patch and patch["model"] not in ("auto", "words"):
        return _bad("model must be auto or words")
    return JSONResponse(await asyncio.to_thread(_pr.set_dispatch_settings, patch))


async def _repeated(batch_id: str) -> JSONResponse:
    """The answer to a message sent again with the same id: the batch it
    became the first time (None once cleared). Nothing is sent."""
    try:
        batch = _pr.view_batch(await asyncio.to_thread(_pr.get_batch, batch_id))
    except _pr.DispatchError:
        batch = None
    return JSONResponse({"batch": batch, "batch_id": batch_id, "replayed": True})


@router.post("/api/dispatch/preview")
async def dispatch_preview(payload: dict, request: Request) -> JSONResponse:
    """Where each thought would go, nothing sent (the phone's line above
    Send, judge 5 daily 2): the same split and places as ``POST
    /api/dispatch``. Sending the pieces back with their ``to`` keeps them
    where they showed. It is asked at every pause in typing, so it goes by
    names, cues and shared words, never by the model (an agent CLI started
    each time)."""
    refused = _refused(request)
    if refused is not None:
        return refused
    payload = payload if isinstance(payload, dict) else {}
    text = str(payload.get("text") or "").strip()[: _pr.TEXT_MAX]
    if not text:
        return _bad("empty message")
    tickets = _tickets(payload.get("tickets"))
    if tickets is None:
        return _bad("tickets must be a list of {source, id, title}")
    settings = await asyncio.to_thread(_pr.dispatch_settings)
    settings = dict(settings, model="words")
    rows = await asyncio.to_thread(_session_rows, request)
    extra = await _where(payload, rows)
    comps = await asyncio.to_thread(_computers)
    person = _person(request)
    talking = await asyncio.to_thread(_target, payload, rows, person)
    applied = talking if "target" in payload else None
    with _topics.context(
        **_focus(_talking_here(payload, applied), rows, person),
        words=not applied,
    ):
        pieces = await asyncio.to_thread(
            _split,
            text,
            rows,
            tickets,
            settings,
            **_with_computers(comps),
            **extra,
            **({"target": applied} if applied else {}),
        )
    pieces = _onto(pieces, comps, str(payload.get("computer") or ""))
    pieces = _mark_here(await _places_there(pieces, comps), comps)
    keep = ("quote", "text", "to", "confidence", "why", "how", "choices", "where")
    # The kind's rows (brief w130): a command, Ask, Open a session; only
    # when the router set them.
    # ``enter_first``: Enter takes its first choice (asked in the box).
    extra_keys = (
        "ask",
        "look",
        "look_tab",
        "command",
        "offer_help",
        "at",
        "enter_first",
    )
    return JSONResponse(
        {
            "pieces": [
                dict(
                    {k: p.get(k) for k in keep},
                    **{k: p[k] for k in extra_keys if p.get(k)},
                )
                for p in pieces
            ],
            # Who Home is talking to (what its field shows), or null.
            "target": talking or None,
        }
    )


@router.get("/api/dispatch/target")
async def dispatch_target(request: Request) -> JSONResponse:
    """Who Home is talking to → ``{"target": {"title", "since", "lapses_at",
    "how"} | null, "quiet_s"}`` (:func:`_target`)."""
    refused = _refused(request)
    if refused is not None:
        return refused
    rows = await asyncio.to_thread(_session_rows, request)
    got = await asyncio.to_thread(_target, {}, rows, _person(request))
    return JSONResponse({"target": got or None, "quiet_s": TARGET_QUIET_S})


@router.post("/api/dispatch/target")
async def dispatch_set_target(payload: dict, request: Request) -> JSONResponse:
    """Talk to another session, or to none: ``{"title": "<session>"}``, or
    ``{"title": ""}`` for Best place until the next send. One press on
    Home's field. → as ``GET /api/dispatch/target``."""
    refused = _refused(request)
    if refused is not None:
        return refused
    payload = payload if isinstance(payload, dict) else {}
    title = str(payload.get("title") or "").strip()
    rows = await asyncio.to_thread(_session_rows, request)
    if title and not any(
        str(r.get("title") or "") == title and not r.get("closed") for r in rows
    ):
        return _bad("no open session is called that")
    person = _person(request)
    await asyncio.to_thread(_pr.target_set, person, title)
    got = await asyncio.to_thread(_target, {}, rows, person)
    return JSONResponse({"target": got or None, "quiet_s": TARGET_QUIET_S})


@router.post("/api/dispatch")
async def dispatch(payload: dict, request: Request) -> JSONResponse:
    refused = _refused(request)
    if refused is not None:
        return refused
    payload = payload if isinstance(payload, dict) else {}
    text = str(payload.get("text") or "").strip()[: _pr.TEXT_MAX]
    if not text:
        return _bad("empty message")
    tickets = _tickets(payload.get("tickets"))
    if tickets is None:
        return _bad("tickets must be a list of {source, id, title}")
    try:
        request_id = _pr.clean_request_id(payload.get("request_id"))
    except ValueError:
        return _bad("request_id must be 8 to 64 letters, digits or -")
    # Asked again before the (slow) split; new_batch checks once more.
    before = await asyncio.to_thread(_pr.seen_request, request_id, _person(request))
    if before:
        return await _repeated(before)
    settings = await asyncio.to_thread(_pr.dispatch_settings)
    rows = await asyncio.to_thread(_session_rows, request)
    extra = await _where(payload, rows)
    comps = await asyncio.to_thread(_computers)
    if payload.get("pieces") is not None:
        # The split the person saw, as it is (a line's place changed by hand).
        lines, places, why = _given_pieces(payload.get("pieces"))
        if why:
            return _bad(why)
        with _topics.context(**_focus(payload, rows, _person(request))):
            pieces = await asyncio.to_thread(
                _split_given, lines, rows, settings, **_with_computers(comps), **extra
            )
        pieces, why = _with_places(pieces, places, rows, comps)
        if why:
            return _bad(why)
    else:
        person = _person(request)
        applied = None
        if "target" in payload:
            applied = await asyncio.to_thread(_target, payload, rows, person)
        with _topics.context(
            **_focus(_talking_here(payload, applied), rows, person),
            words=not applied,
        ):
            pieces = await asyncio.to_thread(
                _split,
                text,
                rows,
                tickets,
                settings,
                **_with_computers(comps),
                **extra,
                **({"target": applied} if applied else {}),
            )
        pieces = _onto(pieces, comps, str(payload.get("computer") or ""))
    pieces = _mark_here(await _places_there(pieces, comps), comps)
    if not pieces:
        return _bad("nothing to send")
    pieces = _to_waiting_starts(pieces, rows, _person(request))
    _sized(pieces, payload)
    try:
        batch = await asyncio.to_thread(
            _pr.new_batch,
            text,
            pieces,
            settings["grace_s"],
            _person(request),
            request_id=request_id,
        )
    except _pr.RepeatedRequest as err:
        return await _repeated(err.batch_id)
    except _pr.DispatchError as err:
        return _err(err)
    await _start(batch, request, float(settings["grace_s"]))
    batch = await asyncio.to_thread(_pr.get_batch, batch["id"])
    return JSONResponse({"batch": _pr.view_batch(batch)})


@router.get("/api/dispatch")
async def dispatch_list(request: Request) -> JSONResponse:
    refused = _refused(request)
    if refused is not None:
        return refused
    got = await asyncio.to_thread(_pr.batches)
    now = time.time()
    return JSONResponse(
        {
            "batches": [_pr.view_batch(b, now) for b in got],
            "settings": await asyncio.to_thread(_pr.dispatch_settings),
            # A sender may repeat a POST with the same request_id safely.
            "request_ids": True,
        }
    )


@router.delete("/api/dispatch")
async def dispatch_clear(request: Request) -> JSONResponse:
    refused = _refused(request)
    if refused is not None:
        return refused
    await asyncio.to_thread(_pr.clear_batches)
    return JSONResponse({"batches": [_pr.view_batch(b) for b in _pr.batches()]})


@router.get("/api/dispatch/{batch_id}")
async def dispatch_get(batch_id: str, request: Request) -> JSONResponse:
    refused = _refused(request)
    if refused is not None:
        return refused
    try:
        batch = await asyncio.to_thread(_pr.get_batch, batch_id)
    except _pr.DispatchError as err:
        return _err(err)
    return JSONResponse({"batch": _pr.view_batch(batch)})


@router.post("/api/dispatch/{batch_id}/{piece_id}/undo")
async def dispatch_undo(batch_id: str, piece_id: str, request: Request):
    refused = _refused(request)
    if refused is not None:
        return refused
    took = {}

    def claim_undo(p, b):
        _mine(b, request)
        state = p.get("state")
        if state in ("waiting", "later", "held"):
            # Held: nothing was sent, so Undo drops it.
            p["state"], p["goes_at"], p["reached"] = "undone", None, False
            return
        undo = _pr.undo_words(p)
        if state in ("sent", "queued") and undo["can"]:
            took["was"] = state
            p["state"] = "undoing"
            return
        raise _pr.DispatchError(undo["words"], cannot_undo=True)

    try:
        out = await asyncio.to_thread(_pr.change_piece, batch_id, piece_id, claim_undo)
    except _pr.DispatchError as err:
        return _err(err)
    if not took:
        # A start taken back while it waited: the details kept on it too.
        await asyncio.to_thread(
            _settle_joined, out["piece"].get("start"), "undone", reached=False
        )
        return _answer(out)
    why, typed = await _reverse_safely(out["piece"], request)
    if why is None:
        piece = await asyncio.to_thread(
            _pr.settle, batch_id, piece_id, "undone", reached=True
        )
    elif why == STOPPING:
        # Still starting: Undo wins when it appears (or its queued start is
        # called back); until then the piece says "stopping".
        res = out["piece"].get("result") or {}
        await asyncio.to_thread(_pr.add_stop, batch_id, piece_id, "undo", res)
        piece = await asyncio.to_thread(
            _pr.settle,
            batch_id,
            piece_id,
            "stopping",
            result=res,
            stopping=_stopping_note(out["piece"]),
        )
        _kick_stops()
    else:
        # It stays where it went; a queued prompt typed in meanwhile is sent.
        res = _typed_now(out["piece"].get("result") or {}, typed)
        back = took["was"]
        if typed and not res.get("queued"):
            back = "sent"
        await asyncio.to_thread(
            _pr.settle, batch_id, piece_id, back, undo_error=why, result=res
        )
        return JSONResponse({"error": why, "cannot_undo": True}, status_code=409)
    batch = await asyncio.to_thread(_pr.get_batch, batch_id)
    return _answer({"batch": batch, "piece": piece})


def _typed_plans(piece: dict, rows: list) -> Dict[str, str]:
    """For a piece already typed into sessions: ``{title: plan}``
    (``core.prompt_router.move_plan``): ``tell`` while its agent is still on
    it, ``acted`` once it finished with it."""
    res = piece.get("result") or {}
    if (piece.get("to") or {}).get("kind") != "session" or piece.get("state") not in (
        "sent",
        "queued",
    ):
        return {}
    try:
        sent_at = float(res.get("sent_at") or 0)
    except (TypeError, ValueError):
        sent_at = 0.0
    by_title = {str(r.get("title") or ""): r for r in rows if isinstance(r, dict)}
    plans = {t: _pr.move_plan(by_title.get(t), sent_at) for t in res.get("typed") or []}
    # A pick on a question menu is acted on the moment it is pressed.
    plans.update({t: "acted" for t in res.get("answered") or []})
    return plans


async def _move(
    batch_id, piece_id, request, to_raw, start_anyway, held_only, anyway=False
):
    """Give a piece a new place (or its own again): the old place loses it
    first, then it waits the grace and goes. A prompt already typed into an
    agent can't be taken back: while the agent is still on it, it is told
    to disregard it; once it has finished with it, the move is 409
    ``{"acted": true}`` (saying so) until asked again with ``anyway``, and
    nothing there is undone."""
    rows = await asyncio.to_thread(_session_rows, request)
    settings = await asyncio.to_thread(_pr.dispatch_settings)
    grace = float(settings["grace_s"])
    try:
        current = await asyncio.to_thread(_pr.get_batch, batch_id)
        _mine(current, request)
        piece = next((p for p in current["pieces"] if p["id"] == piece_id), None)
        if piece is None:
            raise _pr.DispatchError("No such piece: %s" % piece_id, status=404)
    except _pr.DispatchError as err:
        return _err(err)
    if to_raw is None:
        place = piece.get("to")
        if not place:
            return _bad("This piece has no place yet: give to.")
    else:
        place, why = _place(to_raw, piece, rows)
        if place is None:
            return _bad(why)
        await asyncio.to_thread(_learn, piece.get("text") or "", _shown(piece), place)
    plans = {} if held_only else _typed_plans(piece, rows)
    acted = [t for t, plan in plans.items() if plan == "acted"]
    if acted and not anyway and not _pr._same_place(place, piece.get("to")):
        return JSONResponse(
            {
                "acted": True,
                "error": _pr.acted_words(", ".join(acted), _pr.place_words(place)),
            },
            status_code=409,
        )
    took = {}

    def claim_move(p, b):
        state = p.get("state")
        if held_only and state != "held":
            raise _pr.DispatchError("Only a held piece is picked; move this one.")
        if state in ("sending", "undoing"):
            raise _pr.DispatchError("It is on its way; try again in a moment.")
        if state in ("sent", "queued"):
            took["was"] = state
            p["state"] = "undoing"
            return
        p["state"] = "undoing"

    try:
        out = await asyncio.to_thread(_pr.change_piece, batch_id, piece_id, claim_move)
    except _pr.DispatchError as err:
        return _err(err)
    kept_by = None
    stopping = out["piece"].get("stopping")
    if took:
        old = out["piece"]
        typed: List[str] = []
        if _pr.undo_words(dict(old, state=took["was"]))["can"]:
            why, typed = await _reverse_safely(old, request)
        else:
            why = "typed"
        if why == STOPPING:
            # The session it started is still starting: stopped once it
            # appears; the piece says so meanwhile.
            await asyncio.to_thread(
                _pr.add_stop, batch_id, piece_id, "move", old.get("result") or {}
            )
            stopping = _stopping_note(old)
            _kick_stops()
            why = None
        if why is not None:
            # The old place keeps it (a typed-in prompt always does): said.
            where = _pr.place_words(old.get("to"))
            answered = (old.get("result") or {}).get("answered") or []
            if answered:
                words = (
                    "%s took it as the answer to its question; nothing there is "
                    "undone." % ", ".join(answered)
                )
            elif why == "typed" or typed:
                words = "%s keeps it: it was already typed in." % where
                told = [t for t, plan in plans.items() if plan == "tell"]
                for t in typed:  # typed by the queue just now: on it still
                    if t not in plans:
                        told.append(t)
                told_ok, unseen = [], []
                for t in told:
                    st, tb = await _send_session(
                        t, _pr.disregard_words(piece.get("text") or ""), request
                    )
                    if st < 300 and not tb.get("unconfirmed"):
                        told_ok.append(t)
                    else:
                        unseen.append(t)
                if told_ok:
                    words = "%s was told to disregard it." % ", ".join(told_ok)
                if unseen:
                    words = (words + " " if told_ok else "") + (
                        "%s may not have seen the note to disregard it: check it."
                        % ", ".join(unseen)
                    )
                if acted:
                    words = (
                        words + " " if told_ok else ""
                    ) + "%s already acted on it; nothing there is undone." % (
                        ", ".join(acted)
                    )
            else:
                words = "%s keeps it: %s" % (where, why)
            kept_by = {"place": old.get("to"), "words": words}
    same = _pr._same_place(place, piece.get("to"))
    how = piece.get("how") if same and to_raw is None else "moved"
    why_words = piece.get("why") if same and to_raw is None else "You moved it."
    if held_only:
        how, why_words = "picked", "You picked it."
        _learn_pick(piece, place)
    goes = time.time() + grace

    def place_it(p, _b):
        p.update(
            to=place,
            state="waiting",
            goes_at=goes,
            how=how,
            why=why_words,
            confidence="high",
            choices=[],
        )
        for k in ("result", "error", "undo_error", "memory_confirm", "reached"):
            p.pop(k, None)
        if kept_by:
            p["kept_by"] = kept_by
        if stopping:
            p["stopping"] = stopping
        if start_anyway:
            p["start_anyway"] = True
        _resized(p, place)

    try:
        out = await asyncio.to_thread(_pr.change_piece, batch_id, piece_id, place_it)
    except _pr.DispatchError as err:  # the history was cleared meanwhile
        return _err(err)
    if grace <= 0:
        await _go(batch_id, piece_id, request)
    else:
        _arm(batch_id, request)
    batch = await asyncio.to_thread(_pr.get_batch, batch_id)
    piece = next(p for p in batch["pieces"] if p["id"] == piece_id)
    return _answer({"batch": batch, "piece": piece})


@router.post("/api/dispatch/{batch_id}/{piece_id}/move")
async def dispatch_move(
    batch_id: str, piece_id: str, request: Request, payload: Optional[dict] = None
):
    refused = _refused(request)
    if refused is not None:
        return refused
    payload = payload if isinstance(payload, dict) else {}
    return await _move(
        batch_id,
        piece_id,
        request,
        payload.get("to"),
        payload.get("start_anyway") is True,
        held_only=False,
        anyway=payload.get("anyway") is True,
    )


@router.post("/api/dispatch/{batch_id}/{piece_id}/now")
async def dispatch_now(batch_id: str, piece_id: str, request: Request):
    """Send a waiting piece now, without the rest of its Undo grace: the
    page's "Send now" beside "goes in 4 s" (the lead's real try, fault E:
    the 3.5 to 4.7 s from Enter to "went to …" were this grace). Only a
    waiting piece; anything else answers 409 with what it is doing."""
    refused = _refused(request)
    if refused is not None:
        return refused

    def due_now(p, b):
        _mine(b, request)
        if p.get("state") != "waiting":
            raise _pr.DispatchError(_pr.undo_words(p)["words"] or "It is not waiting.")
        p["goes_at"] = time.time()

    try:
        await asyncio.to_thread(_pr.change_piece, batch_id, piece_id, due_now)
    except _pr.DispatchError as err:
        return _err(err)
    await _go(batch_id, piece_id, request)
    batch = await asyncio.to_thread(_pr.get_batch, batch_id)
    piece = next((x for x in batch["pieces"] if x["id"] == piece_id), None)
    return _answer({"batch": batch, "piece": piece})


@router.post("/api/dispatch/{batch_id}/{piece_id}/start")
async def dispatch_start(
    batch_id: str, piece_id: str, request: Request, payload: Optional[dict] = None
):
    """Start right's presses on a waiting start: ``just`` (Just start: it
    starts now, as a small fix), ``full`` (Plan it first: the interview
    opens), ``answer`` ``{q, text}`` (the current question), ``skip`` (the
    rest of the questions: the notes), ``yes`` (the notes are right: it
    starts on the route now). Each answer gives the person
    ``INTERVIEW_WAIT_S`` more before it starts by itself."""
    refused = _refused(request)
    if refused is not None:
        return refused
    payload = payload if isinstance(payload, dict) else {}
    act = str(payload.get("act") or "")
    if act not in START_ACTS:
        return _bad("act must be one of %s" % ", ".join(START_ACTS))
    now = time.time()
    late = {}

    def press(p, b):
        _mine(b, request)
        if p.get("state") != "waiting" and _sr.is_late(p.get("start"), p):
            # Started by itself with questions left: an answer (or Skip the
            # rest) after the start, typed to the running agent.
            late.update(_late_act(p, act, payload))
            return
        _start_act(p, act, payload, now)

    try:
        await asyncio.to_thread(_pr.change_piece, batch_id, piece_id, press)
    except _pr.DispatchError as err:
        return _err(err)
    if late:
        if late.get("tell"):
            status, body = await _send_session(late["session"], late["tell"], request)
            if status >= 300 and not body.get("queued"):
                return _err(
                    _pr.DispatchError(
                        "The agent was not told: %s" % (body.get("error") or status),
                        status=502,
                    )
                )
        if late.get("notes"):
            try:
                await asyncio.to_thread(
                    _sr.keep_notes,
                    late["session"],
                    late["repo"],
                    late["text"],
                    late["notes"],
                )
            except Exception:  # noqa: BLE001 — told the agent; keeping is best effort
                pass
    elif act in ("just", "yes"):
        await _go(batch_id, piece_id, request)
    else:
        _arm(batch_id, request)
    batch = await asyncio.to_thread(_pr.get_batch, batch_id)
    piece = next((x for x in batch["pieces"] if x["id"] == piece_id), None)
    return _answer({"batch": batch, "piece": piece})


@router.post("/api/dispatch/{batch_id}/{piece_id}/pick")
async def dispatch_pick(
    batch_id: str, piece_id: str, request: Request, payload: Optional[dict] = None
):
    refused = _refused(request)
    if refused is not None:
        return refused
    payload = payload if isinstance(payload, dict) else {}
    to = payload.get("to")
    if to is None:
        choice = payload.get("choice")
        try:
            batch = await asyncio.to_thread(_pr.get_batch, batch_id)
        except _pr.DispatchError as err:
            return _err(err)
        piece = next((p for p in batch["pieces"] if p["id"] == piece_id), None)
        if piece is None:
            return _err(_pr.DispatchError("No such piece: %s" % piece_id, status=404))
        if piece.get("state") != "held":
            return _err(
                _pr.DispatchError("Only a held piece is picked; move this one.")
            )
        choices = piece.get("choices") or []
        if isinstance(choice, bool) or not isinstance(choice, int):
            return _bad("give choice (0 or 1) or to")
        if not 0 <= choice < len(choices):
            return _bad("this piece has %d choices" % len(choices))
        to = choices[choice]
    return await _move(batch_id, piece_id, request, to, False, held_only=True)
