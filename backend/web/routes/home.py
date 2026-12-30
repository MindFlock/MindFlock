"""Home: one thread of what the person typed and what came of it
(``core.home``; docs/web-api.md "Home"; the contract both halves build
against is HOME-API.md).

* ``GET /api/home?before=&limit=`` → ``{"entries", "more", "host", "agent"}``.
* ``POST /api/home/say`` ``{text, mode: auto|new|ask, here?, files?, via?,
  request_id?, pieces?}`` → ``{"entry"}``: sent through ``POST
  /api/dispatch`` (its split, its scorer, its grace and Undo); a question
  for the whole flock or about MindFlock becomes a ``home`` leg that Home's
  agent answers.
* ``POST /api/home/leg`` ``{entry, leg, act: undo|move|pick, to?, choice?,
  start_anyway?}`` → ``{"entry"}``: Dispatch's undo / move / pick on the
  leg's piece.
* ``POST /api/home/again`` ``{entry}`` → ``{"entry"}``: Send again.
* ``WS /api/home/live``: ``{"type": "entry" | "gone" | "host" | "agent"}``
  frames as legs change.

A guest link is 403 everywhere here; an answer-only phone may read and
listen but not send. Routes translate HTTP into core calls and Dispatch's
own route functions, so the router and Dispatch stay the one way text is
sent.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from backend.web.core import guests as _guests
from backend.web.core import home as _home
from backend.web.core import phone_gate as _phone_gate
from backend.web.core import prompt_router as _pr
from backend.web.routes import home_steps as _hs

router = APIRouter()

#: The piece kinds (``ask`` on a Dispatch piece) Home's agent answers.
AGENT_ASKS = ("help", "needs_you")
#: Seconds between looks at the legs while a page listens.
LIVE_TICK_S = 1.0
#: How far back the live pump looks for legs that may still change.
LIVE_WINDOW_S = 12 * 3600
#: Frames sent on connect: entries changed in the last this many seconds.
LIVE_BACKLOG_S = 600


# --------------------------------------------------------------------------- #
# Who is asking, and this computer
# --------------------------------------------------------------------------- #
def _guest_refused(scope) -> Optional[JSONResponse]:
    if _guests.scope_guest(scope) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    return None


def _send_refused(request: Request) -> Optional[JSONResponse]:
    refused = _guest_refused(request)
    if refused is not None:
        return refused
    if _phone_gate.is_answer_only(request.scope):
        return JSONResponse(
            {"error": _phone_gate.ANSWER_ONLY_REFUSAL, "code": "answer_only"},
            status_code=403,
        )
    return None


def _bad(msg: str, status: int = 400, **extra) -> JSONResponse:
    return JSONResponse(dict({"error": msg}, **extra), status_code=status)


def _home_err(err: _home.HomeError) -> JSONResponse:
    return _bad(str(err), err.status)


def _me() -> dict:
    """``{"key", "label"}`` of this computer. Module-level: tests replace it."""
    try:
        from backend.web.core import remote as _remote

        ident = _remote.self_identity()
        return {
            "key": str(ident.get("key") or ""),
            "label": str(ident.get("host") or ident.get("key") or ""),
        }
    except Exception:  # noqa: BLE001
        import socket

        host = socket.gethostname()
        return {"key": host.lower(), "label": host}


def _devices() -> List[dict]:
    """The other computers the link layer knows (snapshots). Module-level:
    tests replace it."""
    try:
        from backend.web.core import remote as _remote

        return [dict(d) for d in getattr(_remote, "_DEVICES", {}).values()]
    except Exception:  # noqa: BLE001
        return []


def _label_of(key: str) -> str:
    for d in _devices():
        if d.get("key") == key:
            return str(d.get("host") or key)
    return key


def _keys_by_label() -> Dict[str, str]:
    return {str(d.get("host") or d.get("key")): str(d.get("key")) for d in _devices()}


def _rows() -> Dict[str, dict]:
    """Every session row by title: this computer's (the last listing) and
    each linked computer's (``<key>::<title>``). Module-level: tests
    replace it."""
    out: Dict[str, dict] = {}
    try:
        from backend.web.core import events as _events

        for r in _events.sessions_snapshot():
            if r.get("title"):
                out[str(r["title"])] = r
    except Exception:  # noqa: BLE001
        pass
    for d in _devices():
        if not d.get("instances_ok"):
            continue
        for r in d.get("instances") or []:
            if isinstance(r, dict) and r.get("title"):
                out["%s::%s" % (d.get("key"), r["title"])] = r
    return out


def _closed() -> List[str]:
    try:
        from backend.web.core import recently_closed as _rc

        return [
            str(e.get("title") or "")
            for e in _rc._load_recently_closed()
            if isinstance(e, dict)
        ]
    except Exception:  # noqa: BLE001
        return []


def _link():
    from backend.web.core import home_link as _l

    return _l


def _agent() -> dict:
    """Home's agent's state (``core.home_agent``; on a computer that is not
    home, as home last said). Module-level: tests replace it."""
    try:
        if not _link().is_home():
            return _link().agent_there()
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import home_agent as _ha

        return _ha.agent_state()
    except Exception:  # noqa: BLE001
        return {"state": "off", "line": "", "program": "", "enabled": False}


def _host_view() -> dict:
    """Where Home lives, as the page reads it."""
    try:
        from backend.web.core import home_link as _link

        return _link.host_view()
    except Exception:  # noqa: BLE001
        me = _me()
        h = _home.host()
        return {
            "computer": h.get("label") or me["label"],
            "this_computer": True,
            "epoch": int(h.get("epoch") or 0),
            "on": True,
            "off_since": None,
            "copy_at": None,
            "read_only": bool(h.get("read_only")),
            "moved_to": h.get("moved_to"),
            "can_move_here": False,
            "pending": 0,
            "computers": [],
        }


# --------------------------------------------------------------------------- #
# Views
# --------------------------------------------------------------------------- #
def _batches() -> Dict[str, dict]:
    now = time.time()
    return {b["id"]: _pr.view_batch(b, now) for b in _pr.batches()}


def _refresh(since: Optional[float] = None) -> List[str]:
    """Legs brought up to Dispatch's pieces → ids of entries that changed."""
    return _home.refresh_entries(_batches(), _me(), _label_of, since=since)


def _views(entries: List[dict]) -> List[dict]:
    rows, me, keys, closed = _rows(), _me(), _keys_by_label(), _closed()
    now = time.time()
    return [_home.view_entry(e, rows, me, keys, closed, now) for e in entries]


def _view(entry: dict) -> dict:
    return _views([entry])[0]


def _with_ours(entries: List[dict]) -> List[dict]:
    """The thread (or this computer's copy of it) and our own sends home
    has not shown yet, in time order."""
    try:
        if _link().is_home():
            return entries
        _home.refresh_pending(_batches(), _me(), _label_of)
    except Exception:  # noqa: BLE001
        return entries
    have = {e["id"] for e in entries}
    ours = [e for e in _home.pending() if e["id"] not in have]
    if not ours:
        return entries
    return sorted(entries + ours, key=lambda e: float(e.get("at") or 0))


