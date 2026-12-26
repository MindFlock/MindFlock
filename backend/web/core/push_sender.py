"""The computer's push sender for the MindFlock iPhone app (T-153).

It talks to the push relay exactly as ``relay/CONTRACT.md`` §4 and §6 say,
and to nobody while the switch is off. The reference it follows state for
state is ``relay/mindflock_relay/client.py`` (``ComputerClient``, ``answer``,
``Result``); ``tests/unit/test_push_sender.py`` drives both on the same
answers and checks they agree.

**The switch and the address** (settings ``notifications.app_push``, on by
default, and ``notifications.app_push_relay``, empty by default;
``MINDFLOCK_PUSH_RELAY`` sets the address for tests and self-hosters). Both
are this computer's own and never synced. An empty address means nothing is
ever called: no relay is hosted yet, so none is shipped or guessed. An
address is ``https://`` (plain ``http://`` only for a loopback host), with
no user name, password, query or fragment; a bad one is refused with one
sentence (:func:`check_relay_address`) and treated as none. The switch is
on only while the setting is on AND an address is known
(:func:`switch_on`, what ``X-MindFlock-Push`` reports).

:func:`switch_on` and :func:`relay_address` read no file per call: the
settings store's own process cache, plus a ``stat`` of ``settings.json`` at
most every :data:`RECHECK_S` seconds, so a save in this process is seen at
once and one by another process within a few seconds. The sender itself
reads the switch at the moment of each call with a fresh ``stat``, before
sealing and again just before the connection opens (§6.2).

**Off means off** (§6): from the moment the setting is saved the sender
starts no request of any kind (no send, no unregister, no test, not even a
DNS lookup). The one thing kept while off is a proving ``clear`` that falls
due: it is rescheduled, not sent, as the reference does, and switching on
makes every pairing "need proving", due at once.

**State** lives with each pairing in :mod:`backend.web.core.push_pairs` on
disk (``gone``, ``unproven``, ``tried_at``, ``retry_in``, ``heard_at``, and
this module's ``quiet_until``, ``last_ok_at``, ``last_problem``,
``off_seen``), so a restart neither forgets a proof that is owed nor starts
a day again. A proving try is scheduled on disk before its call, so a second
sender (another server on the same home) finds nothing due meanwhile.

**Calls.** Every call runs on a small pool of worker threads, never on the
event loop: at most :data:`MAX_CALLS` at once in all, one at a time per
pairing (a later push for a pairing waits behind its call in flight, at
most :data:`MAX_WAITING` of them, each re-checked when it runs; nothing is
kept beyond that or for later, and nothing is retried that the contract
says to drop). Short timeouts (:data:`TIMEOUT_S`); redirects are never
followed (``http.client`` does not follow them; a redirect would carry the
sender token elsewhere) and read as a failed push. **Proxy settings are
deliberately not used** (``HTTPS_PROXY`` and the like): the sender token is
the pairing's credential at the relay, a proxy that inspects TLS would read
it, and "off means no request" is only checkable with no other party in the
way. The ntfy channel's client behaves the same (aiohttp ignores the proxy
environment by default).

**Each answer** of §4's table (:func:`answer`, :class:`Result`): ``202``
clears "needs proving" and the hold; ``410`` holds this phone's pushes
(only the proving ``clear`` goes) until the phone's word or a ``202``;
``404 not_registered`` shows "not set up" on the phone's row (not for the
proving clear's own 404); both make a proving ``clear`` due a day later;
``429`` drops the push and pauses this pairing until ``Retry-After``;
``408``, ``502``, ``503``, ``500`` and a network failure drop the push;
``400``, ``401``, ``413`` are bugs, never retried.

**Nothing secret is logged** or put in an exception text, an event or the
status: no key, sender token, uid, push address or card text. Log lines
name a phone id and an answer code at most.

**One sender per MindFlock home** (:class:`Lease`): two servers on one
home share the pairings, so both would push every card and clear each
other's. The first to need the relay takes a non-blocking OS lock,
``push_sender.lock`` beside ``phone_push.json``, and holds it for the life
of its process (:func:`backend.ticket_ingestion.singleton.take`, the
pipeline's own pattern); the other sends nothing at all (cards, clears,
Live Activities, proving), tries again every :data:`LEASE_RETRY` seconds,
and takes over when the holder ends. Its Settings status says so in one
sentence (:data:`ELSEWHERE`). Nothing takes the lock while the switch is
off or no relay address is set.

**Timer.** :meth:`Sender.start` runs a thread that checks every
:data:`CHECK_EVERY` seconds (a proving ``clear`` goes at most ``TRY_LATE``
= 300 s after it is due); the notify app addon starts it with the server's
lifespan, never under pytest unless a test asks. With no phone holding push
keys a check is one ``stat``. Nothing starts at import.
"""

from __future__ import annotations

import concurrent.futures
import http.client
import ipaddress
import json
import logging
import os
import ssl
import threading
import time
import urllib.parse
from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import (
    Any,
    Callable,
    Container,
    Deque,
    Dict,
    List,
    Mapping,
    Optional,
    Set,
    Tuple,
)

from backend.web.core import push_e2e, push_pairs

_logger = logging.getLogger("mindflock.push")

#: The relay address for tests and self-hosters; wins over the setting.
ENV_RELAY = "MINDFLOCK_PUSH_RELAY"

# --- the contract's numbers (relay/CONTRACT.md §4.1; client.py) ---------------
NOTIFY_TTL = push_e2e.NOTIFY_TTL
#: After a /v1/send answered 404 not_registered or 410: the next proving
#: clear is due this much later (23 hours), and so on about once a day.
DAILY_TRY = 23 * 3600
#: How late a due try may go; the timer checks well within it.
TRY_LATE = 300
#: A proving clear that failed (502, 503, 500, 408, 429, no answer, off) is
#: tried again after this many seconds, or ``Retry-After`` if longer.
PROVE_RETRY = 600
#: Proving tries stop this long after the last 202 or word from the phone.
STOP_AFTER = 30 * 86400

