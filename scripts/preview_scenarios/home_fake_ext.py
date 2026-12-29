"""A stand-in for Home's server in the ``home`` preview (never shipped).

The ``home`` scenario copies this file into its scratch home as
``extensions/home-fake/extension.py``. It answers Home's routes from the
contract (~/mindflock-v1/v1/build/HOME-API.md, version 1) with made-up
entries, until the real server parts (the home-server branch) land:

* ``GET /api/home`` and ``WS /api/home/live``: the scene in ``scene.txt``
  beside this file (``empty``, ``ten``, ``asks``, ``wrong``, ``off``,
  ``many``); write another name there and reload the page to switch.
* ``POST /api/home/say|leg|again|confirm``: answered in memory, the way the
  contract says, so the field can be tried.

Names are invented: laptop is this computer, mac-mini is Home's, rig runs
0.24.2. The sessions on laptop are the preview's own stub sessions.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from backend.web.addons.base import Addon

HERE = Path(__file__).resolve().parent
SCENE_FILE = HERE / "scene.txt"

LONG_QUESTION = (
    "The tax rate the customer paid at checkout is stored on the order, but "
    "the invoice is rendered from the account's current country, and 41 "
    "accounts moved country after paying. Which rate should the PDF print for "
    "those: the one stored on the order, the current country's rate, or both "
    "with a note? Printing both makes the invoice longer but keeps the audit "
    "trail in one place."
)


def _scene() -> str:
    try:
        return SCENE_FILE.read_text().strip() or "ten"
    except OSError:
        return "ten"


def _leg(n: int, **kw: Any) -> Dict[str, Any]:
    leg = {
        "id": "l%d" % n,
        "text": "",
        "kind": "session",
        "session": None,
        "computer": None,
        "this_computer": False,
        "batch": "b%04d" % n,
        "piece": "p1",
        "sent_by": "mac-mini",
        "state": "sent",
        "seconds_left": None,
        "why": None,
        "named": False,
        "choices": None,
        "undo": {
            "can": False,
            "words": "It reached the session; send a correction instead.",
        },
        "error": None,
        "session_state": "working",
        "line": None,
        "asking": None,
    }
    leg.update(kw)
    return leg


def _entry(
    i: str, mins_ago: float, text: str, legs: List[Dict[str, Any]], **kw: Any
) -> Dict[str, Any]:
    e = {
        "id": i,
        "at": time.time() - mins_ago * 60,
        "from": {"computer": "laptop", "this_computer": True, "via": "home"},
        "text": text,
        "mode": "auto",
        "here": None,
        "files": [],
        "legs": legs,
        "reply": None,
        "kept": None,
        "state": "working",
    }
    e.update(kw)
    return e


def _ten(asks: bool = False) -> List[Dict[str, Any]]:
    """Ten things sent today, on three computers."""
    out = [
        _entry(
            "h01",
            470,
            "the CSV export writes the header twice when the file is split into parts, fix it and add a test",
            [
                _leg(
                    1,
                    session="billing-export",
                    computer="laptop",
                    this_computer=True,
                    session_state="done",
                    line="Header fix done: 2 files changed, the new test passes",
                    why="It wrote src/export.py this morning",
                )
            ],
            state="done",
        ),
        _entry(
            "h02",
            410,
            "bump the date library to the new major and fix whatever breaks",
            [
                _leg(
                    2,
                    session="deps-bump",
                    computer="mac-mini",
                    line="Fixing type errors in 6 files",
                    why="It made the lockfile change yesterday",
                )
            ],
        ),
        _entry(
            "h03",
            380,
            "login should lock for 15 minutes after 5 wrong tries. also the error text should say how long the lock lasts",
            [
                _leg(
                    3,
                    text="login should lock for 15 minutes after 5 wrong tries.",
                    session="api-auth",
                    computer="laptop",
                    this_computer=True,
                    line="Writing the timer test",
                    why="It owns app/auth.py",
                ),
                _leg(
                    4,
                    text="also the error text should say how long the lock lasts",
                    session="web-copy",
                    computer="mac-mini",
                    session_state="idle",
                    line="Changed the lock message",
                    why="It wrote the login page's words",
                ),
            ],
        ),
        _entry(
            "h04",
            340,
            "search results should keep the filter when I press back",
            [
                _leg(
                    5,
                    session="search-ui",
                    computer="mac-mini",
                    line="Checking the back button",
                    why="You asked it about the filter at 9:20",
                )
            ],
            **{"from": {"computer": "mac-mini", "this_computer": False, "via": "home"}},
        ),
        _entry(
            "h05",
            300,
            "@docs-refresh fix the broken links on the install page",
            [
                _leg(
                    6,
                    session="docs-refresh",
                    computer="laptop",
                    this_computer=True,
                    session_state="idle",
                    named=True,
                    line="Fixed 4 links, merged as #88",
                )
            ],
            state="done",
        ),
        _entry(
            "h06",
            250,
            "why is the nightly import slow since monday",
            [
                _leg(
                    7,
                    session="data-import",
                    computer="rig",
                    line="Reading job logs from the last 7 nights",
                    why="It runs the nightly import",
                )
            ],
        ),
        _entry(
            "h07",
            190,
            "make the invoice PDF print the tax per country, using the rate the customer paid at checkout",
            [
                _leg(
                    8,
                    session="invoice-pdf",
                    computer="rig",
                    session_state="asks" if asks else "working",
                    line="Running the PDF tests",
                    why="It changed invoice/pdf.py 40 minutes ago",
                    asking=(
                        {
                            "kind": "question",
                            "text": LONG_QUESTION,
                            "ts": 0,
                            "dialog_id": "d1",
                            "parsed": None,
                            "source": "screen",
                        }
                        if asks
                        else None
                    ),
                )
            ],
            state="needs_you" if asks else "working",
        ),
        *(
            [
                _entry(
                    "h075",
                    150,
                    "export invoices as CSV with a background job",
                    [
                        _leg(
                            15,
                            session="billing-export",
                            computer="laptop",
                            this_computer=True,
                            session_state="asks",
                            line="Wants to run uv add redis",
                            # The preview's own billing-export asks this: its card is in
                            # Needs you, so Home draws the answer block for it.
                            asking={
                                "kind": "permission",
                                "text": "Wants to run a command: uv add redis",
                                "ts": 0,
                                "dialog_id": "d2",
                                "parsed": None,
                                "source": "screen",
                            },
                        )
                    ],
                    state="needs_you",
                )
            ]
            if asks
            else []
        ),
        _entry(
            "h08",
            120,
            "what is running on mac-mini?",
            [
                _leg(
                    9,
                    kind="home",
                    session=None,
                    computer="mac-mini",
                    batch=None,
                    piece=None,
                    session_state=None,
                )
            ],
            mode="ask",
            reply={
                "state": "done",
                "at": time.time() - 119 * 60,
                "text": "Three sessions are working on mac-mini and one is idle.",
                "rows": [
                    ["Session", "State", "Doing"],
                    ["deps-bump", "working", "Fixing type errors"],
                    ["search-ui", "working", "Checking the back button"],
                    ["web-copy", "idle", "Changed the lock message"],
                ],
                "confirm": None,
            },
            state="done",
        ),
        _entry(
            "h09",
            60,
            "add a dark mode switch to the settings page",
            [
                _leg(
                    10,
                    kind="new",
                    session="dark-mode-switch",
                    computer="laptop",
                    this_computer=True,
                    line="Planning the switch",
                    why="No session has this; laptop has the project",
                )
            ],
            mode="new",
            **{"from": {"computer": "laptop", "this_computer": True, "via": "new"}},
        ),
        _entry(
            "h10",
            15,
            "close everything that is merged",
            [
                _leg(
                    11,
                    kind="home",
                    session=None,
                    computer="mac-mini",
                    batch=None,
                    piece=None,
                    session_state=None,
                )
            ],
            reply={
                "state": "done",
                "at": time.time() - 14 * 60,
                "text": "Three sessions are merged and can close.",
                "rows": [
                    ["Session", "Computer", "State"],
                    ["docs-refresh", "laptop", "merged"],
                    ["web-copy", "mac-mini", "merged"],
                    ["pdf-fonts", "rig", "merged"],
                ],
                "confirm": {
                    "id": "c1",
                    "act": "close",
                    "targets": [
                        {"session": "docs-refresh", "computer": "laptop"},
                        {"session": "web-copy", "computer": "mac-mini"},
                        {"session": "pdf-fonts", "computer": "rig"},
                    ],
                    "words": "Close 3 merged sessions?",
                    "state": "asked",
                    "results": None,
                },
            },
            state="needs_you",
            **{"from": {"computer": "laptop", "this_computer": False, "via": "phone"}},
        ),
    ]
    return out


def _wrong() -> List[Dict[str, Any]]:
    out = _ten()
    out.append(
        _entry(
            "h11",
            0.1,
            "@api-auth add retry with backoff to the PDF upload",
            [
                _leg(
                    12,
                    session=None,
                    computer=None,
                    state="held",
                    session_state=None,
                    why="You named api-auth, but invoice-pdf on rig uploads the PDFs and changed upload.py today",
                    choices=[
                        {
                            "label": "invoice-pdf · rig",
                            "to": {"kind": "session", "title": "rig::invoice-pdf"},
                        },
                        {
                            "label": "api-auth · laptop (this one)",
                            "to": {"kind": "session", "title": "api-auth"},
                        },
                    ],
                )
            ],
            state="needs_you",
        )
    )
    return out


def _many() -> List[Dict[str, Any]]:
    out = []
    for n in range(300):
        out.append(
            _entry(
                "m%03d" % n,
                (300 - n) * 3,
                "thing number %d: make the export faster and keep the old format working"
                % n,
                [
                    _leg(
                        1000 + n,
                        session="api-auth",
                        computer="laptop",
                        this_computer=True,
                        session_state="idle",
                        line="Done: 3 files changed",
                        why="It owns the export",
                    )
                ],
                state="done",
            )
        )
    return out


COMPUTERS = [
    {
        "name": "laptop",
        "this_computer": True,
        "on": True,
        "version": "1.0.0",
        "can_host": True,
    },
    {
        "name": "mac-mini",
        "this_computer": False,
        "on": True,
        "version": "1.0.0",
        "can_host": True,
    },
    {
        "name": "rig",
        "this_computer": False,
        "on": True,
        "version": "0.24.2",
        "can_host": False,
    },
]


def _host(on: bool = True) -> Dict[str, Any]:
    comps = [dict(c) for c in COMPUTERS]
    if not on:
        comps[1]["on"] = False
    return {
        "computer": "mac-mini",
        "this_computer": False,
        "epoch": 3,
        "on": on,
        "off_since": None if on else time.time() - 40 * 60,
        "copy_at": time.time() - 41 * 60,
        "read_only": False,
        "moved_to": None,
        "can_move_here": not on,
        "pending": 0 if on else 2,
        "computers": comps,
    }


AGENT_ON = {
    "state": "asleep",
    "line": "Home's agent is asleep · wakes on the next question",
    "program": "claude",
    "enabled": True,
}
AGENT_OFF = {"state": "off", "line": "", "program": "", "enabled": False}


def _agent() -> Dict[str, Any]:
    """Home's agent: off in the ``agentoff`` scene (the Assistant setting off)."""
    return AGENT_OFF if _scene() == "agentoff" else AGENT_ON