# --------------------------------------------------------------------------- #
# Live: the pages listening
# --------------------------------------------------------------------------- #
class _Live:
    """The sockets listening, and the one pump that looks at the legs while
    any listens."""

    def __init__(self) -> None:
        self.queues: List[asyncio.Queue] = []
        self.sent: Dict[str, str] = {}
        self.task: Optional[asyncio.Task] = None
        self.last_host = ""
        self.last_agent = ""
        self.ticks = 0

    def publish(self, frame: dict) -> None:
        for q in list(self.queues):
            try:
                q.put_nowait(frame)
            except asyncio.QueueFull:
                pass

    def publish_entry(self, view: dict) -> None:
        key = json.dumps(view, sort_keys=True, default=str)
        if self.sent.get(view["id"]) == key:
            return
        self.sent[view["id"]] = key
        self.publish({"type": "entry", "entry": view})

    async def look(self) -> None:
        """One look: changed legs, sessions that moved on, host and agent."""
        since = time.time() - LIVE_WINDOW_S
        self.ticks += 1
        if not _link().is_home() and self.ticks % 2 == 0 and _link().home_on():
            try:
                await _link().pull_copy()
            except Exception:  # noqa: BLE001
                pass
        await asyncio.to_thread(_refresh, since)
        if _link().is_home():
            await asyncio.to_thread(_watch_replies)
        recent = [
            e
            for e in await asyncio.to_thread(_home.all_entries)
            if float(e.get("at") or 0) >= since
        ][-100:]
        recent = await asyncio.to_thread(_with_ours, recent)
        for v in await asyncio.to_thread(_views, recent):
            self.publish_entry(v)
        host = await asyncio.to_thread(_host_view)
        hk = json.dumps(host, sort_keys=True, default=str)
        if hk != self.last_host:
            self.last_host = hk
            self.publish({"type": "host", "host": host})
        agent = await asyncio.to_thread(_agent)
        ak = json.dumps(agent, sort_keys=True, default=str)
        if ak != self.last_agent:
            self.last_agent = ak
            self.publish({"type": "agent", "agent": agent})

    async def pump(self) -> None:
        try:
            while self.queues:
                try:
                    await self.look()
                except Exception:  # noqa: BLE001 — one bad look never ends it
                    pass
                await asyncio.sleep(LIVE_TICK_S)
        finally:
            self.task = None

    def ensure(self) -> None:
        if self.task is None or self.task.done():
            self.task = asyncio.get_running_loop().create_task(self.pump())


LIVE = _Live()


def publish(entry: dict) -> dict:
    """Tell every listening page about an entry now → its view."""
    view = _view(entry)
    try:
        LIVE.publish_entry(view)
    except Exception:  # noqa: BLE001
        pass
    return view


# --------------------------------------------------------------------------- #
# Sending through Dispatch
# --------------------------------------------------------------------------- #
async def _dispatch(payload: dict, request: Request) -> Tuple[int, dict]:
    """``POST /api/dispatch`` in this process → ``(status, body)``.
    Module-level: tests replace it."""
    from backend.web.routes import dispatch as _d

    resp = await _d.dispatch(payload, request)
    return resp.status_code, json.loads(resp.body or b"{}")


async def _piece_act(
    act: str, batch: str, piece: str, payload: dict, request: Request
) -> Tuple[int, dict]:
    """Dispatch's undo / move / pick on one piece → ``(status, body)``."""
    from backend.web.routes import dispatch as _d

    if act == "undo":
        resp = await _d.dispatch_undo(batch, piece, request)
    elif act == "move":
        resp = await _d.dispatch_move(batch, piece, request, payload)
    else:
        resp = await _d.dispatch_pick(batch, piece, request, payload)
    return resp.status_code, json.loads(resp.body or b"{}")


def _for_agent(piece: dict) -> bool:
    """A piece Home's agent answers rather than a place: a question about
    MindFlock or the whole flock, or an order for every session."""
    if piece.get("ask") in AGENT_ASKS:
        return True
    cmd = piece.get("command") or {}
    return bool(
        piece.get("ask") == "command" and cmd.get("all") and not piece.get("at")
    )


def _legs_of(batch: dict, me: dict) -> List[dict]:
    legs = []
    for i, p in enumerate(batch.get("pieces") or []):
        leg_id = "l%d" % (i + 1)
        if _for_agent(p):
            legs.append(
                _home.home_leg(p.get("text") or p.get("quote") or "", me, leg_id)
            )
            continue
        legs.append(
            _home.leg_from_piece(p, batch["id"], me["label"], me, _label_of, leg_id)
        )
    return legs


def _hand_to_agent(entry: dict) -> None:
    """Give an entry's ``home`` legs to Home's agent (asleep, it wakes
    first), then follow it until it is answered or ended in words.
    Module-level: tests replace it."""
    from backend.web.core import home_agent as _ha

    _ha.ask(entry)
    _follow()


def _replayed(request_id: str) -> Optional[dict]:
    if not request_id:
        return None
    for e in reversed(_home.all_entries() + _home.pending()):
        if e.get("request_id") == request_id:
            return e
    return None


def _lines(text: str) -> List[str]:
    return [l.strip() for l in str(text or "").splitlines() if l.strip()]


async def say(
    payload: dict, request: Request, *, via_default: str = "home"
) -> JSONResponse:
    """``POST /api/home/say``'s body, for callers in this process too."""
    text = str(payload.get("text") or "").strip()
    if not text:
        return _bad("empty message")
    mode = str(payload.get("mode") or "auto")
    if mode not in _home.MODES:
        return _bad("mode must be auto, new or ask")
    try:
        request_id = _pr.clean_request_id(payload.get("request_id"))
    except ValueError:
        return _bad("request_id must be 8 to 64 letters, digits or -")
    before = await asyncio.to_thread(_replayed, request_id)
    if before is not None:
        return JSONResponse({"entry": _view(before), "replayed": True})
    agent = _agent()
    if mode == "ask" and not agent.get("enabled", True):
        return _bad(
            "Home's agent is off (Settings › Agents › Assistant). Turn it on to ask it.",
            409,
            code="agent_off",
        )
    me = _me()
    here = payload.get("here")
    entry = _home.make_entry(
        text,
        mode=mode,
        here=str(here) if isinstance(here, str) and here else None,
        files=payload.get("files"),
        via=str(payload.get("via") or via_default),
        computer=me["label"],
    )
    if request_id:
        entry["request_id"] = request_id
    if mode == "ask":
        entry["legs"] = [_home.home_leg(text, me)]
    else:
        body = {"text": text, "request_id": "home-" + entry["id"]}
        if entry["here"]:
            body["here"] = entry["here"]
        if mode == "new":
            body["pieces"] = [
                {"quote": l, "to": {"kind": "new"}, "picked": True}
                for l in _lines(text)
            ]
        elif payload.get("pieces") is not None:
            body["pieces"] = payload.get("pieces")
        if payload.get("tickets") is not None:
            body["tickets"] = payload.get("tickets")
        if payload.get("computer"):
            # The computer picked beside the field: Dispatch checks it.
            body["computer"] = payload.get("computer")
        if entry["files"]:
            # Dispatch reads files from the text, as the top box sends them.
            paths = " ".join(f["path"] for f in entry["files"] if f.get("path"))
            if paths and paths not in text:
                body["text"] = text + "\n" + paths
        status, got = await _dispatch(body, request)
        if status != 200 or not isinstance(got.get("batch"), dict):
            return JSONResponse(
                got if isinstance(got, dict) else {}, status_code=status
            )
        entry["legs"] = _legs_of(got["batch"], me)
    # A picture or file sent as its Shared files code: named in ``files``
    # (after Dispatch got the words: its path is never added to them).
    entry["files"] = list(entry.get("files") or []) + _code_files(
        text, entry.get("files") or []
    )
    return JSONResponse({"entry": await keep_entry(entry)})


