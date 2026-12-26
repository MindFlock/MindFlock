"""A session followed on the phone as a Live Activity (T-153; relay/CONTRACT.md §4.4).

``POST /api/mobile/follow`` ``{session, on}`` (routes/phone_app.py) lands in
:func:`follow`. ``on: true`` starts a Live Activity on that phone through the
relay and answers ``{"ok": true, "activity_id": "<32 hex>"}``; ``on: false``
ends it. While it lives, :class:`Follows` sends an update when what the
activity shows really changes, at most one every :data:`UPDATE_EVERY`
seconds per activity, and ends it when the session closes.

What it shows (sealed for the phone, CONTRACT §3.2 and §3.3; the relay sees
only the activity id, the event and a padded blob):

* attributes (once, at the start): ``{aid, session, computer}``;
* each state: ``{aid, event, seq, state: {session, state, word, line}}`` —
  the sidebar row's own state id and word (``backend.words.row_status``: the
  status icon's state, "Agent closed"…), and line 2 of the row while the
  session waits on you (the card's short line), else ``""``. Nothing more
  than the row shows.

What is kept, per phone, in its push record (core.push_pairs): ``follows``
(activity id → the session and a digest of the state last sent) and
``activities`` (activity id → the last ``seq``, written **before** the call,
so a restart never reuses a number). A phone signed out loses its record and
with it its follows; a phone that drops its keys (``push/none``) loses them
too (``drop_keys``). A restart keeps both: updates go on where they were.

The relay's answers (§4.4 and the answer table): ``404 no_activity`` and
``409 no_start_address`` / ``too_many_activities`` end the follow here (do
not start one by push; stop updating); a ``429`` pauses the pairing as any
call does; a call that got no answer is tried again at the next look.

Nothing runs at import; :meth:`Follows.watch` subscribes to the event bus
and the notify_app addon calls it from the server's lifespan.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from backend.web.core import push_e2e, push_pairs, push_sender

__all__ = [
    "Follows",
    "MAX_FOLLOWS",
    "UPDATE_EVERY",
    "follow",
    "follows",
    "set_follows",
    "shown_state",
]

#: Sessions one phone follows at most (the relay holds 8 per registration).
MAX_FOLLOWS = push_pairs.MAX_FOLLOWS
#: At most one update per activity this often (seconds).
UPDATE_EVERY = 15.0
#: How long the follow call waits for the relay's answer to the start.
START_WAIT = 3 * push_sender.TIMEOUT_S
#: The longest session name and line a state carries.
NAME_MAX = 80
LINE_MAX = 120

#: What the follow call answers, per outcome: (status, code, words).
NOT_FOUND = (404, "not_found", "There is no session with that name.")
TOO_MANY = (
    409,
    "too_many",
    "This phone already follows %d sessions. Stop following one first." % MAX_FOLLOWS,
)
NO_PUSH = (
    409,
    "no_push",
    "This phone was paired without notifications, so it cannot follow a session.",
)
PUSH_OFF = (
    409,
    "push_off",
    "Notifications to the MindFlock app are off on this computer.",
)
NO_START = (
    409,
    "no_start_address",
    "The phone has not given an address to start a Live Activity yet. Open "
    "the MindFlock app on it once.",
)
RELAY = (502, "relay", "The push relay could not start the Live Activity.")
BUSY = (503, "busy", "This computer could not read its phone list just now. Try again.")
BUSY_RETRY = 5


def _cut(text: Any, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def shown_state(title: str, row: Optional[dict]) -> Dict[str, str]:
    """What the activity shows for session ``title`` (``row``: its sidebar
    row, None once it closed)."""
    if row is None:
        return {
            "session": _cut(title, NAME_MAX),
            "state": "closed",
            "word": "Closed",
            "line": "",
        }
    from backend import words as _words

    st = _words.row_status(row)
    try:
        word = _words.state_word(st["state"])
    except Exception:  # noqa: BLE001 - a state the table does not name
        word = str(st["state"])
    return {
        "session": _cut(title, NAME_MAX),
        "state": str(st["state"]),
        "word": _cut(word, 40),
        "line": _cut(st.get("line") or "", LINE_MAX),
    }


def _digest(state: Dict[str, str]) -> str:
    raw = json.dumps(state, sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _seal(
    keys: push_e2e.PushKeys,
    event: str,
    aid: str,
    seq: int,
    state: Dict[str, str],
    attributes: Optional[Dict[str, str]],
    now: float,
) -> Dict[str, Any]:
    """The ``/v1/activity/send`` body (§4.4): the state sealed for ``aid``,
    and at the start the attributes; shortened until it fits."""
    last: Optional[Exception] = None
    for limit in (None, 60, 20):
        st = dict(state)
        attrs = dict(attributes or {})
        if limit is not None:
            st = {k: _cut(v, limit) for k, v in st.items()}
            attrs = {k: _cut(v, limit) for k, v in attrs.items()}
        msg = push_e2e.new_message(
            {"aid": aid, "event": event, "seq": seq, "state": st},
            ttl=push_e2e.ACTIVITY_TTL,
            now=now,
        )
        body: Dict[str, Any] = {"event": event}
        try:
            body["c"] = push_e2e.seal(
                keys,
                push_e2e.aad_activity_state(aid),
                msg,
                push_e2e.ACTIVITY_SIZES,
            )
            if event == "start":
                a = push_e2e.new_message(
                    {"aid": aid, **attrs}, ttl=push_e2e.ACTIVITY_TTL, now=now
                )
                body["a"] = push_e2e.seal(
                    keys,
                    push_e2e.AAD_ACTIVITY_ATTRIBUTES,
                    a,
                    push_e2e.ACTIVITY_SIZES,
                )
            else:
                body["activity_id"] = aid
            return body
        except push_e2e.E2EError as err:
            last = err
    raise push_e2e.E2EError("live activity too large") from last


def _rows() -> List[dict]:
    from backend.web.core import events as _events

    return [r for r in _events.sessions_snapshot() if isinstance(r, dict)]


def _live() -> Optional[set]:
    """The titles the engine holds now, or None when no server runs here. A
    session there whose row is not published yet (a rename under way: the
    stores move before the rows) is not closed."""
    import sys

    srv = sys.modules.get("backend.web.server")
    eng = getattr(srv, "ENGINE", None) if srv is not None else None
    if eng is None:
        return None
    try:
        return set(list(eng.instances.keys()))
    except Exception:  # noqa: BLE001
        return None


def _resolve(title: str) -> str:
    """The session an old title names now (core.rename), else ``title``."""
    try:
        from backend.web.core import rename as _rename

        return _rename.resolve(title)
    except Exception:  # noqa: BLE001
        return title


def _computer() -> str:
    try:
        from backend.web.core import mobile_pair as _mobile_pair

        return _mobile_pair._computer_name()
    except Exception:  # noqa: BLE001
        return "your computer"


class Follows:
    """The follows of every phone. ``sender``: the push sender (its lanes,
    its switch, its relay calls). ``rows``: the live session rows.
    ``live``: the titles the engine holds (None: not known). ``resolve``:
    the session an old title names now. ``clock``: wall clock (``iat``);
    ``monotonic``: the update spacing.

    A follow survives a rename: core.rename's registry moves it
    (:func:`push_pairs.rename_session`), and a look that finds its title
    gone first asks :func:`core.rename.resolve` and the engine, so a rename
    under way (or an entry that failed) never ends it."""

    def __init__(
        self,
        sender: Optional[push_sender.Sender] = None,
        *,
        rows: Callable[[], List[dict]] = _rows,
        computer: Callable[[], str] = _computer,
        monotonic: Callable[[], float] = time.monotonic,
        live: Callable[[], Optional[set]] = _live,
        resolve: Callable[[str], str] = _resolve,
    ) -> None:
        self._sender = sender
        self._rows = rows
        self._live = live
        self._resolve = resolve
        self._computer = computer
        self._mono = monotonic
        self._lock = threading.Lock()
        #: activity id -> when its last state went (monotonic).
        self._sent_at: Dict[str, float] = {}
        #: activity ids with a call in flight or waiting on their lane.
        self._busy: set = set()
        self._timer: Optional[threading.Timer] = None
        self._unsub: Optional[Callable[[], None]] = None

    @property
    def sender(self) -> push_sender.Sender:
        return self._sender or push_sender.sender()

    # -- the follow call --------------------------------------------------------------

    def follow(
        self, phone_id: str, session: str, on: bool
    ) -> Tuple[int, Dict[str, Any], Optional[int]]:
        """``POST /api/mobile/follow`` → ``(status, body, retry_after)``."""
        pid = str(phone_id)
        title = str(session or "")
        try:
            rec = push_pairs.read(pid)
        except OSError:
            return self._try_later()
        rows = {str(r.get("title") or ""): r for r in self._rows()}
        if title not in rows:
            title = self._resolve(title)  # a title from before a rename
        if not on:
            if rec is not None:
                for aid, f in list(rec.follows.items()):
                    if f.get("session") in (title, str(session or "")):
                        self._end(pid, rec.sender_token, aid, f.get("session"))
            return 200, {"ok": True}, None
        if title not in rows:
            return self._refusal(NOT_FOUND)
        if rec is None or not rec.push:
            return self._refusal(NO_PUSH)
        if not self.sender.is_on():
            return self._refusal(PUSH_OFF)
        for aid, f in rec.follows.items():
            if f.get("session") == title:
                return 200, {"ok": True, "activity_id": aid}, None
        if len(rec.follows) >= MAX_FOLLOWS:
            return self._refusal(TOO_MANY)
        aid = push_e2e.new_activity_id()
        state = shown_state(title, rows[title])
        token = rec.sender_token
        claimed = [False]

        def claim(r):
            if r.push and r.sender_token == token and len(r.follows) < MAX_FOLLOWS:
                r.follows[aid] = {"session": title, "shown": _digest(state)}
                r.activities[aid] = 0
                claimed[0] = True

        try:
            push_pairs.update(pid, claim)
        except OSError:
            return self._try_later()
        if not claimed[0]:
            return self._refusal(TOO_MANY)
        attrs = {
            "session": _cut(title, NAME_MAX),
            "computer": _cut(self._computer(), 40),
        }
        done: concurrent.futures.Future = concurrent.futures.Future()

        def job():
            try:
                done.set_result(self._send(pid, token, "start", aid, 0, state, attrs))
            except Exception as err:  # noqa: BLE001
                done.set_exception(err)

        a = None
        if self.sender.submit(pid, job):
            try:
                a = done.result(START_WAIT)
            except Exception:  # noqa: BLE001 - no answer in time
                a = None
        if a is not None and a.result is push_sender.Result.SENT:
            with self._lock:
                self._sent_at[aid] = self._mono()
            return 200, {"ok": True, "activity_id": aid}, None
        self._forget(pid, aid)
        if a is None or a.result is push_sender.Result.FAILED:
            return self._refusal(RELAY)
        if a.result is push_sender.Result.OFF:
            return self._refusal(PUSH_OFF)
        if a.result is push_sender.Result.RATE_LIMITED:
            status, body, _ = self._refusal(RELAY)
            return 429, dict(body, code="rate_limited"), a.retry_after
        if a.code == "too_many_activities":
            return self._refusal(TOO_MANY)
        if a.code == "no_start_address":
            return self._refusal(NO_START)
        if a.result is push_sender.Result.NO_PUSH:
            return self._refusal(NO_PUSH)
        return self._refusal(RELAY)

    @staticmethod
    def _try_later() -> Tuple[int, Dict[str, Any], Optional[int]]:
        status, body, _ = Follows._refusal(BUSY)
        return status, body, BUSY_RETRY

    @staticmethod
    def _refusal(what) -> Tuple[int, Dict[str, Any], None]:
        status, code, words = what
        return status, {"error": words, "code": code}, None

    # -- updates -----------------------------------------------------------------------

    def look(self) -> int:
        """Send what is due: an update where the shown state changed and the
        last one went :data:`UPDATE_EVERY` ago, an end where the session
        closed. Never blocks (the calls go on the phones' lanes). Returns
        how many calls were handed over. Costs a store read when nobody
        follows anything."""
        recs = {p: r for p, r in push_pairs.all().items() if r.push and r.follows}
        if not recs or not self.sender.is_on():
            return 0
        rows = {str(r.get("title") or ""): r for r in self._rows()}
        now = self._mono()
        n = 0
        wait: Optional[float] = None
        live: List[Optional[set]] = []  # read once, when first needed
        for pid, rec in recs.items():
            for aid, f in list(rec.follows.items()):
                title = f.get("session") or ""
                with self._lock:
                    if aid in self._busy:
                        continue
                if title not in rows:
                    if not rows:
                        continue  # no rows yet (just started): nothing is known
                    new = self._resolve(title)
                    if new != title and new in rows:
                        self._moved(title, new)  # renamed: it follows the new
                        title = new
                    else:
                        if not live:
                            live.append(self._live())
                        if live[0] is not None and title in live[0]:
                            continue  # its row is not published yet
                        n += self._end(pid, rec.sender_token, aid, title)
                        continue
                state = shown_state(title, rows[title])
                digest = _digest(state)
                if digest == f.get("shown"):
                    continue
                with self._lock:
                    last = self._sent_at.get(aid)
                if last is not None and now - last < UPDATE_EVERY:
                    left = UPDATE_EVERY - (now - last)
                    wait = left if wait is None else min(wait, left)
                    continue
                n += self._update(pid, rec.sender_token, aid, title, state, digest)
        if wait is not None:
            self._arm(wait)
        return n

    @staticmethod
    def _moved(old: str, new: str) -> None:
        try:
            push_pairs.rename_session(old, new)
        except OSError as err:  # the next look moves it again
            push_sender._log(
                "follow: a renamed session not saved (%s)", type(err).__name__
            )

    def session_closed(self, title: str) -> int:
        """End every follow of ``title`` (the session was deleted)."""
        n = 0
        for pid, rec in push_pairs.all().items():
            for aid, f in list(rec.follows.items()):
                if rec.push and f.get("session") == title:
                    n += self._end(pid, rec.sender_token, aid, title)
        return n

    def _next_seq(self, pid: str, token: str, aid: str) -> Optional[int]:
        """One more than the last ``seq`` of ``aid``, saved before use."""
        got: List[int] = []

        def fn(r):
            if r.push and r.sender_token == token and aid in r.follows:
                seq = r.activities.get(aid, 0) + 1
                r.activities[aid] = seq
                got.append(seq)

        push_pairs.update(pid, fn)
        return got[0] if got else None

    def _update(self, pid, token, aid, title, state, digest) -> int:
        def job():
            try:
                seq = self._next_seq(pid, token, aid)
                if seq is None:
                    return
                a = self._send(pid, token, "update", aid, seq, state, None)
                self._after(pid, token, aid, a, digest)
            finally:
                with self._lock:
                    self._busy.discard(aid)

        return self._hand(pid, aid, job)

    def _end(self, pid, token, aid, title) -> int:
        """End ``aid``: the follow is forgotten now (so nothing updates it
        again) and its last ``seq`` claimed; the end goes on the phone's
        lane, after any update already on it."""
        rows = {str(r.get("title") or ""): r for r in self._rows()}
        # Unfollowed: the last state as it is; closed: "Closed".
        state = shown_state(title, rows.get(title))
        got: List[int] = []

        def fn(r):
            if aid in r.follows:
                r.follows.pop(aid, None)
                seq = r.activities.pop(aid, 0) + 1
                if r.push and r.sender_token == token:
                    got.append(seq)

        try:
            push_pairs.update(pid, fn)
        except OSError:
            return 0
        with self._lock:
            self._sent_at.pop(aid, None)
        if not got:
            return 0
        seq = got[0]
        return int(
            self.sender.submit(
                pid, lambda: self._send(pid, token, "end", aid, seq, state, None)
            )
        )

    def _hand(self, pid: str, aid: str, job: Callable[[], None]) -> int:
        with self._lock:
            if aid in self._busy:
                return 0
            self._busy.add(aid)
        if self.sender.submit(pid, job):
            return 1
        with self._lock:
            self._busy.discard(aid)
        return 0

    def _send(self, pid, token, event, aid, seq, state, attrs) -> push_sender.Answer:
        def seal(rec):
            return _seal(rec.keys(), event, aid, seq, state, attrs, self.sender.clock())

        return self.sender.activity_now(pid, token, seal)

    def _after(self, pid, token, aid, a: push_sender.Answer, digest: str) -> None:
        R = push_sender.Result
        if a.result is R.SENT:
            with self._lock:
                self._sent_at[aid] = self._mono()

            def fn(r):
                if r.sender_token == token and aid in r.follows:
                    r.follows[aid]["shown"] = digest

            try:
                push_pairs.update(pid, fn)
            except OSError as err:  # shown again later: one extra update at most
                push_sender._log(
                    "follow: phone %s state not saved (%s)", pid, type(err).__name__
                )
        elif a.result in (R.NO_ACTIVITY, R.NO_LIVE_ACTIVITY, R.INVALID):
            self._forget(pid, aid)  # stop updating this Live Activity

    def _forget(self, pid: str, aid: str) -> None:
        def fn(r):
            r.follows.pop(aid, None)
            r.activities.pop(aid, None)

        try:
            push_pairs.update(pid, fn)
        except OSError:
            pass
        with self._lock:
            self._sent_at.pop(aid, None)

    # -- the timer and the bus ---------------------------------------------------------

    def _arm(self, seconds: float) -> None:
        with self._lock:
            if self._timer is not None:
                return
            t = threading.Timer(max(0.05, seconds), self._fire)
            t.daemon = True
            self._timer = t
        t.start()

    def _fire(self) -> None:
        with self._lock:
            self._timer = None
        try:
            self.look()
        except Exception:  # noqa: BLE001 - a timer never raises
            pass

    def on_event(self, envelope: dict) -> None:
        """A bus event: a session closed ends its follows; any change to a
        session looks again (on a lane, never on the emitting thread)."""
        try:
            event = str(envelope.get("event") or "")
            if not event.startswith("session."):
                return
            if not any(r.follows for r in push_pairs.all().values()):
                return
            if event == "session.deleted":
                self.session_closed(str(envelope.get("session") or ""))
                return
            self.sender.submit("~follow", self.look)
        except Exception:  # noqa: BLE001 - a subscriber never breaks an emit
            pass

    def watch(self) -> None:
        from backend.web.core import events as _events

        with self._lock:
            if self._unsub is not None:
                return
            self._unsub = _events.BUS.subscribe(self.on_event)

    def unwatch(self) -> None:
        with self._lock:
            unsub, self._unsub = self._unsub, None
            t, self._timer = self._timer, None
        if callable(unsub):
            unsub()
        if t is not None:
            t.cancel()


_FOLLOWS: List[Optional[Follows]] = [None]
_FOLLOWS_LOCK = threading.Lock()


def follows() -> Follows:
    """The process's follows (made on first use; nothing at import)."""
    with _FOLLOWS_LOCK:
        if _FOLLOWS[0] is None:
            _FOLLOWS[0] = Follows()
        return _FOLLOWS[0]


def set_follows(new: Optional[Follows]) -> Optional[Follows]:
    """Swap the process's follows (tests). Returns the old one."""
    with _FOLLOWS_LOCK:
        old, _FOLLOWS[0] = _FOLLOWS[0], new
        return old


def follow(phone_id: str, session: str, on: bool):
    """``POST /api/mobile/follow``: see :meth:`Follows.follow`."""
    return follows().follow(phone_id, session, on)