# --- this sender's own limits ----------------------------------------------------
#: Calls to the relay in flight at once, all pairings together.
MAX_CALLS = 4
#: Pushes for one pairing waiting behind its call in flight; more are dropped.
MAX_WAITING = 8
#: Seconds a key record may lack its phone (a pairing being made) before its
#: keys are dropped as a sign-out that did not finish.
ORPHAN_AFTER = 600.0
#: Seconds for connecting and for each read of one call.
TIMEOUT_S = 5.0
#: Bytes of an answer read at most (the relay's are tiny JSON).
MAX_ANSWER = 4096
#: A 429 without a usable ``Retry-After`` pauses the pairing this long.
DEFAULT_PAUSE = 60
#: A 429's pause is kept at most this long. More left than this means the
#: wall clock was set back since: the pause is over (every wait ends; at
#: worst one call meets a fresh 429).
MAX_PAUSE = 3600
#: How often the timer checks for a due proving clear (well under TRY_LATE).
CHECK_EVERY = 60.0
#: How often :func:`switch_on` looks at settings.json for another process's
#: change (a ``stat``, no read unless it changed).
RECHECK_S = 2.0
#: The test notification: one per phone this often at most.
TEST_EVERY = 10.0
#: How often a server without the lease tries to take it (seconds).
LEASE_RETRY = 5.0
#: The relay problem while settings.json can't be parsed: nothing is sent,
#: and the switch's state is not taken from it (no marks either).
UNREADABLE = (
    "settings.json can't be read, so nothing is sent to your phones until it can."
)
#: The lease's file, beside ``phone_push.json``.
LEASE_NAME = "push_sender.lock"
#: Settings' sentence while another server on this home holds the lease.
ELSEWHERE = (
    "Another MindFlock server on this computer sends the notifications to "
    "your phones, so this one sends none."
)


class Result(Enum):
    """What the computer does next (CONTRACT.md §4; the reference's
    ``Result``, plus :attr:`NO_PUSH`)."""

    SENT = "sent"
    OFF = "off"  # the switch is off: nothing was sent
    NOT_REGISTERED = "not_registered"
    NO_ACTIVITY = "no_activity"
    NO_LIVE_ACTIVITY = "no_live_activity"
    #: 410 gone; also a push held after one (status 0: not sent).
    GONE = "gone"
    #: 429; also a push dropped while the pairing is paused (status 0).
    RATE_LIMITED = "rate_limited"
    TIMEOUT = "timeout"
    BUSY = "busy"
    INVALID = "invalid"
    #: 502 apple, a redirect, no answer at all, or any other answer.
    FAILED = "failed"
    #: This pairing has no push keys here (or no longer): nothing was sent.
    NO_PUSH = "no_push"


@dataclass(frozen=True)
class Answer:
    """One call's outcome: never holds what was sent."""

    result: Result
    status: int = 0
    #: The relay's error code (``""`` for none), or ``"network"`` for a call
    #: that got no answer, ``"paused"`` for one not made during a 429 pause.
    code: str = ""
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
HELD = Answer(Result.GONE)
NO_PUSH = Answer(Result.NO_PUSH)
#: Nothing was sent: the phone list could not be read now.
UNKNOWN = Answer(Result.FAILED, 0, "paired_unknown")


def unsent(a: "Answer") -> bool:
    """No request left for this call and nothing says to drop it: the
    switch was off at the call, the phone has no keys here, or the phone
    list could not be read. A 429's pause and a 410's hold are not: the
    contract drops those (§4, §4.6)."""
    return a.result in (Result.OFF, Result.NO_PUSH) or a == UNKNOWN


#: The relay's error codes (§4's table): only these are kept or shown.
_CODES = frozenset(
    {
        "bad_request",
        "bad_json",
        "missing_field",
        "unknown_field",
        "bad_kind",
        "bad_blob",
        "bad_env",
        "bad_device_token",
        "bad_start_token",
        "bad_event",
        "bad_activity_id",
        "bad_token",
        "unauthorized",
        "timeout",
        "not_registered",
        "no_activity",
        "no_start_address",
        "too_many_activities",
        "too_many_pairings",
        "gone",
        "too_large",
        "rate_limited",
        "apple",
        "full",
        "busy",
        "internal",
    }
)


def _error_code(body: bytes) -> str:
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return ""  # the relay server's own 503 is plain text
    code = data.get("error") if isinstance(data, dict) else None
    return code if isinstance(code, str) and code in _CODES else ""


def _retry_after(headers: Mapping[str, str]) -> Optional[int]:
    value = next((v for k, v in headers.items() if k.lower() == "retry-after"), "")
    value = str(value).strip()
    return int(value) if value.isdigit() and len(value) < 9 else None


def answer(status: int, headers: Mapping[str, str], body: bytes) -> Answer:
    """Read one relay answer as CONTRACT.md §4 says to act on it (the
    reference ``client.answer``, with codes off the fixed list dropped)."""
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


# --- what the person reads -------------------------------------------------------

#: ``last_problem`` codes and the sentence the status shows for each.
PROBLEMS: Dict[str, str] = {
    "not_registered": "Your phone is not set up for notifications. Open the "
    "MindFlock app on it once to set them up.",
    "gone": "Apple says this phone's notification address no longer works. "
    "Notifications start again when the MindFlock app next opens on it.",
    "rate_limited": "The push relay asked this computer to slow down, so "
    "notifications to this phone are paused for a short while.",
    "apple": "Apple refused or could not be reached for the last notification.",
    "busy": "The push relay was busy and dropped the last notification.",
    "timeout": "The last notification took too long to reach the push relay.",
    "network": "The push relay could not be reached.",
    "invalid": "The push relay refused a notification from this computer. "
    "This is a fault in MindFlock; please report it.",
    "failed": "The push relay could not deliver the last notification.",
    "too_large": "A notification was too large to send, even shortened.",
}

NO_KEYS = (
    "This phone was paired without notifications. Pair it again from the "
    "MindFlock app to get them."
)


def _problem_of(a: Answer) -> Optional[str]:
    """The ``last_problem`` code for an answer, None for one that changes
    nothing on the phone's row."""
    r = a.result
    if r is Result.SENT:
        return ""
    if r is Result.FAILED:
        if a.code == "apple":
            return "apple"
        return "network" if a.code == "network" else "failed"
    return {
        Result.NOT_REGISTERED: "not_registered",
        Result.GONE: "gone",
        Result.RATE_LIMITED: "rate_limited",
        Result.TIMEOUT: "timeout",
        Result.BUSY: "busy",
        Result.INVALID: "invalid",
    }.get(r)