def _code_files(text: str, have: list) -> List[dict]:
    """The Shared files a text points at by code → ``[{name, path, code,
    kind}]``, in order, each once; a code on another computer, or not in
    Shared files, gets ``{code}`` alone (the page says so on its chip)."""
    from backend.web.core import hub as _hub

    if not _hub.has_code(text):
        return []
    out: List[dict] = []
    seen = {f.get("code") for f in have if isinstance(f, dict)}
    for m in _hub.HANDLE_RE.finditer(text):
        if not _hub._code_match(m):
            continue
        dev, iid = (m.group(2) or "").lower(), m.group(3).lower()
        code = ("file@%s:%s" % (dev, iid)) if dev else "file:" + iid
        if code in seen:
            continue
        seen.add(code)
        item = None
        if not dev:
            try:
                item = _hub.get(iid)
            except Exception:  # noqa: BLE001 — not here (gone, another computer's)
                item = None
        if item:
            out.append(
                {
                    "name": str(item.get("name") or iid),
                    "path": str(item.get("path") or ""),
                    "code": code,
                    "kind": str(item.get("kind") or ""),
                }
            )
        else:
            out.append({"name": "", "path": "", "code": code, "kind": ""})
        if len(out) >= 20:
            break
    return out


def _with_reply(entry: dict) -> dict:
    """An entry with a part for Home's agent gets its (waiting) reply;
    "off" while the home computer is off."""
    if any(l.get("kind") == "home" for l in entry.get("legs") or []):
        here = _link().is_home()
        on = here or _link().home_on()
        entry["reply"] = {
            "state": "waiting" if on else "off",
            "at": None,
            "text": (
                ""
                if on
                else "Questions for Home's agent wait for %s."
                % _link().record().get("label")
            ),
            "rows": None,
            "confirm": None,
        }
    return entry


# --------------------------------------------------------------------------- #
# A question for Home's agent arrives, and its reply always ends
# --------------------------------------------------------------------------- #
REPLY_OPEN = ("waking", "answering")
#: A wake this long is stuck (its own wait is ``home_agent.WAKE_WAIT_S``).
WAKE_GIVE_UP_S = 75.0
#: Typed this long and not in its transcript, the agent idle: look again.
ARRIVE_S = 8.0
#: Its input box not seen drawn this long after the typing: type it again
#: anyway (late, never dropped; the queue driver's rule).
READY_GRACE_S = 30.0
#: Typed again (or Enter pressed again) this long and still not taken.
RETRY_GIVE_UP_S = 20.0
#: Its terminal gone this long while answering: it stopped.
GONE_AFTER_S = 4.0
#: On the question, then idle this long with no answer sent: it stopped.
QUIET_AFTER_S = 25.0
#: An agent CLI whose transcript can't be read: idle this long, no answer.
UNREAD_QUIET_S = 60.0
#: However it goes, no answer this long after the question: ended.
ANSWER_CAP_S = 15 * 60.0
#: When this MindFlock started: a reply open from before it is settled.
_BOOT = time.time()


def _agent_transcript():
    """Home's agent's transcript → ``(path, kind)`` or ``(None, "")`` (an
    agent CLI whose transcript MindFlock cannot read). Module-level: tests
    replace it."""
    try:
        from backend.web.addons import assistant as _a
        from backend.web.core import transcript_blocks as _tb

        program = _a._assistant_program()
        kind = _tb.provider_kind(program)
        if not kind:
            return None, ""
        path = _tb.session_transcript(program, str(_a.ASSIST_DIR), _a.ASSIST_TMUX)
        return (path, kind) if path else (None, "")
    except Exception:  # noqa: BLE001 — no transcript, never a broken Home
        return None, ""


def _transcript_fresh() -> bool:
    """Home's agent is in a conversation whose transcript is not written yet
    (its CLI writes the file with the first message): nothing reached it.
    Module-level: tests replace it."""
    try:
        from backend.providers import thread_markers
        from backend.web.addons import assistant as _a
        from backend.web.core import transcript_blocks as _tb

        program = _a._assistant_program()
        kind = _tb.provider_kind(program)
        tid = thread_markers.read(_a.ASSIST_TMUX) if kind else ""
        return bool(tid) and not _tb.conversation_path(kind, str(_a.ASSIST_DIR), tid)
    except Exception:  # noqa: BLE001
        return False


def _read_blocks(path, kind, after, max_bytes):
    from backend.web.core import transcript_blocks as _tb

    return _tb.read_blocks(path, kind, after, max_bytes)


_STEPS = _hs.Reader(lambda: _agent_transcript(), lambda *a: _read_blocks(*a))
#: entry id → {"gone": first seen gone, "idle": idle since, "again": typed again at}.
_SEEN: Dict[str, dict] = {}
_WATCHING = threading.Lock()


def _agent_box(text: str) -> str:
    """Home's agent's input box, on a fresh screen: ``"ready"`` (drawn and
    empty: it takes typing), ``"holds"`` (``text`` sits in it unsent),
    ``"busy"`` (not drawn) or ``"unknown"``. By its provider's own signs: a
    declared ``ready_pattern``, else its box reader. Module-level: tests
    replace it."""
    try:
        from backend import providers
        from backend.providers import dialogs
        from backend.web.addons import assistant as _a
        from backend.web.core import agent_io as _io
        from backend.web.core import send_outcome as _so

        provider = providers.resolve(_a._assistant_program() or "")
        ansi, err = _io.capture_screen(_a.ASSIST_TMUX, colors=True)
        if err is not None or not ansi:
            return "unknown"
        screen = "\n".join(dialogs.strip_ansi(ln) for ln in ansi.split("\n"))
        holds = provider.input_holds(screen, text)
        if holds:
            return "holds"
        pattern = _so.ready_pattern_of(provider)
        if pattern:
            ready = _so.ready_on_screen(pattern, screen)
            return "unknown" if ready is None else ("ready" if ready else "busy")
        if holds is False or provider.input_draft(ansi) is False:
            return "ready"
        return "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def _type_again(entry: dict, enter_only: bool) -> bool:
    """Give the question to Home's agent once more: Enter alone when it sits
    unsent in its box, else typed whole. Module-level: tests replace it."""
    from backend.web.addons import assistant as _a
    from backend.web.core import agent_sessions as _as
    from backend.web.core import home_agent as _ha

    if enter_only:
        return _as._send_to_agent(_a.ASSIST_TMUX, "", submit=True)
    return _ha._type(_ha.framed(entry))


def _watch_replies(now: Optional[float] = None) -> List[str]:
    """One look at every open reply (home only): a question typed and not in
    the agent's transcript is given once more when its box is drawn, and a
    reply the agent will not answer ends in words with what to do: never an
    "answering" that sits for good → ids that changed."""
    if not _WATCHING.acquire(blocking=False):
        return []  # another look is on it (the follower, a reader's poll)
    try:
        return _watch(time.time() if now is None else now)
    finally:
        _WATCHING.release()


