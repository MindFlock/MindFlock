"""The relay's HTTP API (CONTRACT.md §4 is the reference for callers).

    GET  /v1/health           -> {"ok": true}
    POST /v1/register         phone: its push addresses for this pairing
    POST /v1/unregister       phone or computer: delete this pairing's data
    POST /v1/activity/token   phone: a Live Activity's push address
    POST /v1/send             computer: one notification (kind + sealed blob)
    POST /v1/activity/send    computer: start, update or end a Live Activity

Every call but health carries ``Authorization: Bearer <sender token>`` (64 hex);
the relay keys everything on SHA-256 of it. Bodies are small JSON objects with
an exact set of fields; anything else is refused with a fixed error code, and
no error, response or log line ever repeats what the caller sent.

Built on Starlette alone (no FastAPI): no generated docs routes, no validation
errors that echo input, and the body is read under a byte cap before parsing.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import ipaddress
import os
import json
import logging
import re
import sqlite3
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple

from starlette.applications import Starlette
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from . import e2e
from .apns import ApnsPush, ApnsResult, ApnsSender
from .config import Config
from .ratelimit import Buckets, SourceKeys
from .store import Store, locked

log = logging.getLogger("mindflock_relay")

APPLE_MAX_PAYLOAD = 4096

#: Always used with ``fullmatch``: ``$`` with ``match`` accepts a trailing newline.
HEX_TOKEN = re.compile(r"[0-9a-f]{64}")
PUSH_ADDRESS = re.compile(r"(?:[0-9a-f]{2}){32,100}")
ACTIVITY_ID = re.compile(r"[0-9a-f]{32}")

#: Where an untrusted proxy usually sits: loopback, private and link-local
#: ranges, and carrier-grade NAT (Docker's bridge is 172.17.0.0/16). Python's
#: ``is_private`` also counts the documentation ranges, so the list is explicit.
PROXY_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in (
        "127.0.0.0/8",
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "100.64.0.0/10",
        "169.254.0.0/16",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
)

#: Byte caps per route.
CAP_REGISTER = 1024
CAP_SMALL = 512
CAP_SEND = 4096


#: Logged when the caller hung up before its body arrived (nginx's number for
#: it). No caller ever reads it: there is nobody left to answer.
STATUS_HUNG_UP = 499

#: ``Retry-After`` on ``503 busy``: another process holds the database (D48).
BUSY_RETRY_AFTER = 5
#: Spacing of the relay's own VACUUMs (D44): the next may start this many
#: times the last one's duration after the last one started, at least
#: ``VACUUM_GAP_MIN`` and at most ``VACUUM_GAP_MAX`` seconds, so anyone who can
#: make the relay delete something cannot keep it VACUUMing.
VACUUM_GAP_FACTOR = 20
VACUUM_GAP_MIN = 60
VACUUM_GAP_MAX = 3600
#: A normal stop runs an owed VACUUM when the last one took at most this long:
#: half of Docker's 10 s between its stop signal and a kill. A VACUUM killed
#: midway leaves the file as it was (rollback journal), and the next start
#: does it (``Store.dirty`` starts True).
STOP_VACUUM_MAX = 5.0
#: Writes owed after Apple accepted a push but the database was busy, kept in
#: memory and tried again every minute (D48). Past this many, more are dropped.
MAX_OWED_WRITES = 10_000


class Refuse(Exception):
    def __init__(self, status: int, code: str, retry_after: Optional[int] = None):
        super().__init__(code)
        self.status, self.code, self.retry_after = status, code, retry_after


@dataclass
class Outcome:
    """What one request's log line may hold. Only validated, fixed-vocabulary values."""

    kind: str = "-"
    apple: str = "-"


def _json(status: int, data: Dict[str, Any], retry_after: Optional[int] = None):
    headers = {"cache-control": "no-store"}
    if retry_after is not None:
        headers["retry-after"] = str(max(1, int(retry_after)))
    return JSONResponse(data, status_code=status, headers=headers)


