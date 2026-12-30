"""What a paired phone's own sign-in reaches (T-151): the gate's phone branch.

``core/auth.py`` calls :func:`serve_phone` for a request that came in on a
paired phone's credential (its cookie or its bearer). Two rules, and nothing
else:

* **An answer-only phone is deny-by-default.** It reaches only
  :data:`ANSWER_ONLY_ALLOWED`: the phone page and its own static files, the
  decision cards and their answer routes (the card's own and the
  notification's), the widgets' summary, following a session as a Live
  Activity, signing itself out, the event stream,
  a read-only watch of this computer's own sessions, and the reads the phone
  page draws from (each named with why). Everything else, any method, is
  403: the device forwarder, ``/extensions/…``, mounted apps, anything
  unmatched.
* **Every phone, typing or not, never receives a credential that would
  outlive its sign-out.** :data:`CREDENTIAL_ROUTES` are refused on every
  method (also through the device forwarder), and :data:`PHONE_VIEWS` take the
  lasting secret out of every JSON answer of their routes, whatever the
  method. Handlers that build such an answer themselves ask
  :func:`may_receive_lasting_credential`. Ordinary screens are not refused
  to a typing phone: it can open a shell, so refusing them would protect
  nothing.

A phone's websocket is guarded for its whole life (:class:`PhoneSocketGuard`).
"""

from __future__ import annotations

import json
import re
import time
from typing import Callable, Optional

from backend.web.core import mobile_access as _ma

#: What an answer-only phone is told when it reaches past its allow-list.
ANSWER_ONLY_REFUSAL = (
    "This phone can only answer the agents' questions. Turn on typing for it "
    "in Settings › Your phone on your computer."
)

#: What an answer-only phone is told when it presses a card answer that does
#: more than answer (:data:`ANSWER_ONLY_CARD_OPS`).
ANSWER_ONLY_CARD_REFUSAL = (
    "This phone can only answer, and this answer runs commands, changes what "
    "an agent may touch, sends work out or spends money. Answer it on your "
    "computer, or turn on typing for this phone in Settings › Your phone."
)

#: What a phone is told when it asks for a lasting credential.
CREDENTIAL_REFUSAL = (
    "This holds a credential that would keep working after this phone is "
    "signed out, so it is shown only on your computer."
)

#: Set (to True) by ``routes/decisions.py`` on the in-process calls that carry
#: out a card's op. Only server code builds such a scope: a request from the
#: network never carries this key.
CARD_STEP_SCOPE_KEY = "mf_card_step"
#: What a phone view shows in place of a secret it hides (the settings
#: addon's ``SECRET_MASK``, without the import).
_MASK = "•••set"


# --------------------------------------------------------------------------- #
# Who is asking
# --------------------------------------------------------------------------- #
def is_phone(scope) -> bool:
    """Whether a request came in on a paired phone's credential (the gate
    sets ``state.phone``)."""
    state = (scope or {}).get("state") or {}
    return isinstance(state, dict) and bool(state.get("phone"))


def is_answer_only(scope) -> bool:
    state = (scope or {}).get("state") or {}
    return isinstance(state, dict) and state.get("phone_answer_only") is True


def may_receive_lasting_credential(scope) -> bool:
    """THE test for every answer that can hold a credential that keeps
    working after the caller is signed out (the access token, the devices'
    key or a join code, a guest link's token, a flight hook's token, the ntfy
    topic, the settings export, a secret-looking shared file): never a paired
    phone, which can be signed out (or lost) while a copy lives on."""
    return not is_phone(scope)


def keeps_stored(scope, value) -> bool:
    """Whether a save must keep the stored value of a field a phone view
    hides (the ntfy topic and server, a someone stop's webhook, a hook
    trigger's token) instead of writing ``value``: always for a paired phone
    (its screen never showed the real value, so what it sends back, blank,
    the mask or a stripped URL, would erase or rewrite it), and for every
    caller when ``value`` is the mask itself."""
    return not may_receive_lasting_credential(scope) or value == _MASK


# --------------------------------------------------------------------------- #
# Answer only: the allow-list (deny everything else)
# --------------------------------------------------------------------------- #
#: One of this computer's own sessions: never ``<device>::<title>``.
_LOCAL_TITLE = r"(?:(?!::)[^/])+"

