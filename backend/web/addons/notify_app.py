"""The app notify channel: pushes to the MindFlock iPhone app (T-153).

A third channel beside the browser's and ntfy's (``app`` in notify.py's
``CHANNELS``: a switch per rule and per group in Settings, saved with the
others). The sending is :mod:`backend.web.core.push_sender`; this addon gives
it the server's lifespan (the timers start with the server, never under
pytest unless a test asks, and stop with it), :class:`AppChannel` (which
cards are pushed, and when) and the two routes Settings uses.

**What is pushed** (:class:`AppChannel`): the source is the card list itself
(core.decisions; its ``decisions.changed`` event, plus a look every
:data:`RECHECK_S` while something waits), never the older session events,
so one card gives at most one push per phone:

* a card whose relay kind (core.card_answer ``relay_kind``) is None is never
  pushed; every other kind goes while the notify rule :data:`RULE_OF` names
  for it is on for the ``app`` channel (a kind no rule covers goes on the
  app switch alone);
* it goes once it has stayed in the list :data:`SETTLE_S` seconds (a card
  answered at the desk within that time gives nothing);
* the delivery switches quiet it as they quiet ntfy: someone looking at its
  session drops it (``quiet_while_viewing``); a desktop in use holds it until
  the desktop goes idle, at most notify's ``DEFER_MAX_S``
  (``push_only_when_away``). A card about no session always goes;
* what went to each phone is kept in its push record (``cards``: card id →
  answer id), so a restart pushes nothing twice; a card that left the list,
  or now asks something else (its answer id changed), gets a ``clear`` for
  the old id: the ones answered while the server was down are cleared at the
  first look after it starts;
* **a burst** (several cards at once): each card still gets its one push, but
  only the first in :data:`LOUD_EVERY` seconds per phone makes a sound; the
  others carry ``"quiet": true`` inside the sealed note and the phone shows
  them without one (twenty cards: one sound).

The note (CONTRACT §3.3, sealed): ``kind``; ``badge`` (THE count every badge
reads, core.decisions ``summary``); ``thread`` (the session; none for a card
about no session); and ``card`` = :func:`note_card`: ``id`` (the answer id the
phone sends back unchanged), ``session``, ``computer``, ``headline``,
``look`` (its Look at line), ``yes``/``no`` (the card's own button words,
each only when it is one plain action and, on an answer-only phone, only
when that phone may press it), ``no_note`` (a No needs a note; never on an
answer-only phone, whose No goes with a fixed note),
``face_id`` (the Yes grants a permission, ships or pushes: OD-70),
``outward`` and ``careful`` (as the card says). Nothing the card does not
show.

The routes:

* ``GET /api/mobile/push`` → ``{on, relay_set, relay_problem, phones:
  [{phone_id, name, push, held, version_message, last_ok_at,
  last_problem}]}``: ``on`` the setting, ``relay_set`` whether a usable relay
  address is known (both: the switch is on), ``relay_problem`` one sentence
  when the address set is refused, ``last_problem`` one plain sentence or
  ``""``. No key, token, uid or push address.
* ``POST /api/mobile/push/test`` ``{phone_id}`` → ``{ok, result, problem}``:
  one harmless notification to that phone, waited for; one per phone every
  10 seconds (429 with ``Retry-After``); 409 while off, with no relay, or
  for a phone with no push keys; 404 for an unknown phone.

Both are for the person at the computer only: a browser's own fetch with
this computer's sign-in, never a bearer call (the iPhone app, the CLI, an
agent's tools), a paired phone, a guest or a request relayed by another
MindFlock (the rule of managing paired phones).
"""

from __future__ import annotations

import asyncio
import functools
import math
import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import push_pairs, push_sender

from .base import Addon, AppContext

#: Set to 1 to start the proving timer under pytest (a test that asks).
ENV_TIMER = "MINDFLOCK_PUSH_TIMER"

_REFUSED = "only the person at this computer can see or test phone notifications"


def _person_here(request: Request) -> bool:
    """The person at the computer: what managing paired phones requires
    (``server._phone_manager``), and never a phone or a guest."""
    try:
        from backend.web import server as _server
        from backend.web.core import auth as _auth
        from backend.web.core import guests as _guests
        from backend.web.core import phone_gate as _phone_gate

        scope = request.scope
        if _phone_gate.is_phone(scope) or _guests.scope_guest(scope) is not None:
            return False
        if not _server._phone_link_person(scope):
            return False
        return bool(_auth.may_see_own_token(scope, open_gate=True))
    except Exception:  # noqa: BLE001 - refuse on doubt
        return False


