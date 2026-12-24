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
import ipaddress
import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from . import e2e
from .apns import ApnsPush, ApnsResult, ApnsSender
from .config import Config
from .ratelimit import Buckets, SourceKeys
from .store import Store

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
    ) -> None:
        self.cfg, self.apple, self.store, self.clock = cfg, apple, store, clock
        lim = cfg.limits
        mk = lambda burst, rate: Buckets(  # noqa: E731
            burst, rate, clock, lim.forget_after, lim.max_buckets
        )
        self.per_source = mk(lim.source_burst, lim.source_rate)
        self.per_source_register = mk(lim.register_burst, lim.register_rate)
        self.per_registration = mk(lim.send_burst, lim.send_rate)
        #: One bucket for every caller together: new registrations (M3).
        self.new_registrations = mk(
            lim.new_registration_burst, lim.new_registration_rate
        )
        self.source_key = SourceKeys()
        self.proxy_warned = False

    def now(self) -> int:
        return int(self.clock())

    # --- maintenance -----------------------------------------------------------

    def maintain(self) -> int:
        """Retention and forgetting; runs hourly and at start."""
        lim = self.cfg.limits
        removed = self.store.purge(
            self.now(), lim.registration_ttl, lim.activity_ttl, lim.unproven_ttl
        )
        self.sweep()
        if self.cfg.log_dir not in ("", "-"):
            from .logfiles import prune

            prune(self.cfg.log_dir, lim.log_days, self.clock())
        return removed

    def sweep(self) -> None:
        """Forget idle rate-limit entries (every ``Limits.sweep_every`` seconds)."""
        for table in (
            self.per_source,
            self.per_source_register,
            self.per_registration,
            self.new_registrations,
        ):
            table.sweep()

    def check_proxy(self, request: Request) -> None:
        """Warn once when a proxy's forwarded address is being ignored (M1).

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
        if not raw and allow_empty:
            return {}
        try:
            data = json.loads(bytes(raw))
        except (ValueError, UnicodeDecodeError, RecursionError):
            raise Refuse(400, "bad_json") from None
        if not isinstance(data, dict):
            raise Refuse(400, "bad_json")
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
        self, push: ApnsPush, out: Outcome, on_dead: Callable[[ApnsResult], None]
    ) -> None:
        result = await self.apple.send(push)
        if result.status:
            out.apple = str(result.status)
        else:  # not sent: the network failed, or the 403 breaker is open
            out.apple = "held" if result.reason == "held" else "network"
        if result.ok:
            return
        if result.dead:
            on_dead(result)
            raise Refuse(410, "gone")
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
        try:
            relay.check_proxy(request)
            relay.limit(relay.per_source, relay.source_key(_host(request)))
            status, data = await handler(relay, request, out)
        except Refuse as refuse:
            status, data, retry = (
                refuse.status,
                {"error": refuse.code},
                refuse.retry_after,
            )
        except Exception as exc:  # never log the message: it could hold input
            log.error("event=%s error=%s", event, type(exc).__name__)
            status, data = 500, {"error": "internal"}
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
    if known is None:
        # Every caller shares this bucket, so junk cannot outgrow the table:
        # at most rate x unproven_ttl + burst rows that nobody sends to. It also
        # bounds how often the count below runs.
        relay.limit(relay.new_registrations, b"new")
        if relay.store.count() >= lim.max_registrations:
            raise Refuse(503, "full")
    if (known is None or known.device_token != device) and relay.store.count_device(
        device
    ) >= lim.max_per_device:
        raise Refuse(409, "too_many_pairings")
    relay.store.upsert(reg_key, env, device, start, relay.now())
    return 200, {"ok": True}


async def h_unregister(relay: Relay, request: Request, out: Outcome):
    _, reg_key = relay.auth(request)
    relay.limit(relay.per_source_register, relay.source_key(_host(request)))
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
            # Only the registration that sent loses it (DECISIONS.md D17).
            relay.store.delete(reg_key)

    await relay.deliver(push, out, dead)
    relay.store.touch(reg_key, relay.now())  # Apple took it: the row is proven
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
            relay.store.gone_start_token(reg_key, token)

    else:
        token = relay.store.get_activity(reg_key, aid)
        if token is None:
            raise Refuse(404, "no_activity")
        priority = 10 if event == "end" else 5

        def dead(result: ApnsResult) -> None:
            relay.store.gone_activity_token(reg_key, token)

    push = relay.push(
        reg.env,
        token,
        "liveactivity",
        {"aps": aps},
        priority,
        relay.cfg.limits.activity_expiry,
    )
    await relay.deliver(push, out, dead)
    # Not ``touch``: a Live Activity push reaches another address, so it does
    # not prove the registration's notification address (M3).
    now = relay.now()
    if event == "end":
        relay.store.delete_activity(reg_key, aid)
    elif event == "update":
        relay.store.touch_activity(reg_key, aid, now)
    return 202, {"ok": True}


# --- app ------------------------------------------------------------------------


async def maintenance_loop(relay, purge_every: float, sweep_every: float) -> None:
    """Retention every ``purge_every`` seconds, rate-limit sweep every
    ``sweep_every``. An error is logged by type only (its message could hold a
    path or data) and the loop goes on: the 30-day promise depends on it."""
    last_purge = None
    while True:
        try:
            now = time.monotonic()
            if last_purge is None or now - last_purge >= purge_every:
                last_purge = now
                relay.maintain()
            else:
                relay.sweep()
        except Exception as exc:
            log.error("event=maintain error=%s", type(exc).__name__)
        await asyncio.sleep(min(purge_every, sweep_every))


def create_app(
    cfg: Config,
    apple: ApnsSender,
    *,
    store: Optional[Store] = None,
    clock: Callable[[], float] = time.time,
    maintain_every: Optional[float] = 3600,
) -> Starlette:
    store = store or Store(cfg.db_path)
    relay = Relay(cfg, apple, store, clock)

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
