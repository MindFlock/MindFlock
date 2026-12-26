"""Reference clients for the relay (CONTRACT.md §4, §5): the computer's and the phone's.

These are what the tests drive, and what T-153 (computer) and T-157/T-158
(phone) follow. They are transport-agnostic: give them ``post(url, headers,
body) -> (status, response headers, body)``; the computer's backend can wire
aiohttp, the tests wire the relay app in memory.

The computer's calls return an ``Answer``: one ``Result`` per action CONTRACT.md
§4 asks of the caller, the relay's error code, and ``Retry-After`` when the
relay sent one.

The off switch (CONTRACT.md §6) is ``is_on``: a callable read at the moment of
each call, before anything touches the network. When it says off,
``ComputerClient`` returns ``Result.OFF`` and makes no request at all, not even
an unregister. The one thing it keeps is a proving clear that is due: kept,
not sent, until the switch is on (§6.3).

Proving a registration (CONTRACT.md §4.1): the relay deletes a registration
a day after it started unless Apple accepts a notification for it. The
computer keeps "needs proving" (``unproven``) on disk from the moment of
pairing and of switching on, and after a ``404 not_registered`` or ``410``,
until a ``/v1/send`` is answered ``202``; nothing else clears it. While it
is set, ``tick`` sends a ``clear``: at once after pairing, switching on, or
the phone's word ``proven: false``; ``PROVE_RETRY`` after a try that failed;
``DAILY_TRY`` (23 hours) after one answered 404 or 410. Every ``/v1/send``
counts as a try. The tries stop ``STOP_AFTER`` (30 days) after the last
``202`` or word, and start again at the phone's next word. The phone's word
(``PhoneClient.tell`` → ``ComputerClient.phone_registered``) ends a hold
after a ``410``; ``proven: true`` changes nothing else.

The switch is a state (§6): the computer reports its current value at every
contact with a phone, and the phone acts on any difference from what it last
acted on (``PhoneClient.heard_switch``). The phone's unregister (§4.2): owed
until ``200``. Switching on again cancels one owed for switching off;
removing the computer is final, and its unregister is never cancelled.

A phone that pairs again with the same computer (CONTRACT.md §2.9) replaces
its old pairing there: ``replace_pairing``.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Tuple

from . import e2e

Post = Callable[
    [str, Dict[str, str], bytes], Awaitable[Tuple[int, Mapping[str, str], bytes]]
]

#: Lifetimes the computer puts inside each message (the phone enforces them).
NOTIFY_TTL = 86400
ACTIVITY_TTL = 8 * 3600
#: After a /v1/send answered 404 not_registered or 410, the next proving
#: clear is due this many seconds later, and so on about once a day
#: (CONTRACT.md §4.1). It goes at or up to ``TRY_LATE`` after it is due, so
#: two tries are at most 23 h 5 min apart: less than the relay's day for an
#: unproven registration (86 400 s) by 55 minutes, and every registration
#: made after one try is still there at the next, purge or no purge.
DAILY_TRY = 23 * 3600
#: How late a due try may go: T-153 checks at least once a minute, or sets a
#: timer for the due time; a sleeping computer is the exception (§4.1).
TRY_LATE = 300
#: A proving clear that got no answer, or 502, 503, 408 or 429, is tried
#: again after this many seconds (or ``Retry-After``, if longer).
PROVE_RETRY = 600
#: Proving tries stop this many seconds after the last 202 or word from the
#: phone, and start again at its next word: a phone that is gone for good
#: is not sent a clear every day for ever.
STOP_AFTER = 30 * 86400


class Result(Enum):
    """What the computer does next (CONTRACT.md §4, the answer table)."""

    SENT = "sent"
    OFF = "off"  # the switch is off: nothing was sent
    #: 404 not_registered: show "Your phone is not set up for notifications".
    NOT_REGISTERED = "not_registered"
    #: 404 no_activity: stop updating this Live Activity; the phone is fine.
    NO_ACTIVITY = "no_activity"
    #: 409 no_start_address / too_many_activities: do not start one by push.
    NO_LIVE_ACTIVITY = "no_live_activity"
    #: 410 gone: hold this phone's pushes until the phone's word or a 202
    #: (a daily clear tries). Also the answer for a push held that way
    #: (status 0: not sent).
    GONE = "gone"
    #: 429: drop this push; send nothing to this pairing before ``retry_after``.
    RATE_LIMITED = "rate_limited"
    #: 408: the body was too slow; drop this call.
    TIMEOUT = "timeout"
    #: 503: the relay is at its limit of requests at once, its database is
    #: busy, or it is full; drop this push.
    BUSY = "busy"
    #: 400, 401, 413: a mistake in the caller's code; never retry it.
    INVALID = "invalid"
    #: 502 apple, or any other answer: drop this push.
    FAILED = "failed"


@dataclass(frozen=True)
class Answer:
    """One call's outcome. Compares equal to its ``Result``."""

    result: Result
    status: int = 0
    #: The relay's error code ("" for none): always from its fixed list.
    code: str = ""
    #: Seconds from ``Retry-After``, if the relay sent it (429, 503 busy).
    retry_after: Optional[int] = None

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Result):
            return self.result is other
        if isinstance(other, Answer):
            return (self.result, self.status, self.code, self.retry_after) == (
                other.result,
                other.status,
                other.code,
                other.retry_after,
            )
        return NotImplemented

    def __hash__(self) -> int:
        return hash(self.result)