#: ``(method, full-path pattern, why)``. ``"GET"`` also covers ``HEAD``;
#: ``"WS"`` is a websocket. Every GET here was read: it returns no lasting
#: credential to a phone (PHONE_VIEWS apply) and changes nothing beyond
#: bookkeeping. ``tests/unit/test_phone_gate.py`` pins this list.
ANSWER_ONLY_ALLOWED = (
    ("GET", r"/m", "the phone page (a load stamps the first-run phone step)"),
    (
        "GET",
        r"/(?:mobile(?:-[a-z]+)*\.(?:js|css)|theme\.css|spoken-text\.js"
        r"|favicon\.png|apple-touch-icon\.png|logo\.png"
        r"|mobile\.webmanifest|mobile-icon-(?:192|512)\.png"
        r"|vendor/xterm(?:-addon-fit)?\.(?:js|css))",
        "the phone page's own static files (committed build output), its "
        "web manifest and Home Screen icons",
    ),
    (
        "GET",
        r"/agents/[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\.(?:svg|png)",
        "an agent's logo on a card head (the shared files of "
        "frontend/public/agents); a picture, nothing else of that folder",
    ),
    (
        "GET",
        r"/fonts/[A-Za-z0-9_-]+\.woff2",
        "the page's type (the shared files of frontend/public/fonts); "
        "the font files only",
    ),
    ("GET", r"/api/decisions", "the decision cards it answers"),
    ("GET", r"/api/home", "Home's thread: what was sent and what came of it"),
    ("WS", r"/api/home/live", "Home's thread as it changes"),
    (
        "POST",
        r"/api/decisions/[^/]+/[^/]+",
        "answer a card with one of the ops it offers (the route checks the "
        "op; a No needing a note gets the server's note)",
    ),
    (
        "POST",
        r"/api/mobile/cards/answer",
        "answer a card from a notification: the same op, rules and note rule "
        "as the card's own answer route (core.card_answer)",
    ),
    (
        "GET",
        r"/api/mobile/summary",
        "the widgets' summary: the count, the top card's headline, the usage "
        "line, the computers' states (no credential)",
    ),
    (
        "POST",
        r"/api/mobile/phones/[^/]+/revoke",
        "sign itself out (the route allows only its own id)",
    ),
    (
        "POST",
        r"/api/mobile/push/(?:registered|none)",
        "its word about its own notifications (no text; its own pairing only)",
    ),
    (
        "POST",
        r"/api/mobile/follow",
        "follow one of this computer's sessions on the Lock Screen: what the "
        "sidebar row shows, sealed to this phone (core.phone_follow); a "
        "watch, it changes nothing in the session",
    ),
    ("GET", r"/api/mobile/phones", "the Paired phones sheet (never a credential)"),
    ("GET", r"/api/instances", "the session list the page draws"),
    (
        "GET",
        r"/api/instances/%s/(?:conversation|history|output|dialog|keys|diff"
        r"|voice|code-map/live)" % _LOCAL_TITLE,
        "watching one of this computer's sessions: its conversation, "
        "scrollback, last reply, the prompt it waits on and its key strip, "
        "its diff, its voice state, its live map",
    ),
    ("GET", r"/api/away", "While you were away: the four numbers (core.away)"),
    (
        "POST",
        r"/api/away/here",
        "the person's own tap or key on the page, so an absence ends "
        "(bookkeeping: a time, nothing else)",
    ),
    (
        "GET",
        r"/api/todo",
        "Your list on Home and the list it opens, read only (every change "
        "to it is refused)",
    ),
    ("GET", r"/api/todo/review", "the Ready to check cards"),
    ("GET", r"/api/work-open", "open work: what is not really done, read only"),
    (
        "POST",
        r"/api/work-open/[^/]+/(?:works|set_aside|reopen|keep_waiting|open)",
        "answer one piece of open work: it works, set it aside, undo that, "
        "keep waiting, or where it is (bookkeeping: nothing runs; starting a "
        "check or sending a note to a session goes through its card)",
    ),
    (
        "POST",
        r"/api/work-open/(?:set_aside|reopen)",
        "set several pieces of open work aside at once, or undo that "
        "(bookkeeping: nothing runs)",
    ),
    ("GET", r"/api/outbox", "what is waiting on you"),
    ("GET", r"/api/mobile-scroll-speed", "the page's scroll speed"),
    ("GET", r"/api/settings", "the page's accent and surface, nothing else"),
    ("GET", r"/api/prefs", "the page's theme and keymap"),
    ("GET", r"/api/notify/ntfy", "the pop-up switch (the phone view applies)"),
    ("GET", r"/api/remote/hello", "the version check"),
    ("WS", r"/api/events", "the event stream the page draws from"),
    (
        "WS",
        r"/api/instances/%s/terminal" % _LOCAL_TITLE,
        "watch one of this computer's sessions: read-only, never woken, "
        "no keyboard, no resize",
    ),
)