def _watch(now: float) -> List[str]:
    open_ = [
        e
        for e in _home.all_entries()[-100:]
        if (e.get("reply") or {}).get("state") in REPLY_OPEN
    ]
    ids = [e["id"] for e in open_]
    _STEPS.forget(ids)
    for k in list(_SEEN):
        if k not in ids:
            del _SEEN[k]
    if not open_:
        return []
    a = _agent().get("state")
    seen = _STEPS.look(ids)
    if not any(g.get("readable") for g in seen.values()) and _transcript_fresh():
        for g in seen.values():
            g["readable"] = True  # an empty transcript: nothing arrived
    changed = []
    ahead = False
    for e in open_:
        r = e.get("reply") or {}
        got = seen.get(e["id"]) or {}
        me = _SEEN.setdefault(e["id"], {})
        since = float(r.get("since") or e.get("at") or now)
        asked = r.get("asked_at")
        if r.get("state") == "answering" and not asked:
            asked = now
        if a == "idle":
            me.setdefault("idle", now)
        else:
            me.pop("idle", None)
        if a in ("asleep", "off"):
            me.setdefault("gone", now)
        else:
            me.pop("gone", None)
        fail, again = _ending(e, r, got, me, a, now, since, asked, ahead)
        ahead = True
        if again is not None:
            me["again"] = now
            try:
                _type_again(e, enter_only=(again == "enter"))
            except Exception:  # noqa: BLE001 — a failed typing ends below
                pass
        want = {"since": since, "asked_at": asked, "again": me.get("again")}
        if not fail and all(r.get(k) == v for k, v in want.items()):
            continue

        def fn(entry, want=want, fail=fail):
            rr = entry.get("reply") or {}
            if rr.get("state") not in REPLY_OPEN:
                return  # answered or stopped meanwhile: theirs stands
            rr = dict(rr, **{k: v for k, v in want.items() if v is not None})
            if fail:
                rr["state"] = "failed"
                rr["text"] = fail
            entry["reply"] = rr

        try:
            _home.change(e["id"], fn)
            changed.append(e["id"])
        except _home.HomeError:
            pass
    return changed