OFF = Answer(Result.OFF)
#: A push held after a 410 (CONTRACT.md §4.1): nothing was sent.
HELD = Answer(Result.GONE)


def _error_code(body: bytes) -> str:
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return ""  # uvicorn's own 503 is plain text
    code = data.get("error") if isinstance(data, dict) else None
    return code if isinstance(code, str) else ""


def _retry_after(headers: Mapping[str, str]) -> Optional[int]:
    value = next((v for k, v in headers.items() if k.lower() == "retry-after"), "")
    return int(value) if value.isdigit() else None


def answer(status: int, headers: Mapping[str, str], body: bytes) -> Answer:
    """Read one relay answer the way CONTRACT.md §4 says to act on it."""
    code = _error_code(body) if status >= 400 else ""
    if status in (200, 202):
        result = Result.SENT
    elif status == 404:
        result = Result.NO_ACTIVITY if code == "no_activity" else Result.NOT_REGISTERED
    elif status == 409:
        result = Result.NO_LIVE_ACTIVITY
    elif status == 410:
        result = Result.GONE
    elif status == 429:
        result = Result.RATE_LIMITED
    elif status == 408:
        result = Result.TIMEOUT
    elif status == 503:
        result = Result.BUSY
    elif status in (400, 401, 413):
        result = Result.INVALID
    else:
        result = Result.FAILED
    retry = _retry_after(headers) if status in (429, 503) else None
    return Answer(result, status, code, retry)


def _headers(token: str) -> Dict[str, str]:
    return {"authorization": f"Bearer {token}", "content-type": "application/json"}