#: What an answer-only phone may press on a card, by the card's kind: a set
#: of ops it may make, or None for every op the card offers. A card's steps
#: pass the allow-list above (:data:`CARD_STEP_SCOPE_KEY`), so this is where
#: a kind whose Yes does more than answer is narrowed. A kind not named here
#: is answerable with every op (the asks of an agent and MindFlock's own
#: questions). Every kind of ``core.decision_kinds`` (T-165) is named here;
#: ``tests/unit/test_decision_kinds.py`` pins that.
ANSWER_ONLY_CARD_OPS = {
    # Runs commands the repository wrote on this computer: such a phone may
    # decline them (the decline route takes a card step), never approve them
    # (the approve route is the device owner's, auth.may_configure).
    # Skip this stop (a route parked on it) runs nothing either.
    "setup": frozenset({"no", "open", "skip"}),
    # Raising a budget spends money: such a phone may leave the session
    # stopped, never raise it (Spending is a setting).
    "budget": frozenset({"no", "open"}),
    # Allow this file writes a lasting zone (configuration): No only.
    # Conservative default, pending the owner's answer.
    "scope": frozenset({"no", "open"}),
    # Rebase and push sends work out of this computer: Not now only.
    # Conservative default, pending the owner's answer.
    "branch_moved": frozenset({"no", "open"}),
    # Fixed words to the agent, or off the list.
    "pr_checks": None,
    # Two sessions, one file (core.overlap): either order only writes down
    # who goes first, and later sends the second fixed words to rebase once
    # the first is merged (no command runs, nothing is merged or pushed, the
    # files named are the server's); Leave both takes it off the list.
    "overlap": None,
    # Is this the finish line? (core.projects): agreeing is the person's at
    # their desk (the projects routes refuse such a phone); Let's change it…
    # only takes the card off the list.
    "finish_line": frozenset({"no"}),
    # MindFlock's own helper: restart it or leave it; Allow it and Keep
    # restarting it change its memory allowance, a setting.
    "memory": frozenset({"yes", "no"}),
    # Open work's live check (core.work_open_cards): It works, Set it aside,
    # Keep waiting only write down the person's answer; Something's wrong
    # gives their note to the session, as a Verify card's No does; Try again
    # and Check now start the live check, as a Verify card's Run again does.
    "live_check": None,
    # Where a project runs is a setting: such a phone may only put the
    # question off (Not now writes no setting).
    "project_production": frozenset({"later"}),
}


def answer_only_card_op(kind: str, op: str) -> bool:
    """Whether an answer-only phone may make ``op`` on a card of ``kind``
    (``POST /api/decisions/{id}/{op}``; see :data:`ANSWER_ONLY_CARD_OPS`)."""
    ops = ANSWER_ONLY_CARD_OPS.get(str(kind or ""))
    return ops is None or op in ops


_ALLOWED_RX = [(m, re.compile(p)) for m, p, _why in ANSWER_ONLY_ALLOWED]
_TERMINAL_RX = re.compile(r"/api/instances/%s/terminal" % _LOCAL_TITLE)


def answer_only_allowed(kind: str, method: str, path: str) -> bool:
    """Whether an answer-only phone may make this request: ``kind`` is
    ``"http"`` or ``"websocket"``."""
    if kind == "websocket":
        want = ("WS",)
    else:
        method = (method or "GET").upper()
        want = ("GET",) if method in ("GET", "HEAD") else (method,)
    return any(m in want and rx.fullmatch(path) for m, rx in _ALLOWED_RX)


