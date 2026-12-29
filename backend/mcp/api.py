"""The MCP server's view of the MindFlock HTTP API — a thin, retrying wrapper
over :mod:`backend.client`.

Discovery is lazy (the first call probes; a server that is down at agent start
is not an error until a tool actually needs it) and is redone after any
connection failure, because the usual cause is a server restart.

Retries: connection failures are retried with backoff for a budget —
:data:`NORMAL_RETRY_S` for an ordinary call, :data:`WAIT_RETRY_S` inside the
long waits (a restart mid-wait must not read as "the worker failed"). Only
idempotent requests (GET) are retried after a READ timeout
(:class:`client.RequestTimeout`) or a connection that dropped after the
request was sent (:class:`client.ConnectionDropped`), since the server may
already have acted on a POST; a refused connection is safe to retry for any
method. The final failure becomes a :class:`ToolError` naming the address.

A POST to a route that keeps request receipts (:func:`receipt_route`: create
a session, a batch of them, leave a message) is the exception: it carries a
``request_id`` (the caller's, or one made here), so after a timeout it is
asked ONCE more with that id — the server answers the first result
(``replayed``) instead of acting twice, or says it is still at it, which is
waited out briefly. When even that gets no answer the error gives the id and
the call that checks; any other POST's timeout says how to check.

HTTP errors are not retried: :class:`client.ApiError` propagates for the tool
to translate (most become a ``ToolError`` with the server's own message); a
401/403 becomes a ``ToolError`` naming the auth problem at once. A 5xx other
than 502/503/504 (upstream: peer offline, push refused, timeout) is marked
``fault`` on its way out, so the failure it causes is reported as a MindFlock
fault (:data:`backend.mcp.protocol.FAULT_HINT`).
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
import uuid
from typing import Any, Callable, List, Mapping, Optional

from backend import client
from backend.mcp.protocol import ToolError

__all__ = [
    "Api",
    "NORMAL_RETRY_S",
    "WAIT_RETRY_S",
    "quote_title",
    "receipt_route",
    "how_to_check",
]

#: Connection-retry budget for an ordinary tool call.
NORMAL_RETRY_S = 5.0
#: Connection-retry budget inside the long waits (rides out a server restart).
WAIT_RETRY_S = 120.0

_IDEMPOTENT = ("GET",)

#: 5xx statuses that name a failure UPSTREAM of MindFlock — a remote or peer
#: that is offline, a push the remote refused, a model that timed out — not a
#: MindFlock fault; every other 5xx is one (see :meth:`Api.request`).
_UPSTREAM_5XX = (502, 503, 504)


#: POST routes that run at most once per ``request_id`` (server.py's
#: ``_once_per_request``): a local session's messages (a ``device::title``
#: is proxied to a computer that may predate receipts), a create, a batch.
_RECEIPT_ROUTES = re.compile(r"^/api/instances(/batch|/[^/?:]+/messages)?$")
#: How long a retried request may wait on "still being handled" (409).
_IN_PROGRESS_WAIT_S = 20.0


def receipt_route(method: str, path: str) -> bool:
    """Whether ``method path`` keeps request receipts, so it is safe to send
    again with the same ``request_id``."""
    return method == "POST" and bool(_RECEIPT_ROUTES.match(path.split("?", 1)[0]))


def how_to_check(path: str) -> str:
    """The call that tells whether a request that got no answer took effect."""
    bare = path.split("?", 1)[0]
    m = re.match(r"^/api/instances/([^/]+)(/.*)?$", bare)
    if m and m.group(1) != "batch":
        title = urllib.parse.unquote(m.group(1))
        if (m.group(2) or "").startswith("/messages"):
            return "read_output(title=%r) or check_inbox on that side" % title
        return "get_session(title=%r)" % title
    if bare.startswith("/api/instances"):
        return "list_sessions"
    return "the matching list or get tool"


def quote_title(title: str) -> str:
    """A session title as one URL path segment (titles may hold spaces;
    ``::`` of remote titles stays readable — ``:`` is legal in a segment)."""
    return urllib.parse.quote(title, safe=":@")


def _is_remote_instance_path(path: str) -> bool:
    """A per-instance route for a REMOTE (``device::title``) session — one the
    local server proxies to the peer, passing the peer's status through."""
    bare = path.split("?", 1)[0]
    return bare.startswith("/api/instances/") and "::" in bare


