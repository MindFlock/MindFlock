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

HEX_TOKEN = re.compile(r"^[0-9a-f]{64}$")
PUSH_ADDRESS = re.compile(r"^(?:[0-9a-f]{2}){32,100}$")
ACTIVITY_ID = re.compile(r"^[0-9a-f]{32}$")

#: Byte caps per route (all under Limits.max_body).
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
        self.source_key = SourceKeys()

    def now(self) -> int:
        return int(self.clock())

    # --- maintenance -----------------------------------------------------------

    def maintain(self) -> int:
        """Retention and forgetting; runs hourly and at start."""
        lim = self.cfg.limits
        removed = self.store.purge(self.now(), lim.registration_ttl, lim.activity_ttl)
        for table in (self.per_source, self.per_source_register, self.per_registration):
            table.sweep()
        return removed

    # --- request plumbing ------------------------------------------------------

    def limit(self, table: Buckets, key: bytes) -> None:
        wait = table.take(key)
        if wait is not None:
            raise Refuse(429, "rate_limited", retry_after=int(wait) + 1)

    @staticmethod
    def auth(request: Request) -> Tuple[str, bytes]:
        value = request.headers.get("authorization", "")
        scheme, _, token = value.partition(" ")
        if scheme.lower() != "bearer" or not HEX_TOKEN.match(token):
            raise Refuse(401, "unauthorized")
        return token, e2e.token_hash(token)

    @staticmethod
    async def body(
        request: Request, cap: int, allow_empty: bool = False
    ) -> Dict[str, Any]:
        declared = request.headers.get("content-length")
        if declared is not None:
            if not declared.isdigit():
                raise Refuse(400, "bad_request")
            if int(declared) > cap:
                raise Refuse(413, "too_large")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > cap:
                raise Refuse(413, "too_large")
        if not raw and allow_empty:
            return {}
        try:
            data = json.loads(bytes(raw))
        except (ValueError, UnicodeDecodeError):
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
        out.apple = str(result.status) if result.status else "network"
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
    if not isinstance(device, str) or not PUSH_ADDRESS.match(device):
        raise Refuse(400, "bad_device_token")
    if start is not None and (
        not isinstance(start, str) or not PUSH_ADDRESS.match(start)
    ):
        raise Refuse(400, "bad_start_token")
    if (
        relay.store.get(reg_key) is None
        and relay.store.count() >= relay.cfg.limits.max_registrations
    ):
        raise Refuse(503, "full")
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
    if not isinstance(aid, str) or not ACTIVITY_ID.match(aid):
        raise Refuse(400, "bad_activity_id")
    if not isinstance(token, str) or not PUSH_ADDRESS.match(token):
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
        ts = result.timestamp_ms // 1000 if result.timestamp_ms else None
        relay.store.gone_device(reg.device_token, ts)

    await relay.deliver(push, out, dead)
    relay.store.touch(reg_key, relay.now())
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
    if event != "start" and (not isinstance(aid, str) or not ACTIVITY_ID.match(aid)):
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
            relay.store.gone_start_token(token)

    else:
        token = relay.store.get_activity(reg_key, aid)
        if token is None:
            raise Refuse(404, "no_activity")
        priority = 10 if event == "end" else 5

        def dead(result: ApnsResult) -> None:
            relay.store.gone_activity_token(token)

    push = relay.push(
        reg.env,
        token,
        "liveactivity",
        {"aps": aps},
        priority,
        relay.cfg.limits.activity_expiry,
    )
    await relay.deliver(push, out, dead)
    now = relay.now()
    relay.store.touch(reg_key, now)
    if event == "end":
        relay.store.delete_activity(reg_key, aid)
    elif event == "update":
        relay.store.touch_activity(reg_key, aid, now)
    return 202, {"ok": True}


# --- app ------------------------------------------------------------------------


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

            async def loop():
                while True:
                    relay.maintain()
                    await asyncio.sleep(maintain_every)

            task = asyncio.create_task(loop())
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