class _State:
    def __init__(self) -> None:
        self.scene = ""
        self.entries: List[Dict[str, Any]] = []
        self.host: Dict[str, Any] = _host()
        self.socks: List[WebSocket] = []
        self.seen_ids: Dict[str, str] = {}

    def load(self) -> None:
        scene = _scene()
        if scene == self.scene:
            return
        self.scene = scene
        self.host = _host(scene != "off")
        if scene == "empty":
            self.entries = []
        elif scene == "asks":
            self.entries = _ten(asks=True)
        elif scene == "wrong":
            self.entries = _wrong()
        elif scene == "many":
            self.entries = _many()
        elif scene == "off":
            self.entries = _ten()[:8] + [
                _entry(
                    "k1",
                    20,
                    "the receipts should show the shop's address under the logo",
                    [
                        _leg(
                            20,
                            session="pdf-receipts",
                            computer="laptop",
                            this_computer=True,
                            line="Reading the receipt template",
                        )
                    ],
                    kept="waiting",
                ),
                _entry(
                    "k2",
                    5,
                    "and use the same font as the invoice",
                    [
                        _leg(
                            21,
                            session="pdf-receipts",
                            computer="laptop",
                            this_computer=True,
                            state="queued",
                            session_state="working",
                        )
                    ],
                    kept="waiting",
                ),
            ]
        else:
            self.entries = _ten()

    async def push(self, entry: Dict[str, Any]) -> None:
        for s in list(self.socks):
            try:
                await s.send_text(json.dumps({"type": "entry", "entry": entry}))
            except Exception:  # noqa: BLE001 — a closed page
                self.socks.remove(s)