def _auth_error(err: "client.ApiError", path: str, where: str) -> str:
    """The ToolError text for a 401/403 on ``path``.

    A proxied ``device::title`` route carries the PEER's refusal (remote
    control off, a rotated pairing key) — blaming the local token there sends
    the user to fix something that isn't broken, so the peer's reason is
    shown instead. Everything else gets the local-token hint, with the
    server's own words kept."""
    if isinstance(err, client.AuthRejected):
        return err.message
    if _is_remote_instance_path(path):
        return (
            "the remote device refused the request (HTTP %d: %s); the local "
            "server's token is fine — check remote control / pairing on that "
            "device" % (err.status, err.message)
        )
    hint = client.auth_hint(where)
    if err.message and err.message not in hint:
        hint = "%s (server said: %s)" % (hint, err.message)
    return hint


class Api:
    """Lazy-discovering, retrying JSON client for one MindFlock server."""

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        env: Optional[Mapping[str, str]] = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.host = host
        self.port = port
        self.env = env
        self._sleep = sleep
        self._clock = clock
        self._base: Optional[str] = None
        self._config: Optional[dict] = None

    # -- discovery ------------------------------------------------------------ #
    def describe(self) -> str:
        """The address this wrapper talks to (for messages), discovered or not."""
        if self._base:
            return self._base
        host = (
            self.host or (self.env or {}).get("MINDFLOCK_HOST") or client.DEFAULT_HOST
        )
        port = (
            self.port or (self.env or {}).get("MINDFLOCK_PORT") or client.DEFAULT_PORT
        )
        return "http://%s:%s" % (host, port)

    def base(self) -> str:
        """The server's base URL, discovering it on first use."""
        if self._base is None:
            self._base = client.discover(self.host, self.port, self.env)
        return self._base

    def config(self, refresh: bool = False) -> dict:
        """``GET /api/config`` (cached; ``refresh`` re-reads)."""
        if self._config is None or refresh:
            cfg = self.get("/api/config")
            self._config = cfg if isinstance(cfg, dict) else {}
        return self._config

    # -- requests ------------------------------------------------------------- #
    def request(
        self,
        method: str,
        path: str,
        payload: Optional[dict] = None,
        *,
        timeout: float = client.REQUEST_TIMEOUT_S,
        retry_s: float = NORMAL_RETRY_S,
        text: bool = False,
        sleep: Optional[Callable[[float], None]] = None,
    ) -> Any:
        """One API call with connection retries (see the module docstring).

        ``sleep`` lets a waiting tool pass its cancellable sleep, so a cancel
        interrupts the backoff too."""
        nap = sleep or self._sleep
        deadline = self._clock() + max(0.0, retry_s)
        delay = 0.25
        receipts = receipt_route(method, path) and (
            payload is None or isinstance(payload, dict)
        )
        if receipts:
            payload = dict(payload or {})
            if not payload.get("request_id"):
                payload["request_id"] = "mcp-" + uuid.uuid4().hex[:16]
        asked_again = False
        while True:
            try:
                base = self.base()
                if text:
                    return client.get_text(base, path, timeout=timeout)
                if method == "GET":
                    return client.get(base, path, timeout=timeout)
                if method == "DELETE":
                    return client.delete(base, path, timeout=timeout)
                if method == "PATCH":
                    # backend.client has no patch(); its one round-trip
                    # takes any method (the flight rename / step edit).
                    return client._request(
                        base + path,
                        json.dumps(payload or {}).encode("utf-8"),
                        timeout,
                        method="PATCH",
                    )
                return client.post(base, path, payload, timeout=timeout)
            except (client.RequestTimeout, client.ConnectionDropped) as err:
                if receipts and not asked_again:
                    # Safe to ask again: the same request_id answers the
                    # first result instead of doing it twice.
                    asked_again = True
                    timeout = max(timeout, client.REQUEST_TIMEOUT_S)
                    return self._ask_again(method, path, payload, timeout, nap)
                if method not in _IDEMPOTENT:
                    raise ToolError(
                        self._no_answer(method, path, payload, err)
                    ) from None
                last: Exception = err
            except client.ServerNotFound as err:
                last = err
            except client.ApiError as err:
                if err.status in (401, 403) and not (
                    isinstance(err.payload, dict) and err.payload.get("code")
                ):
                    # A server that refuses our token is THERE: never retried,
                    # never reported as "not reachable". (A route's own refusal
                    # carries a ``code`` — a secret file, not your item — and
                    # is the tool's to explain.)
                    raise ToolError(_auth_error(err, path, self.describe())) from None
                if err.status >= 500 and err.status not in _UPSTREAM_5XX:
                    # A MindFlock server fault: the ToolError a tool raises
                    # while handling this carries it in __context__, and the
                    # protocol layer offers report_issue (protocol.FAULT_HINT).
                    err.fault = True
                raise
            # Connection-level failure: forget the address (a restarted server
            # may come back elsewhere) and back off until the budget runs out.
            self._base = None
            if self._clock() + delay > deadline:
                raise ToolError(
                    "MindFlock server not reachable at %s (%s). Is `mindflock "
                    "serve` running?" % (self.describe(), last)
                ) from None
            nap(delay)
            delay = min(delay * 2, 5.0)

    def _no_answer(
        self, method: str, path: str, payload: Optional[dict], err: Exception
    ) -> str:
        """What to say when a request that changes things got no answer."""
        rid = (payload or {}).get("request_id") if receipt_route(method, path) else None
        if rid:
            return (
                "MindFlock server at %s did not answer %s %s, asked twice (%s). "
                "Nothing is done twice: call the tool again with "
                "request_id=%r and it answers the first result; or check "
                "with %s"
                % (self.describe(), method, path, err, rid, how_to_check(path))
            )
        return (
            "MindFlock server at %s did not answer %s %s (%s); it may still "
            "have done it: check with %s before trying again"
            % (self.describe(), method, path, err, how_to_check(path))
        )

    def _ask_again(
        self,
        method: str,
        path: str,
        payload: dict,
        timeout: float,
        nap: Callable[[float], None],
    ) -> Any:
        """The one retry of a receipt route after no answer: same
        ``request_id``. "Still being handled" (409 in_progress) is waited out
        for :data:`_IN_PROGRESS_WAIT_S`."""
        until = self._clock() + _IN_PROGRESS_WAIT_S
        while True:
            try:
                return client.post(self.base(), path, payload, timeout=timeout)
            except (client.RequestTimeout, client.ConnectionDropped) as err:
                raise ToolError(self._no_answer(method, path, payload, err)) from None
            except client.ServerNotFound as err:
                raise ToolError(self._no_answer(method, path, payload, err)) from None
            except client.ApiError as err:
                busy = isinstance(err.payload, dict) and err.payload.get("in_progress")
                if busy and self._clock() < until:
                    nap(1.0)
                    continue
                if busy:
                    raise ToolError(
                        self._no_answer(method, path, payload, err)
                    ) from None
                raise

    def get(self, path: str, **kw: Any) -> Any:
        return self.request("GET", path, **kw)

    def post(self, path: str, payload: Optional[dict] = None, **kw: Any) -> Any:
        return self.request("POST", path, payload, **kw)

    def delete(self, path: str, **kw: Any) -> Any:
        return self.request("DELETE", path, **kw)

    def patch(self, path: str, payload: Optional[dict] = None, **kw: Any) -> Any:
        return self.request("PATCH", path, payload, **kw)

    def get_text(self, path: str, **kw: Any) -> str:
        return self.request("GET", path, text=True, **kw)

    # -- convenience ---------------------------------------------------------- #
    def instances(self, **kw: Any) -> List[dict]:
        """``GET /api/instances`` as a list of dict rows (never None)."""
        rows = self.get("/api/instances", **kw)
        return (
            [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
        )

    @staticmethod
    def inst_path(title: str, suffix: str = "") -> str:
        return "/api/instances/" + quote_title(title) + suffix