def watches_terminal(path: str) -> bool:
    """This computer's own session terminal (what an answer-only phone watches)."""
    return bool(_TERMINAL_RX.fullmatch(path or ""))


# --------------------------------------------------------------------------- #
# Every phone: no credential that outlives its sign-out
# --------------------------------------------------------------------------- #
#: ``(full-path pattern, what it hands out)``: refused to every paired phone
#: on every method, also as a device forwarder's inner path.
CREDENTIAL_ROUTES = (
    (r"/api/settings/auth-token", "this computer's access token"),
    (r"/api/settings/sync/export", "the settings export (GitHub, ticket tokens)"),
    (r"/api/fleet/invite", "a code that lets a new computer in"),
    (r"/api/fleet/request", "this computer's join code"),
    (
        r"/api/devices/anywhere/invite",
        "a code for a new computer that hands out the key",
    ),
    (r"/api/peer/invites", "a peer-link pair code and its join URL"),
)
_CREDENTIAL_RX = [re.compile(p) for p, _what in CREDENTIAL_ROUTES]

#: ``/api/devices/<device>/fwd/<path>``: the forwarder's inner path.
_FWD_RX = re.compile(r"/api/devices/[^/]+/fwd(/.*)")


def inner_path(path: str) -> str:
    """The path a device-forwarder request reaches on the target, else
    ``path`` itself."""
    m = _FWD_RX.fullmatch(path or "")
    return m.group(1) if m else (path or "")


def credential_route(path: str) -> bool:
    paths = {path, inner_path(path)}
    return any(rx.fullmatch(p) for rx in _CREDENTIAL_RX for p in paths)


def _mask(value) -> str:
    return _MASK if value else ""


def _ntfy_fields(notes) -> None:
    if isinstance(notes, dict):
        for k in ("ntfy_topic", "ntfy_server"):
            if k in notes:
                notes[k] = _mask(notes[k])


def _view_settings(doc):
    """``/api/settings`` (GET and POST): the ntfy topic (the credential on a
    public server) and server (it can carry typed userinfo) masked."""
    if isinstance(doc, dict) and isinstance(doc.get("settings"), dict):
        _ntfy_fields(doc["settings"].get("notifications"))
    return doc


_SCHEMA_SECRET_IDS = ("notifications.ntfy_topic", "notifications.ntfy_server")


def _view_schema(doc):
    """``/api/settings/schema``: the same two values masked in its rows."""
    rows = doc.get("settings") if isinstance(doc, dict) else None
    for row in rows if isinstance(rows, list) else ():
        if isinstance(row, dict) and row.get("id") in _SCHEMA_SECRET_IDS:
            row["value"] = _mask(row.get("value"))
    return doc


def _view_ntfy(doc):
    """``/api/notify/ntfy`` (GET and POST): the switches, never the topic,
    its subscribe URL or QR; the server without userinfo."""
    if isinstance(doc, dict):
        for k in ("topic", "subscribe_url", "qr_svg", "suggested_topic"):
            if k in doc:
                doc[k] = None
        if isinstance(doc.get("server"), str):
            doc["server"] = doc["server"].split("://", 1)[-1].rsplit("@", 1)[-1]
    return doc


def _view_fleet(doc):
    """``/api/fleet``: the joins waiting for approval stay (the phone approves
    them, comparing their codes); no invite codes, no join code of its own."""
    if isinstance(doc, dict):
        if "invites" in doc:
            doc["invites"] = []
        if isinstance(doc.get("join"), dict) and "code" in doc["join"]:
            doc["join"]["code"] = ""
    return doc


#: A stop's detail keys that hold its hook token or a URL with it.
_HOOK_DETAIL_KEYS = ("token", "url", "full_url", "done_url")


#: A stop's options that hold a credential: a someone stop's ``webhook`` (a
#: Slack incoming webhook URL is one) and a call stop's ``headers`` (an
#: ``Authorization`` line). A phone sees the mask; a save keeps the stored
#: value (``routes/flights._phone_safe_steps``).
SECRET_STEP_CONFIG = ("webhook", "headers")


