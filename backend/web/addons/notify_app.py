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
import hashlib
import json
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
#: How often the list is looked at again while part of it can't be read.
RECHECK_S = 15.0
#: How often a card held back by a desktop in use is looked at again.
HOLD_RECHECK_S = 30.0
#: A clear is tried at most this many times; the waits between tries.
CLEAR_TRIES = 3
CLEAR_SPACING = (60.0, 300.0)
#: How long "no phone has push keys" spares an event its look (seconds).
PHONES_RECHECK_S = 60.0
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


def question(card: dict) -> str:
    """A digest of what ``card`` asks: its session (or subject), kind,
    headline and its Yes and No. The same question under another id (a
    restart numbers asks anew) has the same digest."""
    from backend.web.core import card_answer as _ca

    raw = json.dumps(
        [
            _session_of(card) or str(card.get("subject") or ""),
            str(card.get("kind") or ""),
            str(card.get("headline") or ""),
            _ca.plain_op(card, "yes"),
            _ca.plain_op(card, "no"),
        ],
        separators=(",", ":"),
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _mark_seen(rec: push_pairs.PushPair, cid: str, aid: str) -> None:
    rec.seen.pop(cid, None)
    rec.seen[cid] = aid
    while len(rec.seen) > push_pairs.MAX_SEEN:
        rec.seen.pop(next(iter(rec.seen)))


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
        #: answer ids this process saw in a list (a card that leaves and was
        #: never seen here was pushed before a restart).
        self._here: Set[str] = set()
        #: the answer ids of the newest list (None: none read yet).
        self._current: Optional[Set[str]] = None
        #: (phone, answer id) -> when its clear may be tried again.
        self._clear_at: Dict[Tuple[str, str], float] = {}
        #: whether any phone had push keys at the last look, and when.
        self._phones: Optional[bool] = None
        self._phones_at = 0.0
        #: keys of the calls handed to a lane and not run yet.
        self._flight: Set[Tuple[str, ...]] = set()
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
        """``decisions.changed``: the list changed. Tiny: no store read, no
        file, no lock but this channel's own (never held across a call); a
        look on a lane of its own. Nothing while the last look found no
        phone with push keys, for :data:`PHONES_RECHECK_S`."""
        try:
            with self._lock:
                none = (
                    self._phones is False
                    and self._mono() - self._phones_at < PHONES_RECHECK_S
                )
            if not none:
                self.poke()
        except Exception:  # noqa: BLE001 - a subscriber never breaks an emit
            pass

    # -- the look ----------------------------------------------------------------------

    def look(self, cards: Optional[List[dict]] = None, gaps=()) -> int:
        """Bring every phone in line with the card list: push what settled,
        clear what left. Returns how many relay calls were handed over.
        Costs a store read when no phone has push keys, and nothing more
        while the switch is off (but marking the phones ``backlog`` once).

        ``gaps``: the parts of the list that could not be read (the
        ``cards`` source may also answer ``(cards, gaps)``). While there are
        any, a card absent from the list is not known to be answered: it is
        not cleared and not forgotten, no badge goes, and the list is read
        again soon. A card that is there, or asks something else now, is
        pushed and cleared as ever."""
        from backend.web.core import card_answer as _ca

        phones = {p: r for p, r in push_pairs.all().items() if r.push}
        now = self._mono()
        with self._lock:
            self._phones, self._phones_at = bool(phones), now
        if not phones:
            return 0
        if not self.sender.is_on():
            if not self.sender.switch_now():
                self._note_off(phones)  # §6.3: what waits now never goes
            return 0
        if cards is None:
            got = self._cards()
            cards, gaps = got if isinstance(got, tuple) else (got, ())
        whole = not gaps
        wall = self._clock()
        by_id = {str(c.get("id") or ""): c for c in cards}
        aids = {_ca.answer_id(c): c for c in cards}
        ready: List[Tuple[str, str, dict]] = []  # (answer id, relay kind, card)
        fit: Dict[str, Tuple[str, dict]] = {}  # may be pushed: (kind, card)
        wake: List[float] = []
        with self._lock:
            self._last_look = now
            self._current = set(aids)
            if whole:
                for d in (self._first, self._held):
                    for k in [k for k in d if k not in aids]:
                        del d[k]
                self._dropped &= set(aids)
                known = {a for r in phones.values() for a in r.cards.values()}
                self._here &= set(aids) | known
                for k in [k for k in self._clear_at if k[1] not in known]:
                    if not any(k[1] in r.clears for r in phones.values()):
                        del self._clear_at[k]
            for aid, card in aids.items():
                kind = _ca.relay_kind(card)
                if kind is None:
                    continue
                rule = rule_of(str(card.get("kind") or ""))
                if rule is not None and not self._quiet.rule_on(rule):
                    continue
                if aid not in self._dropped:
                    fit[aid] = (kind, card)
                first = self._first.setdefault(aid, now)
                if now - first < SETTLE_S:
                    wake.append(SETTLE_S - (now - first))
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
                        wake.append(HOLD_RECHECK_S)
                    continue
                self._held.pop(aid, None)
                ready.append((aid, kind, card))
            here = set(self._here)
            self._here.update(aids)
        badge = _badge(cards) if whole else None
        computer = self._computer()
        n = 0
        for pid, rec in phones.items():
            batch, again = self._plan(
                pid, rec, by_id, aids, ready, fit, whole, badge, computer, now, here
            )
            wake.extend(again)
            n += self._hand(pid, batch)
        if not whole:
            wake.append(RECHECK_S)  # the part that could not be read may answer
        if wake:
            self._arm(max(0.0, min(wake)))
        return n

    def _note_off(self, phones: Dict[str, push_pairs.PushPair]) -> None:
        """The switch is off: every phone with keys gets ``backlog`` (once)."""
        for pid, rec in phones.items():
            if rec.backlog:
                continue
            token = rec.sender_token

            def fn(r, token=token):
                if r.push and r.sender_token == token:
                    r.backlog = True

            try:
                push_pairs.update(pid, fn)
            except OSError as err:
                push_sender._log(
                    "push channel: phone %s not marked (%s)", pid, type(err).__name__
                )

    def _plan(
        self, pid, rec, by_id, aids, ready, fit, whole, badge, computer, now, here
    ):
        """One phone's calls of this look, in order: the backlog marked (the
        switch was off), the cards that left retired, the clears owed, the
        same questions replaced, the new cards pushed. Returns ``(batch,
        seconds until a clear may be tried again)``."""
        from backend.web.core import card_answer as _ca

        token = rec.sender_token
        batch: List[Tuple[Tuple[str, ...], Callable[[], None], bool]] = []
        again: List[float] = []
        catching = rec.backlog
        if catching:
            if not whole:
                return [], [RECHECK_S]  # a card not read now would go as new
            marks = {
                str(c.get("id") or ""): aid
                for aid, c in aids.items()
                if rec.cards.get(str(c.get("id") or "")) != aid
            }
            job = functools.partial(self._mark, pid, token, marks)
            batch.append(((pid, "mark"), job, False))
        leaving = {
            cid: old
            for cid, old in rec.cards.items()
            if (cid in by_id and _ca.answer_id(by_id[cid]) != old)
            or (cid not in by_id and whole)
        }
        if leaving:
            job = functools.partial(self._retire, pid, token, dict(leaving))
            batch.append(((pid, "retire") + tuple(sorted(leaving)), job, False))
        owed = dict(rec.clears)
        for old in leaving.values():
            owed.setdefault(old, 0)
        for old, tries in owed.items():
            if old in aids:
                continue  # asked again: not cleared while it is asked
            with self._lock:
                at = self._clear_at.get((pid, old), 0.0)
            if tries > 0 and at > now:
                again.append(at - now)
                continue
            job = functools.partial(self._clear, pid, token, old, badge)
            batch.append(((pid, "clear", old), job, True))
        if catching:
            return batch, again
        # The same question under a new id (a restart numbers asks anew):
        # the notification is replaced at once and quietly, never rung again.
        used: Set[str] = set()
        only: List[Optional[bool]] = [None]

        def note(card):
            if only[0] is None:
                only[0] = self._answer_only(pid)
            return note_card(card, answer_only=only[0], computer=computer)

        for cid, old in leaving.items():
            digest = rec.asks.get(cid)
            if not digest or old in here:
                continue  # seen asked in this process: really answered
            for aid, (kind, card) in fit.items():
                ncid = str(card.get("id") or "")
                if aid in used or rec.cards.get(ncid) == aid:
                    continue
                if rec.seen.get(ncid) == aid or question(card) != digest:
                    continue
                used.add(aid)
                job = functools.partial(
                    self._push,
                    pid,
                    token,
                    ncid,
                    aid,
                    kind,
                    note(card),
                    badge,
                    _session_of(card) or None,
                    True,
                    digest,
                )
                batch.append(((pid, "push", aid), job, True))
                break
        for aid, kind, card in ready:
            cid = str(card.get("id") or "")
            if aid in used or rec.cards.get(cid) == aid or rec.seen.get(cid) == aid:
                continue
            with self._lock:
                if (pid, "push", aid) in self._flight:
                    continue  # on its way already (its sound counted)
            job = functools.partial(
                self._push,
                pid,
                token,
                cid,
                aid,
                kind,
                note(card),
                badge,
                _session_of(card) or None,
                not self._take_loud(pid, now),
                question(card),
            )
            batch.append(((pid, "push", aid), job, True))
        return batch, again

    def _take_loud(self, pid: str, now: float) -> bool:
        with self._lock:
            last = self._loud_at.get(pid)
            if last is not None and now - last < LOUD_EVERY:
                return False
            self._loud_at[pid] = now
            return True

    def _hand(self, pid: str, batch) -> int:
        """One phone's jobs of this look, as ONE job on its lane, in order
        (a burst never overflows the lane's waiting line). Before each, a
        stop (the server ends) ends the batch. Returns how many relay calls
        were handed over; one already on its way is not again."""
        with self._lock:
            batch = [b for b in batch if b[0] not in self._flight]
            self._flight.update(b[0] for b in batch)
        if not batch:
            return 0

        def run():
            for key, job, _call in batch:
                try:
                    if not (self._stop.is_set() or self.sender.stopped()):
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
            return sum(1 for b in batch if b[2])
        with self._lock:
            self._flight.difference_update(b[0] for b in batch)
        return 0

    def _asked(self, aid: str) -> Optional[bool]:
        """Whether ``aid`` is in the newest list (None: no list read yet)."""
        with self._lock:
            cur = self._current
        return None if cur is None else aid in cur

    def _update(self, pid: str, fn) -> bool:
        try:
            push_pairs.update(pid, fn)
            return True
        except OSError as err:
            push_sender._log(
                "push channel: phone %s not saved (%s)", pid, type(err).__name__
            )
            return False

    def _mark(self, pid, token, marks) -> None:
        """The switch was off: what is in the list now is never pushed
        (CONTRACT §6.3); only new cards go."""

        def fn(r):
            if r.push and r.sender_token == token:
                for cid, aid in marks.items():
                    if r.cards.get(cid) != aid:
                        _mark_seen(r, cid, aid)
                r.backlog = False

        self._update(pid, fn)

    def _retire(self, pid, token, leaving) -> None:
        """Cards that left (or ask something new): their clears are owed,
        and the old ids are never pushed again."""

        def fn(r):
            if not (r.push and r.sender_token == token):
                return
            for cid, old in leaving.items():
                if r.cards.get(cid) == old:
                    del r.cards[cid]
                    r.asks.pop(cid, None)
                    r.clears.setdefault(old, 0)
                    _mark_seen(r, cid, old)
            while len(r.clears) > push_pairs.MAX_CARDS:
                r.clears.pop(next(iter(r.clears)))

        self._update(pid, fn)

    def _push(self, pid, token, cid, aid, kind, note, badge, thread, quiet, digest):
        """One card to one phone: recorded on disk first, then sent, whatever
        the answer: a card is never pushed twice to one phone (CONTRACT §4,
        §4.6: drop, never retry). Nothing goes when the record can't be
        saved, when the card was answered meanwhile, or when the phone has
        :data:`push_pairs.MAX_CARDS` already (the card is then never
        pushed)."""
        if self._asked(aid) is False:
            return
        claimed = [False]

        def fn(r):
            if not (r.push and r.sender_token == token):
                return
            if r.cards.get(cid) == aid or r.seen.get(cid) == aid:
                return
            if len(r.cards) >= push_pairs.MAX_CARDS:
                _mark_seen(r, cid, aid)
                return
            old = r.cards.get(cid)
            if old is not None:
                r.clears.setdefault(old, 0)
            r.cards[cid] = aid
            r.asks[cid] = digest
            claimed[0] = True

        if not self._update(pid, fn) or not claimed[0]:
            return
        self.sender.card_now(pid, kind, note, badge=badge, thread=thread, quiet=quiet)

    def _clear(self, pid, token, old, badge) -> None:
        """One try of a clear owed (at most :data:`CLEAR_TRIES`, spaced by
        :data:`CLEAR_SPACING`), counted on disk before the call. Done when
        the relay took it, the phone has no keys or is held, or the tries
        are spent."""
        R = push_sender.Result
        if self._asked(old):
            return
        cur = push_pairs.get(pid)
        wall = self.sender.clock()
        if cur is not None and push_sender._paused(cur, wall):
            wait = cur.quiet_until - wall  # a 429's pause: no try spent
            with self._lock:
                self._clear_at[(pid, old)] = self._mono() + wait
            self._arm(wait)
            return
        tries = [0]

        def claim(r):
            if r.push and r.sender_token == token and old in r.clears:
                if r.clears[old] >= CLEAR_TRIES:
                    del r.clears[old]  # given up
                    return
                r.clears[old] += 1
                tries[0] = r.clears[old]

        if not self._update(pid, claim) or not tries[0]:
            return
        a = self.sender.card_now(pid, "clear", {"id": old}, badge=badge)
        if a.result in (R.SENT, R.NO_PUSH, R.GONE, R.INVALID) or (
            tries[0] >= CLEAR_TRIES
        ):

            def done(r):
                r.clears.pop(old, None)

            self._update(pid, done)
            with self._lock:
                self._clear_at.pop((pid, old), None)
            return
        wait = CLEAR_SPACING[min(tries[0], len(CLEAR_SPACING)) - 1]
        with self._lock:
            self._clear_at[(pid, old)] = self._mono() + wait
        self._arm(wait)

    # -- the timer ---------------------------------------------------------------------

    def _arm(self, seconds: float) -> None:
        with self._lock:
            self._wake_at = min(self._wake_at, self._mono() + seconds)

    def start(self, every: float = 1.0) -> None:
        """The channel's own timer: a look when one was asked for
        (settling, held back, a clear to try again) and every
        :data:`HEARTBEAT_S` while the switch is on. Between, each wake is a
        comparison in memory: while off or with no relay address it reads
        no file but settings.json's ``stat`` once a minute. Idempotent."""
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
                    asked = now >= self._wake_at
                    beat = now - self._last_look >= HEARTBEAT_S
                    if asked or beat:
                        self._wake_at = float("inf")
                        self._last_look = now
                if asked or (beat and self.sender.switch_now()):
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
            fo = _phone_follow.follows()
            fo.watch()
            fo.start()
            self._started = True

    async def on_shutdown(self, ctx: AppContext) -> None:
        if self._started:
            from backend.web.core import phone_follow as _phone_follow

            self._started = False
            fo = _phone_follow.follows()
            fo.unwatch()
            ch = channel()
            ch.unwatch()
            await asyncio.to_thread(ch.stop)
            await asyncio.to_thread(fo.stop)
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