ST = _State()


def _roll(e: Dict[str, Any]) -> None:
    legs = e["legs"]
    if any(l["state"] == "held" or l.get("asking") for l in legs) or (
        e.get("reply") and (e["reply"].get("confirm") or {}).get("state") == "asked"
    ):
        e["state"] = "needs_you"
    elif legs and all(l["state"] == "failed" for l in legs):
        e["state"] = "failed"
    elif all(
        l.get("session_state") in ("idle", "done", None)
        and l["state"] in ("sent", "undone", "queued")
        for l in legs
    ):
        e["state"] = (
            "done"
            if e.get("reply") is None or e["reply"].get("state") == "done"
            else "working"
        )
    else:
        e["state"] = "working"


def _find(eid: str) -> Optional[Dict[str, Any]]:
    return next((e for e in ST.entries if e["id"] == eid), None)


class _HomeFake(Addon):
    id = "home-fake"
    label = "Home (preview stand-in)"

    @property
    def router(self) -> APIRouter:
        r = APIRouter()

        @r.get("/api/home")
        async def home(before: Optional[str] = None, limit: int = 100):
            ST.load()
            ents = ST.entries
            if before:
                idx = next(
                    (i for i, e in enumerate(ents) if e["id"] == before), len(ents)
                )
                ents = ents[:idx]
            limit = max(1, min(300, limit))
            page = ents[-limit:]
            return {
                "entries": page,
                "more": len(ents) > len(page),
                "host": ST.host,
                "agent": _agent(),
            }

        @r.websocket("/api/home/live")
        async def live(ws: WebSocket):
            await ws.accept()
            ST.load()
            ST.socks.append(ws)
            await ws.send_text(json.dumps({"type": "host", "host": ST.host}))
            await ws.send_text(json.dumps({"type": "agent", "agent": _agent()}))
            try:
                while True:
                    await ws.receive_text()
            except WebSocketDisconnect:
                pass
            finally:
                if ws in ST.socks:
                    ST.socks.remove(ws)

        @r.post("/api/home/say")
        async def say(req: Request):
            ST.load()
            body = await req.json()
            text = str(body.get("text") or "").strip()
            if not text:
                return JSONResponse(
                    {"error": "Type something to send."}, status_code=400
                )
            rid = str(body.get("request_id") or "")
            if rid and rid in ST.seen_ids:
                e = _find(ST.seen_ids[rid])
                return {"entry": e, "replayed": True}
            mode = body.get("mode") or "auto"
            if mode == "ask" and not _agent()["enabled"]:
                return JSONResponse(
                    {"error": "Home's agent is off (the Assistant setting)."},
                    status_code=409,
                )
            here = body.get("here")
            n = len(ST.entries) + 100
            if mode == "ask":
                legs = [
                    _leg(
                        n,
                        kind="home",
                        session=None,
                        computer="mac-mini",
                        batch=None,
                        piece=None,
                        session_state=None,
                    )
                ]
                reply = {
                    "state": "waking",
                    "at": None,
                    "text": None,
                    "rows": None,
                    "confirm": None,
                }
            elif mode == "new":
                legs = [
                    _leg(
                        n,
                        kind="new",
                        session=None,
                        computer="laptop",
                        this_computer=True,
                        state="waiting",
                        seconds_left=4,
                        session_state=None,
                        why="Every line starts a new session",
                        undo={"can": True, "words": "Undo now and it never starts."},
                    )
                ]
                reply = None
            else:
                to = here or "api-auth"
                legs = [
                    _leg(
                        n,
                        session=to,
                        computer="laptop",
                        this_computer=True,
                        state="waiting",
                        seconds_left=4,
                        session_state=None,
                        why=("You were in " + to) if here else "It owns app/auth.py",
                        undo={
                            "can": True,
                            "words": "Undo now and it never reaches " + to + ".",
                        },
                    )
                ]
                reply = None
            e = _entry(
                "h" + uuid.uuid4().hex[:12],
                0,
                text,
                legs,
                mode=mode,
                here=here,
                reply=reply,
                files=body.get("files") or [],
                **{
                    "from": {
                        "computer": "laptop",
                        "this_computer": True,
                        "via": body.get("via") or "home",
                    }
                },
            )
            _roll(e)
            ST.entries.append(e)
            if rid:
                ST.seen_ids[rid] = e["id"]
            asyncio.get_running_loop().create_task(_land(e["id"]))
            return {"entry": e}

        @r.post("/api/home/leg")
        async def leg(req: Request):
            body = await req.json()
            e = _find(str(body.get("entry")))
            if not e:
                return JSONResponse({"error": "That entry is gone."}, status_code=404)
            l = next((x for x in e["legs"] if x["id"] == body.get("leg")), None)
            if not l:
                return JSONResponse({"error": "That part is gone."}, status_code=404)
            act = body.get("act")
            if act == "undo":
                if not (l.get("undo") or {}).get("can"):
                    return JSONResponse(
                        {"error": l["undo"]["words"], "cannot_undo": True},
                        status_code=409,
                    )
                l.update(
                    state="undone",
                    undo={
                        "can": False,
                        "words": "Taken back: it never reached "
                        + (l["session"] or "a session")
                        + ".",
                    },
                )
            elif act == "pick":
                c = (l.get("choices") or [])[int(body.get("choice") or 0)]
                title = str(c["to"].get("title") or "")
                comp = title.split("::")[0] if "::" in title else "laptop"
                l.update(
                    state="sent",
                    session=title.split("::")[-1],
                    computer=comp,
                    this_computer="::" not in title,
                    session_state="working",
                    choices=None,
                    why="You chose it",
                )
            elif act == "move":
                to = body.get("to") or {}
                title = str(to.get("title") or l.get("session") or "")
                l.update(
                    state="waiting",
                    seconds_left=4,
                    session=title.split("::")[-1] or None,
                    undo={"can": True, "words": "Undo now and it never reaches it."},
                )
                asyncio.get_running_loop().create_task(_land(e["id"]))
            _roll(e)
            await ST.push(e)
            return {"entry": e}

        @r.post("/api/home/confirm")
        async def confirm(req: Request):
            body = await req.json()
            e = _find(str(body.get("entry")))
            c = (e or {}).get("reply", {}) and e["reply"].get("confirm")
            if not e or not c or c["id"] != body.get("confirm"):
                return JSONResponse(
                    {"error": "That question is gone."}, status_code=404
                )
            if body.get("yes"):
                c["state"] = "done"
                c["results"] = [
                    {
                        "session": t["session"],
                        "computer": t["computer"],
                        "ok": True,
                        "words": "Closed",
                    }
                    for t in c["targets"]
                ]
            else:
                c["state"] = "declined"
            _roll(e)
            await ST.push(e)
            return {"entry": e}

        return r


async def _land(eid: str) -> None:
    """A waiting leg's grace runs out: it is sent, then the session works."""
    await asyncio.sleep(4)
    e = _find(eid)
    if not e:
        return
    for l in e["legs"]:
        if l["state"] == "waiting":
            l.update(
                state="sent",
                seconds_left=None,
                session_state="working",
                session=l["session"] or "dark-mode-switch",
                undo={
                    "can": False,
                    "words": "It reached the session; send a correction instead.",
                },
                line="Reading the request",
            )
    if e.get("reply") and e["reply"]["state"] == "waking":
        e["reply"].update(
            state="done",
            at=time.time(),
            text="Three sessions are working and one asks you a question.",
        )
    _roll(e)
    await ST.push(e)


def build(ctx):
    return _HomeFake(ctx)