def _view_flights(doc):
    """``/api/flights…`` (every method): no hook, listen or someone-stop
    token or URL in a stop's detail, no trigger token in a plan, and a
    stop's secret options (:data:`SECRET_STEP_CONFIG`) as the mask, anywhere
    in the answer."""

    def walk(node):
        if isinstance(node, list):
            for x in node:
                walk(x)
            return
        if not isinstance(node, dict):
            return
        states = node.get("step_states")
        if isinstance(states, dict):
            for ss in states.values():
                det = ss.get("detail") if isinstance(ss, dict) else None
                if isinstance(det, dict):
                    for k in _HOOK_DETAIL_KEYS:
                        det.pop(k, None)
        trig = node.get("trigger")
        if isinstance(trig, dict):
            trig.pop("token", None)
        cfg = node.get("config")
        if isinstance(cfg, dict):
            for key in SECRET_STEP_CONFIG:
                if cfg.get(key):
                    cfg[key] = _MASK
        for v in node.values():
            walk(v)

    walk(doc)
    return doc


#: ``(full-path pattern, view)``: every JSON answer of these routes to a phone
#: (whatever the method, also as a forwarder's inner path) goes through its
#: view. Guest links and shared files are filtered in their own handlers
#: (``routes/guests.py``, ``routes/hub.py``) with the same test.
PHONE_VIEWS = (
    (re.compile(r"/api/settings"), _view_settings),
    (re.compile(r"/api/settings/schema"), _view_schema),
    (re.compile(r"/api/notify/ntfy"), _view_ntfy),
    (re.compile(r"/api/fleet"), _view_fleet),
    (re.compile(r"/api/flights(?:/.*)?"), _view_flights),
)


def _view_settings_answer_only(doc):
    """``GET /api/settings`` for an answer-only phone: only what the phone
    page reads (``mobile.js`` ``syncAppearance``: ``settings.ui.accent`` and
    ``settings.ui.surface``), not the whole document."""
    ui = ((doc or {}).get("settings") or {}).get("ui") or {}
    return {
        "settings": {
            "ui": {
                k: ui[k]
                for k in ANSWER_ONLY_SETTINGS_FIELDS
                if isinstance(ui.get(k), str)
            }
        }
    }


#: The ``settings.ui`` fields an answer-only phone is sent (what the phone
#: page reads to draw itself).
ANSWER_ONLY_SETTINGS_FIELDS = ("accent", "surface")


def view_for(path: str, answer_only: bool = False) -> Optional[Callable]:
    """The phone view for ``path`` (or its forwarder inner path), or None.
    ``answer_only``: the narrower view of ``/api/settings``."""
    if answer_only and path == "/api/settings":
        return _view_settings_answer_only
    for p in (path, inner_path(path)):
        for rx, view in PHONE_VIEWS:
            if rx.fullmatch(p or ""):
                return view
    return None


async def _viewed(app, view, scope, receive, send) -> None:
    """Run the request with its JSON answer put through ``view``. The inner
    GZip layer is told the phone takes no compression (so the body is
    readable here); a body that says JSON but does not parse is not sent."""
    headers = [
        (k, v)
        for k, v in (scope.get("headers") or [])
        if k.lower() != b"accept-encoding"
    ]
    scope = dict(scope, headers=headers)
    start: dict = {}
    chunks: list = []

    async def capture(message) -> None:
        kind = message.get("type")
        if kind == "http.response.start":
            start.update(message)
            return
        if kind != "http.response.body":
            await send(message)
            return
        chunks.append(message.get("body") or b"")
        if message.get("more_body"):
            return
        body = b"".join(chunks)
        hdrs = list(start.get("headers") or [])
        ctype = b""
        for k, v in hdrs:
            if k.lower() == b"content-type":
                ctype = v.lower()
        status = start.get("status", 200)
        if b"json" in ctype and body:
            try:
                body = json.dumps(view(json.loads(body))).encode("utf-8")
            except (ValueError, TypeError):
                body, status = b'{"error": "unreadable answer"}', 502
        hdrs = [(k, v) for k, v in hdrs if k.lower() != b"content-length"]
        if scope.get("method") != "HEAD":
            # A HEAD answer has no body to measure: the GET's length is not
            # the viewed one, so it goes without the header.
            hdrs.append((b"content-length", str(len(body)).encode()))
        await send(dict(start, status=status, headers=hdrs))
        await send({"type": "http.response.body", "body": body})

    await app(scope, receive, capture)


