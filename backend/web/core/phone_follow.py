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
ELSEWHERE = (409, "elsewhere", push_sender.ELSEWHERE)
#: An end is tried at most this many times; the waits between tries.
END_TRIES = 3
END_SPACING = (30.0, 120.0)
#: How often the follows are looked at while anything is followed.
FOLLOW_EVERY = 30.0
#: A ``404 no_activity`` this soon after the start is the phone not having
#: sent the activity's address yet: tried again, not the end of it.
START_GRACE = 120.0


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


def _published() -> bool:
    from backend.web.core import decisions as _decisions

    return _decisions.rows_published()


def _started(f: Dict[str, str]) -> float:
    """When a follow's activity started (wall clock; 0: not known)."""
    try:
        return float(f.get("at") or 0)
    except ValueError:
        return 0.0


def _expired(f: Dict[str, str], wall: float) -> bool:
    """The activity is over on the phone: Live Activities last
    :data:`push_e2e.ACTIVITY_TTL` from their start."""
    return wall - _started(f) >= push_e2e.ACTIVITY_TTL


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
    ``published``: whether those rows are known (core.decisions
    ``rows_published``: the server's first tick ran); before that a missing
    row says nothing. ``live``: the titles the engine holds (None: not
    known). ``resolve``: the session an old title names now. ``clock``: wall
    clock (``iat``); ``monotonic``: the update spacing.

    A follow survives a rename: core.rename's registry moves it
    (:func:`push_pairs.rename_session`), and a look that finds its title
    gone first asks :func:`core.rename.resolve` and the engine, so a rename
    under way (or an entry that failed) never ends it."""

    def __init__(
        self,
        sender: Optional[push_sender.Sender] = None,
        *,
        rows: Callable[[], List[dict]] = _rows,
        published: Callable[[], bool] = _published,
        computer: Callable[[], str] = _computer,
        monotonic: Callable[[], float] = time.monotonic,
        live: Callable[[], Optional[set]] = _live,
        resolve: Callable[[str], str] = _resolve,
    ) -> None:
        self._sender = sender
        self._rows = rows
        self._published = published
        self._live = live
        self._resolve = resolve
        self._computer = computer
        self._mono = monotonic
        self._lock = threading.Lock()
        #: activity id -> when its last call was tried (monotonic): updates
        #: and ends are spaced by tries, not successes.
        self._sent_at: Dict[str, float] = {}
        #: activity ids with a call in flight or waiting on their lane.
        self._busy: set = set()
        #: activity ids whose start is not answered yet: nothing updates them.
        self._starting: set = set()
        #: whether any phone follows anything (None: not known yet).
        self._any: Optional[bool] = None
        #: titles a session.deleted event named, for the next look.
        self._closed: set = set()
        self._queued = False
        self._last_look = 0.0
        self._wake_at = float("inf")
        self._timer: Optional[threading.Thread] = None
        self._stop = threading.Event()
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
                        self._end(pid, rec.sender_token, aid)
            return 200, {"ok": True}, None
        if title not in rows:
            return self._refusal(NOT_FOUND)
        if rec is None or not rec.push:
            return self._refusal(NO_PUSH)
        if not self.sender.is_on():
            return self._refusal(ELSEWHERE if self.sender.switch_now() else PUSH_OFF)
        wall = self.sender.clock()
        for aid, f in rec.follows.items():
            if f.get("session") == title and "end" not in f:
                if not _expired(f, wall):
                    return 200, {"ok": True, "activity_id": aid}, None
                self._forget(pid, aid)  # over on the phone: its place is free
        if sum(1 for f in rec.follows.values() if not _expired(f, wall)) >= MAX_FOLLOWS:
            return self._refusal(TOO_MANY)
        aid = push_e2e.new_activity_id()
        state = shown_state(title, rows[title])
        token = rec.sender_token
        claimed = [False]

        def claim(r):
            if not (r.push and r.sender_token == token):
                return
            for a in [a for a, f in r.follows.items() if _expired(f, wall)]:
                r.follows.pop(a, None)
                r.activities.pop(a, None)
            if len(r.follows) < MAX_FOLLOWS:
                r.follows[aid] = {
                    "session": title,
                    "shown": _digest(state),
                    "at": str(int(wall)),
                }
                r.activities[aid] = 0
                claimed[0] = True

        with self._lock:
            self._starting.add(aid)
        try:
            try:
                push_pairs.update(pid, claim)
            except OSError:
                return self._try_later()
            if not claimed[0]:
                return self._refusal(TOO_MANY)
            with self._lock:
                self._any = True
            return self._start(pid, token, aid, title, state)
        finally:
            with self._lock:
                self._starting.discard(aid)

    def _start(self, pid, token, aid, title, state):
        """Send the start on the phone's lane and wait for its answer. A
        start that never left (the lane stayed busy :data:`START_WAIT`) is
        called off before it can go; one that left and got no answer may
        have started an activity, so it is ended (spaced tries), never left
        for nobody to update or end."""
        attrs = {
            "session": _cut(title, NAME_MAX),
            "computer": _cut(self._computer(), 40),
        }
        done: concurrent.futures.Future = concurrent.futures.Future()
        gate = {"off": False, "left": False}

        def job():
            with self._lock:
                if gate["off"]:
                    return
                gate["left"] = True
            with self._lock:
                self._sent_at[aid] = self._mono()
            try:
                done.set_result(self._send(pid, token, "start", aid, 0, state, attrs))
            except Exception as err:  # noqa: BLE001
                done.set_exception(err)

        a = None
        left = False
        if self.sender.submit(pid, job):
            try:
                a = done.result(START_WAIT)
            except Exception:  # noqa: BLE001 - no answer in time
                with self._lock:
                    gate["off"] = not gate["left"]
                    left = gate["left"]
                if left:  # on the wire: its own timeouts end it soon
                    try:
                        a = done.result(2 * push_sender.TIMEOUT_S + 1)
                    except Exception:  # noqa: BLE001
                        a = None
        R = push_sender.Result
        if a is not None and a.result is R.SENT:
            with self._lock:
                self._sent_at[aid] = self._mono()  # the first update waits
            return 200, {"ok": True, "activity_id": aid}, None
        if (a is None and left) or (
            a is not None and a.result is R.FAILED and a.code == "network"
        ):
            self._end(pid, token, aid)  # it may have started: end it
            return self._refusal(RELAY)
        self._forget(pid, aid)
        if a is None or a.result is R.FAILED:
            return self._refusal(RELAY)
        if a.result is R.OFF:
            return self._refusal(PUSH_OFF)
        if a.result is R.RATE_LIMITED:
            status, body, _ = self._refusal(RELAY)
            return 429, dict(body, code="rate_limited"), a.retry_after
        if a.code == "too_many_activities":
            return self._refusal(TOO_MANY)
        if a.code == "no_start_address":
            return self._refusal(NO_START)
        if a.result is R.NO_PUSH:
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
        last try was :data:`UPDATE_EVERY` ago, an end where the session
        closed, an end tried again (:data:`END_SPACING`). A follow over on
        the phone (:data:`push_e2e.ACTIVITY_TTL` after its start) is
        forgotten. Never blocks (the calls go on the phones' lanes). Returns
        how many calls were handed over. Costs a store read when nobody
        follows anything."""
        recs = {p: r for p, r in push_pairs.all().items() if r.push and r.follows}
        with self._lock:
            self._any = bool(recs)
        if not recs or not self.sender.is_on():
            return 0  # a session deleted meanwhile stays noted for the next look
        with self._lock:
            closed, self._closed = self._closed, set()
        rows = {str(r.get("title") or ""): r for r in self._rows()}
        complete = bool(rows) and self._published()
        now = self._mono()
        wall = self.sender.clock()
        with self._lock:
            self._last_look = now
        n = 0
        wake: List[float] = [FOLLOW_EVERY]  # while anything is followed
        live: List[Optional[set]] = []  # read once, when first needed
        for pid, rec in recs.items():
            token = rec.sender_token
            for aid, f in list(rec.follows.items()):
                title = f.get("session") or ""
                with self._lock:
                    if aid in self._busy or aid in self._starting:
                        continue
                    last = self._sent_at.get(aid)
                if "end" in f:
                    spacing = END_SPACING[min(int(f["end"]), len(END_SPACING)) - 1]
                    if int(f["end"]) and last is not None and now - last < spacing:
                        wake.append(spacing - (now - last))
                        continue
                    n += self._end_try(pid, token, aid, title)
                    continue
                if _expired(f, wall):
                    self._forget(pid, aid)  # over on the phone: nothing to send
                    continue
                if title in closed:  # deleted: its row may linger a tick
                    n += self._end(pid, token, aid)
                    continue
                if title not in rows:
                    if not complete:
                        continue  # the rows are not all known yet: nothing is
                    new = self._resolve(title)
                    if new != title and new in rows:
                        self._moved(title, new)  # renamed: it follows the new
                        title = new
                    else:
                        if not live:
                            live.append(self._live())
                        if live[0] is not None and title in live[0]:
                            continue  # its row is not published yet
                        n += self._end(pid, token, aid)
                        continue
                state = shown_state(title, rows[title])
                digest = _digest(state)
                if digest == f.get("shown"):
                    continue
                if last is not None and now - last < UPDATE_EVERY:
                    wake.append(UPDATE_EVERY - (now - last))
                    continue
                n += self._update(pid, token, aid, title, state, digest)
        self._arm(max(0.0, min(wake)))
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
                if rec.push and f.get("session") == title and "end" not in f:
                    n += self._end(pid, rec.sender_token, aid)
        return n

    def _next_seq(self, pid: str, token: str, aid: str) -> Optional[int]:
        """One more than the last ``seq`` of ``aid``, saved before use."""
        got: List[int] = []

        def fn(r):
            f = r.follows.get(aid)
            if r.push and r.sender_token == token and f and "end" not in f:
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
                with self._lock:
                    self._sent_at[aid] = self._mono()  # a try, whatever comes
                a = self._send(pid, token, "update", aid, seq, state, None)
                self._after(pid, token, aid, a, digest)
            finally:
                with self._lock:
                    self._busy.discard(aid)

        return self._hand(pid, aid, job)

    def _end(self, pid, token, aid) -> int:
        """End ``aid``: from now on nothing updates it (``end`` on disk, with
        its ``seq`` claimed), and its end is tried, at most
        :data:`END_TRIES` times, spaced (it is the call that leaves a wrong
        Lock Screen when lost). Returns 1 when its first try was handed
        over. A server that does not send (no lease, or off) leaves the end
        on disk for the one that does (its looks try every end owed)."""

        def fn(r):
            f = r.follows.get(aid)
            if f is None or "end" in f:
                return
            if not (r.push and r.sender_token == token):
                r.follows.pop(aid, None)
                r.activities.pop(aid, None)
                return
            f["end"] = "0"
            r.activities[aid] = r.activities.get(aid, 0) + 1

        try:
            push_pairs.update(pid, fn)
        except OSError:
            return 0
        rec = push_pairs.get(pid)
        f = (rec.follows.get(aid) if rec is not None else None) or {}
        if "end" not in f or not self.sender.is_on():
            return 0
        return self._end_try(pid, token, aid, f.get("session") or "")

    def _end_try(self, pid, token, aid, title) -> int:
        def job():
            try:
                if not self.sender.is_on():
                    return  # not this server's to send: the end stays owed
                cur = push_pairs.get(pid)
                wall = self.sender.clock()
                if cur is not None and push_sender._paused(cur, wall):
                    self._arm(cur.quiet_until - wall)  # a 429's pause: no try spent
                    return
                tries: List[int] = []

                def claim(r):
                    f = r.follows.get(aid)
                    if f is None or "end" not in f:
                        return
                    if int(f["end"]) >= END_TRIES or not (
                        r.push and r.sender_token == token
                    ):
                        r.follows.pop(aid, None)  # given up
                        r.activities.pop(aid, None)
                        return
                    f["end"] = str(int(f["end"]) + 1)
                    tries.append(int(f["end"]))

                try:
                    rec = push_pairs.update(pid, claim)
                except OSError as err:
                    push_sender._log(
                        "follow: phone %s end not saved (%s)", pid, type(err).__name__
                    )
                    return
                if not tries or rec is None:
                    return
                with self._lock:
                    self._sent_at[aid] = self._mono()
                rows = {str(r.get("title") or ""): r for r in self._rows()}
                # Unfollowed: the last state as it is; closed: "Closed".
                state = shown_state(title, rows.get(title))
                seq = rec.activities.get(aid, 1)
                a = self._send(pid, token, "end", aid, seq, state, None)
                R = push_sender.Result
                if tries[0] >= END_TRIES or a.result not in (
                    R.FAILED,
                    R.RATE_LIMITED,
                    R.TIMEOUT,
                    R.BUSY,
                ):
                    self._forget(pid, aid)  # ended, or never to be
                else:
                    self._arm(END_SPACING[min(tries[0], len(END_SPACING)) - 1])
            finally:
                with self._lock:
                    self._busy.discard(aid)

        return self._hand(pid, aid, job)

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

            def fn(r):
                if r.sender_token == token and aid in r.follows:
                    r.follows[aid]["shown"] = digest

            try:
                push_pairs.update(pid, fn)
            except OSError as err:  # shown again later: one extra update at most
                push_sender._log(
                    "follow: phone %s state not saved (%s)", pid, type(err).__name__
                )
        elif a.result in (R.NO_ACTIVITY, R.NO_LIVE_ACTIVITY):
            rec = push_pairs.get(pid)
            f = (rec.follows.get(aid) if rec is not None else None) or {}
            if self.sender.clock() - _started(f) < START_GRACE:
                self._arm(UPDATE_EVERY)  # the phone has not sent its address yet
            else:
                self._forget(pid, aid)  # stop updating this Live Activity
        elif a.result is R.INVALID:
            self._forget(pid, aid)
        else:
            self._arm(UPDATE_EVERY)  # no answer: the next try, spaced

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
            self._wake_at = min(self._wake_at, self._mono() + seconds)

    def poke(self) -> None:
        """Look again soon, on a lane of its own (one look waiting at most)."""
        with self._lock:
            if self._queued:
                return
            self._queued = True
        if not self.sender.submit("~follow", self._run):
            with self._lock:
                self._queued = False

    def _run(self) -> None:
        with self._lock:
            self._queued = False
        self.look()

    def start(self, every: float = 1.0) -> None:
        """The follows' own timer: a look when one was asked for (an update
        or an end to try again) and every :data:`FOLLOW_EVERY` while
        anything is followed (a change whose event came before its row was
        published). Each wake between is a comparison in memory.
        Idempotent."""
        with self._lock:
            if self._timer is not None and self._timer.is_alive():
                return
            self._stop.clear()
            t = threading.Thread(
                target=self._loop, args=(every,), name="push-follows", daemon=True
            )
            self._timer = t
        t.start()

    def _loop(self, every: float) -> None:
        while not self._stop.wait(every):
            try:
                now = self._mono()
                with self._lock:
                    due = now >= self._wake_at or (
                        self._any is not False and now - self._last_look >= FOLLOW_EVERY
                    )
                    if due:
                        self._wake_at = float("inf")
                        self._last_look = now
                if due:
                    self.poke()
            except Exception:  # noqa: BLE001 - the timer never dies
                pass

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            t, self._timer = self._timer, None
        if t is not None:
            t.join(2.0)

    def on_event(self, envelope: dict) -> None:
        """A bus event: a session closed ends its follows; any change to a
        session looks again. Tiny: no store read, no file, no lock but this
        object's own (never held across a call); the look runs on a lane of
        its own. Nothing while nobody follows anything."""
        try:
            event = str(envelope.get("event") or "")
            if not event.startswith("session."):
                return
            with self._lock:
                if self._any is False:
                    return
                if event == "session.deleted":
                    self._closed.add(str(envelope.get("session") or ""))
            self.poke()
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
        if callable(unsub):
            unsub()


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