@dataclass
class ComputerClient:
    """The computer's side: send notifications and Live Activity changes."""

    base_url: str
    keys: e2e.PushKeys
    post: Post
    is_on: Callable[[], bool]
    #: Per activity id, the last ``seq`` sent. T-153 keeps this with the
    #: activity id on disk, so it survives a restart (CONTRACT.md §3.3).
    seqs: Dict[str, int] = field(default_factory=dict)
    #: The last 410 holds this phone's pushes: nothing but the proving clear
    #: goes until the phone's word or a ``/v1/send`` answered 202.
    gone: bool = False
    #: "Needs proving": the relay may hold, or soon hold, a registration for
    #: this pairing that no notification has proven, which it deletes a day
    #: after it started. True from the moment of pairing (a new client) and
    #: of switching on, set again by the word ``proven: false`` and by a 404
    #: not_registered or 410; cleared only by a ``/v1/send`` answered 202.
    unproven: bool = True
    #: When the next proving clear is due: ``retry_in`` seconds after
    #: ``tried_at`` (wall clock); None: due at once. A clock that steps back
    #: before ``tried_at`` makes it due at once rather than late.
    tried_at: Optional[float] = None
    retry_in: float = 0.0
    #: The last 202 or word from the phone, or the pairing or switching on:
    #: tries stop ``STOP_AFTER`` after it. None: set at the first ``tick``.
    heard_at: Optional[float] = None
    clock: Callable[[], float] = time.time

    # ``gone``, ``unproven``, ``tried_at``, ``retry_in`` and ``heard_at`` are
    # storage: T-153 keeps them with the pairing on disk, so a restart
    # neither forgets a proof that is owed nor restarts a day.

    def held(self) -> bool:
        """True while this phone's pushes are held after a 410."""
        return self.gone

    def due(self) -> bool:
        """True when a proving clear should go now (``tick``)."""
        if not self.unproven:
            return False
        now = self.clock()
        if self.heard_at is None:
            self.heard_at = now
        if now - self.heard_at >= STOP_AFTER:  # quiet for 30 days: stop
            return False
        if self.tried_at is None:  # needs proving, never tried: go now
            return True
        return not (self.tried_at <= now < self.tried_at + self.retry_in)

    def switched_on(self) -> None:
        """T-153 calls this when the person turns the relay switch on (and a
        new pairing starts the same way): needs proving, due at once, since
        the relay may have deleted or never had this phone's registration."""
        self.unproven, self.tried_at, self.heard_at = True, None, self.clock()

    def _schedule(self, seconds: float) -> None:
        self.tried_at, self.retry_in = self.clock(), seconds

    def _after_send(self, result: Answer) -> None:
        """What one ``/v1/send`` answer means for proving and the hold. A
        Live Activity's answer means nothing here: it reaches another push
        address and proves nothing (CONTRACT.md §4.4)."""
        r = result.result
        if r is Result.SENT:
            self.gone = self.unproven = False
            self.tried_at, self.heard_at = None, self.clock()
        elif r in (Result.GONE, Result.NOT_REGISTERED):
            # The relay holds no registration: the phone's next one is new and
            # unproven, and the phone's word about it may be lost, so a clear
            # is tried about a day from now, and so on (DAILY_TRY).
            self.unproven = True
            self.gone = self.gone or r is Result.GONE
            self._schedule(DAILY_TRY)
        elif self.unproven:
            if r is Result.INVALID:  # a bug in this code: not retried soon
                self._schedule(DAILY_TRY)
            else:  # 502, 503, 408, 429, other: the proof is still owed
                self._schedule(max(PROVE_RETRY, result.retry_after or 0))

    async def _call(
        self,
        path: str,
        body: Dict[str, Any],
        *,
        holds: bool = True,
        notify: bool = False,
    ) -> Answer:
        if not self.is_on():  # read now, every call; never cached
            return OFF
        if holds and self.held():
            return HELD
        status, headers, raw = await self.post(
            self.base_url.rstrip("/") + path,
            _headers(self.keys.sender_token),
            json.dumps(body, separators=(",", ":")).encode(),
        )
        result = answer(status, headers, raw)
        if notify:
            self._after_send(result)
        return result

    async def _prove(self, now: Optional[float]) -> Answer:
        # Scheduled before the call: one that gets no answer (a network
        # error) is tried again in PROVE_RETRY, the switch being off too, and
        # a second caller meanwhile finds nothing due.
        self._schedule(PROVE_RETRY)
        return await self.send_card("clear", {"id": ""}, now=now, prove=True)

    async def phone_registered(
        self, proven: bool, *, now: Optional[float] = None
    ) -> Optional[Answer]:
        """The phone said, through the computer's own API (T-153), that a
        register for this pairing was answered 200, and whether that answer
        said ``proven`` (CONTRACT.md §4.1).

        Ends any hold after a 410 and restarts the 30 days. ``proven: true``
        does nothing more: the word may be older than a 410 the computer has
        seen since, so it never clears "needs proving" or moves its timer.
        ``proven: false`` sets "needs proving" and sends one ``clear`` now."""
        self.gone, self.heard_at = False, self.clock()
        if proven:
            return None
        self.unproven = True
        return await self._prove(now)

    async def tick(self, *, now: Optional[float] = None) -> Optional[Answer]:
        """T-153 calls this for each pairing at least once a minute (or on a
        timer set for the due time): a due clear goes at or just after its
        time, at most ``TRY_LATE`` late. Due: at once after pairing,
        switching on or ``proven: false``; ``DAILY_TRY`` after a 404
        not_registered or 410; ``PROVE_RETRY`` (or ``Retry-After``) after a
        try that failed; never ``STOP_AFTER`` after the last 202 or word."""
        if not self.due():
            return None
        return await self._prove(now)

    async def send_card(
        self,
        kind: str,
        card: Dict[str, Any],
        *,
        badge: Optional[int] = None,
        thread: Optional[str] = None,
        now: Optional[float] = None,
        prove: bool = False,
    ) -> Answer:
        """One notification. Everything readable goes inside the sealed blob.
        ``prove``: the proving clear, which goes through a hold."""
        if not self.is_on():
            return OFF
        body: Dict[str, Any] = {"kind": kind, "card": card}
        if badge is not None:
            body["badge"] = badge
        if thread is not None:
            body["thread"] = thread
        message = e2e.new_message(body, ttl=NOTIFY_TTL, now=now)
        blob = e2e.seal(self.keys, e2e.aad_notify(kind), message, e2e.NOTIFY_SIZES)
        return await self._call(
            "/v1/send", {"kind": kind, "c": blob}, holds=not prove, notify=True
        )

    async def send_clear(self, card_id: str, *, now: Optional[float] = None) -> Answer:
        """A card was answered elsewhere: a background push whose sealed card
        holds only its id (CONTRACT.md §3.3)."""
        return await self.send_card("clear", {"id": card_id}, now=now)

    async def activity(
        self,
        event: str,
        activity_id: str,
        state: Dict[str, Any],
        attributes: Optional[Dict[str, Any]] = None,
        now: Optional[float] = None,
    ) -> Answer:
        """Start, update or end a Live Activity. ``activity_id``: 32 random hex.

        Every state is sealed with the activity id (in its AAD and inside), the
        event, and ``seq``: 0 at the start, one more for each later state, so
        the phone shows only the newest (e2e.ActivityView)."""
        if not self.is_on():
            return OFF
        seq = 0 if event == "start" else self.seqs.get(activity_id, -1) + 1
        self.seqs[activity_id] = seq
        if event == "end":
            del self.seqs[activity_id]
        msg = e2e.new_message(
            {"aid": activity_id, "event": event, "seq": seq, "state": state},
            ttl=ACTIVITY_TTL,
            now=now,
        )
        body: Dict[str, Any] = {
            "event": event,
            "c": e2e.seal(
                self.keys,
                e2e.aad_activity_state(activity_id),
                msg,
                e2e.ACTIVITY_SIZES,
            ),
        }
        if event == "start":
            attrs = e2e.new_message(
                {"aid": activity_id, **(attributes or {})}, ttl=ACTIVITY_TTL, now=now
            )
            body["a"] = e2e.seal(
                self.keys, e2e.AAD_ACTIVITY_ATTRIBUTES, attrs, e2e.ACTIVITY_SIZES
            )
        else:
            body["activity_id"] = activity_id
        return await self._call("/v1/activity/send", body)

    async def unregister(self) -> Answer:
        """When the person signs this phone out on the computer (switch on
        only). Never held: a deletion goes even after a 410."""
        return await self._call("/v1/unregister", {}, holds=False)