# --------------------------------------------------------------------------- #
# The verdict
# --------------------------------------------------------------------------- #
def phone_verdict(scope, answer_only: bool) -> str:
    """What the gate refuses a paired phone: ``""`` (let it by), or the words
    of the refusal."""
    path = scope.get("path", "")
    if credential_route(path):
        return CREDENTIAL_REFUSAL
    if answer_only and scope.get(CARD_STEP_SCOPE_KEY) is not True:
        if not answer_only_allowed(scope.get("type"), scope.get("method"), path):
            return ANSWER_ONLY_REFUSAL
    return ""


# --------------------------------------------------------------------------- #
# Sockets
# --------------------------------------------------------------------------- #
#: How often an open phone socket re-reads the phone store even when this
#: process saw no change (another process may have written it), and how
#: often an idle one is checked without waiting for a frame.
_SOCKET_RECHECK_S = 2.0

#: The phone's typing switch changed while it held a terminal: the socket
#: closes with this code and the page reconnects in the new mode (watching or
#: typing).
SWITCH_CHANGED_CLOSE = 4012


class PhoneSocketGuard:
    """Wraps a phone's websocket so the phone's CURRENT record decides every
    frame, both ways, and a watcher (:meth:`watch`) closes an idle socket
    within :data:`_SOCKET_RECHECK_S`:

    * signed out → closed (4401, "This iPhone was signed out");
    * phone sign-ins or the sign-in gate turned off (``pairing_live``) →
      closed (4401, "Phone sign-ins are off on this computer");
    * its typing switch changed on a terminal → closed
      (:data:`SWITCH_CHANGED_CLOSE`): the page reconnects, watching or typing;
    * switched to answer only on any other socket it may not hold → 4403;
    * while it watches a terminal, every frame it sends is dropped (keys,
      pastes and resizes alike: a watcher never sizes the shared window).
    """

    def __init__(self, phone: dict, path: str, receive, send) -> None:
        self.pid = str(phone.get("id") or "")
        self.word = _ma._word_for(phone)
        self.path = path
        self.terminal = watches_terminal(path)
        self.watching = phone.get("can_type") is False
        self._receive = receive
        self._send = send
        self._send_lock = None  # made on first use (needs the running loop)
        self.rev = _ma.revision()
        self.at = time.monotonic()
        self.phone: Optional[dict] = dict(phone)
        self.cut = 0
        self.off = False
        self.closed = False

    def _current(self, force: bool = False) -> Optional[dict]:
        if self.cut:
            return None
        rev = _ma.revision()
        now = time.monotonic()
        if force or rev != self.rev or now - self.at >= _SOCKET_RECHECK_S:
            self.phone = _ma.phone_by_id(self.pid)
            self.rev = _ma.revision()
            self.at = now
            if self.phone is not None and not _ma.pairing_live():
                self.phone, self.off = None, True
        return self.phone

    def verdict(self, force: bool = False) -> str:
        """``"ok"``, ``"drop"`` (a watcher's frame) or ``"cut"``."""
        rec = self._current(force)
        if rec is None:
            self.cut = self.cut or 4401
            return "cut"
        answer_only = rec.get("can_type") is False
        if self.terminal:
            if answer_only != self.watching:
                self.cut = SWITCH_CHANGED_CLOSE
                return "cut"
            return "drop" if self.watching else "ok"
        if answer_only and not answer_only_allowed("websocket", "", self.path):
            self.cut = 4403
            return "cut"
        return "ok"

    def _reason(self) -> str:
        from backend.web.core import mobile_pair as _mp

        if self.cut == 4403:
            return ANSWER_ONLY_REFUSAL
        if self.cut == SWITCH_CHANGED_CLOSE:
            return "This phone's typing switch changed. Reconnecting."
        if self.off:
            return "Phone sign-ins are off on this computer"
        return _mp.signed_out_line(self.word)

    async def _lock(self):
        import asyncio

        if self._send_lock is None:
            self._send_lock = asyncio.Lock()
        return self._send_lock

    async def _close(self) -> None:
        if self.closed:
            return
        self.closed = True
        lock = await self._lock()
        async with lock:
            try:
                await self._send(
                    {
                        "type": "websocket.close",
                        "code": self.cut or 4401,
                        "reason": self._reason(),
                    }
                )
            except Exception:  # noqa: BLE001 — already gone
                pass

    async def _cut(self) -> None:
        from starlette.websockets import WebSocketDisconnect

        await self._close()
        raise WebSocketDisconnect(self.cut or 4401)

    async def receive(self):
        while True:
            if self.verdict() == "cut":
                await self._cut()
            msg = await self._receive()
            if msg.get("type") == "websocket.disconnect":
                self.closed = True
                return msg
            if msg.get("type") != "websocket.receive":
                return msg
            v = self.verdict()
            if v == "cut":
                await self._cut()
            if v == "drop":
                continue  # a watcher's keystroke, paste or resize
            return msg

    async def send(self, message) -> None:
        kind = message.get("type")
        if kind == "websocket.close":
            if self.closed:
                return
            self.closed = True
        elif kind != "websocket.accept" and self.verdict() == "cut":
            await self._cut()
        lock = await self._lock()
        async with lock:
            await self._send(message)

    async def watch(self) -> None:
        """Run beside the app: close the socket within a recheck interval of
        the phone losing it, even when no frame moves (an idle terminal, a
        quiet event stream). The app's next receive then sees the close."""
        import asyncio

        while not self.closed:
            await asyncio.sleep(_SOCKET_RECHECK_S)
            if self.closed:
                return
            if self.verdict(force=True) == "cut":
                await self._close()
                return