# --------------------------------------------------------------------------- #
# Which notify rule governs a card kind
# --------------------------------------------------------------------------- #
#: Card kind → the notify rule (notify.py ``NOTIFY_RULES``) whose ``app``
#: switch governs its push: the rule whose event announces the same moment.
#: None: no rule covers that moment; such a card goes on the app switch
#: alone. Every pushed kind (core.card_answer ``RELAY_KIND``) is named here
#: (tests/unit/test_push_channel.py pins it).
RULE_OF: Dict[str, Optional[str]] = {
    # An agent waits on you.
    "permission": "needs_input",  # a dialog: activity → clarify
    "question": "needs_input",  # a question asked in prose
    "plan": "needs_input",  # a plan waits for Go
    "scope": "red_zone_blocked",  # an edit outside its zone was refused
    "team_step": "run_needs_you",
    "budget": "budget_exceeded",
    "account_switch": "usage_limit",  # out of usage: continue elsewhere?
    # Routes.
    "stop": "flight_needs_you",
    "verify_stop": "flight_needs_you",
    "paused": "flight_needs_you",
    "failed_stop": "flight_needs_you",
    "scheduled_failure": "unattended_failed",
    # To check.
    "review": "todo_review_ready",
    "verify": "verify_needs_you",
    "followup": "followup_needs_you",
    # Stopped.
    "agent_closed": "session_offline",
    "memory": "helper_restarted",  # restart a helper that holds too much
    # No rule announces these moments.
    "setup": None,  # a repository's commands wait for approval
    "ship": None,  # a ship you asked to see first
    "ready_for_pr": None,  # pushed work is ready for a PR
    "branch_moved": None,  # the remote branch moved
    "checks": None,  # the worktree's check command failed
    "pr_checks": None,  # the PR's checks failed on GitHub
    "share_history": None,  # share an account's history
    "memory_move": None,  # move a session to another computer
    "device_takes": None,  # may that computer take sessions
}

#: A card must stay in the list this long before it is pushed (seconds).
SETTLE_S = 5.0
#: How often the list is looked at again while a card settles or is held.
RECHECK_S = 15.0
#: A look at least this often while any phone has push keys (a changed
#: question the list's own fingerprint does not see).
HEARTBEAT_S = 60.0
#: At most one push with a sound per phone this often; the rest are quiet.
LOUD_EVERY = 30.0
#: The card kinds whose Yes needs Face ID on the phone (OD-70: it grants a
#: permission or ships); a Yes that pushes (``outward``) or spends
#: (``careful``) needs it on any kind.
FACE_ID_KINDS = frozenset({"k-permission", "k-ship"})
#: The longest headline, Look at line and session name a note carries.
HEADLINE_MAX = 300
LOOK_MAX = 200
NAME_MAX = 80


def rule_of(kind: str) -> Optional[str]:
    """The notify rule governing a card kind's push (None: no rule)."""
    return RULE_OF.get(str(kind or ""))


