"""The app notify channel: pushes to the MindFlock iPhone app (T-153).

A third channel beside the browser's and ntfy's (``app`` in notify.py's
``CHANNELS``: a switch per rule and per group in Settings, saved with the
others). The sending is :mod:`backend.web.core.push_sender`; this addon gives
it the server's lifespan (the timers start with the server, never under
pytest unless a test asks, and stop with it), :class:`AppChannel` (which
cards are pushed, and when) and the two routes Settings uses.

**The rules** (:class:`AppChannel` follows them; per phone, a card is a card
id with its answer id, core.card_answer ``answer_id``):

1. **The rule that wins over the others**: a card that waits in the list and
   was never put on this phone while the switch was on is tried once. Only
   a card first listed while the switch was off is never pushed (rule 2);
   a card the person chose not to get (its notify rule is off for the app)
   does not wait for the phone. A push no request left for (the switch went
   off under it, the phone list could not be read) is not a try: a later
   look tries it. A 429's pause and a 410's hold are the contract's drops.
2. **Backlog is what was listed while off**, never a time (a card's
   ``since`` is often when its agent went idle, not when it opened). While
   off (the setting off, an address set, a phone with keys, this server
   holding the lease) the channel keeps looking, sends nothing, and notes
   on disk each card it lists for the first time (push_pairs ``backlog``).
   A card listed while on is noted too (``seen``), so a card that waited
   (settling, looked at, held) when the switch went off stays owed, also
   across a restart or another server taking the lease. On again, the
   backlog stays unpushed and everything else is new; a look follows
   switching on at once. A card that leaves the list leaves its note. A
   restart stamps a waiting card anew (a new ``since``, so a new answer
   id): the same question (session, kind, headline, Yes and No) under an
   id this process never listed takes the old note's place; asked again
   while this process runs it is a new card. If nobody looked while it
   was off (the server was down), the card counts as new.
3. **Tried once per stay**: while a card stays in the list it is never sent
   to a phone twice, whatever the answer (written down before the call). A
   card cleared from the phone whose answer id comes back is sent again,
   quietly; at most :data:`RETURNS_PER_HOUR` such returns an hour per card.
4. **A clear needs the card missing from two looks** at least
   :data:`CLEAR_AFTER_S` apart; a card answered from the phone
   (core.card_answer) may be cleared at the first look it is missing from.
   A card still in the list is never cleared.
5. **Gaps are per source** (``decisions.GAP_KINDS``): a source that could
   not be read holds back the clears of the kinds it makes; for its first
   :data:`GAP_GRACE_S` it holds back every clear. It never holds back a new
   card. A phone is full when :data:`push_pairs.MAX_CARDS` cards still in
   the list are on it.
6. **Only the lease holder writes marks about the switch** (push_sender
   ``reconcile``) or notes backlog. Off means the setting says off; no
   address, or a settings.json that can't be parsed, sends nothing and
   marks nothing, and a server with no address never takes or keeps the
   lease, so it never silences one that has an address. A settings.json
   that could not be read is read again at each recheck, not only after
   the next save.
7. A follow stopped by a server without the lease leaves its end on disk
   for the holder (core.phone_follow).
8. **The sound of a burst** goes to a push that was accepted: the first
   accepted push in :data:`LOUD_EVERY` seconds has it; the others, and every
   return or replacement, are quiet.

**What is pushed**: the source is the card list itself (core.decisions; its
``decisions.changed`` event, plus a look every :data:`HEARTBEAT_S` while a
phone has keys), never the older session events:

* a card whose relay kind (core.card_answer ``relay_kind``) is None is never
  pushed; every other kind goes while the notify rule :data:`RULE_OF` names
  for it is on for the ``app`` channel (a kind no rule covers goes on the
  app switch alone);
* it goes once it has stayed in the list :data:`SETTLE_S` seconds (a card
  answered at the desk within that time gives nothing);
* the delivery switches hold it as they quiet ntfy: while someone looks at
  its session (``quiet_while_viewing``) it waits; a desktop in use holds it
  until the desktop goes idle, at most notify's ``DEFER_MAX_S``
  (``push_only_when_away``), and it goes then. A card about no session
  always goes;
* what went to each phone is kept in its push record (``cards``: card id →
  answer id), so a restart pushes nothing twice; a card that left the list,
  or now asks something else (its answer id changed), gets a ``clear`` for
  the old id (rule 4), also the ones answered while the server was down;
* the same question under a new id (a restart numbers asks anew) is pushed
  quietly when the phone holds it under an id this process never saw listed;
* **a burst** (several cards at once): each card still gets its one push, but
  only one accepted push in :data:`LOUD_EVERY` seconds per phone makes a
  sound; the others carry ``"quiet": true`` inside the sealed note and the
  phone shows them without one (twenty cards: one sound).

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
    "live_check": "verify_needs_you",  # merged work: does it work live?
    # Stopped.
    "agent_closed": "session_offline",
    "sign_in": "session_offline",  # its agent can't go on until you sign in
    "couldnt_start": "session_offline",  # its agent couldn't start
    "memory": "helper_restarted",  # restart a helper that holds too much
    # No rule announces these moments.
    "setup": None,  # a repository's commands wait for approval
    "ship": None,  # a ship you asked to see first
    "finished": None,  # a finished turn left files not committed
    "ready_for_pr": None,  # pushed work is ready for a PR
    "branch_moved": None,  # the remote branch moved
    "checks": None,  # the worktree's check command failed
    "pr_checks": None,  # the PR's checks failed on GitHub
    "share_history": None,  # share an account's history
    "memory_move": None,  # move a session to another computer
    "device_takes": None,  # may that computer take sessions
    "finish_line": None,  # a project's finish line to agree to (only opens)
}

#: A card must stay in the list this long before it is pushed (seconds).
SETTLE_S = 5.0
#: How often the list is looked at again while part of it can't be read.
RECHECK_S = 15.0
#: How often a card held back (looked at, a desktop in use) is looked at again.
HOLD_RECHECK_S = 30.0
#: Rule 4: a card is missing from two looks at least this far apart before
#: its clear goes.
CLEAR_AFTER_S = 5.0
#: Rule 5: for this long a source that can't be read holds back every clear.
GAP_GRACE_S = 600.0
#: Rule 3: a card cleared from a phone comes back at most this often an hour.
RETURNS_PER_HOUR = 3
RETURN_WINDOW_S = 3600.0
#: A card that left the phone this recently and is back with newer numbers
#: (core.card_answer SAME_ASK) is being replaced, not asked anew.
REPLACED_S = 60.0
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
YES_MAX = 40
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
        out["yes"] = _yes_label(card)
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


def _yes_label(card: dict) -> str:
    """The Yes button's words. A check card's say how far the work goes, last
    step last ("Looks good: commit, push, open PR, merge when green"): too
    long for the button, they are cut to the last step, never at it."""
    yes = card.get("yes") or {}
    label = " ".join(str(yes.get("label") or "Yes").split())
    word, colon, steps = label.partition(": ")
    if len(label) > YES_MAX and colon and card.get("kind") == "review":
        label = "%s: %s" % (word, steps.rsplit(", ", 1)[-1])
    return _cut(label, YES_MAX)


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


def _kind_of(aid: str) -> str:
    """The card kind of an answer id (``<kind>-<key>.<digest>``)."""
    from backend.web.core import card_answer as _ca

    return _ca.card_id_of(aid).rsplit("-", 1)[0]


def _gap_kinds(name: str) -> Optional[frozenset]:
    try:
        from backend.web.core import decisions as _decisions

        return _decisions.gap_kinds(name)
    except Exception:  # noqa: BLE001 - unsure: every kind
        return None


def _left(r: push_pairs.PushPair, aid: str, wall: float) -> None:
    """``aid`` left the phone now (its clear is owed): noted for rule 3."""
    times = [t for t in r.left.pop(aid, []) if 0 <= wall - t < RETURN_WINDOW_S]
    r.left[aid] = (times + [wall])[-(RETURNS_PER_HOUR + 1) :]
    # Kept past the hour too (at most MAX_KEPT): a card back after it is
    # still a return, sent quietly, never rung a second time.
    while len(r.left) > push_pairs.MAX_KEPT:
        r.left.pop(next(iter(r.left)))


def _trim(r: push_pairs.PushPair, wall: float) -> None:
    """Keep a record within :data:`push_pairs.MAX_KEPT`: the oldest cards
    over it leave the phone (their clears owed), the oldest clears go."""
    while len(r.cards) > push_pairs.MAX_KEPT:
        cid = next(iter(r.cards))
        aid = r.cards.pop(cid)
        r.asks.pop(cid, None)
        r.clears.setdefault(aid, 0)
        _left(r, aid, wall)
    while len(r.clears) > push_pairs.MAX_KEPT:
        r.clears.pop(next(iter(r.clears)))


def _books(backlog, seen, listed, gone, known, off):
    """Rule 2's two notes of one phone, new: ``(backlog, seen)``, answer id
    -> question digest. ``listed``: the cards listed now (answer id ->
    digest); ``gone``: surely gone from the list (rule 4); ``known``: the
    answer ids this process listed before. A listed card in neither goes in
    ``backlog`` while off, in ``seen`` while on. A card gone leaves them. The
    same question under a new id takes the old id's place only when this
    process never listed the old one (a restart stamped it anew, or another
    server listed it): asked again here, it is a new card, and the old one's
    note goes (a later restart then finds only the newest)."""
    backlog, seen = dict(backlog), dict(seen)
    for book in (seen, backlog):
        for a in [a for a in book if a in gone]:
            del book[a]  # it left the list
        free = {d: a for a, d in book.items() if a not in listed and a not in known}
        for a, d in listed.items():
            if a in seen or a in backlog or d not in free:
                continue
            del book[free.pop(d)]  # the same question under a new id
            book[a] = d
    for a, d in listed.items():
        if a in backlog or a in seen:
            continue
        for book in (seen, backlog):  # asked again here: the older one is over
            for old in [o for o, x in book.items() if x == d and o in known]:
                if old not in listed:
                    del book[old]
        (backlog if off else seen)[a] = d
    for book in (seen, backlog):
        while len(book) > push_pairs.MAX_KEPT:
            book.pop(next(iter(book)))
    return backlog, seen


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
        #: answer ids this process saw in a list (a card on a phone under an
        #: id never seen here was pushed before a restart).
        self._here: Set[str] = set()
        #: the answer ids of the newest list (None: none read yet).
        self._current: Optional[Set[str]] = None
        #: answer id -> the first look it was missing from, in a row (rule 4).
        #: answer ids this process listed that a phone's rule 2 notes still hold.
        self._listed: Set[str] = set()
        self._absent: Dict[str, float] = {}
        #: answer id -> when it was answered from the phone (rule 4).
        self._answered: Dict[str, float] = {}
        #: gap name -> since when that source can't be read (rule 5).
        self._gap_since: Dict[str, float] = {}
        #: (phone, answer id) -> when its clear may be tried again.
        self._clear_at: Dict[Tuple[str, str], float] = {}
        #: whether any phone had push keys at the last look, and when.
        self._phones: Optional[bool] = None
        self._phones_at = 0.0
        #: keys of the calls handed to a lane and not run yet.
        self._flight: Set[Tuple[str, ...]] = set()
        #: phone -> when its last accepted push with a sound went (rule 8).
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

    def answered(self, aid: str) -> None:
        """A card was answered from the phone (core.card_answer): its clear
        may go at the first look it is missing from (rule 4). Tiny."""
        try:
            with self._lock:
                self._answered[str(aid)] = self._mono()
            self.poke()
        except Exception:  # noqa: BLE001
            pass

    # -- the look ----------------------------------------------------------------------

    def look(self, cards: Optional[List[dict]] = None, gaps=()) -> int:
        """Bring every phone in line with the card list (the module's
        rules). Returns how many relay calls were handed over. Costs a store
        read when no phone has push keys, and nothing more while the switch
        is off (the sender's marks aside: rule 6).

        ``gaps``: the sources of the list that could not be read (the
        ``cards`` source may also answer ``(cards, gaps)``): rule 5."""
        from backend.web.core import card_answer as _ca

        phones = {p: r for p, r in push_pairs.all().items() if r.push}
        now = self._mono()
        with self._lock:
            self._phones, self._phones_at = bool(phones), now
        if not phones:
            return 0
        try:
            if self.sender.reconcile():  # rule 6: the holder notes the switch
                phones = {p: r for p, r in push_pairs.all().items() if r.push}
        except Exception as err:  # noqa: BLE001 - the look goes on
            push_sender._log("push channel: switch not noted (%s)", type(err).__name__)
        on = self.sender.is_on()
        noting = not on and self.sender.records()
        if not (on or noting):
            return 0
        if cards is None:
            got = self._cards()
            cards, gaps = got if isinstance(got, tuple) else (got, ())
            # Switched while the list was being read: as it is now, so a card
            # that opened after switching on is not noted as from before it.
            on = self.sender.is_on()
            noting = not on and self.sender.records()
            if not (on or noting):
                return 0
        gaps = [str(g) for g in gaps or ()]
        whole = not gaps
        presence = self._clock()
        wall = self.sender.clock()
        aids = {_ca.answer_id(c): c for c in cards}
        wake: List[float] = []
        with self._lock:
            for g in [g for g in self._gap_since if g not in gaps]:
                del self._gap_since[g]
            for g in gaps:
                self._gap_since.setdefault(g, now)
            young = [GAP_GRACE_S - (now - self._gap_since[g]) for g in gaps]
        young = [t for t in young if t > 0]
        wake.extend(young)
        held_kinds = [_gap_kinds(g) for g in gaps]

        def clear_held(kind: str) -> bool:
            return bool(young) or any(k is None or kind in k for k in held_kinds)

        # Rule 4: which cards on a phone (or owed a clear) are surely gone.
        on_phone = {a for r in phones.values() for a in r.cards.values()}
        owed = {a for r in phones.values() for a in r.clears}
        # Rule 2's notes leave with the card too.
        owed |= {a for r in phones.values() for a in list(r.backlog) + list(r.seen)}
        gone: Set[str] = set()
        with self._lock:
            for a in [a for a in self._absent if a in aids or a not in on_phone | owed]:
                del self._absent[a]
            for a in [a for a, t in self._answered.items() if now - t > 3600]:
                del self._answered[a]
            for a in on_phone | owed:
                if a in aids:
                    continue
                if a in self._answered:
                    gone.add(a)
                    continue
                if clear_held(_kind_of(a)):
                    self._absent.pop(a, None)  # a look that can't tell
                    continue
                first = self._absent.setdefault(a, now)
                if now - first >= CLEAR_AFTER_S:
                    gone.add(a)
                else:
                    wake.append(CLEAR_AFTER_S - (now - first))
        listed = {a: question(c) for a, c in aids.items() if _ca.relay_kind(c)}
        with self._lock:
            known = set(self._listed)
            booked = {
                a for r in phones.values() for a in list(r.backlog) + list(r.seen)
            }
            self._listed = (self._listed | set(listed)) & (set(listed) | booked)
        phones = self._note(phones, listed, gone, known, off=noting)
        if noting:  # rule 2: off, nothing is sent; what is listed is noted
            if not whole:
                wake.append(RECHECK_S)
            if wake:
                self._arm(max(0.0, min(wake)))
            return 0
        ready: List[Tuple[str, str, dict]] = []  # (answer id, relay kind, card)
        fit: Dict[str, Tuple[str, dict]] = {}  # may be pushed: (kind, card)
        with self._lock:
            self._last_look = now
            self._current = set(aids)
            for d in (self._first, self._held):
                for k in [k for k in d if k not in aids]:
                    if not clear_held(_kind_of(k)):
                        del d[k]
            for aid, card in aids.items():
                kind = _ca.relay_kind(card)
                if kind is None:
                    continue
                rule = rule_of(str(card.get("kind") or ""))
                if rule is not None and not self._quiet.rule_on(rule):
                    continue
                fit[aid] = (kind, card)
                first = self._first.setdefault(aid, now)
                if now - first < SETTLE_S:
                    wake.append(SETTLE_S - (now - first))
                    continue
                session = _session_of(card)
                if session and self._quiet.viewing(session, presence):
                    wake.append(HOLD_RECHECK_S)  # it waits while looked at
                    continue
                if session and self._quiet.away_hold(presence):
                    held = self._held.setdefault(aid, now)
                    left = self._quiet.hold_max() - (now - held)
                    if left > 0:
                        wake.append(min(HOLD_RECHECK_S, left))
                        continue
                else:
                    self._held.pop(aid, None)
                ready.append((aid, kind, card))
            here = set(self._here)
            self._here.update(aids)
            for a in [a for a in self._here if a not in aids and a not in on_phone]:
                self._here.discard(a)
        badge = _badge(cards) if whole else None
        computer = self._computer()
        n = 0
        for pid, rec in phones.items():
            batch, again = self._plan(
                pid, rec, aids, ready, fit, gone, badge, computer, now, wall, here
            )
            wake.extend(again)
            n += self._hand(pid, batch)
        if not whole:
            wake.append(RECHECK_S)  # the part that could not be read may answer
        if wake:
            self._arm(max(0.0, min(wake)))
        return n

    def _note(self, phones, listed, gone, known, *, off: bool):
        """Rule 2, per phone, on disk (only on a change): a card first listed
        while off goes in ``backlog``; one listed while on in ``seen``, so a
        restart or another holder never takes it for backlog; a card gone
        from the list leaves them; the same question under a new id (a
        restart's) keeps its place. Returns the phones as written."""
        out = dict(phones)
        for pid, rec in phones.items():
            args = (listed, gone, known, off)
            if _books(rec.backlog, rec.seen, *args) == (rec.backlog, rec.seen):
                continue

            def fn(r, args=args):
                r.backlog, r.seen = _books(r.backlog, r.seen, *args)

            if self._update(pid, fn):
                got = push_pairs.get(pid)
                if got is not None and got.push:
                    out[pid] = got
        return out

    def _plan(self, pid, rec, aids, ready, fit, gone, badge, computer, now, wall, here):
        """One phone's calls of this look, in order: the cards gone from the
        list leave the phone (and one that came back before its clear went
        is on it again), the clears owed, the cards to push. Returns
        ``(batch, seconds until something here may be tried again)``."""
        from backend.web.core import card_answer as _ca

        token = rec.sender_token
        batch: List[Tuple[Tuple[str, ...], Callable[[], None], bool]] = []
        again: List[float] = []
        leaving = {cid: a for cid, a in rec.cards.items() if a in gone}
        back = {
            a: question(aids[a])
            for a, tries in rec.clears.items()
            if tries == 0 and a in aids and _ca.card_id_of(a) not in rec.cards
        }
        if leaving or back:
            job = functools.partial(self._retire, pid, token, leaving, back, wall)
            key = (pid, "retire") + tuple(sorted(leaving)) + tuple(sorted(back))
            batch.append((key, job, False))
        owed = dict(rec.clears)
        for a in leaving.values():
            owed.setdefault(a, 0)
        for old, tries in owed.items():
            if old in aids or old in back or old not in gone:
                continue  # listed, or not surely gone yet: never cleared
            with self._lock:
                at = self._clear_at.get((pid, old), 0.0)
            if tries > 0 and at > now:
                again.append(at - now)
                continue
            job = functools.partial(self._clear, pid, token, old, badge)
            batch.append(((pid, "clear", old), job, True))
        only: List[Optional[bool]] = [None]

        def note(card):
            if only[0] is None:
                only[0] = self._answer_only(pid)
            return note_card(card, answer_only=only[0], computer=computer)

        # Rule 5: full counts the cards on the phone that are still listed.
        full = sum(1 for a in rec.cards.values() if a in aids)
        on_before = {d: a for c, a in rec.cards.items() for d in [rec.asks.get(c)] if d}
        for aid, kind, card in ready:
            cid = str(card.get("id") or "")
            if rec.cards.get(cid) == aid or aid in back:
                continue  # on the phone in this stay (rule 3)
            if aid in rec.backlog:
                continue  # first listed while the switch was off (rule 2)
            if full >= push_pairs.MAX_CARDS:
                continue  # the phone is full: it waits (rule 1 still holds)
            with self._lock:
                if (pid, "push", aid) in self._flight:
                    continue  # on its way already
            digest = question(card)
            quiet = False
            if aid in rec.left:  # cleared from this phone and back (rule 3)
                # A leave "in the future" (the wall clock was set back) holds
                # nothing back: a return beats silence.
                recent = [t for t in rec.left[aid] if 0 <= wall - t < RETURN_WINDOW_S]
                if len(recent) > RETURNS_PER_HOUR:
                    again.append(recent[0] + RETURN_WINDOW_S - wall)
                    continue
                quiet = True
            else:
                old = on_before.get(digest)
                quiet = bool(old and old not in aids and old not in here)
                if card.get("kind") in _ca.SAME_ASK:
                    # The same ask with newer numbers: on the phone, or just
                    # off it.
                    quiet = quiet or cid in rec.cards
                    quiet = quiet or any(
                        _ca.card_id_of(a) == cid
                        and any(0 <= wall - t < REPLACED_S for t in times)
                        for a, times in rec.left.items()
                    )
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
                quiet,
                digest,
                wall,
            )
            batch.append(((pid, "push", aid), job, True))
            full += 1
        return batch, again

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

    def _retire(self, pid, token, leaving, back, wall) -> None:
        """Cards surely gone leave the phone (their clears owed); a card
        back in the list before its clear went is on the phone still."""
        from backend.web.core import card_answer as _ca

        def fn(r):
            if not (r.push and r.sender_token == token):
                return
            for cid, old in leaving.items():
                if r.cards.get(cid) == old:
                    del r.cards[cid]
                    r.asks.pop(cid, None)
                    r.clears.setdefault(old, 0)
                    _left(r, old, wall)
            for aid, digest in back.items():
                cid = _ca.card_id_of(aid)
                if r.clears.get(aid) == 0 and cid not in r.cards:
                    del r.clears[aid]
                    r.cards[cid] = aid
                    r.asks[cid] = digest
            _trim(r, wall)

        self._update(pid, fn)

    def _push(
        self, pid, token, cid, aid, kind, note, badge, thread, quiet, digest, wall
    ):
        """One card to one phone: recorded on disk first, then sent, whatever
        the answer (rule 3; CONTRACT §4, §4.6: drop, never retry). Nothing
        goes when the record can't be saved or the card was answered
        meanwhile. The sound is taken at the call, and kept only when the
        relay took it (rule 8)."""
        if self._asked(aid) is False:
            return
        claimed = [False]
        before: Dict[str, Any] = {}

        def fn(r):
            if not (r.push and r.sender_token == token):
                return
            if r.cards.get(cid) == aid:
                return
            old = r.cards.get(cid)
            before.update(
                old=old,
                ask=r.asks.get(cid),
                cleared=r.clears.get(aid),
                old_clear=r.clears.get(old) if old else None,
                old_left=list(r.left.get(old, ())) if old else None,
            )
            if old is not None:  # the card asks something else now
                r.clears.setdefault(old, 0)
                _left(r, old, wall)
            r.cards[cid] = aid
            r.asks[cid] = digest
            r.clears.pop(aid, None)  # sent again: no clear owed for it now
            _trim(r, wall)
            claimed[0] = True

        if not self._update(pid, fn) or not claimed[0]:
            return
        if not quiet:
            with self._lock:
                last = self._loud_at.get(pid)
                quiet = last is not None and self._mono() - last < LOUD_EVERY
        a = self.sender.card_now(
            pid, kind, note, badge=badge, thread=thread, quiet=quiet
        )
        if push_sender.unsent(a):  # no request left: as if never tried (rule 1)
            self._unclaim(pid, token, cid, aid, before)
            return
        if not quiet and a.result is push_sender.Result.SENT:
            with self._lock:
                self._loud_at[pid] = self._mono()

    def _unclaim(self, pid, token, cid, aid, before) -> None:
        """Undo :meth:`_push`'s record of a push no request left for, so a
        later look tries it (rule 1)."""

        def fn(r):
            if not (r.push and r.sender_token == token) or r.cards.get(cid) != aid:
                return
            old = before.get("old")
            if old is None:
                del r.cards[cid]
                r.asks.pop(cid, None)
            else:
                r.cards[cid] = old
                if before.get("ask") is not None:
                    r.asks[cid] = before["ask"]
                if before.get("old_clear") is None:
                    r.clears.pop(old, None)
                else:
                    r.clears[old] = before["old_clear"]
                if before.get("old_left"):
                    r.left[old] = before["old_left"]
                else:
                    r.left.pop(old, None)
            if before.get("cleared") is not None:
                r.clears[aid] = before["cleared"]

        self._update(pid, fn)
        self._arm(RECHECK_S)

    def _clear(self, pid, token, old, badge) -> None:
        """One try of a clear owed (at most :data:`CLEAR_TRIES`, spaced by
        :data:`CLEAR_SPACING`), counted on disk before the call. Done when
        the relay took it, the phone has no keys or is held, or the tries
        are spent. Never while the card is listed (rule 4)."""
        R = push_sender.Result
        if self._asked(old) is not False:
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
        if push_sender.unsent(a) and a.result is not R.NO_PUSH:

            def unclaim(r):
                if r.clears.get(old) == tries[0]:
                    r.clears[old] = tries[0] - 1  # no request left: no try spent

            self._update(pid, unclaim)
            with self._lock:
                self._clear_at[(pid, old)] = self._mono() + RECHECK_S
            self._arm(RECHECK_S)
            return
        if a.result in (R.SENT, R.NO_PUSH, R.GONE, R.INVALID) or (
            tries[0] >= CLEAR_TRIES
        ):

            def done(r):
                if r.clears.get(old) == tries[0]:
                    r.clears.pop(old, None)

            self._update(pid, done)
            with self._lock:
                self._clear_at.pop((pid, old), None)
                self._answered.pop(old, None)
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
                if asked or (beat and self.sender.has_address()):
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
        """Subscribe to ``decisions.changed`` and to the phone's answers
        (core.card_answer, rule 4). Idempotent."""
        from backend.web.core import card_answer as _ca
        from backend.web.core import decisions as _decisions
        from backend.web.core import events as _events

        with self._lock:
            if self._unsub is not None:
                return

        def cb(envelope: dict) -> None:
            if envelope.get("event") == _decisions.EVENT:
                self.on_event(envelope)

        unsub = _events.BUS.subscribe(cb)
        _ca.ON_ANSWERED.append(self.answered)
        push_sender.ON_SWITCH.append(self.poke)  # a look follows switching on

        def both() -> None:
            unsub()
            for hooks, fn in (
                (_ca.ON_ANSWERED, self.answered),
                (push_sender.ON_SWITCH, self.poke),
            ):
                try:
                    hooks.remove(fn)
                except ValueError:
                    pass

        with self._lock:
            self._unsub = both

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