def new_activity_id() -> str:
    return os.urandom(16).hex()


async def replace_pairing(
    pairings: Dict[bytes, ComputerClient],
    pairing: e2e.ComputerPairing,
    new: Optional[ComputerClient],
) -> Optional[Answer]:
    """The computer's side of a pairing that succeeded (CONTRACT.md §2.9).

    Only a pairing with push (row 9 of §2.7) carries the phone's uid, which
    the phone's key proof covered; it replaces a pairing the computer holds
    for that uid: the old pairing's unregister is sent once with its own
    sender token (nothing when the switch is off: the relay deletes a
    registration nobody uses 30 days after its last use), then its keys are
    forgotten and its proving tries end with it. T-151 also revokes the old
    pairing's phone credential. In every other row (``pairing.phone_uid`` is
    None) nothing is replaced or revoked: both pairings stay, and the person
    signs the old one out in Settings › Your phone. Returns the old
    unregister's answer, or None when nothing was replaced."""
    if pairing.phone_uid is None or new is None:
        return None
    old = pairings.get(pairing.phone_uid)
    pairings[pairing.phone_uid] = new
    if old is None:
        return None
    return await old.unregister()


@dataclass
class PhoneClient:
    """The phone's side, for tests and as the reference for the Swift app.

    One per pairing. ``owed_tell``, ``unregister_owed``, ``off``,
    ``removed`` and ``dropped`` are storage, not process memory: on a phone
    they live in the app group with the pairing, so a relaunch keeps what is
    still owed."""

    base_url: str
    #: None once the pairing is dropped (``drop``): its keys are deleted.
    keys: Optional[e2e.PushKeys]
    post: Post
    #: Tells this pairing's computer, through its own API (T-153), that a
    #: register was answered 200 and whether it said ``proven``:
    #: ``tell(proven)`` returns True once the computer has it
    #: (``ComputerClient.phone_registered``).
    tell: Optional[Callable[[bool], Awaitable[bool]]] = None
    #: A word the computer has not had yet: None, or its ``proven`` (the
    #: latest register's answer: it says what the relay holds now).
    owed_tell: Optional[bool] = None
    #: Set when the phone starts to unregister this pairing; cleared by 200,
    #: and by switching the relay on again unless the computer was removed.
    unregister_owed: bool = False
    #: The switch state the phone last acted on (CONTRACT.md §6): True after
    #: it heard "off" and unregistered, False after "on".
    off: bool = False
    #: The person removed this computer: final, its unregister is never
    #: cancelled and the pairing never registers again.
    removed: bool = False
    #: The phone dropped this pairing (CONTRACT.md §2.8, §2.9): a newer one
    #: with the same computer replaced it, or the computer said this phone was
    #: signed out. Its keys are deleted and it makes no call again, but for the
    #: unregister of a replaced pairing (``retired_token``).
    dropped: bool = False
    #: A replaced pairing's sender token, kept for its unregister alone and
    #: deleted when the relay answers it 200.
    retired_token: Optional[str] = field(default=None, repr=False)

    def drop(self) -> None:
        """Delete this pairing's keys and token and anything it still owed (a
        word, an unregister); it never registers or calls again."""
        self.dropped, self.keys, self.retired_token = True, None, None
        self.owed_tell, self.unregister_owed = None, False

    async def retire(self) -> None:
        """A newer pairing with the same computer replaced this one: its keys
        are deleted now and it makes no other call, but it still owes the
        relay an unregister, called again at every launch until it gets 200
        (the computer may go on pushing to this registration, so it would not
        lapse by itself). Then its token goes too. Never raises for a failed
        call."""
        if self.dropped:
            return
        token = self.keys.sender_token if self.keys else None
        self.drop()
        self.retired_token, self.unregister_owed = token, token is not None
        await self._retired_unregister()

    async def _retired_unregister(self) -> None:
        if self.retired_token is None:
            return
        try:
            status, _, _ = await self.post(
                self.base_url.rstrip("/") + "/v1/unregister",
                _headers(self.retired_token),
                b"{}",
            )
        except Exception:  # the relay cannot be reached: at the next launch
            return
        if status == 200:
            self.retired_token, self.unregister_owed = None, False

    def signed_out(self) -> None:
        """The computer answered this phone with ``"signed_out": true``: it
        signed this pairing out (§2.8) and sent the unregister itself."""
        self.drop()

    async def _call(self, path: str, body: Dict[str, Any]) -> Tuple[int, bytes]:
        if self.dropped or self.keys is None:  # a dropped pairing calls nothing
            return 0, b""
        status, _, raw = await self.post(
            self.base_url.rstrip("/") + path,
            _headers(self.keys.sender_token),
            json.dumps(body, separators=(",", ":")).encode(),
        )
        return status, raw

    async def register(
        self,
        device_token: str,
        env: str = "production",
        la_start_token: Optional[str] = None,
    ) -> int:
        """Register this pairing's push addresses (CONTRACT.md §4.1). After
        a 200 the phone must tell the computer (``contact_computer``) whether
        the answer said ``proven``. Never while an unregister is owed or the
        relay is off or the computer removed: returns 0 and sends nothing."""
        if self.dropped or self.removed or self.off or self.unregister_owed:
            return 0
        body: Dict[str, Any] = {"env": env, "device_token": device_token}
        if la_start_token:
            body["la_start_token"] = la_start_token
        status, raw = await self._call("/v1/register", body)
        if status == 200:
            try:
                proven = json.loads(raw).get("proven") is True
            except (ValueError, AttributeError):
                proven = False  # an answer without it: prove it to be safe
            self.owed_tell = proven
            await self.contact_computer()
        return status

    async def launch(
        self,
        device_token: str,
        env: str = "production",
        la_start_token: Optional[str] = None,
    ) -> None:
        """What the phone does for this pairing at every launch: an owed
        unregister first, then a register unless the relay is off or the
        computer removed, then any word still owed. A dropped pairing does
        nothing but the unregister a replaced one still owes."""
        if self.dropped:
            await self._retired_unregister()
            return
        if self.unregister_owed:
            await self.unregister()
        if not (self.removed or self.off):
            await self.register(device_token, env, la_start_token)
        await self.contact_computer()

    async def heard_switch(
        self,
        on: bool,
        device_token: str,
        env: str = "production",
        la_start_token: Optional[str] = None,
    ) -> int:
        """Every answer of the computer's API to this phone carries the
        computer's switch as it is now (CONTRACT.md §6); the phone acts on any
        difference from what it last acted on, and on nothing else. Returns
        the status of the call it made, or 0 for none."""
        if self.dropped or on == (not self.off):
            return 0
        if on:
            return await self.relay_on(device_token, env, la_start_token)
        return await self.relay_off()

    async def relay_off(self) -> int:
        """The computer's switch is off (CONTRACT.md §6.4)."""
        self.off = True
        return await self.unregister()

    async def relay_on(
        self,
        device_token: str,
        env: str = "production",
        la_start_token: Optional[str] = None,
    ) -> int:
        """The computer's switch is on again: this cancels an unregister still
        owed for switching it off, then registers. Never for a removed
        computer (returns 0)."""
        if self.removed or self.dropped:
            return 0
        self.off, self.unregister_owed = False, False
        return await self.register(device_token, env, la_start_token)

    async def remove(self) -> int:
        """The person removed this computer (or signed out): final."""
        self.removed = True
        self.owed_tell = None
        return await self.unregister()

    async def contact_computer(self) -> None:
        """Call after every register and at every contact with this pairing's
        computer: hands over a tell that is still owed (CONTRACT.md §4.1)."""
        if self.owed_tell is None or self.tell is None or self.removed or self.dropped:
            return
        try:
            told = await self.tell(self.owed_tell)
        except Exception:  # the computer cannot be reached: tell it next time
            told = False
        if told:
            self.owed_tell = None

    async def activity_token(self, activity_id: str, token: str) -> int:
        status, _ = await self._call(
            "/v1/activity/token", {"activity_id": activity_id, "token": token}
        )
        return status

    async def unregister(self) -> int:
        """Delete this pairing's data at the relay (CONTRACT.md §4.2). The
        phone keeps the pairing's sender token and calls again, after
        ``Retry-After`` or at its next launch at the latest, until it gets
        200; ``unregister_owed`` says one is still owed."""
        if self.dropped:
            return 0
        self.unregister_owed = True
        status, _ = await self._call("/v1/unregister", {})
        if status == 200:
            self.unregister_owed = False
        return status


async def phone_paired(
    pairings: List[Tuple[str, PhoneClient]],
    fingerprint: str,
    new: PhoneClient,
    *,
    identity_proven: bool,
) -> List[PhoneClient]:
    """The phone's side of a pairing that completed, in any row of CONTRACT.md
    §2.7 that pairs (§2.9): one pairing per computer, known by the computer's
    identity fingerprint. ``identity_proven``: the phone checked that
    computer's signed hello for the address it paired with, and that address
    is in the hello's signed list. Only then is every pairing the phone already
    holds for that fingerprint retired (``PhoneClient.retire``): a fingerprint
    is public, so a made-up code can name another computer's. Otherwise both
    pairings stay. Returns the retired pairings."""
    old: List[PhoneClient] = []
    if identity_proven:
        for known, pairing in pairings:
            if known == fingerprint and pairing is not new and not pairing.dropped:
                old.append(pairing)
    pairings.append((fingerprint, new))
    for pairing in old:
        await pairing.retire()
    # A retired pairing stays listed only while its unregister is owed.
    pairings[:] = [p for p in pairings if not p[1].dropped or p[1].unregister_owed]
    return old