# --- the relay address -------------------------------------------------------------


def _loopback(host: str) -> bool:
    host = (host or "").strip("[]").lower()
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_relay_address(raw: Any) -> Tuple[str, str]:
    """``(address, "")`` for a usable relay base URL (normalized: lowercase
    scheme and host, no trailing slash), ``("", "")`` for none, or
    ``("", sentence)`` for one that is refused. Never raises."""
    text = str(raw or "").strip()
    if not text:
        return "", ""
    if len(text) > 2048 or any(ord(c) <= 32 or ord(c) == 127 for c in text):
        return "", "The push relay address has spaces or control characters in it."
    if not text.isascii():
        return "", "The push relay address must be plain ASCII."
    try:
        parts = urllib.parse.urlsplit(text)
        host = parts.hostname or ""
        port = parts.port
    except ValueError:
        return "", "The push relay address is not a web address."
    scheme = parts.scheme.lower()
    if scheme not in ("https", "http") or not host:
        return "", "The push relay address must start with https://."
    if "@" in parts.netloc:
        return "", "The push relay address must not hold a user name or password."
    if parts.query or parts.fragment or "?" in text or "#" in text:
        return "", "The push relay address must not have a query (?) or a fragment (#)."
    if scheme == "http" and not _loopback(host):
        return (
            "",
            "The push relay address must use https:// (plain http:// only for "
            "this computer itself).",
        )
    shown = "[%s]" % host if ":" in host else host
    netloc = shown + (":%d" % port if port else "")
    return "%s://%s%s" % (scheme, netloc, parts.path.rstrip("/")), ""


def _stat(path: str):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_ino, st.st_size, st.st_mtime_ns)


def _unparsable(settings_store) -> bool:
    """Whether settings.json exists and can't be parsed now (its loader
    answers the defaults then, which must not decide the switch)."""
    try:
        settings_store.load_settings_strict()
        return False
    except Exception:  # noqa: BLE001 - SettingsUnreadable or anything odd
        return True


class _Switch:
    """The setting and the address, read from the settings store's process
    cache, with a ``stat`` of settings.json at most every :data:`RECHECK_S`
    (always when ``fresh``) to see another process's save."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._obj: Any = None
        self._sig: Any = None
        self._at: Optional[float] = None
        self._val: Tuple[bool, str] = (True, "")
        self._checked: Dict[str, Tuple[str, str]] = {}
        self._last_on: Optional[bool] = None
        #: settings.json exists but can't be parsed (its last read).
        self.unreadable = False

    def read(self, fresh: bool = False) -> Tuple[bool, str, str]:
        """``(setting on, address, problem)``."""
        from backend.config import settings as settings_store

        now = time.monotonic()
        with self._lock:
            s = settings_store.load_settings()  # the process cache: no read
            if fresh or self._at is None or now - self._at >= RECHECK_S:
                self._at = now
                sig = _stat(str(settings_store.settings_path()))
                if sig != self._sig or self.unreadable:
                    # The file is not the one these values came from (or its
                    # last read failed: read again at each recheck). Read it,
                    # whoever wrote it: a cache reloaded here meanwhile may
                    # still be older than another process's "off".
                    settings_store.invalidate()
                    s = settings_store.load_settings()
                    self.unreadable = _unparsable(settings_store)
                    # Kept only once the read is good: a failed one is read again.
                    self._sig = None if self.unreadable else sig
            if s is not self._obj:
                n = s.notifications
                self._obj, self._val = s, (bool(n.app_push), n.app_push_relay or "")
            on, raw = self._val
            env = os.environ.get(ENV_RELAY, "")
            raw = env if env.strip() else raw
            checked = self._checked.get(raw)
            if checked is None:
                checked = check_relay_address(raw)
                if checked[1]:
                    _log("push relay address not used: %s", checked[1])
                self._checked = {raw: checked}
            address, problem = checked
            if self.unreadable:
                address, problem = "", UNREADABLE
            now_on = bool(on and address)
            changed = self._last_on is not None and now_on != self._last_on
            self._last_on = now_on
        if changed:
            _switch_changed()
        return on, address, problem

    def forget(self) -> None:
        """Read everything again at the next call (tests)."""
        with self._lock:
            self._obj, self._sig, self._at, self._checked = None, None, None, {}
            self._last_on = None
            self.unreadable = False


SWITCH = _Switch()


def relay_address() -> str:
    """The relay's base URL, checked; ``""`` for none or a refused one."""
    return SWITCH.read()[1]


def switch_on() -> bool:
    """On while the setting is on AND a relay address is known. No file is
    read per call (:class:`_Switch`)."""
    on, address, _ = SWITCH.read()
    return bool(on and address)


#: Called (no argument, must not block) when the switch changes in this
#: process's sight, after the sender's own marks are handed over:
#: addons/notify_app looks at once (its rule 2).
ON_SWITCH: List[Callable[[], None]] = []


def _switch_changed() -> None:
    try:
        s = _SENDER
        if s is not None:
            s.switch_changed()
    except Exception as err:  # noqa: BLE001
        _log("push sender: switch change not handled (%s)", type(err).__name__)
    for hook in list(ON_SWITCH):
        try:
            hook()
        except Exception as err:  # noqa: BLE001
            _log("push sender: switch hook failed (%s)", type(err).__name__)


# --- the transport -------------------------------------------------------------------

Post = Callable[[str, Dict[str, str], bytes], Tuple[int, Mapping[str, str], bytes]]

_TLS: Optional[ssl.SSLContext] = None


def _tls() -> ssl.SSLContext:
    global _TLS
    if _TLS is None:
        _TLS = ssl.create_default_context()
    return _TLS