class Relay:
    def __init__(
        self,
        cfg: Config,
        apple: ApnsSender,
        store: Store,
        clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        """``clock`` is the wall clock, for what is stored and sent to Apple;
        ``monotonic`` runs every rate limit, so a wall-clock step neither
        blocks callers nor refills a bucket (D38)."""
        self.cfg, self.apple, self.store, self.clock = cfg, apple, store, clock
        self.monotonic = monotonic
        lim = cfg.limits
        mk = lambda burst, rate: Buckets(  # noqa: E731
            burst, rate, monotonic, lim.forget_after, lim.max_buckets
        )
        self.per_source = mk(lim.source_burst, lim.source_rate)
        self.per_source_register = mk(lim.register_burst, lim.register_rate)
        self.per_registration = mk(lim.send_burst, lim.send_rate)
        #: Sends per push address, whichever registrations hold it (D34).
        self.per_address = mk(lim.address_send_burst, lim.address_send_rate)
        #: Per registration: sends that go through when its address's bucket
        #: is empty, so strangers sharing the address cannot shut it out (D34).
        self.per_registration_reserve = mk(
            lim.address_reserve_burst, lim.address_reserve_rate
        )
        #: Starts of an unproven registration's day per source, taken before
        #: the global bucket (D13). An entry is kept until its bucket would be
        #: full again (a day with the defaults), never less than the hour the
        #: other tables keep: forgetting it sooner would hand back a burst.
        rate = lim.source_new_registration_rate
        self.per_source_new = Buckets(
            lim.source_new_registration_burst,
            rate,
            monotonic,
            max(
                lim.forget_after,
                lim.source_new_registration_burst / rate if rate > 0 else 0,
            ),
            lim.max_buckets,
        )
        #: One bucket for every caller together: every start of an unproven
        #: registration's day, a new token or a proven one moving to a new
        #: push address (D13). Never forgotten: it names no caller, and
        #: forgetting it would refill it to a full burst early.
        self.new_registrations = Buckets(
            lim.new_registration_burst,
            lim.new_registration_rate,
            monotonic,
            float("inf"),
            1,
        )
        self.source_key = SourceKeys()
        #: Keys push addresses for ``per_address``; new at every start, never
        #: written, so the table holds no push address (D34).
        self._address_secret = os.urandom(32)
        #: Requests in progress per source (D32); an entry goes at zero.
        self.in_flight: Dict[bytes, int] = {}
        #: The purge batch or VACUUM running in its worker thread, and how many
        #: requests are waiting for it in ``settled`` (D33, D37).
        self._purging: Optional[asyncio.Task] = None
        self._waiting = 0
        self.proxy_warned = False
        #: Store writes that came after Apple accepted a push while another
        #: process held the database: tried again at each maintenance tick, so
        #: the push is answered 202 and still proves its registration (D48).
        self.owed: Dict[Tuple[str, bytes, str], Tuple[Any, ...]] = {}
        #: The last VACUUM's start (monotonic) and how long it took (D44).
        self.vacuum_started: Optional[float] = None
        self.vacuum_took = 0.0

    def now(self) -> int:
        return int(self.clock())

    # --- maintenance -----------------------------------------------------------

    def _ttls(self) -> Tuple[int, int, int]:
        lim = self.cfg.limits
        return lim.registration_ttl, lim.activity_ttl, lim.unproven_ttl

    def _prune_logs(self, now: float) -> None:
        if self.cfg.log_dir not in ("", "-"):
            from .logfiles import prune

            prune(self.cfg.log_dir, self.cfg.limits.log_days, now)

    def maintain(self) -> int:
        """Retention and forgetting, in the calling thread (tests, tools)."""
        now = self.clock()
        removed = self.store.purge(
            int(now), *self._ttls(), batch=self.cfg.limits.purge_batch
        )
        self.store.vacuum()
        self._prune_logs(now)
        self.sweep()
        self.write_owed()
        return removed

    async def _hold(self, fn, *args):
        """Run ``fn`` in a worker thread while requests wait in ``settled``;
        then let every waiting request run its store calls (D33)."""
        self._purging = asyncio.create_task(asyncio.to_thread(fn, *args))
        try:
            return await self._purging
        finally:
            self._purging = None
            while self._waiting:  # each waiter's store calls run in one step
                await asyncio.sleep(0)

    def vacuum_gap(self) -> float:
        """Seconds from the last VACUUM's start to the earliest next one."""
        gap = VACUUM_GAP_FACTOR * self.vacuum_took
        return min(VACUUM_GAP_MAX, max(VACUUM_GAP_MIN, gap))

    async def vacuum_async(self, *, now_or_never: bool = False) -> bool:
        """VACUUM the database if a write removed anything since the last one
        and the last one started at least ``vacuum_gap`` ago, in a worker
        thread with requests held, like a purge batch (D37, D44). A busy
        database (another process holds it) is logged by type and tried at
        the next tick: ``dirty`` stays set. ``now_or_never``: the stop's
        VACUUM, which ignores the gap."""
        if not self.store.dirty:
            return False
        started = self.monotonic()
        last = self.vacuum_started
        if not now_or_never and last is not None and started - last < self.vacuum_gap():
            return False
        self.vacuum_started = started
        try:
            return await self._hold(self.store.vacuum)
        except sqlite3.OperationalError as exc:
            log.error("event=vacuum error=%s", type(exc).__name__)
            return False
        finally:
            self.vacuum_took = self.monotonic() - started

    async def stop(self) -> None:
        """A normal stop: the owed VACUUM, when the last one took at most
        ``STOP_VACUUM_MAX`` (D44)."""
        if self.store.dirty and self.vacuum_took <= STOP_VACUUM_MAX:
            await self.vacuum_async(now_or_never=True)

    def later(self, fn, *args) -> None:
        """Owe a store write that hit a busy database after Apple accepted a
        push (D48). One entry per write and registration: a newer one
        replaces it."""
        key = (fn.__name__, args[0], str(args[1]))
        if key in self.owed or len(self.owed) < MAX_OWED_WRITES:
            self.owed[key] = (fn, args)

    def write_owed(self) -> None:
        """Try the owed writes again; one still busy stays owed."""
        for key, (fn, args) in list(self.owed.items()):
            try:
                fn(*args)
            except sqlite3.OperationalError as exc:
                if not locked(exc):
                    raise
                return
            del self.owed[key]

    def after_delivery(self, fn, *args) -> None:
        """A store write after Apple accepted a push: a busy database never
        turns the delivery into a failure; the write is owed instead (D48)."""
        try:
            fn(*args)
        except sqlite3.OperationalError as exc:
            if not locked(exc):
                raise
            self.later(fn, *args)

    async def maintain_async(self) -> int:
        """Retention and forgetting from the event loop (D33).

        The purge runs batch by batch, each a short transaction in a worker
        thread (``asyncio.to_thread``), so the loop is never blocked on it.
        While a batch runs, ``settled`` holds back any request about to touch
        the database; after each batch every request that waited runs its
        store calls before the next batch starts, so none waits longer than
        one batch. Then, if the purge or any request removed data, one VACUUM
        the same way (``vacuum_async``, D37): no request waits longer than one
        batch or one VACUUM. Log files are pruned in a thread too, without
        holding anything back: they are not the database.
        """
        now = self.clock()
        removed, more = 0, True
        while more:
            n, more = await self._hold(
                self.store.purge_batch,
                int(now),
                *self._ttls(),
                self.cfg.limits.purge_batch,
            )
            removed += n
        await self.vacuum_async()
        await asyncio.to_thread(self._prune_logs, now)
        self.sweep()
        self.write_owed()
        return removed

    async def settled(self) -> None:
        """Wait, without blocking the loop, until no purge batch is running.

        Every handler calls this after its last ``await`` and before touching
        the store; nothing between it and the store calls yields, so a batch
        cannot start in between, and the loop never waits on the store's lock.
        """
        purge = self._purging
        while purge is not None and not purge.done():
            self._waiting += 1
            try:
                # ``wait`` neither raises the purge's error here nor cancels
                # the purge if this request is cancelled.
                await asyncio.wait({purge})
            finally:
                self._waiting -= 1
            purge = self._purging

    def address_key(self, env: str, push_address: str) -> bytes:
        """A ``per_address`` key that cannot be read back to the address."""
        msg = f"{env}|{push_address}".encode("ascii")
        return hmac.new(self._address_secret, msg, hashlib.sha256).digest()

    def sweep(self) -> None:
        """Forget idle rate-limit entries (every ``Limits.sweep_every`` seconds)."""
        for table in (
            self.per_source,
            self.per_source_register,
            self.per_registration,
            self.per_address,
            self.per_registration_reserve,
            self.per_source_new,
            self.new_registrations,
        ):
            table.sweep()

    def check_proxy(self, request: Request) -> None:
        """Warn once when a proxy's forwarded address is being ignored (M1). One
        of the uses of the caller's address the paragraph names ("to notice a
        proxy that is set up wrong").

        uvicorn replaces the client with the X-Forwarded-For address only for a
        proxy in MFR_FORWARDED_ALLOW_IPS. A request that still carries the
        header and comes from a private address is almost always a proxy that
        is not trusted, such as Caddy reaching a container through Docker's
        bridge: every caller then shares that proxy's rate limits. Neither
        address is written down.
        """
        if self.proxy_warned or "x-forwarded-for" not in request.headers:
            return
        try:
            peer = ipaddress.ip_address(_host(request) or "")
        except ValueError:
            return
        if isinstance(peer, ipaddress.IPv6Address) and peer.ipv4_mapped:
            peer = peer.ipv4_mapped
        if any(peer in net for net in PROXY_NETWORKS):
            self.proxy_warned = True
            log.warning(
                "proxy: a request from a private address carries X-Forwarded-For "
                "that is not trusted, so every caller shares one rate limit; set "
                "MFR_FORWARDED_ALLOW_IPS to the proxy's address (OPERATIONS.md §3)"
            )

    # --- request plumbing ------------------------------------------------------

    def limit(self, table: Buckets, key: bytes) -> None:
        wait = table.take(key)
        if wait is not None:
            raise Refuse(429, "rate_limited", retry_after=int(wait) + 1)

    @staticmethod
    def auth(request: Request) -> Tuple[str, bytes]:
        value = request.headers.get("authorization", "")
        scheme, _, token = value.partition(" ")
        if scheme.lower() != "bearer" or not HEX_TOKEN.fullmatch(token):
            raise Refuse(401, "unauthorized")
        return token, e2e.token_hash(token)

    async def body(
        self, request: Request, cap: int, allow_empty: bool = False
    ) -> Dict[str, Any]:
        declared = request.headers.get("content-length")
        if declared is not None:
            if not declared.isdigit():
                raise Refuse(400, "bad_request")
            if int(declared) > cap:
                raise Refuse(413, "too_large")
        raw = bytearray()

        async def read() -> None:
            async for chunk in request.stream():
                raw.extend(chunk)
                if len(raw) > cap:
                    raise Refuse(413, "too_large")

        try:
            await asyncio.wait_for(read(), self.cfg.limits.body_timeout)
        except asyncio.TimeoutError:
            raise Refuse(408, "timeout") from None
        except ClientDisconnect:
            # The caller hung up mid-body: not a fault of the relay's.
            raise Refuse(STATUS_HUNG_UP, "hung_up") from None
        if not raw and allow_empty:
            return {}
        try:
            data = json.loads(bytes(raw))
        except (ValueError, UnicodeDecodeError, RecursionError):
            raise Refuse(400, "bad_json") from None
        if not isinstance(data, dict):
            raise Refuse(400, "bad_json")
        await self.settled()  # every handler touches the store next
        return data

    @staticmethod
    def fields(
        data: Dict[str, Any], required: set, optional: set = frozenset()
    ) -> None:
        keys = set(data)
        if not required <= keys:
            raise Refuse(400, "missing_field")
        if keys - required - set(optional):
            raise Refuse(400, "unknown_field")

    def registration(self, reg_key: bytes):
        reg = self.store.get(reg_key)
        if reg is None:
            raise Refuse(404, "not_registered")
        return reg

    # --- Apple -----------------------------------------------------------------

    def push(
        self,
        env: str,
        token: str,
        push_type: str,
        payload: Dict[str, Any],
        priority: int,
        expiry: int,
    ) -> ApnsPush:
        body = json.dumps(payload, separators=(",", ":")).encode()
        if len(body) > APPLE_MAX_PAYLOAD:
            raise Refuse(413, "too_large")
        topic = self.cfg.topic
        if push_type == "liveactivity":
            topic += ".push-type.liveactivity"
        return ApnsPush(
            env, token, push_type, topic, priority, self.now() + expiry, body
        )

    async def deliver(
        self,
        push: ApnsPush,
        out: Outcome,
        on_dead: Callable[[ApnsResult], None],
        reg_key: bytes,
    ) -> None:
        wait = self.per_address.take(self.address_key(push.env, push.token))
        if wait is not None:
            # The address's bucket is empty, perhaps from strangers who hold
            # the same address: this registration still has its own reserve,
            # so the phone's real computer is never shut out by them (D34).
            own = self.per_registration_reserve.take(reg_key)
            if own is not None:
                raise Refuse(429, "rate_limited", retry_after=int(min(wait, own)) + 1)
        result = await self.apple.send(push)
        await self.settled()  # on_dead and the caller's store calls come next
        if result.status:
            out.apple = str(result.status)
        else:  # not sent: the network failed, or the 403 breaker is open
            out.apple = "held" if result.reason == "held" else "network"
        if result.ok:
            return
        if result.dead:
            on_dead(result)
            if self.store.get(reg_key) is None:
                raise Refuse(410, "gone")
            # The registration is still there: it moved to another address
            # or environment while the push was with Apple, registered again
            # after Apple's 410, or only a Live Activity address died. The
            # caller must keep sending, so this is not ``gone`` (D31).
            raise Refuse(502, "apple")
        if result.status == 429:
            raise Refuse(429, "rate_limited", retry_after=60)
        raise Refuse(502, "apple")


# --- handlers -------------------------------------------------------------------

Handler = Callable[[Relay, Request, Outcome], Awaitable[Tuple[int, Dict[str, Any]]]]


def endpoint(event: str, handler: Handler):
    """Wrap a handler: source limit, fixed errors, one log line, no echo."""

    async def run(request: Request):
        relay: Relay = request.app.state.relay
        out = Outcome()
        start = time.monotonic()
        retry = None
        source = relay.source_key(_host(request))
        counted = False
        try:
            relay.check_proxy(request)
            relay.limit(relay.per_source, source)
            # One source may hold only a few of uvicorn's request slots while
            # it sends its body (D32): a refusal here reads no body at all.
            if relay.in_flight.get(source, 0) >= relay.cfg.limits.source_in_flight:
                raise Refuse(429, "rate_limited", retry_after=1)
            relay.in_flight[source] = relay.in_flight.get(source, 0) + 1
            counted = True
            status, data = await handler(relay, request, out)
        except Refuse as refuse:
            status, data, retry = (
                refuse.status,
                {"error": refuse.code},
                refuse.retry_after,
            )
        except sqlite3.OperationalError as exc:
            if not locked(exc):  # a fault, not another process's lock
                log.error("event=%s error=%s", event, type(exc).__name__)
                status, data = 500, {"error": "internal"}
            else:  # another process holds the database (D48)
                status, data, retry = 503, {"error": "busy"}, BUSY_RETRY_AFTER
        except Exception as exc:  # never log the message: it could hold input
            log.error("event=%s error=%s", event, type(exc).__name__)
            status, data = 500, {"error": "internal"}
        finally:
            if counted:
                left = relay.in_flight[source] - 1
                if left:
                    relay.in_flight[source] = left
                else:
                    del relay.in_flight[source]  # nothing kept per source at rest
        ms = int((time.monotonic() - start) * 1000)
        log.info(
            "event=%s kind=%s status=%d apple=%s ms=%d",
            event,
            out.kind,
            status,
            out.apple,
            ms,
        )
        return _json(status, data, retry)

    return run


def _host(request: Request) -> Optional[str]:
    return request.client.host if request.client else None


async def h_health(relay: Relay, request: Request, out: Outcome):
    return 200, {"ok": True}


async def h_register(relay: Relay, request: Request, out: Outcome):
    _, reg_key = relay.auth(request)
    relay.limit(relay.per_source_register, relay.source_key(_host(request)))
    data = await relay.body(request, CAP_REGISTER)
    relay.fields(data, {"env", "device_token"}, {"la_start_token"})
    env = data["env"]
    if env not in ("production", "development") or (
        env == "development" and not relay.cfg.allow_development
    ):
        raise Refuse(400, "bad_env")
    device = data["device_token"]
    start = data.get("la_start_token")
    if not isinstance(device, str) or not PUSH_ADDRESS.fullmatch(device):
        raise Refuse(400, "bad_device_token")
    if start is not None and (
        not isinstance(start, str) or not PUSH_ADDRESS.fullmatch(start)
    ):
        raise Refuse(400, "bad_start_token")
    lim = relay.cfg.limits
    known = relay.store.get(reg_key)
    moving = known is not None and (known.env, known.device_token) != (env, device)
    if known is None or moving:
        if relay.store.count_device(device) >= lim.max_per_device:
            raise Refuse(409, "too_many_pairings")
    took = None  # the source whose day token this request took
    if known is None or (moving and known.used_at):
        # This starts an unproven registration's one day: a new token, or a
        # proven one moving to a push address Apple has not accepted for it.
        # Every caller shares the global bucket and an unproven row's day
        # never restarts (store.upsert), so rows nobody sends to never pass
        # burst + rate x unproven_ttl (D13). The source's own bucket comes
        # first, so a few sources cannot drain the global one for everyone.
        # Together they also bound how often the count below runs.
        source = relay.source_key(_host(request))
        relay.limit(relay.per_source_new, source)
        took = source
        try:
            relay.limit(relay.new_registrations, b"new")
            if known is None and relay.store.count() >= lim.max_registrations:
                raise Refuse(503, "full")
        except (Refuse, sqlite3.OperationalError):
            # Refused for everyone, not for this source: its own token for
            # the day goes back, since no day started. Nothing awaits between
            # the take and this, so it undoes exactly that take (D13). The
            # global token a "full" took stays spent, so the global bucket
            # still bounds how often the count runs.
            relay.per_source_new.refund(source)
            raise
    try:
        relay.store.upsert(reg_key, env, device, start, relay.now())
    except sqlite3.OperationalError:
        if took is not None:  # busy (D48): no day started, the token goes back
            relay.per_source_new.refund(took)
        raise
    # Proven: Apple has accepted a notification for the address this
    # registration now holds. The phone passes it on to the computer, which
    # sends a clear to prove it when it is false (CONTRACT.md §4.1, D45).
    proven = known is not None and known.used_at > 0 and not moving
    return 200, {"ok": True, "proven": proven}


async def h_unregister(relay: Relay, request: Request, out: Outcome):
    # No register limit here: a deletion must not wait (CONTRACT.md §4.2).
    # The per-source limits every call shares still apply (``endpoint``).
    _, reg_key = relay.auth(request)
    data = await relay.body(request, CAP_SMALL, allow_empty=True)
    relay.fields(data, set())
    relay.store.delete(reg_key)
    return 200, {"ok": True}


async def h_activity_token(relay: Relay, request: Request, out: Outcome):
    _, reg_key = relay.auth(request)
    relay.limit(relay.per_source_register, relay.source_key(_host(request)))
    data = await relay.body(request, CAP_SMALL)
    relay.fields(data, {"activity_id", "token"})
    aid, token = data["activity_id"], data["token"]
    if not isinstance(aid, str) or not ACTIVITY_ID.fullmatch(aid):
        raise Refuse(400, "bad_activity_id")
    if not isinstance(token, str) or not PUSH_ADDRESS.fullmatch(token):
        raise Refuse(400, "bad_token")
    relay.registration(reg_key)
    if (
        relay.store.get_activity(reg_key, aid) is None
        and relay.store.activity_count(reg_key) >= relay.cfg.limits.max_activities
    ):
        raise Refuse(409, "too_many_activities")
    relay.store.put_activity(reg_key, aid, token, relay.now())
    return 200, {"ok": True}


async def h_send(relay: Relay, request: Request, out: Outcome):
    _, reg_key = relay.auth(request)
    data = await relay.body(request, CAP_SEND)
    relay.fields(data, {"kind", "c"})
    kind = data["kind"]
    if not isinstance(kind, str) or kind not in relay.cfg.kinds:
        raise Refuse(400, "bad_kind")
    out.kind = kind  # validated against the fixed list: safe to log
    if not e2e.blob_shape_ok(data["c"], e2e.NOTIFY_SIZES):
        raise Refuse(400, "bad_blob")
    reg = relay.registration(reg_key)
    relay.limit(relay.per_registration, reg_key)
    lim = relay.cfg.limits
    if kind in relay.cfg.background_kinds:
        payload = {"aps": {"content-available": 1}, "k": kind, "c": data["c"]}
        push = relay.push(
            reg.env, reg.device_token, "background", payload, 5, lim.background_expiry
        )
    else:
        aps = {
            "alert": {"title": relay.cfg.alert_title, "body": relay.cfg.alert_body},
            "mutable-content": 1,
            "category": kind,
            "sound": "default",
        }
        payload = {"aps": aps, "k": kind, "c": data["c"]}
        push = relay.push(
            reg.env, reg.device_token, "alert", payload, 10, lim.alert_expiry
        )

    def dead(result: ApnsResult) -> None:
        if result.status == 410:
            # Apple: the address is no longer active in this environment.
            ts = result.timestamp_ms // 1000 if result.timestamp_ms else None
            relay.store.gone_device(reg.device_token, reg.env, ts)
        else:
            # 400 BadDeviceToken: wrong or malformed for this environment, which
            # anyone can cause by registering someone's address as development.
            # Only the registration that sent loses it (DECISIONS.md D17), and
            # only if it still holds the address the push went to (D31).
            relay.store.delete_if(reg_key, reg.device_token, reg.env)

    await relay.deliver(push, out, dead, reg_key)
    # Apple took it: the address it went to is proven, if the registration
    # still holds it (the phone may have registered another meanwhile, D31).
    # A busy database never makes a delivered push a failure (D48).
    relay.after_delivery(
        relay.store.touch, reg_key, reg.device_token, reg.env, relay.now()
    )
    return 202, {"ok": True}


async def h_activity_send(relay: Relay, request: Request, out: Outcome):
    _, reg_key = relay.auth(request)
    data = await relay.body(request, CAP_SEND)
    event = data.get("event")
    if event == "start":
        relay.fields(data, {"event", "c", "a"})
    elif event in ("update", "end"):
        relay.fields(data, {"event", "c", "activity_id"})
    else:
        raise Refuse(400, "bad_event")
    out.kind = f"activity-{event}"
    if not e2e.blob_shape_ok(data["c"], e2e.ACTIVITY_SIZES):
        raise Refuse(400, "bad_blob")
    if event == "start" and not e2e.blob_shape_ok(data["a"], e2e.ACTIVITY_SIZES):
        raise Refuse(400, "bad_blob")
    aid = data.get("activity_id")
    if event != "start" and (
        not isinstance(aid, str) or not ACTIVITY_ID.fullmatch(aid)
    ):
        raise Refuse(400, "bad_activity_id")
    reg = relay.registration(reg_key)
    relay.limit(relay.per_registration, reg_key)
    aps: Dict[str, Any] = {
        "timestamp": relay.now(),
        "event": event,
        "content-state": {"c": data["c"]},
    }
    if event == "start":
        token = reg.la_start_token
        if not token:
            raise Refuse(409, "no_start_address")
        aps["attributes-type"] = relay.cfg.activity_attributes_type
        aps["attributes"] = {"c": data["a"]}
        aps["alert"] = {
            "title": relay.cfg.alert_title,
            "body": relay.cfg.activity_alert_body,
        }
        priority = 10

        def dead(result: ApnsResult) -> None:
            relay.store.gone_start_token(reg_key, token, reg.env)

    else:
        token = relay.store.get_activity(reg_key, aid)
        if token is None:
            raise Refuse(404, "no_activity")
        priority = 10 if event == "end" else 5

        def dead(result: ApnsResult) -> None:
            relay.store.gone_activity_token(reg_key, token, reg.env)

    push = relay.push(
        reg.env,
        token,
        "liveactivity",
        {"aps": aps},
        priority,
        relay.cfg.limits.activity_expiry,
    )
    await relay.deliver(push, out, dead, reg_key)
    # Not ``touch``: a Live Activity push reaches another address, so it does
    # not prove the registration's notification address (M3). Both writes
    # match the address the push went to: the phone may have sent a new one.
    now = relay.now()
    if event == "end":
        relay.after_delivery(relay.store.delete_activity, reg_key, aid, token)
    elif event == "update":
        relay.after_delivery(relay.store.touch_activity, reg_key, aid, token, now)
    return 202, {"ok": True}


# --- app ------------------------------------------------------------------------


async def maintenance_loop(relay, purge_every: float, sweep_every: float) -> None:
    """Retention every ``purge_every`` seconds; every ``sweep_every`` the
    rate-limit sweep, a VACUUM if anything was removed since the last one
    (D37), and the writes owed from a busy database (D48). An error is logged
    by type only (its message could hold a path or data) and the loop goes
    on: the 30-day promise depends on it."""
    last_purge = None
    while True:
        try:
            now = time.monotonic()
            if last_purge is None or now - last_purge >= purge_every:
                last_purge = now
                await relay.maintain_async()  # the purge runs in a thread (D33)
            else:
                relay.sweep()
                await relay.vacuum_async()
                relay.write_owed()
        except Exception as exc:
            log.error("event=maintain error=%s", type(exc).__name__)
        await asyncio.sleep(min(purge_every, sweep_every))


def create_app(
    cfg: Config,
    apple: ApnsSender,
    *,
    store: Optional[Store] = None,
    clock: Callable[[], float] = time.time,
    monotonic: Callable[[], float] = time.monotonic,
    maintain_every: Optional[float] = 3600,
) -> Starlette:
    store = store or Store(cfg.db_path)
    relay = Relay(cfg, apple, store, clock, monotonic)

    @contextlib.asynccontextmanager
    async def lifespan(app):
        task = None
        if maintain_every:
            task = asyncio.create_task(
                maintenance_loop(relay, maintain_every, cfg.limits.sweep_every)
            )
        try:
            yield
        finally:
            if task:
                task.cancel()
            try:
                await relay.stop()
            except Exception as exc:  # logged by type; the stop goes on
                log.error("event=vacuum error=%s", type(exc).__name__)
            await apple.aclose()
            store.close()

    routes = [
        Route("/v1/health", endpoint("health", h_health), methods=["GET"]),
        Route("/v1/register", endpoint("register", h_register), methods=["POST"]),
        Route("/v1/unregister", endpoint("unregister", h_unregister), methods=["POST"]),
        Route(
            "/v1/activity/token",
            endpoint("activity-token", h_activity_token),
            methods=["POST"],
        ),
        Route("/v1/send", endpoint("send", h_send), methods=["POST"]),
        Route(
            "/v1/activity/send",
            endpoint("activity-send", h_activity_send),
            methods=["POST"],
        ),
    ]
    app = Starlette(routes=routes, lifespan=lifespan)
    app.state.relay = relay
    return app