# --------------------------------------------------------------------------- #
# The gate's phone branch
# --------------------------------------------------------------------------- #
async def serve_phone(app, phone: dict, scope, receive, send) -> None:
    """The request comes from paired phone ``phone`` (its public record).
    Notes who it is on the scope, refuses what this phone may not reach
    (:func:`phone_verdict`), puts the answers of :data:`PHONE_VIEWS` through
    their view, and guards a socket for the life of the connection."""
    import asyncio

    from starlette.websockets import WebSocketDisconnect

    from backend.web.core import auth as _a

    state = scope.setdefault("state", {})
    answer_only = phone.get("can_type") is False
    if isinstance(state, dict):
        state["phone"] = phone.get("id")
        state["phone_answer_only"] = answer_only
    refusal = phone_verdict(scope, answer_only)
    if refusal:
        await _a._deny(
            scope,
            receive,
            send,
            status=403,
            message=refusal,
            ws_code=_a._WS_CLOSE_FORBIDDEN,
        )
        return
    if scope.get("type") != "websocket":
        view = view_for(scope.get("path", ""), answer_only)
        if view is None:
            await app(scope, receive, send)
        else:
            await _viewed(app, view, scope, receive, send)
        return
    guard = PhoneSocketGuard(phone, scope.get("path", ""), receive, send)
    watcher = asyncio.ensure_future(guard.watch())
    try:
        await app(scope, guard.receive, guard.send)
    except WebSocketDisconnect:
        if not guard.cut:  # ours: the socket is closed already
            raise
    finally:
        guard.closed = True
        watcher.cancel()


# --------------------------------------------------------------------------- #
# The watch-only terminal (server.terminal_ws)
# --------------------------------------------------------------------------- #
def watch_only(ws) -> bool:
    """Whether this websocket is an answer-only phone's: it watches a
    session's terminal and never wakes, relaunches, drives or sizes it."""
    return is_answer_only(getattr(ws, "scope", ws))


#: Why a watch-only terminal did not attach.
NOT_RUNNING_LINE = (
    "This session isn't running. Start it from your computer, or from a phone "
    "that may type."
)


def watch_terminal_name(title: str):
    """The tmux session a watch-only terminal may attach to: the session's own,
    only while it is already running (never woken, never relaunched, never one
    being closed). → ``(name, None)`` or ``(None, why)``. Blocking."""
    from backend.session import tmux
    from backend.web.core import session_teardown as _teardown

    name = tmux.to_mindflock_tmux_name(title)
    if _teardown.is_ending(name):
        return None, NOT_RUNNING_LINE
    live = _ma._server()._live_session_name(name)
    if live is None:
        return None, NOT_RUNNING_LINE
    return live, None