def https_post(
    url: str, headers: Dict[str, str], body: bytes
) -> Tuple[int, Mapping[str, str], bytes]:
    """One POST to the relay: ``https`` (``http`` only to loopback), no
    proxy, no redirect followed, :data:`TIMEOUT_S` per connect and read, at
    most :data:`MAX_ANSWER` bytes of answer. Raises on no answer."""
    parts = urllib.parse.urlsplit(url)
    host, port = parts.hostname or "", parts.port
    if parts.scheme == "https":
        conn: http.client.HTTPConnection = http.client.HTTPSConnection(
            host, port, timeout=TIMEOUT_S, context=_tls()
        )
    elif parts.scheme == "http" and _loopback(host):
        conn = http.client.HTTPConnection(host, port, timeout=TIMEOUT_S)
    else:
        raise ValueError("not a relay address")
    try:
        conn.request("POST", parts.path or "/", body=body, headers=headers)
        resp = conn.getresponse()
        raw = resp.read(MAX_ANSWER)
        return resp.status, {k.lower(): v for k, v in resp.getheaders()}, raw
    finally:
        conn.close()


def _headers(token: str) -> Dict[str, str]:
    return {
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
        "User-Agent": "MindFlock",
    }


# --- the proving state, on a record (the reference's ComputerClient) ---------------


def due(rec: push_pairs.PushPair, now: float) -> bool:
    """A proving clear should go now (``ComputerClient.due``). Sets
    ``heard_at`` when it was never set."""
    if not rec.unproven:
        return False
    if rec.heard_at is None:
        rec.heard_at = now
    if now - rec.heard_at >= STOP_AFTER:
        return False
    if rec.tried_at is None:
        return True
    return not (rec.tried_at <= now < rec.tried_at + rec.retry_in)


def _schedule(rec: push_pairs.PushPair, seconds: float, now: float) -> None:
    rec.tried_at, rec.retry_in = now, float(seconds)


def switched_on(rec: push_pairs.PushPair, now: float) -> None:
    """The switch went on (``ComputerClient.switched_on``): needs proving,
    due at once, the 30 days start again."""
    rec.unproven, rec.tried_at, rec.heard_at = True, None, now


def after_send(
    rec: push_pairs.PushPair,
    a: Answer,
    now: float,
    before: Optional[push_pairs.PushPair] = None,
) -> None:
    """What one ``/v1/send`` answer means for proving and the hold
    (``ComputerClient._after_send``). ``before``: the record as the call began. A
    proof that came to be owed since (the phone registered anew, the switch
    went on) is still owed: this 202 was for the registration before it."""
    r = a.result
    if r is Result.SENT:
        rec.gone = False
        if before is not None and rec.unproven and rec.heard_at != before.heard_at:
            return
        rec.unproven = False
        rec.tried_at, rec.heard_at = None, now
    elif r in (Result.GONE, Result.NOT_REGISTERED):
        rec.unproven = True
        rec.gone = rec.gone or r is Result.GONE
        _schedule(rec, DAILY_TRY, now)
    elif rec.unproven:
        if r is Result.INVALID:
            _schedule(rec, DAILY_TRY, now)
        else:  # 502, 503, 500, 408, 429, no answer: the proof is still owed
            _schedule(rec, max(PROVE_RETRY, a.retry_after or 0), now)


def _paused(rec: push_pairs.PushPair, now: float) -> bool:
    return rec.quiet_until is not None and 0 < rec.quiet_until - now <= MAX_PAUSE


def _pause(a: "Answer") -> int:
    """The seconds a 429 pauses its pairing (:data:`MAX_PAUSE` at most)."""
    return min(MAX_PAUSE, max(1, a.retry_after or DEFAULT_PAUSE))


# --- sealing ---------------------------------------------------------------------------


def _cut(text: str, n: int) -> str:
    return text if len(text) <= n else text[: max(0, n - 1)] + "…"


def _shorter(card: Dict[str, Any], step: int) -> Dict[str, Any]:
    """The card made shorter for try ``step`` (§3.1: cut the headline, drop
    the Look at line, then everything long)."""
    card = dict(card)
    if step >= 1:
        card.pop("look", None)
    if step >= 2 and isinstance(card.get("headline"), str):
        card["headline"] = _cut(card["headline"], 160 if step == 2 else 60)
    if step >= 4:
        card = {
            k: _cut(v, 40) if isinstance(v, str) else v
            for k, v in card.items()
            if not isinstance(v, (list, dict))
        }
    return card


def seal_card(
    keys: push_e2e.PushKeys,
    kind: str,
    card: Dict[str, Any],
    *,
    badge: Optional[int] = None,
    thread: Optional[str] = None,
    now: Optional[float] = None,
    quiet: bool = False,
) -> str:
    """The sealed note of one notification (§3.3), shortened until it fits
    the largest size. ``quiet``: the note says ``"quiet": true`` (one of a
    burst: the phone shows it without a sound). Raises
    :class:`push_e2e.E2EError` when even the shortest does not fit (its
    message names no content)."""
    last: Optional[Exception] = None
    for step in range(5):
        body: Dict[str, Any] = {"kind": kind, "card": _shorter(card, step)}
        if quiet:
            body["quiet"] = True
        if badge is not None:
            body["badge"] = int(badge)
        if thread is not None:
            body["thread"] = _cut(str(thread), 64) if step else str(thread)
        message = push_e2e.new_message(body, ttl=NOTIFY_TTL, now=now)
        try:
            return push_e2e.seal(
                keys, push_e2e.aad_notify(kind), message, push_e2e.NOTIFY_SIZES
            )
        except push_e2e.E2EError as err:
            last = err
    raise push_e2e.E2EError("notification too large") from last


# --- logging -------------------------------------------------------------------------------


def _log(fmt: str, *args: Any) -> None:
    """One line, to Python logging and the MindFlock log. Callers pass a
    phone id, an answer code or an exception's type name: never a key, a
    token, a uid, an address or card text."""
    try:
        _logger.info(fmt, *args)
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend import log as _log_mod

        if _log_mod.ErrorLog is not None:
            _log_mod.ErrorLog.Printf(fmt, *args)
    except Exception:  # noqa: BLE001
        pass


# --- one sender per home --------------------------------------------------------------------