def _ending(e, r, got, me, a, now, since, asked, ahead):
    """For one open reply → ``(failed words or None, "type" | "enter" |
    None)``. Pure but for the box look, which runs only when it may type."""
    state = r.get("state")
    arrived = bool(got.get("arrived") or got.get("found"))
    readable = bool(got.get("readable"))
    if float(e.get("at") or now) < _BOOT and not (arrived and a == "working"):
        return (
            "Home's agent did not answer this before MindFlock restarted. "
            "Ask again.",
            None,
        )
    if state == "waking":
        if now - since > WAKE_GIVE_UP_S:
            return (
                "Home's agent did not wake in %d seconds. Open it to see why, "
                "or ask again." % int(now - since),
                None,
            )
        return None, None
    if now - since > ANSWER_CAP_S:
        return (
            "Home's agent did not answer in %d minutes. Open it to see what it "
            "is doing, or ask again." % int(ANSWER_CAP_S // 60),
            None,
        )
    if a in ("asleep", "off"):
        if now - me.get("gone", now) >= GONE_AFTER_S:
            return (
                (
                    (
                        "Home's agent was turned off before it answered. Turn it on "
                        "in Settings › Agents, then ask again."
                    )
                    if a == "off"
                    else (
                        "Home's agent stopped before it answered: its terminal "
                        "closed. Ask again; it starts by itself."
                    )
                ),
                None,
            )
        return None, None
    if a != "idle":
        return None, None  # working, asking in its terminal, at its limit
    idle_for = now - me.get("idle", now)
    if not readable:
        if idle_for > UNREAD_QUIET_S and now - float(asked or now) > UNREAD_QUIET_S:
            return (
                "Home's agent did not answer. Open it to read what it wrote, "
                "or ask again.",
                None,
            )
        return None, None
    if arrived:
        if (
            got.get("found")
            and not got.get("answered")
            and now - float(got.get("last_at") or since) > QUIET_AFTER_S
        ):
            return (
                "Home's agent stopped without answering here. Open it to read "
                "what it wrote, or ask again.",
                None,
            )
        return None, None
    if ahead or asked is None:
        return None, None  # its turn comes after the question before it
    typed_for = now - float(asked)
    if me.get("again") is not None or r.get("again") is not None:
        again_at = float(me.get("again") or r.get("again"))
        if now - again_at > RETRY_GIVE_UP_S and idle_for > RETRY_GIVE_UP_S / 2:
            return (
                "Home's agent did not take the question, typed twice. Open it "
                "to see why, or ask again.",
                None,
            )
        return None, None
    if typed_for < ARRIVE_S or idle_for < ARRIVE_S / 2:
        return None, None
    box = _agent_box(_framed(e))
    if box == "holds":
        return None, "enter"
    if box == "ready" or typed_for >= READY_GRACE_S:
        return None, "type"
    return None, None


def _framed(entry: dict) -> str:
    from backend.web.core import home_agent as _ha

    return _ha.framed(entry)


_FOLLOWER: Dict[str, Optional[threading.Thread]] = {"t": None}
#: How often the follower looks while a reply is open.
FOLLOW_TICK_S = 1.0


def _follow() -> None:
    """Follow open replies on a thread of their own, once a second until
    none is open, so a question is checked and ended with no page
    listening (asked from the phone, the page closed)."""
    t = _FOLLOWER["t"]
    if t is not None and t.is_alive():
        return

    def run() -> None:
        quiet = 0
        while quiet < 3:
            time.sleep(FOLLOW_TICK_S)
            try:
                _watch_replies()
                still = any(
                    (e.get("reply") or {}).get("state") in REPLY_OPEN
                    for e in _home.all_entries()[-100:]
                )
            except Exception:  # noqa: BLE001
                still = True
            quiet = 0 if still else quiet + 1

    t = threading.Thread(target=run, name="home-follow", daemon=True)
    _FOLLOWER["t"] = t
    t.start()


async def keep_entry(entry: dict) -> dict:
    """Keep a new entry where it belongs → its view. On the home computer:
    in the thread, and Home's agent gets its part. Elsewhere: kept as ours
    and merged into home's thread now, or when home is back."""
    for leg in entry.get("legs") or []:
        leg.setdefault("sent_by", _me()["label"])
    _with_reply(entry)
    if _link().is_home():
        await asyncio.to_thread(_home.add, entry)
        if entry.get("reply") is not None:
            await asyncio.to_thread(_hand_to_agent, entry)
            entry = await asyncio.to_thread(_home.get, entry["id"])
        return publish(entry)
    await asyncio.to_thread(_home.add_pending, entry)
    try:
        await _link().push_ours()
    except Exception:  # noqa: BLE001 — it waits for home, said in the entry
        pass
    got, _where = await asyncio.to_thread(_home.find, entry["id"])
    return publish(got or entry)


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
@router.get("/api/home")
async def home_list(request: Request) -> JSONResponse:
    refused = _guest_refused(request)
    if refused is not None:
        return refused
    before = request.query_params.get("before") or None
    try:
        limit = int(request.query_params.get("limit") or _home.PAGE_DEFAULT)
    except ValueError:
        return _bad("limit must be a number")
    if not 1 <= limit <= _home.PAGE_MAX:
        return _bad("limit must be 1 to %d" % _home.PAGE_MAX)
    _link().ensure_loop()
    await asyncio.to_thread(_home.note_first_open, _me()["key"])
    if not _link().is_home():
        dev = _link().home_device()
        if before and dev is not None and dev.get("reachable"):
            status, body = await _link()._get(
                dev, "/api/home?" + str(request.url.query)
            )
            if status == 200 and isinstance(body, dict):
                views = await asyncio.to_thread(_views, list(body.get("entries") or []))
                return JSONResponse(
                    dict(body, entries=views, host=await asyncio.to_thread(_host_view))
                )
        if _home.copy_at() is None:
            # No copy yet: wait for one (once per computer).
            try:
                await _link().pull_copy()
            except Exception:  # noqa: BLE001 — what this computer has answers
                pass
        else:
            # The copy answers now (Home opens at once); a fresh one follows
            # over /api/home/live.
            _link().pull_soon()
    await asyncio.to_thread(_refresh, time.time() - LIVE_WINDOW_S)
    if not before and _link().is_home():
        # A question left open (from before a restart, a page closed) ends.
        await asyncio.to_thread(_watch_replies)
    got, more = await asyncio.to_thread(_home.entries, before, limit)
    if not before:
        got = await asyncio.to_thread(_with_ours, got)
    views = await asyncio.to_thread(_views, got)
    return JSONResponse(
        {
            "entries": views,
            "more": more,
            "host": await asyncio.to_thread(_host_view),
            "agent": await asyncio.to_thread(_agent),
        }
    )


@router.post("/api/home/say")
async def home_say(payload: dict, request: Request) -> JSONResponse:
    refused = _send_refused(request)
    if refused is not None:
        return refused
    return await say(payload if isinstance(payload, dict) else {}, request)


async def _forward(key: str, path: str, payload: dict) -> Optional[JSONResponse]:
    """The same request on computer ``key`` → its answer, or a 503 when it
    does not answer."""
    dev = _link().device(key)
    if dev is None or not dev.get("reachable"):
        return _bad(
            "%s is off now: try again when it is back." % _label_of(key),
            503,
            code="computer_off",
        )
    status, body = await _link()._post(dev, path, payload, 60.0)
    if status == 0:
        return _bad("%s did not answer." % _label_of(key), 503, code="computer_off")
    if isinstance(body, dict) and isinstance(body.get("entry"), dict):
        body = dict(body, entry=_view(body["entry"]))
    return JSONResponse(body if isinstance(body, dict) else {}, status_code=status)


@router.post("/api/home/leg")
async def home_leg_act(payload: dict, request: Request) -> JSONResponse:
    refused = _send_refused(request)
    if refused is not None:
        return refused
    payload = payload if isinstance(payload, dict) else {}
    act = str(payload.get("act") or "")
    if act not in ("undo", "move", "pick"):
        return _bad("act must be undo, move or pick")
    entry, where = await asyncio.to_thread(_home.find, str(payload.get("entry") or ""))
    if entry is None:
        return _bad("No such entry in Home: %s" % payload.get("entry"), 404)
    leg = next(
        (l for l in entry.get("legs") or [] if l.get("id") == payload.get("leg")), None
    )
    if leg is None:
        return _bad("No such leg in that entry.", 404)
    if not leg.get("batch"):
        return _bad("Home's agent has this one: there is nothing to %s." % act, 409)
    me = _me()
    sender = str(leg.get("sent_by") or me["label"])
    if sender not in (me["label"], me["key"]):
        # The piece lives in the Dispatch of the computer that sent it.
        return await _forward(_computer_key(sender), "/api/home/leg", payload)
    body = {
        k: payload[k]
        for k in ("to", "choice", "start_anyway", "anyway")
        if k in payload
    }
    status, got = await _piece_act(act, leg["batch"], leg["piece"], body, request)
    if status != 200:
        return JSONResponse(got, status_code=status)
    await asyncio.to_thread(_refresh)
    if where == "pending" or not _link().is_home():
        await asyncio.to_thread(_home.refresh_pending, _batches(), me, _label_of)
        try:
            await _link().push_ours()
        except Exception:  # noqa: BLE001
            pass
    entry, _w = await asyncio.to_thread(_home.find, entry["id"])
    return JSONResponse({"entry": publish(entry)})


@router.post("/api/home/again")
async def home_again(payload: dict, request: Request) -> JSONResponse:
    refused = _send_refused(request)
    if refused is not None:
        return refused
    payload = payload if isinstance(payload, dict) else {}
    try:
        old = await asyncio.to_thread(_home.get, str(payload.get("entry") or ""))
    except _home.HomeError as err:
        return _home_err(err)
    return await say(
        {
            "text": old.get("text"),
            "mode": old.get("mode"),
            "here": old.get("here"),
            "files": old.get("files"),
            "via": (old.get("from") or {}).get("via") or "home",
        },
        request,
    )


@router.websocket("/api/home/live")
async def home_live(ws: WebSocket) -> None:
    if _guests.scope_guest(ws) is not None:
        await ws.close(code=4403)
        return
    await ws.accept()
    queue: asyncio.Queue = asyncio.Queue(maxsize=512)
    LIVE.queues.append(queue)
    try:
        await ws.send_json(
            {"type": "host", "host": await asyncio.to_thread(_host_view)}
        )
        await ws.send_json({"type": "agent", "agent": await asyncio.to_thread(_agent)})
        cut = time.time() - LIVE_BACKLOG_S
        await asyncio.to_thread(_refresh, cut)
        recent = [
            e
            for e in await asyncio.to_thread(_home.all_entries)
            if float(e.get("at") or 0) >= cut
        ]
        for v in await asyncio.to_thread(_views, recent):
            await ws.send_json({"type": "entry", "entry": v})
        LIVE.ensure()

        async def _reader() -> None:
            while True:
                await ws.receive_text()

        reader = asyncio.create_task(_reader())
        try:
            while True:
                getter = asyncio.create_task(queue.get())
                done, _ = await asyncio.wait(
                    {getter, reader}, return_when=asyncio.FIRST_COMPLETED
                )
                if reader in done:
                    getter.cancel()
                    break
                await ws.send_json(getter.result())
        finally:
            reader.cancel()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        try:
            LIVE.queues.remove(queue)
        except ValueError:
            pass


# --------------------------------------------------------------------------- #
# + New: the plan (chips) and the start
# --------------------------------------------------------------------------- #
#: Lines one plan takes (Dispatch's own cap on one message's thoughts).
PLAN_LINES_MAX = _pr.PIECES_MAX


def _session_rows(request: Request) -> list:
    """``GET /api/instances``'s rows and the recently closed ones, as
    Dispatch places by them. Module-level: tests replace it."""
    from backend.web.routes import dispatch as _d

    return _d._session_rows(request)


def _guess(line: str) -> Optional[dict]:
    from backend.web.routes import dispatch as _d

    return _d._guess(line)


def _where_new(
    here: Optional[str], rows: list
) -> Tuple[Optional[dict], Optional[dict]]:
    """``(project you are in, likely project)`` for a new session."""
    from backend.web.core import work_place as _wp

    proj = _wp.project_of(str(here or ""), rows) if here else None
    likely = None if proj else _wp.likely_place(rows)
    return proj, likely


def _repo_for(line: str, here_proj, likely) -> Optional[dict]:
    from backend.web.core import work_place as _wp

    g = _wp.new_repo(_guess(line), here_proj, likely)
    if not g or not g.get("path"):
        return None
    why = str(g.get("why") or "")
    if not why:
        why = "The project you are in" if g is here_proj else "Your usual project"
    return {"path": str(g["path"]), "name": str(g.get("name") or ""), "why": why}


def _computer_for(line: str, repo: Optional[dict]) -> dict:
    """Where Auto placement would start it (``core.placement.advise``; no
    model, no network) → the plan's computer chip. Module-level: tests
    replace it."""
    me = _me()
    try:
        from backend.web.core import placement as _placement

        d = _placement.advise(
            {"prompt": line, "repo_path": (repo or {}).get("path") or ""}
        )
    except Exception:  # noqa: BLE001 — placement never blocks a plan
        d = None
    if d and not d.get("here") and d.get("device"):
        why = str(d.get("reason") or "")
        why = why.split(": ", 1)[1] if ": " in why else why
        return {
            "name": str(d.get("label") or _label_of(d["device"])),
            "key": str(d["device"]),
            "this_computer": False,
            "why": why[:1].upper() + why[1:] if why else "More room there",
        }
    return {
        "name": me["label"],
        "key": me["key"],
        "this_computer": True,
        "why": "This computer",
    }


def _default_agent() -> str:
    try:
        from backend.config import program as _program

        return _program.resolve_default_program()
    except Exception:  # noqa: BLE001
        return "claude"


def _default_route(repo: Optional[dict]) -> dict:
    """The route New picks: the project's own default, else yours, else
    Just the agent."""
    rid = ""
    try:
        from backend.config import settings as _settings

        rs = _settings.load_settings().repository
        rid = str(rs.default_route or "")
        if repo and repo.get("path"):
            from backend.web.core import placement_store as _ps

            slug = _ps.repo_key_for_path(repo["path"])
            rid = str((rs.repo_routes or {}).get(slug) or rid)
    except Exception:  # noqa: BLE001
        pass
    if rid in ("", "none"):
        return {"id": "", "label": "Just the agent"}
    label = ""
    try:
        from backend.web.core import lanes as _lanes

        label = _lanes.route_name(rid)
    except Exception:  # noqa: BLE001
        pass
    return {"id": rid, "label": label or rid}


def _agent_installed(program: str) -> bool:
    try:
        from backend.web.addons import templates as _t

        return _t._agent_installed(program)
    except Exception:  # noqa: BLE001
        return True


def _fits(line: str, here: Optional[str], rows: list, request: Request) -> List[dict]:
    """The sessions this work fits, best first, at most 3: the router's
    ``fits`` with ``want: "new"`` (``core.session_topics``) when this build
    has it, else the router's own pick by names and words. Never a score
    of Home's own."""
    try:
        from backend.web.core import session_topics as _topics  # router-memory

        got = _topics.fits(line, rows, here, "new")
        return list((got or {}).get("fits") or [])[:3]
    except ImportError:
        pass
    except Exception:  # noqa: BLE001
        return []
    try:
        pick = _pr.route(line, rows, _pr.words_only)
    except Exception:  # noqa: BLE001
        return []
    target = str(pick.get("target") or "")
    if not target or pick.get("new"):
        return []
    row = next((r for r in rows if str(r.get("title") or "") == target), {})
    dev, name = _home._split_title(target)
    act = str(row.get("activity") or "")
    state = (
        "closed"
        if row.get("closed") or act == "offline"
        else (
            "asleep"
            if row.get("sleeping")
            else (
                "working"
                if act in ("working", "limit")
                else "waiting" if act == "clarify" else "idle"
            )
        )
    )
    return [
        {
            "title": target,
            "name": name,
            "computer": _label_of(dev) if dev else "",
            "state": state,
            "sure": "yes" if pick.get("confidence") == "high" else "likely",
            "why": str(pick.get("reason") or ""),
            "score": 1.0 if pick.get("confidence") == "high" else 0.5,
        }
    ]


def _stops(repo: Optional[dict], agent: str) -> List[dict]:
    import os as _os

    out = []
    path = (repo or {}).get("path") or ""
    if (
        path
        and _os.path.isdir(path)
        and not _os.path.exists(_os.path.join(path, ".git"))
    ):
        out.append(
            {
                "kind": "plain_folder",
                "words": "%s is a plain folder, not a git project. Choose in Options "
                "how a session works in it." % ((repo or {}).get("name") or path),
            }
        )
    if agent and not _agent_installed(agent):
        out.append(
            {
                "kind": "no_agent",
                "words": "%s is not installed on this computer. Pick another agent "
                "or install it from Settings › Agents." % agent,
            }
        )
    return out


def _button(items: List[dict]) -> str:
    new = sum(1 for i in items if i["action"] == "new")
    cont = len(items) - new
    if not cont:
        return "Start" if new == 1 else "Start %d" % new
    there = (
        "send 1 to a session that fits"
        if cont == 1
        else ("send %d to sessions that fit" % cont)
    )
    if not new:
        return "Continue there" if cont == 1 else "Send %d to sessions that fit" % cont
    return "Start %d, %s" % (new, there)


def plan_items(text: str, here: Optional[str], request: Request) -> dict:
    """``POST /api/home/plan``'s answer (blocking; no model, nothing written)."""
    from backend.web.core import session_create as _sc

    lines = _lines(text)[:PLAN_LINES_MAX]
    rows = _session_rows(request)
    here_proj, likely = _where_new(here, rows)
    agent = _default_agent()
    taken: set = set()
    items = []
    for line in lines:
        repo = _repo_for(line, here_proj, likely)
        base = _sc.title_from_prompt(line) or "untitled"
        name = _sc.free_title(base, waiting=taken)
        taken.add(name)
        fits = _fits(line, here, rows, request)
        items.append(
            {
                "line": line,
                "repo": repo,
                "computer": {
                    k: v for k, v in _computer_for(line, repo).items() if k != "key"
                },
                "name": name,
                "agent": agent,
                "route": _default_route(repo),
                "fits": fits,
                "action": (
                    "continue" if fits and fits[0].get("sure") == "yes" else "new"
                ),
                "stops": _stops(repo, agent),
            }
        )
    return {"items": items, "button": _button(items) if items else ""}


@router.post("/api/home/plan")
async def home_plan(payload: dict, request: Request) -> JSONResponse:
    refused = _send_refused(request)
    if refused is not None:
        return refused
    payload = payload if isinstance(payload, dict) else {}
    text = str(payload.get("text") or "").strip()
    if not text:
        return JSONResponse({"items": [], "button": ""})
    here = payload.get("here") if isinstance(payload.get("here"), str) else None
    return JSONResponse(await asyncio.to_thread(plan_items, text, here, request))


#: Keys of New's Options a start passes to ``POST /api/instances`` as they
#: are (the New window's page 2).
START_OPTIONS = (
    "model",
    "profile_id",
    "profile_model",
    "base_ref",
    "base_branch",
    "continue_branch",
    "in_place",
    "init_repo",
    "provisioned",
    "full_clone",
    "plan_first",
    "ask_before_ship",
    "split_workers",
    "extra_launch_args",
    "launch_args",
    "skip_permissions",
    "template",
    "plain_folder",
)


def _computer_key(name: str) -> str:
    me = _me()
    if not name or name in (me["label"], me["key"]):
        return ""
    for d in _devices():
        if name in (d.get("host"), d.get("key")):
            return str(d.get("key"))
    return name


def _plain_new(item: dict, defaults: dict) -> bool:
    """A new item New's chips left as planned (only project and computer
    chosen): it goes through Dispatch, with its grace and Undo."""
    if item.get("options"):
        return False
    if item.get("agent") and item["agent"] != defaults["agent"]:
        return False
    if item.get("route") and item["route"] != defaults["route"]:
        return False
    return True


async def _create_direct(item: dict, request: Request, start_anyway: bool) -> dict:
    """A new session with New's own choices (name, agent, route, Options):
    ``POST /api/instances`` here, or the same call on its computer → a leg.
    Module-level: tests replace it."""
    from backend.web.core import auth as _auth
    from backend.web.core import session_create as _sc

    me = _me()
    line = str(item.get("line") or "")
    title = str(item.get("name") or "") or (_sc.title_from_prompt(line) or "untitled")
    body: dict = {"title": title, "prompt": line, "from_main": True}
    if item.get("agent"):
        body["program"] = str(item["agent"])
    if item.get("route"):
        body["plan"] = str(item["route"])
    for k, v in (item.get("options") or {}).items():
        if k in START_OPTIONS:
            body[k] = v
    if start_anyway:
        body["start_anyway"] = True
    key = _computer_key(str(item.get("computer") or ""))
    leg = _home.home_leg(line, me)
    leg.update(
        kind="new", session=None, state="sending", undo={"can": False, "words": ""}
    )
    if not key:
        if item.get("repo"):
            body["repo_path"] = str(item["repo"])
        else:
            body["guess_place"] = True
        title = await asyncio.to_thread(_sc.free_title, title)
        body["title"] = title
        resp = await _sc.create_requested(body, person=_auth.request_person(request))
        try:
            got = json.loads(resp.body)
        except Exception:  # noqa: BLE001
            got = {}
        status = resp.status_code
        name = str((got or {}).get("title") or title)
        computer, here = me["label"], True
    else:
        from backend.web.core import remote as _remote
        from backend.web.core import send_session as _send
        from backend.web.routes import dispatch as _d

        dev = await asyncio.to_thread(_d._device, key)
        computer, here = _label_of(key), False
        if dev is None:
            leg.update(
                state="failed",
                computer=computer,
                this_computer=False,
                error="%s is off now: nothing was started." % computer,
            )
            return leg
        if item.get("repo"):
            path = await _d._repo_there(dev, {"path": str(item["repo"]), "name": ""})
            if path:
                body["repo_path"] = path
            else:
                body["guess_place"] = True
        try:
            name, got = await _send._create_once(dev, title, body, "", how="home")
            status = 202
        except _send.Refusal as err:
            status, got, name = 409, {"error": err.message.strip()}, title
        try:
            await _remote.refresh_instances(key)
        except Exception:  # noqa: BLE001
            pass
    leg.update(computer=computer, this_computer=here)
    if status in (200, 201, 202):
        leg.update(
            state="sent",
            session=name,
            undo={
                "can": False,
                "words": "%s started. To take it back, close it." % name,
            },
        )
    else:
        leg.update(
            state="failed",
            error=str((got or {}).get("error") or (got or {}).get("message") or "")
            or "It did not start (HTTP %d)." % status,
        )
        if (got or {}).get("memory_confirm"):
            leg["memory_confirm"] = True
    return leg


@router.post("/api/home/start")
async def home_start(payload: dict, request: Request) -> JSONResponse:
    refused = _send_refused(request)
    if refused is not None:
        return refused
    payload = payload if isinstance(payload, dict) else {}
    items = payload.get("items")
    if not isinstance(items, list) or not items or len(items) > PLAN_LINES_MAX:
        return _bad("items must be 1 to %d lines" % PLAN_LINES_MAX)
    for it in items:
        if not isinstance(it, dict) or not str(it.get("line") or "").strip():
            return _bad("each item needs its line")
        if it.get("action") not in ("new", "continue"):
            return _bad("each item's action is new or continue")
        if it["action"] == "continue" and not it.get("to"):
            return _bad("a continue item names the session in to")
    try:
        request_id = _pr.clean_request_id(payload.get("request_id"))
    except ValueError:
        return _bad("request_id must be 8 to 64 letters, digits or -")
    before = await asyncio.to_thread(_replayed, request_id)
    if before is not None:
        return JSONResponse({"entry": _view(before), "replayed": True})
    me = _me()
    text = str(payload.get("text") or "").strip() or "\n".join(
        str(i["line"]).strip() for i in items
    )
    entry = _home.make_entry(
        text,
        mode="new",
        files=payload.get("files"),
        via=str(payload.get("via") or "new"),
        computer=me["label"],
    )
    if request_id:
        entry["request_id"] = request_id
    defaults = {"agent": _default_agent(), "route": ""}
    start_anyway = payload.get("start_anyway") is True
    pieces, slots, legs = [], [], []
    for idx, it in enumerate(items):
        line = str(it["line"]).strip()
        if it["action"] == "continue":
            key = _computer_key(str(it.get("computer") or ""))
            title = str(it["to"])
            if key and "::" not in title:
                title = "%s::%s" % (key, title)
            pieces.append(
                {
                    "quote": line,
                    "to": {"kind": "session", "title": title},
                    "picked": True,
                }
            )
            slots.append(idx)
            legs.append(None)
        elif _plain_new(it, defaults):
            to: dict = {"kind": "new"}
            if str(it.get("name") or "").strip():
                to["name"] = str(it["name"]).strip()
            if it.get("repo"):
                to["repo_path"] = str(it["repo"])
            key = _computer_key(str(it.get("computer") or ""))
            if key:
                to["device"] = key
                if it.get("repo"):
                    to.pop("repo_path", None)
                    to["repo_here"] = {"path": str(it["repo"]), "name": ""}
            pieces.append({"quote": line, "to": to, "picked": True})
            slots.append(idx)
            legs.append(None)
        else:
            legs.append(await _create_direct(it, request, start_anyway))
    if pieces:
        body = {
            "text": "\n".join(p["quote"] for p in pieces),
            "pieces": pieces,
            "request_id": "home-" + entry["id"],
        }
        status, got = await _dispatch(body, request)
        if status != 200 or not isinstance(got.get("batch"), dict):
            if not any(legs):
                return JSONResponse(
                    got if isinstance(got, dict) else {}, status_code=status
                )
            for idx in slots:
                legs[idx] = dict(
                    _home.home_leg(str(items[idx]["line"]), me),
                    kind="new" if items[idx]["action"] == "new" else "session",
                    state="failed",
                    error=str((got or {}).get("error") or "It did not go."),
                )
        else:
            made = _legs_of(got["batch"], me)
            for idx, leg in zip(slots, made):
                legs[idx] = leg
    for i, leg in enumerate(legs):
        leg["id"] = "l%d" % (i + 1)
    entry["legs"] = legs
    return JSONResponse({"entry": await keep_entry(entry)})


# --------------------------------------------------------------------------- #
# Home's agent: its answers, and the person's press on its question
# --------------------------------------------------------------------------- #
def _from_agent(scope) -> str:
    from backend.web.core import home_agent as _ha

    return _ha.marker(scope)


@router.post("/api/home/reply")
async def home_reply(payload: dict, request: Request) -> JSONResponse:
    """Home's agent answers an entry (its ``home_reply`` tool). Refused to
    every caller that is not Home's agent."""
    refused = _guest_refused(request)
    if refused is not None:
        return refused
    if _from_agent(request) != "home":
        return _bad("Only Home's agent answers here.", 403, code="not_home_agent")
    payload = payload if isinstance(payload, dict) else {}
    text = str(payload.get("text") or "").strip()
    if not text:
        return _bad("text is the answer: say it in words")
    try:
        entry = await asyncio.to_thread(
            _home.reply,
            str(payload.get("entry") or ""),
            text,
            payload.get("rows"),
            payload.get("confirm"),
        )
    except _home.HomeError as err:
        return _home_err(err)
    return JSONResponse({"entry": publish(entry)})


async def _do_act(act: str, target: dict, request: Request) -> dict:
    """Carry out one confirmed act on one session, through the session's
    own route (here, or over the device link) → ``{session, computer, ok,
    words}``. Module-level: tests replace it."""
    import urllib.parse

    import httpx

    from backend.web.core import home_agent as _ha

    method, suffix = _ha.ACT_ROUTES[act]
    session = str(target.get("session") or "")
    computer = str(target.get("computer") or "")
    key = _computer_key(computer)
    path = "/api/instances/%s%s" % (urllib.parse.quote(session, safe=""), suffix)
    if key:
        path = "/api/devices/%s/fwd%s" % (urllib.parse.quote(key, safe=""), path)
    keep = (b"authorization", b"cookie", b"host", b"origin")
    headers = {
        k.decode("latin-1"): v.decode("latin-1")
        for k, v in request.scope.get("headers") or []
        if k in keep
    }
    transport = httpx.ASGITransport(app=request.app)
    try:
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1", timeout=120.0
        ) as c:
            resp = await c.request(
                method, path, headers=headers, json=None if method == "DELETE" else {}
            )
        try:
            body = resp.json()
        except Exception:  # noqa: BLE001
            body = {}
        ok = resp.status_code in (200, 201, 202)
        words = (
            {
                "close": "Closed",
                "delete": "Deleted",
                "merge": "Merged",
                "push": "Pushed",
            }[act]
            if ok
            else str(
                (body or {}).get("error")
                or "It did not go (HTTP %d)." % resp.status_code
            )
        )
    except Exception as err:  # noqa: BLE001
        ok, words = False, "It did not go: %s" % err
    return {
        "session": session,
        "computer": computer or _me()["label"],
        "ok": ok,
        "words": words,
    }