def _cut(text: Any, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _session_of(card: dict) -> str:
    sess = card.get("session") if isinstance(card.get("session"), dict) else {}
    return str(sess.get("title") or "")


def note_card(card: dict, *, answer_only: bool, computer: str) -> Dict[str, Any]:
    """The ``card`` of the sealed note for ``card`` (see the module docs)."""
    from backend.web.core import card_answer as _ca
    from backend.web.core import phone_gate as _pg

    kind = str(card.get("kind") or "")
    yes_op, no_op = _ca.plain_op(card, "yes"), _ca.plain_op(card, "no")
    if answer_only:
        if yes_op and not _pg.answer_only_card_op(kind, yes_op):
            yes_op = None
        if no_op and not _pg.answer_only_card_op(kind, no_op):
            no_op = None
    out: Dict[str, Any] = {
        "id": _ca.answer_id(card),
        "session": _cut(_session_of(card) or card.get("subject") or "", NAME_MAX),
        "computer": _cut(computer, 40),
        "headline": _cut(card.get("headline") or "", HEADLINE_MAX),
    }
    look = card.get("look_at") if isinstance(card.get("look_at"), dict) else {}
    if look.get("text"):
        out["look"] = _cut(look["text"], LOOK_MAX)
    yes = card.get("yes") if isinstance(card.get("yes"), dict) else {}
    no = card.get("no") if isinstance(card.get("no"), dict) else {}
    if yes_op:
        out["yes"] = _cut(yes.get("label") or "Yes", 40)
        out["outward"] = bool(yes.get("outward"))
        out["careful"] = bool(yes.get("careful"))
        out["face_id"] = bool(
            _ca.relay_kind(card) in FACE_ID_KINDS or out["outward"] or out["careful"]
        )
    if no_op:
        out["no"] = _cut(no.get("label") or "No", 40)
        # An answer-only phone sends no words: its No goes with a fixed note
        # (routes/decisions.py), so it must not ask for one.
        out["no_note"] = bool(no.get("note_required")) and not answer_only
    return out


def _live_cards() -> Tuple[List[dict], List[str]]:
    """The card list and its gaps (``decisions.decisions``): the sources
    that could not be read; empty when the list is complete."""
    from backend.web.core import decisions as _decisions

    gaps: List[str] = []
    cards = _decisions.decisions(gaps=gaps)
    return cards, gaps


def _badge(cards: List[dict]) -> Optional[int]:
    try:
        from backend.web.core import decisions as _decisions

        return int(_decisions.summary(cards).get("count") or 0)
    except Exception:  # noqa: BLE001
        return None


def _computer_name() -> str:
    try:
        from backend.web.core import mobile_pair as _mobile_pair

        return _mobile_pair._computer_name()
    except Exception:  # noqa: BLE001
        return "your computer"


def _answer_only(pid: str) -> bool:
    try:
        from backend.web.core import mobile_access as _ma

        rec = _ma.phone_by_id(pid) or {}
        return rec.get("can_type") is False
    except Exception:  # noqa: BLE001 - unsure: the narrower note
        return True


class _Quiet:
    """The delivery switches and presence (notify.py), read at each look."""

    @staticmethod
    def viewing(session: str, now: float) -> bool:
        from . import notify as _n

        return _n.policy_enabled("quiet_while_viewing") and _n.viewing(session, now)

    @staticmethod
    def away_hold(now: float) -> bool:
        from . import notify as _n

        return _n.policy_enabled("push_only_when_away") and _n.desktop_active(now)

    @staticmethod
    def rule_on(rule: str) -> bool:
        from . import notify as _n

        return _n.rule_enabled(rule, "app")

    @staticmethod
    def hold_max() -> float:
        from . import notify as _n

        return float(_n.DEFER_MAX_S)


class AppChannel:
    """Which cards are pushed to which phone, and when (module docs).

    ``sender``: the push sender (lanes, switch, relay calls). ``cards``:
    the live card list. ``quiet``: the delivery switches and the rules'
    ``app`` switches. ``clock``: wall clock (presence); ``monotonic``: the
    settle and hold times."""

    def __init__(
        self,
        sender: Optional[push_sender.Sender] = None,
        *,
        cards: Callable[[], Any] = _live_cards,
        quiet: Any = _Quiet,
        computer: Callable[[], str] = _computer_name,
        answer_only: Callable[[str], bool] = _answer_only,
        clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._sender = sender
        self._cards = cards
        self._quiet = quiet
        self._computer = computer
        self._answer_only = answer_only
        self._clock = clock
        self._mono = monotonic
        self._lock = threading.Lock()
        #: answer id -> when this process first saw it (monotonic).
        self._first: Dict[str, float] = {}
        #: answer id -> when a desktop in use first held it back.
        self._held: Dict[str, float] = {}
        #: answer ids never pushed (looked at, or held too long).
        self._dropped: Set[str] = set()
        #: (phone, card id, answer id) with a call on its way.
        self._flight: Set[Tuple[str, str, str]] = set()
        #: phone -> when its last push with a sound went (monotonic).
        self._loud_at: Dict[str, float] = {}
        self._queued = False
        self._last_look = 0.0
        #: When the timer should look next (monotonic; inf: no need).
        self._wake_at = float("inf")
        self._timer: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._unsub: Optional[Callable[[], None]] = None

    @property
    def sender(self) -> push_sender.Sender:
        return self._sender or push_sender.sender()

    # -- when to look ------------------------------------------------------------------

    def poke(self) -> None:
        """Look again soon, on a lane of its own (never on the caller's
        thread; one look waiting at most)."""
        with self._lock:
            if self._queued:
                return
            self._queued = True
        if not self.sender.submit("~cards", self._run):
            with self._lock:
                self._queued = False

    def _run(self) -> None:
        with self._lock:
            self._queued = False
        self.look()

    def on_event(self, envelope: dict) -> None:
        """``decisions.changed``: the list changed. Tiny: hands off."""
        try:
            if any(r.push for r in push_pairs.all().values()):
                self.poke()
        except Exception:  # noqa: BLE001 - a subscriber never breaks an emit
            pass

    # -- the look ----------------------------------------------------------------------

    def look(self, cards: Optional[List[dict]] = None, gaps=()) -> int:
        """Bring every phone in line with the card list: push what settled,
        clear what left. Returns how many calls were handed over. Costs a
        store read when no phone has push keys, and nothing more while the
        switch is off.

        ``gaps``: the parts of the list that could not be read (the
        ``cards`` source may also answer ``(cards, gaps)``). While there are
        any, a card absent from the list is not known to be answered: it is
        not cleared and not forgotten, no badge goes, and the list is read
        again soon. A card that is there, or asks something else now, is
        pushed and cleared as ever."""
        from backend.web.core import card_answer as _ca

        phones = {p: r for p, r in push_pairs.all().items() if r.push}
        if not phones or not self.sender.is_on():
            return 0
        if cards is None:
            got = self._cards()
            cards, gaps = got if isinstance(got, tuple) else (got, ())
        whole = not gaps
        now, wall = self._mono(), self._clock()
        with self._lock:
            self._last_look = now
        by_id = {str(c.get("id") or ""): c for c in cards}
        aids = {_ca.answer_id(c): c for c in cards}
        ready: List[Tuple[str, str, dict]] = []  # (answer id, relay kind, card)
        waiting = False
        with self._lock:
            if whole:
                for d in (self._first, self._held):
                    for k in [k for k in d if k not in aids]:
                        del d[k]
                self._dropped &= set(aids)
            for aid, card in aids.items():
                kind = _ca.relay_kind(card)
                if kind is None:
                    continue
                rule = rule_of(str(card.get("kind") or ""))
                if rule is not None and not self._quiet.rule_on(rule):
                    continue
                first = self._first.setdefault(aid, now)
                if now - first < SETTLE_S:
                    waiting = True
                    continue
                if aid in self._dropped:
                    continue
                session = _session_of(card)
                if session and self._quiet.viewing(session, wall):
                    self._dropped.add(aid)
                    continue
                if session and self._quiet.away_hold(wall):
                    held = self._held.setdefault(aid, now)
                    if now - held > self._quiet.hold_max():
                        self._dropped.add(aid)
                    else:
                        waiting = True
                    continue
                self._held.pop(aid, None)
                ready.append((aid, kind, card))
        badge = _badge(cards) if whole else None
        computer = self._computer()
        n = 0
        for pid, rec in phones.items():
            token = rec.sender_token
            batch: List[Tuple[Tuple[str, str, str], Callable[[], None]]] = []
            for cid, old in list(rec.cards.items()):
                card = by_id.get(cid)
                if card is not None and _ca.answer_id(card) == old:
                    continue
                if card is None and not whole:
                    continue  # maybe in the part that could not be read
                job = functools.partial(self._clear, pid, token, cid, old, badge)
                batch.append(((pid, cid, old), job))
            only = None
            for aid, kind, card in ready:
                cid = str(card.get("id") or "")
                if rec.cards.get(cid) == aid:
                    continue
                with self._lock:
                    if (pid, cid, aid) in self._flight:
                        continue  # on its way already (its sound counted)
                if only is None:
                    only = self._answer_only(pid)
                note = note_card(card, answer_only=only, computer=computer)
                job = functools.partial(
                    self._push,
                    pid,
                    token,
                    cid,
                    aid,
                    kind,
                    note,
                    badge,
                    _session_of(card) or None,
                    not self._take_loud(pid, now),
                )
                batch.append(((pid, cid, aid), job))
            n += self._hand(pid, batch)
        if waiting:
            self._arm(min(SETTLE_S, RECHECK_S))
        elif not whole:
            self._arm(RECHECK_S)  # the part that could not be read may answer
        return n

    def _take_loud(self, pid: str, now: float) -> bool:
        with self._lock:
            last = self._loud_at.get(pid)
            if last is not None and now - last < LOUD_EVERY:
                return False
            self._loud_at[pid] = now
            return True

    def _hand(self, pid: str, batch) -> int:
        """One phone's calls of this look, as ONE job on its lane, in order
        (a burst never overflows the lane's waiting line). Returns how many
        calls were handed over; one already on its way is not again."""
        with self._lock:
            batch = [(key, job) for key, job in batch if key not in self._flight]
            self._flight.update(key for key, _ in batch)
        if not batch:
            return 0

        def run():
            for key, job in batch:
                try:
                    job()
                except Exception as err:  # noqa: BLE001 - the next call still goes
                    push_sender._log(
                        "push channel: a call for phone %s failed (%s)",
                        pid,
                        type(err).__name__,
                    )
                finally:
                    with self._lock:
                        self._flight.discard(key)

        if self.sender.submit(pid, run):
            return len(batch)
        with self._lock:
            self._flight.difference_update(key for key, _ in batch)
        return 0

    def _push(self, pid, token, cid, aid, kind, note, badge, thread, quiet) -> None:
        R = push_sender.Result
        a = self.sender.card_now(
            pid, kind, note, badge=badge, thread=thread, quiet=quiet
        )
        # Sent, or dropped for good (a 429 drops the push, CONTRACT §4; a
        # held phone or one that can never fit it): never again. No answer
        # (network, 5xx) or the switch off meanwhile: the next look tries.
        if a.result not in (R.SENT, R.RATE_LIMITED, R.GONE, R.INVALID):
            return

        def fn(r):
            if r.push and r.sender_token == token:
                r.cards.pop(cid, None)
                r.cards[cid] = aid
                while len(r.cards) > push_pairs.MAX_CARDS:
                    r.cards.pop(next(iter(r.cards)))

        push_pairs.update(pid, fn)

    def _clear(self, pid, token, cid, old, badge) -> None:
        R = push_sender.Result
        a = self.sender.card_now(pid, "clear", {"id": old}, badge=badge)
        if a.result in (R.OFF, R.FAILED, R.BUSY, R.TIMEOUT):
            return  # the next look tries again

        def fn(r):
            if r.sender_token == token and r.cards.get(cid) == old:
                del r.cards[cid]

        push_pairs.update(pid, fn)

    # -- the timer ---------------------------------------------------------------------

    def _arm(self, seconds: float) -> None:
        with self._lock:
            self._wake_at = min(self._wake_at, self._mono() + seconds)

    def start(self, every: float = 1.0) -> None:
        """The channel's own timer: a look when one was asked for
        (settling, held back) and every :data:`HEARTBEAT_S`. Idempotent."""
        with self._lock:
            if self._timer is not None and self._timer.is_alive():
                return
            self._stop.clear()
            t = threading.Thread(
                target=self._loop, args=(every,), name="push-cards", daemon=True
            )
            self._timer = t
        t.start()

    def _loop(self, every: float) -> None:
        while not self._stop.wait(every):
            try:
                now = self._mono()
                with self._lock:
                    wake = self._wake_at
                    due = now >= wake or now - self._last_look >= HEARTBEAT_S
                    if due:
                        self._wake_at = float("inf")
                if due and any(r.push for r in push_pairs.all().values()):
                    self.poke()
            except Exception:  # noqa: BLE001 - the timer never dies
                pass

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            t, self._timer = self._timer, None
        if t is not None:
            t.join(2.0)

    def watch(self) -> None:
        """Subscribe to ``decisions.changed`` (idempotent)."""
        from backend.web.core import decisions as _decisions
        from backend.web.core import events as _events

        with self._lock:
            if self._unsub is not None:
                return

        def cb(envelope: dict) -> None:
            if envelope.get("event") == _decisions.EVENT:
                self.on_event(envelope)

        unsub = _events.BUS.subscribe(cb)
        with self._lock:
            self._unsub = unsub

    def unwatch(self) -> None:
        with self._lock:
            unsub, self._unsub = self._unsub, None
        if callable(unsub):
            unsub()


_CHANNEL: List[Optional[AppChannel]] = [None]
_CHANNEL_LOCK = threading.Lock()


def channel() -> AppChannel:
    """The process's app channel (made on first use; nothing at import)."""
    with _CHANNEL_LOCK:
        if _CHANNEL[0] is None:
            _CHANNEL[0] = AppChannel()
        return _CHANNEL[0]


def set_channel(new: Optional[AppChannel]) -> Optional[AppChannel]:
    """Swap the process's channel (tests). Returns the old one."""
    with _CHANNEL_LOCK:
        old, _CHANNEL[0] = _CHANNEL[0], new
        return old


def _timer_wanted() -> bool:
    from backend.config import home_guard

    return not home_guard.under_pytest() or os.environ.get(ENV_TIMER) == "1"


class NotifyAppAddon(Addon):
    id = "notify_app"
    label = "Notifications to the MindFlock app"

    def __init__(self, ctx: Optional[AppContext] = None) -> None:
        super().__init__(ctx)
        self._router = self._build_router()
        self._started = False

    @property
    def router(self) -> APIRouter:
        return self._router

    async def on_startup(self, ctx: AppContext) -> None:
        if _timer_wanted() and not self._started:
            from backend.web.core import phone_follow as _phone_follow

            push_sender.sender().start()
            ch = channel()
            ch.watch()
            ch.start()
            _phone_follow.follows().watch()
            self._started = True

    async def on_shutdown(self, ctx: AppContext) -> None:
        if self._started:
            from backend.web.core import phone_follow as _phone_follow

            self._started = False
            _phone_follow.follows().unwatch()
            ch = channel()
            ch.unwatch()
            await asyncio.to_thread(ch.stop)
            await asyncio.to_thread(push_sender.sender().stop, 1.0)

    def _build_router(self) -> APIRouter:
        router = APIRouter()

        @router.get("/api/mobile/push")
        async def push_status(request: Request) -> JSONResponse:
            """Settings' view of the app channel (see the module docs)."""
            if not _person_here(request):
                return JSONResponse({"error": _REFUSED}, status_code=403)
            doc = await asyncio.to_thread(push_sender.sender().status)
            return JSONResponse(doc, headers={"Cache-Control": "no-store"})

        @router.post("/api/mobile/push/test")
        async def push_test(request: Request) -> JSONResponse:
            """One harmless notification to one phone (see the module docs)."""
            if not _person_here(request):
                return JSONResponse({"error": _REFUSED}, status_code=403)
            try:
                body = await request.json()
            except Exception:  # noqa: BLE001
                body = None
            pid = body.get("phone_id") if isinstance(body, dict) else None
            if not isinstance(pid, str) or not pid or len(pid) > 128:
                return JSONResponse({"error": "send {phone_id}"}, status_code=400)
            from backend.web.core import mobile_access as _ma

            if pid not in {str(p.get("id")) for p in _ma.list_phones()}:
                return JSONResponse({"error": "no such phone"}, status_code=404)
            s = push_sender.sender()
            on, address, problem = push_sender.SWITCH.read(fresh=True)
            if not on:
                return JSONResponse(
                    {"error": "Notifications to the app are off on this computer."},
                    status_code=409,
                )
            if not address:
                return JSONResponse(
                    {
                        "error": problem
                        or "No push relay address is set on this computer."
                    },
                    status_code=409,
                )
            if not push_pairs.has_push(pid):
                return JSONResponse({"error": push_sender.NO_KEYS}, status_code=409)
            wait = s.may_test(pid)
            if wait > 0:
                secs = max(1, math.ceil(wait))
                return JSONResponse(
                    {"error": "One test every 10 seconds; try again in %d s." % secs},
                    status_code=429,
                    headers={"Retry-After": str(secs)},
                )
            a = await asyncio.to_thread(s.test, pid)
            if a is None:
                return JSONResponse(
                    {
                        "ok": False,
                        "result": "busy",
                        "problem": "This phone has too many notifications on the "
                        "way; try again in a moment.",
                    }
                )
            problem_code = push_sender._problem_of(a) or ""
            sentence = ""
            if a.result is push_sender.Result.OFF:
                sentence = "Notifications to the app are off on this computer."
            elif a.result is push_sender.Result.NO_PUSH:
                sentence = push_sender.NO_KEYS
            elif a.result is not push_sender.Result.SENT:
                sentence = push_sender.PROBLEMS.get(
                    a.code if a.code in push_sender.PROBLEMS else problem_code,
                    push_sender.PROBLEMS["failed"],
                )
            return JSONResponse(
                {
                    "ok": a.result is push_sender.Result.SENT,
                    "result": a.result.value,
                    "problem": sentence,
                }
            )

        return router