class Lease:
    """The right to talk to the relay for this MindFlock home (module docs):
    a non-blocking OS lock on ``push_sender.lock`` beside the push store,
    held for the life of the process once taken. ``path``: a fixed lock
    file (tests); by default it follows the push store."""

    def __init__(self, path: Optional[str] = None) -> None:
        self._fixed = path
        self._lock = threading.Lock()
        self._fh: Any = None
        self._held_at: Optional[str] = None
        self._tried_at: Optional[float] = None
        self._tried_for: Optional[str] = None

    def path(self) -> str:
        if self._fixed:
            return self._fixed
        return os.path.join(os.path.dirname(push_pairs.path()) or ".", LEASE_NAME)

    def held(self) -> bool:
        """Whether this process holds the lease, taking it when it is free
        (at most every :data:`LEASE_RETRY` seconds while another holds it).
        Never raises."""
        try:
            p = self.path()
        except Exception:  # noqa: BLE001
            return False
        with self._lock:
            if self._fh is not None and self._held_at == p:
                return True
            if self._fh is not None:  # the store moved (tests): let the old go
                self._close()
            now = time.monotonic()
            if (
                self._tried_for == p
                and self._tried_at is not None
                and now - self._tried_at < LEASE_RETRY
            ):
                return False
            self._tried_at, self._tried_for = now, p
            try:
                from pathlib import Path

                from backend.ticket_ingestion import singleton as _singleton

                os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
                fh = _singleton.take(Path(p), "%d\n" % os.getpid())
            except OSError as err:
                _log("push sender: the lease can't be taken (%s)", type(err).__name__)
                fh = None
            if fh is None:
                return False
            self._fh, self._held_at = fh, p
            return True

    def release(self) -> None:
        """Let the lease go (tests; a process that ends lets it go itself)."""
        with self._lock:
            self._close()
            self._tried_at = None

    def _close(self) -> None:
        fh, self._fh, self._held_at = self._fh, None, None
        if fh is not None:
            try:
                fh.close()
            except OSError:
                pass


LEASE = Lease()


# --- the sender ----------------------------------------------------------------------------


def _paired_ids() -> Optional[Container[str]]:
    from backend.web.core import mobile_access

    return mobile_access.paired_ids()