@router.post("/api/home/confirm")
async def home_confirm(payload: dict, request: Request) -> JSONResponse:
    """The person's press on a confirm card. Never an agent's: a request an
    agent's MindFlock tools made is refused here (and, for Home's agent,
    before it reaches this route: ``core.home_agent.Guard``)."""
    refused = _send_refused(request)
    if refused is not None:
        return refused
    if _from_agent(request):
        return _bad(
            "Only the person's own press answers this, never an agent.",
            403,
            code="not_a_person",
        )
    payload = payload if isinstance(payload, dict) else {}
    yes = payload.get("yes")
    if not isinstance(yes, bool):
        return _bad("yes must be true or false")
    if not _link().is_home():
        # Home's agent and its question live on the home computer.
        return await _forward(_link().home_key(), "/api/home/confirm", payload)
    entry_id = str(payload.get("entry") or "")
    confirm_id = str(payload.get("confirm") or "")
    try:
        entry, todo = await asyncio.to_thread(
            _home.press_confirm, entry_id, confirm_id, yes
        )
    except _home.HomeError as err:
        return _home_err(err)
    publish(entry)
    if todo is not None:
        results = [await _do_act(todo["act"], t, request) for t in todo["targets"]]
        entry = await asyncio.to_thread(
            _home.finish_confirm, entry_id, confirm_id, results
        )
    return JSONResponse({"entry": publish(entry)})