class Sender:
    """Sends to every paired phone with push keys. See the module docs.

    ``post``: the transport (:func:`https_post` by default; tests wire the
    relay app in memory). ``clock``: the wall clock. ``switch``: what says
    ``(setting on, address)``; by default the settings (:data:`SWITCH`), read
    fresh at every call. ``paired``: the ids of the phones paired now, or
    None when that can't be told (:func:`mobile_access.paired_ids`).
    ``lease``: whether this process may talk to the relay (:data:`LEASE`)."""

    def __init__(
        self,
        post: Optional[Post] = None,
        *,
        clock: Callable[[], float] = time.time,
        switch: Optional[Callable[[], Tuple[bool, str]]] = None,
        max_calls: int = MAX_CALLS,
        paired: Optional[Callable[[], Optional[Container[str]]]] = None,
        lease: Optional[Callable[[], bool]] = None,
    ) -> None:
        self._post = post or https_post
        self._paired = paired or _paired_ids
        self._lease = lease or LEASE.held
        self.clock = clock
        self._switch = switch
        self._max_calls = max_calls
        self._lock = threading.Condition()
        self._pool: Optional[concurrent.futures.ThreadPoolExecutor] = None
        self._busy: Set[str] = set()
        self._waiting: Dict[str, Deque[Callable[[], None]]] = {}
        self._jobs = 0
        self._stopped = False
        self._timer: Optional[threading.Thread] = None
        self._timer_stop = threading.Event()
        self._tested: Dict[str, float] = {}

    # -- the switch, read at each call ----------------------------------------------

    def _setting(self) -> Tuple[bool, str, bool]:
        """``(setting on, address, readable)``, read now. An injected switch
        may answer a third value: whether the settings could be read."""
        if self._switch is not None:
            got = tuple(self._switch())
            on, address = bool(got[0]), str(got[1] or "")
            return on, address, bool(got[2]) if len(got) > 2 else True
        on, address, _ = SWITCH.read(fresh=True)
        return bool(on), address, not SWITCH.unreadable

    def _address(self) -> str:
        on, address, readable = self._setting()
        return address if on and address and readable else ""

    def _holds(self, address: str) -> bool:
        """Whether this process holds the lease, taking it when free; never
        without a relay address: a server with none lets it go, so it never
        silences the one that has one (rule 6)."""
        if not address:
            self._let_go()
            return False
        return bool(self._lease())

    def _let_go(self) -> None:
        lease = getattr(self._lease, "__self__", None)
        if isinstance(lease, Lease):
            lease.release()

    def target(self) -> str:
        """The relay address when the switch is on now and this process
        holds the lease, else ``""``. Read fresh (§6.2): call it at the
        moment of each call."""
        on, address, readable = self._setting()
        if not (readable and address):
            self._let_go()  # never kept without an address (rule 6)
            return ""
        if not on:
            return ""  # off: the lease is kept (its holder notes the backlog)
        return address if self._holds(address) else ""

    def records(self) -> bool:
        """The switch is off (the setting says off) with an address set and
        a readable settings.json, and this process holds the lease: the
        channel notes what it lists while off (addons/notify_app rule 2)."""
        on, address, readable = self._setting()
        return readable and not on and self._holds(address)

    def has_address(self) -> bool:
        """A relay address is set and settings.json reads, on or off; no
        lease taken (the channel's heartbeat looks only then)."""
        _on, address, readable = self._setting()
        return bool(readable and address)

    def is_on(self) -> bool:
        """The switch is on and this process sends (holds the lease)."""
        return bool(self.target())

    def switch_now(self) -> bool:
        """The switch alone, read now: on with an address, whoever sends."""
        return bool(self._address())

    def stopped(self) -> bool:
        with self._lock:
            return self._stopped

    # -- lanes: one call per pairing, MAX_CALLS in all -----------------------------

    def _submit(self, lane: str, job: Callable[[], None]) -> bool:
        with self._lock:
            if self._stopped:
                return False
            if lane in self._busy:
                line = self._waiting.setdefault(lane, deque())
                if len(line) >= MAX_WAITING:
                    _log(
                        "push sender: phone %s has too many waiting; one dropped", lane
                    )
                    return False
                line.append(job)
                self._jobs += 1
                return True
            self._busy.add(lane)
            self._jobs += 1
            if self._pool is None:
                self._pool = concurrent.futures.ThreadPoolExecutor(
                    max_workers=self._max_calls, thread_name_prefix="push-sender"
                )
            pool = self._pool
        pool.submit(self._run, lane, job)
        return True

    def _run(self, lane: str, job: Callable[[], None]) -> None:
        try:
            job()
        except Exception as err:  # noqa: BLE001 - never out of a worker
            _log(
                "push sender: a call for phone %s failed (%s)", lane, type(err).__name__
            )
        nxt = None
        with self._lock:
            self._jobs -= 1
            line = self._waiting.get(lane)
            if line and not self._stopped:
                nxt = line.popleft()  # the lane stays busy: its next call
                if not line:
                    del self._waiting[lane]
            else:  # stop() already dropped (and uncounted) what waited
                self._waiting.pop(lane, None)
                self._busy.discard(lane)
            pool = self._pool
            self._lock.notify_all()
        if nxt is not None and pool is not None:
            try:
                pool.submit(self._run, lane, nxt)
            except RuntimeError:  # the pool was shut down meanwhile
                with self._lock:
                    self._jobs -= 1
                    self._busy.discard(lane)
                    self._lock.notify_all()

    def wait_idle(self, timeout: float = 10.0) -> bool:
        """Wait until no call is in flight or waiting (tests, shutdown)."""
        end = time.monotonic() + timeout
        with self._lock:
            while self._jobs > 0:
                left = end - time.monotonic()
                if left <= 0:
                    return False
                self._lock.wait(left)
        return True

    # -- what callers use ---------------------------------------------------------------

    def _phones(self, phone_ids: Optional[List[str]] = None) -> List[str]:
        recs = push_pairs.all()
        wanted = None if phone_ids is None else {str(p) for p in phone_ids}
        return [
            pid
            for pid, rec in recs.items()
            if rec.push and (wanted is None or pid in wanted)
        ]

    def send_card(
        self,
        kind: str,
        card: Dict[str, Any],
        *,
        badge: Optional[int] = None,
        thread: Optional[str] = None,
        phone_ids: Optional[List[str]] = None,
    ) -> int:
        """One notification of card kind ``kind`` to every paired phone with
        push keys (or those of ``phone_ids``). Returns at once; the number
        of phones it was handed to (0 while off: nothing is sealed or
        started). ``card``: the card as the second half of T-153 defines it;
        it goes only inside the sealed note."""
        if kind not in push_e2e.KINDS:
            raise ValueError("not a card kind")
        if not self.is_on():
            return 0
        card = dict(card)
        n = 0
        for pid in self._phones(phone_ids):
            if self._submit(
                pid,
                lambda pid=pid: self.card_now(
                    pid, kind, card, badge=badge, thread=thread
                ),
            ):
                n += 1
        return n

    def send_clear(self, card_id: str, *, phone_ids: Optional[List[str]] = None) -> int:
        """A card was answered elsewhere: a background ``clear`` whose sealed
        card holds only its id (§3.3), to every phone with push keys."""
        return self.send_card("clear", {"id": str(card_id)}, phone_ids=phone_ids)

    def tick(self) -> int:
        """Hand every due proving clear to its pairing's lane (the timer
        calls this; the switch's change and the phone's word too). Returns
        how many. Nothing at all without the lease: the server that holds
        it does this. Nothing either with no address or a settings.json that
        can't be parsed (rule 6: sends nothing, marks nothing; the lease is
        let go), and no lease is taken while no phone is paired for push."""
        _on, address, readable = self._setting()
        if not readable or not address:
            self._let_go()
            return 0
        if not push_pairs.all() or not self._holds(address):
            return 0
        self.forget_signed_out()
        self.reconcile()
        now = self.clock()
        n = 0
        for pid, rec in push_pairs.all().items():
            if rec.push and due(rec, now):
                n += self._submit(pid, lambda pid=pid: self.prove_now(pid))
        return n

    def word(self, phone_id: str) -> None:
        """Hook: the phone said it registered (its record is already
        updated): the proving clear goes now if it is due (at once after
        ``proven: false``). Never blocks."""
        pid = str(phone_id)
        rec = push_pairs.get(pid)
        if rec is not None and rec.push and due(rec, self.clock()):
            self._submit(pid, lambda: self.prove_now(pid))

    def unregister(self, record: push_pairs.PushPair) -> None:
        """Hook: a pairing with keys ended (its record is already gone): one
        ``/v1/unregister`` with its old token, only while on, best effort.
        Never blocks a sign-out."""
        if not record.push or not self.is_on():
            return
        record = push_pairs.PushPair(
            phone_id=record.phone_id,
            sender_token=record.sender_token,
            quiet_until=record.quiet_until,
        )
        self._submit(record.phone_id, lambda: self.unregister_now(record))

    def switch_changed(self) -> None:
        """The switch changed in this process's sight: mark the pairings
        (and, when on, send what is due) on a worker."""
        self._submit("~switch", self.tick)

    def forget_signed_out(self) -> None:
        """Drop the keys of phones no longer paired: a sign-out writes the
        phone list first, and may have failed or stopped before the keys.
        Nothing when the list can't be read; a pairing just made is left."""
        now = self.clock()
        old = [
            pid
            for pid, rec in push_pairs.all().items()
            if abs(now - rec.created) > ORPHAN_AFTER
        ]
        if not old:
            return
        paired = self._paired()
        if paired is None:
            return
        for pid in old:
            if pid not in paired:
                push_pairs.delete(pid)  # and its one unregister

    def reconcile(self) -> int:
        """Bring the pairings in line with the switch (§6). Off means the
        setting says off: each pairing with keys is marked ``off_seen``. On:
        each one so marked needs proving, due at once. No address, or a settings.json
        that can't be parsed: nothing is marked. Only the lease holder
        writes; nothing is taken or written while nothing changes. Returns
        how many changed."""
        on, address, readable = self._setting()
        if not readable or not address:
            return 0
        now = self.clock()
        todo = [
            pid
            for pid, rec in push_pairs.all().items()
            if rec.push and (rec.off_seen if on else not rec.off_seen)
        ]
        if not todo or not self._holds(address):
            return 0
        n = 0
        for pid in todo:

            def fn(r, on=on):
                if not r.push:
                    return
                if on:
                    if r.off_seen:
                        switched_on(r, now)
                    r.off_seen = False
                else:
                    r.off_seen = True

            try:
                push_pairs.update(pid, fn)
                n += 1
            except OSError as err:
                _log("push sender: phone %s not marked (%s)", pid, type(err).__name__)
        return n

    def test(self, phone_id: str, timeout: float = 3 * TIMEOUT_S) -> Optional[Answer]:
        """One harmless notification to one phone, waited for (the Settings
        test). None when it could not be handed over in time."""
        pid = str(phone_id)
        done: concurrent.futures.Future = concurrent.futures.Future()

        def job():
            try:
                done.set_result(self.test_now(pid))
            except Exception as err:  # noqa: BLE001
                done.set_exception(err)

        if not self._submit(pid, job):
            return None
        try:
            return done.result(timeout)
        except Exception:  # noqa: BLE001
            return None

    def may_test(self, phone_id: str) -> float:
        """Seconds until ``phone_id`` may be sent a test again (0: now; the
        test is counted)."""
        now = time.monotonic()
        with self._lock:
            last = self._tested.get(str(phone_id))
            if last is not None and now - last < TEST_EVERY:
                return TEST_EVERY - (now - last)
            self._tested[str(phone_id)] = now
            return 0.0

    # -- the calls themselves, on a lane ------------------------------------------------

    def card_now(
        self,
        phone_id: str,
        kind: str,
        card: Dict[str, Any],
        *,
        badge: Optional[int] = None,
        thread: Optional[str] = None,
        prove: bool = False,
        quiet: bool = False,
    ) -> Answer:
        """One ``/v1/send`` to one phone, now, on the caller's thread (run on
        that phone's lane). ``prove``: the proving clear, which goes through
        a hold. ``quiet``: see :func:`seal_card`."""
        if not self.is_on():  # read now, every call; before sealing
            return OFF
        pid = str(phone_id)
        rec = push_pairs.get(pid)
        if rec is None or not rec.push:
            return NO_PUSH
        paired = self._paired()
        if paired is None:  # the phone list can't be read now: not known
            return UNKNOWN
        if pid not in paired:
            return NO_PUSH
        now = self.clock()
        if _paused(rec, now):  # 429: nothing to this pairing before Retry-After
            if prove:
                wait = max(PROVE_RETRY, rec.quiet_until - now)
                self._update(pid, rec.sender_token, lambda r: _schedule(r, wait, now))
            return Answer(Result.RATE_LIMITED, 0, "paused")
        if not prove and rec.gone:
            return HELD
        try:
            blob = seal_card(
                rec.keys(),
                kind,
                card,
                badge=badge,
                thread=thread,
                now=now,
                quiet=quiet,
            )
        except push_e2e.E2EError:
            _log("push sender: a notification for phone %s was too large", pid)
            self._update(pid, rec.sender_token, lambda r: _set_problem(r, "too_large"))
            return Answer(Result.INVALID, 0, "too_large")
        body = json.dumps({"kind": kind, "c": blob}, separators=(",", ":")).encode()
        a = self._call("/v1/send", rec.sender_token, body)
        if a is OFF:
            return OFF
        self._record(pid, rec.sender_token, a, prove=prove, before=rec)
        return a

    def prove_now(self, phone_id: str) -> Optional[Answer]:
        """The proving clear for one phone if it is due (``tick``/``_prove``):
        scheduled on disk before the call, so a second sender meanwhile
        finds nothing due. None when nothing was due."""
        pid = str(phone_id)
        if self.switch_now() and not self._holds(self._address()):
            return None  # another server on this home proves: claim nothing
        now = self.clock()
        claimed = [False]

        def fn(rec):
            if rec.push and due(rec, now):
                _schedule(rec, PROVE_RETRY, now)
                claimed[0] = True

        try:
            push_pairs.update(pid, fn)
        except OSError as err:
            _log(
                "push sender: phone %s proving not saved (%s)", pid, type(err).__name__
            )
            return None
        if not claimed[0]:
            return None
        return self.card_now(pid, "clear", {"id": ""}, prove=True)

    def test_now(self, phone_id: str) -> Answer:
        """The test notification for one phone, now (on its lane)."""
        if not self.is_on():
            return OFF
        from backend.web.core import mobile_pair as _mobile_pair

        try:
            name = _mobile_pair._computer_name()
        except Exception:  # noqa: BLE001
            name = "your computer"
        card = {
            "id": "",
            "test": True,
            "computer": name,
            "headline": "A test notification from %s. Nothing to answer." % name,
        }
        return self.card_now(phone_id, "k-followup", card)

    def activity_now(
        self, phone_id: str, token: str, seal: Callable[[Any], Dict[str, Any]]
    ) -> Answer:
        """One ``/v1/activity/send`` to one phone, now (on its lane).
        ``token``: the sender token the caller's state belongs to (a phone
        that re-paired meanwhile is not sent to). ``seal(record)`` → the
        request body (core.phone_follow seals it). A Live Activity push
        never proves a registration (§4.4): a ``202`` changes nothing here; a
        ``404 not_registered``/``410`` and a ``429`` count as on any call."""
        if not self.is_on():
            return OFF
        pid = str(phone_id)
        rec = push_pairs.get(pid)
        if rec is None or not rec.push or rec.sender_token != token:
            return NO_PUSH
        paired = self._paired()
        if paired is None:  # the phone list can't be read now: not known
            return UNKNOWN
        if pid not in paired:
            return NO_PUSH  # signed out; tick drops its keys
        now = self.clock()
        if _paused(rec, now):
            return Answer(Result.RATE_LIMITED, 0, "paused")
        try:
            body = json.dumps(seal(rec), separators=(",", ":")).encode()
        except push_e2e.E2EError:
            _log("push sender: a Live Activity for phone %s was too large", pid)
            return Answer(Result.INVALID, 0, "too_large")
        a = self._call("/v1/activity/send", rec.sender_token, body)
        if a is OFF:
            return OFF

        def fn(r):
            if a.result in (Result.GONE, Result.NOT_REGISTERED):
                after_send(r, a, now, rec)
            if a.result is Result.RATE_LIMITED:
                r.quiet_until = now + _pause(a)

        self._update(pid, rec.sender_token, fn)
        return a

    def submit(self, lane: str, job: Callable[[], None]) -> bool:
        """Run ``job`` on ``lane`` (a phone id: one call at a time per
        phone; any other name: a lane of its own). False when dropped."""
        return self._submit(str(lane), job)

    def unregister_now(self, record: push_pairs.PushPair) -> Answer:
        """The one ``/v1/unregister`` of a pairing that ended (never held)."""
        if not self.is_on():
            return OFF
        if _paused(record, self.clock()):
            return Answer(Result.RATE_LIMITED, 0, "paused")
        a = self._call("/v1/unregister", record.sender_token, b"{}")
        if a.result is not Result.SENT and a is not OFF:
            _log(
                "push sender: unregister for phone %s answered %s",
                record.phone_id,
                a.code or a.status,
            )
        return a

    def _call(self, path: str, token: str, body: bytes) -> Answer:
        base = self.target()  # the switch again, just before the request
        if not base:
            return OFF
        try:
            status, headers, raw = self._post(base + path, _headers(token), body)
        except Exception as err:  # noqa: BLE001 - DNS, TLS, timeout, refused
            _log("push sender: the relay could not be reached (%s)", type(err).__name__)
            return Answer(Result.FAILED, 0, "network")
        return answer(int(status), headers or {}, raw or b"")

    def _update(self, pid: str, token: str, fn: Callable[[Any], None]) -> None:
        """Change the record only while it still holds the keys used."""

        def go(rec):
            if rec.push and rec.sender_token == token:
                fn(rec)

        try:
            push_pairs.update(pid, go)
        except OSError as err:
            _log("push sender: phone %s state not saved (%s)", pid, type(err).__name__)

    def _record(
        self,
        pid: str,
        token: str,
        a: Answer,
        *,
        prove: bool,
        before: push_pairs.PushPair,
    ) -> None:
        now = self.clock()

        def fn(rec):
            after_send(rec, a, now, before)
            if a.result is Result.SENT:
                rec.last_ok_at, rec.quiet_until = now, None
            if a.result is Result.RATE_LIMITED:
                rec.quiet_until = now + _pause(a)
            problem = _problem_of(a)
            if problem is None or (prove and problem == "not_registered"):
                return  # the proving clear's own 404 is not shown (§4)
            if problem != rec.last_problem and problem:
                _log("push sender: phone %s: %s", pid, problem)
            rec.last_problem = problem

        self._update(pid, token, fn)

    # -- the timer --------------------------------------------------------------------------

    def start(self, every: float = CHECK_EVERY) -> None:
        """Start the timer thread (idempotent)."""
        with self._lock:
            if self._timer is not None and self._timer.is_alive():
                return
            self._stopped = False
            self._timer_stop.clear()
            self._timer = threading.Thread(
                target=self._loop, args=(every,), name="push-sender-timer", daemon=True
            )
            self._timer.start()

    def _loop(self, every: float) -> None:
        while not self._timer_stop.is_set():
            try:
                if push_pairs.all():  # no phone with a record: nothing to do
                    self.tick()
            except Exception as err:  # noqa: BLE001
                _log("push sender: the timer's check failed (%s)", type(err).__name__)
            self._timer_stop.wait(every)

    def stop(self, wait: float = 0.0) -> None:
        """Stop the timer and drop what waits; a call in flight may finish."""
        self._timer_stop.set()
        with self._lock:
            self._stopped = True
            for line in self._waiting.values():
                self._jobs -= len(line)
                line.clear()
            pool, self._pool = self._pool, None
            timer, self._timer = self._timer, None
            self._lock.notify_all()
        if pool is not None:
            pool.shutdown(wait=wait > 0, cancel_futures=True)
        if timer is not None and wait > 0:
            timer.join(wait)

    # -- the status for Settings -----------------------------------------------------------

    def status(self) -> dict:
        """``{on, relay_set, relay_problem, elsewhere, phones: [...]}`` for
        Settings (GET /api/mobile/push). ``elsewhere``: :data:`ELSEWHERE`
        while another server on this home sends, else ``""``. No key, token,
        uid or push address."""
        on, address, problem = SWITCH.read(fresh=True)
        if self._switch is not None:
            on, address, _readable = self._setting()
        elsewhere = ELSEWHERE if on and address and not self._holds(address) else ""
        from backend.web.core import mobile_access as _ma

        recs = push_pairs.all()
        now = self.clock()
        rows = []
        for phone in _ma.list_phones():
            pid = str(phone.get("id") or "")
            rec = recs.get(pid)
            has = bool(rec and rec.push)
            code = rec.last_problem if rec and has else ""
            if code == "rate_limited" and rec and not _paused(rec, now):
                code = ""
            if rec and has and rec.gone:
                code = "gone"
            sentence = PROBLEMS.get(code, "") if has else NO_KEYS
            if rec and rec.version_message and not has:
                sentence = ""  # the version message says it
            rows.append(
                {
                    "phone_id": pid,
                    "name": str(phone.get("name") or ""),
                    "push": has,
                    "held": bool(rec and has and rec.gone),
                    "version_message": bool(rec and rec.version_message),
                    "last_ok_at": rec.last_ok_at if rec and has else None,
                    "last_problem": sentence,
                }
            )
        return {
            "on": bool(on),
            "relay_set": bool(address),
            "relay_problem": problem,
            "elsewhere": elsewhere,
            "phones": rows,
        }


def _set_problem(rec: push_pairs.PushPair, code: str) -> None:
    rec.last_problem = code


_SENDER: Optional[Sender] = None
_SENDER_LOCK = threading.Lock()


def sender() -> Sender:
    """The process's sender (made on first use; starts no thread itself)."""
    global _SENDER
    with _SENDER_LOCK:
        if _SENDER is None:
            _SENDER = Sender()
        return _SENDER


def set_sender(new: Optional[Sender]) -> Optional[Sender]:
    """Replace the process's sender (tests); returns the old one."""
    global _SENDER
    with _SENDER_LOCK:
        old, _SENDER = _SENDER, new
        return old