# --------------------------------------------------------------------------- #
# Between computers
# --------------------------------------------------------------------------- #
def _link_refused(request: Request) -> Optional[JSONResponse]:
    """Server-to-server routes: never a guest, a phone that only answers,
    or an agent's tools."""
    refused = _send_refused(request)
    if refused is not None:
        return refused
    if _from_agent(request):
        return _bad("Not for an agent.", 403, code="not_a_person")
    return None


@router.get("/api/home/host")
async def home_host(request: Request) -> JSONResponse:
    refused = _guest_refused(request)
    if refused is not None:
        return refused
    _link().ensure_loop()
    return JSONResponse(
        {
            "host": await asyncio.to_thread(_link().record),
            "view": await asyncio.to_thread(_host_view),
            "proto": _link().PROTO,
        }
    )


@router.post("/api/home/adopt")
async def home_adopt(payload: dict, request: Request) -> JSONResponse:
    """Another computer chose (or moved) Home: take its record when it wins."""
    refused = _link_refused(request)
    if refused is not None:
        return refused
    rec = (payload or {}).get("host") if isinstance(payload, dict) else None
    if not isinstance(rec, dict) or not rec.get("computer"):
        return _bad("host must be {computer, label, epoch}")
    adopted, was_home = await asyncio.to_thread(_link().adopt, rec)
    if was_home:
        asyncio.get_running_loop().create_task(_link().hand_over())
    return JSONResponse(
        {"adopted": adopted, "host": await asyncio.to_thread(_link().record)}
    )


@router.post("/api/home/merge")
async def home_merge(payload: dict, request: Request) -> JSONResponse:
    """On the home computer: entries another computer kept (by id, each once)
    and later states of the legs it sent. Not home: 409 with where Home is."""
    refused = _link_refused(request)
    if refused is not None:
        return refused
    payload = payload if isinstance(payload, dict) else {}
    if not _link().is_home():
        return _bad(
            "Home lives on %s, not here." % _link().record().get("label"),
            409,
            code="not_home",
            host=_link().record(),
        )
    sender = str(payload.get("from") or "")
    try:
        epoch = int(payload.get("epoch") or 0)
    except (TypeError, ValueError):
        epoch = 0
    incoming = [e for e in payload.get("entries") or [] if isinstance(e, dict)]
    had = {e["id"] for e in await asyncio.to_thread(_home.all_entries)}
    merged, skipped = await asyncio.to_thread(_home.merge, incoming)
    updated = await asyncio.to_thread(
        _home.update_legs, list(payload.get("update") or []), sender
    )
    for e in incoming:
        if str(e.get("id") or "") in had:
            continue  # already in the thread: written (and asked) once
        got, where = await asyncio.to_thread(_home.find, str(e.get("id") or ""))
        if got is None or where != "thread":
            continue
        reply = got.get("reply") or {}
        if reply.get("state") == "off" or (
            reply.get("state") == "waiting" and not reply.get("at")
        ):
            if any(l.get("kind") == "home" for l in got.get("legs") or []):
                await asyncio.to_thread(_home.set_reply_state, got["id"], "waiting", "")
                got = await asyncio.to_thread(_home.get, got["id"])
                await asyncio.to_thread(_hand_to_agent, got)
                got = await asyncio.to_thread(_home.get, got["id"])
        publish(got)
    return JSONResponse(
        {
            "merged": merged,
            "skipped": skipped,
            "updated": updated,
            "epoch": int(_link().record().get("epoch") or 0),
            "seen_epoch": epoch,
        }
    )


@router.post("/api/home/move")
async def home_move(payload: dict, request: Request) -> JSONResponse:
    """Move Home to another computer on 1.0 (a person's press only; refused
    to Home's agent before it gets here). From home: it hands its thread over
    and its copy turns read-only. Home off: this computer takes it with a
    higher epoch, and the old home hands over when it is back."""
    refused = _link_refused(request)
    if refused is not None:
        return refused
    payload = payload if isinstance(payload, dict) else {}
    link = _link()
    me = _me()
    to = str(payload.get("to") or "")
    key = me["key"] if to in ("", me["key"], me["label"]) else _computer_key(to)
    if key != me["key"]:
        dev = link.device(key)
        if dev is None or not link.can_host(dev):
            return _bad(
                "%s can't hold Home: it needs MindFlock 1.0." % (to or key), 409
            )
        if not dev.get("reachable"):
            return _bad("%s is off now." % _label_of(key), 409, code="computer_off")
    here = link.is_home()
    if not here and link.home_on() and key != link.home_key():
        # Home is on: it moves itself, so its thread goes along.
        return await _forward(link.home_key(), "/api/home/move", {"to": key})
    if not here and link.home_on():
        return JSONResponse({"host": await asyncio.to_thread(_host_view)})
    epoch = int(link.record().get("epoch") or 0) + 1
    rec = {"computer": key, "label": _label_of(key), "epoch": epoch}
    adopted, was_home = await asyncio.to_thread(link.adopt, rec)
    for d in link.devices():
        if d.get("reachable") and link.can_host(d):
            await link._post(d, "/api/home/adopt", {"host": rec})
    if was_home:
        await link.hand_over()
    return JSONResponse({"host": await asyncio.to_thread(_host_view)})
