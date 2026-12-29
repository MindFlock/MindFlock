"""Bearer-token auth for the web server — the productization safety gate.

The server prints a Tailscale URL and now drives real workflows (creating
sessions, sending prompts, committing), so exposing it on a tailnet with no
login is a real risk. This adds a single shared bearer token, checked by one
ASGI middleware that covers **both** HTTP routes and websockets (the terminal /
events sockets included) before any handler runs.

Design goals: zero friction for the existing localhost workflow, one-scan setup
for the phone.

* **When it's on.** Auth engages when the server is started EXPLICITLY beyond
  localhost (``CS_WEB_MODE`` set to a non-local mode, e.g. tailscale) OR an env
  token is provided (``MINDFLOCK_AUTH_TOKEN``) OR ``MINDFLOCK_AUTH=1``. It stays
  off for a plain localhost run, a bare ``uvicorn``, and the test suite (all of
  which leave ``CS_WEB_MODE`` local/unset) unless forced. ``MINDFLOCK_AUTH=0``
  forces it off. A *persisted* ``general.auth_token`` is only the token VALUE —
  it never flips the gate on by itself (so a local test run whose real settings
  carry one isn't suddenly gated).
* **The token.** Resolved ``MINDFLOCK_AUTH_TOKEN`` env → ``general.auth_token``
  setting → auto-generated once and persisted to the settings store. Printed in
  the startup banner and baked into the ``/m?token=…`` QR so a phone lands
  authenticated in one scan.
* **How a request proves it.** A ``mf_auth`` cookie (set after first auth), an
  ``Authorization: Bearer <token>`` header, or a ``?token=`` query param. A
  valid ``?token=`` triggers a redirect that sets the cookie and strips the
  token from the URL so it doesn't linger in history. A browser navigation with
  no valid token gets a tiny inline login page; an API/websocket call gets a
  401 / close. Untagged devices owned by a trusted Tailscale login skip the
  token entirely (opt-in, :mod:`backend.web.core.tailnet_trust`).
* **One origin, several servers.** The shared phone link
  (:mod:`backend.web.core.shared_link`) is one hostname answered by whichever
  of the user's devices is up, each with its OWN token. So the browser keeps a
  cookie per token — ``mf_auth_<hash>`` beside the plain ``mf_auth`` — and a
  server accepts the request when ANY of them is its token. The shared QR
  carries every paired device's token (``?token=a&token=b``); whichever device
  answers the scan validates its own and stores all of them, so the next
  request is signed in no matter which device takes it. A server never accepts
  another device's token: the fan-out widens what the browser remembers, not
  what any server trusts.
* **The fleet key.** The one exception is the key the owner's devices share
  once they are joined ("Your devices", :mod:`backend.web.core.fleet`). Every
  member accepts it beside its own token (:func:`token_valid`), so members
  authenticate to each other with it and a phone that holds it is accepted by
  any of them — on the origin it signed in on (cookies are per origin; the
  shared link is the one origin every member answers). Holding it IS being
  one of the owner's devices; it only ever leaves a member inside an approved
  join. :func:`own_token_valid` is the check that excludes it.
* **Privileged actions.** Some routes (approving a device into the fleet,
  showing a join code) must be done by the person AT this device, never
  relayed by another MindFlock nor reached by an anonymous tailnet caller of a
  gate-off server: :func:`privileged`. Changing what runs on the owner's
  devices (launch flags, accounts, templates, custom agents, the gate itself
  — anything settings sync would spread) needs the same, unless the server
  can't be reached from beyond this machine at all: :func:`may_configure`.

Comparisons use ``hmac.compare_digest`` (constant-time). The token is a
capability, not a password — treat the URL+token like an SSH key. A
compromised token is rotated via :func:`rotate_token` (Settings → Security),
which invalidates every issued cookie/QR/paired device at once.

Independent of the token gate — enforced even when it's off — the middleware
refuses browser cross-origin requests (:func:`origin_ok`; WebSocket handshakes
ignore CORS, so this is what stops a malicious webpage from driving the agent
terminals on 127.0.0.1) and DNS-rebinding ``Host`` headers (:func:`host_ok`):
in local mode only loopback names pass; in an exposed mode, loopback plus this
node's own tailnet addresses and names (and, bound to every interface, its
LAN addresses).
"""

from __future__ import annotations

import asyncio
import contextvars
import hashlib
import hmac
import ipaddress
import os
import re
import secrets
import socket
import threading
import time
from typing import Iterable, List, Optional
from urllib.parse import parse_qs

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse

COOKIE_NAME = "mf_auth"
QUERY_PARAM = "token"
_WS_CLOSE_UNAUTHORIZED = 4401
_WS_CLOSE_FORBIDDEN = 4403

# Hostnames that are always this machine. Used by the browser-attack guards
# below (Origin / Host checks) — compared with the port stripped.
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

# Paths reachable without a token (the login page posts here; the favicon keeps
# the tab from 404-spamming the login page; the remote hello is the tailnet
# device-discovery identity ping — tiny, read-only, and it must answer before
# any pairing has happened, see backend.web.core.remote; /join is the static
# page a peer invite link opens — the joiner is a stranger with no token, and
# the code stays in the URL fragment, so the page holds nothing of ours).
_PUBLIC_PATHS = frozenset({"/api/auth", "/favicon.ico", "/api/remote/hello", "/join"})

# The device-to-device half of joining "Your devices" (backend.web.core.fleet):
# a device that is not yet a member holds no credential here, so redeeming a
# join code, asking to join, and polling for the answer must get past both the
# token gate and the remote-control gate. Matched on (METHOD, exact path) — the
# approve/deny routes beside them are privileged and must stay gated, so no
# prefix match. Each route guards itself (single-use codes, a per-request
# secret, a per-IP rate limit).
_PUBLIC_FLEET_ROUTES = frozenset(
    {("POST", "/api/fleet/redeem"), ("POST", "/api/fleet/requests")}
)
#: ``GET /api/fleet/requests/<id>`` — the joiner's poll; the id is
#: ``token_hex(8)``, so exactly one segment of 16 lower-case hex.
_PUBLIC_FLEET_POLL = re.compile(r"/api/fleet/requests/[a-f0-9]{16}")
#: ``POST /api/fleet/requests/<id>/cancel`` — the joiner withdraws its own
#: request (it proves which with the request's secret).
_PUBLIC_FLEET_CANCEL = re.compile(r"/api/fleet/requests/[a-f0-9]{16}/cancel")
#: ``POST /api/notify/act/<token>`` — the Yes / No button of a dialog push,
#: fired by the ntfy app on the phone, which holds no credential of ours. The
#: token IS the credential: 32 lower-case hex (``secrets.token_hex(16)``),
#: single use, ten minutes, bound to one dialog and one key
#: (backend.web.core.voice_actions). POST only — the route has no GET — and
#: exactly that shape, so nothing else under /api/notify opens up.
_PUBLIC_VOICE_ACT = re.compile(r"/api/notify/act/[a-f0-9]{32}")
#: ``/api/hooks/flight/<token>`` — a flight stop's inbound hook (the ``listen``
#: kind: Grafana, Slack, CI post to it) and ``…/<token>/done`` — the
#: ``someone`` perch's one-tap page, opened by a person who holds no
#: credential of ours (backend.web.core.flight_kinds._hooks). The token IS
#: the credential: 32 lower-case hex, bound to one stop, spent on use, 404
#: otherwise. POST for both; GET only for the ``/done`` page (it has no side
#: effect).
_PUBLIC_FLIGHT_HOOK = re.compile(r"/api/hooks/flight/[a-f0-9]{32}(/done)?")
#: ``POST /api/hooks/flyway/<token>`` — an outside system (Grafana, Slack, CI)
#: firing a flyway whose trigger is ``hook``; it holds no credential of ours,
#: the token IS the credential: 32 lower-case hex minted when the plan was
#: saved (backend.web.core.flight_triggers). POST only, exactly that shape.
_PUBLIC_FLYWAY_HOOK = re.compile(r"/api/hooks/flyway/[a-f0-9]{32}")

# Member-to-member routes: each handler checks the fleet key itself and
# refuses with the fleet-aware 401 (fleet.unauthorized_body: id, key epoch,
# key fingerprint — nothing secret). A member that missed a key change holds
# an OLD key, so if the gates here answered first (a generic 401, or the
# remote-control 403 for a key that isn't the current one) the caller could
# never learn that, and never hand it the new key. So these exact (METHOD,
# path) pairs get past both gates — except a relayed request bearing this
# device's OWN token while remote control is off: that is a paired
# non-member, which the toggle governs (the export route would accept it).
_MEMBER_FLEET_ROUTES = frozenset(
    {
        ("GET", "/api/fleet/roster"),
        ("POST", "/api/fleet/roster"),
        ("POST", "/api/fleet/rekey"),
        ("POST", "/api/fleet/rotate-token"),
        # Approve from wherever you are: a member hands over the requests
        # waiting on it, and sends back the answer given there.
        ("POST", "/api/fleet/pending"),
        ("POST", "/api/fleet/member-approve"),
        # "Update all my devices": another member asks this one to update
        # (backend.web.core.fleet_update), and follows its progress.
        ("POST", "/api/fleet/update/apply"),
        ("GET", "/api/fleet/update/state"),
        ("POST", "/api/settings/sync/nudge"),
        ("GET", "/api/settings/sync/export"),
    }
)

# Requests proxied by ANOTHER MindFlock device carry this header (lower-case
# for the ASGI header list). They're refused outright unless this device's
# `general.remote_control` toggle is on — that toggle is the permission the
# user grants, independent of (and checked before) the token gate. It only
# governs devices paired by pasted token that are NOT in this device's fleet:
# a request bearing the current fleet key is a member's, and passes.
_REMOTE_HEADER = b"x-mindflock-remote"

#: The person the relaying device belongs to (docs/people.md), lower-case for
#: the ASGI header list. Recorded on the request (:func:`request_person`);
#: an identifier only — it never lets anything through this gate.
_PERSON_HEADER = b"x-mindflock-person"

#: Most ``mf_auth*`` cookies / ``?token=`` values one request is checked
#: against — one per device on the shared link, with room to spare. A bound,
#: so a request stuffed with candidates can't turn each check into a loop.
_MAX_CANDIDATES = 16

#: What a token may look like to be stored as a cookie. Generated tokens are
#: ``token_urlsafe`` (base64url); an operator-set one is held to the same
#: alphabet before it is ever echoed into a ``Set-Cookie`` header.
_COOKIE_SAFE = re.compile(r"^[A-Za-z0-9_-]{8,256}$")

#: Hostnames that reach this server through a ``tailscale serve`` front — the
#: shared phone link's service name. ``host_ok`` accepts them in local mode
#: (tailscale serve preserves the ``Host`` header, and the proxied request
#: arrives on 127.0.0.1). Registered by :mod:`backend.web.core.shared_link`.
_FRONTED_HOSTS: set = set()


def _truthy(v: Optional[str]) -> Optional[bool]:
    if v is None or v == "":
        return None
    return v.strip().lower() in ("1", "true", "yes", "on")


def _exposed_mode() -> bool:
    """True only when the server was started EXPLICITLY beyond localhost.

    ``run.py`` always exports ``CS_WEB_MODE`` (``tailscale`` by default,
    ``local`` for a localhost run). An UNSET value means neither — a bare
    ``uvicorn`` run or the test suite — and must NOT auto-enable auth, or every
    TestClient call would 401. So: set AND not a local mode == exposed.
    """
    mode = (os.environ.get("CS_WEB_MODE") or "").strip().lower()
    return bool(mode) and mode not in ("local", "localhost")


def _env_token() -> str:
    """Token from the environment only (an explicit enable signal)."""
    return (os.environ.get("MINDFLOCK_AUTH_TOKEN") or "").strip()


def _configured_token() -> str:
    """Env → settings token (no generation). Empty when none is set.

    Used to resolve the token VALUE — not to decide whether auth is on. A
    persisted ``general.auth_token`` is auto-generated as a side effect, so its
    mere presence must not flip auth on (that would break a local test run whose
    real settings happen to carry one); enabling is an explicit signal only
    (see :func:`auth_enabled`).
    """
    env = _env_token()
    if env:
        return env
    try:
        from backend.config import settings as _settings

        return (_settings.load_settings().general.auth_token or "").strip()
    except Exception:  # noqa: BLE001 — settings must never break the request path
        return ""


def _auth_mode() -> str:
    """User's persisted gate choice: ``"on"`` | ``"off"`` | ``"auto"`` (default).

    Read fresh each call so a change in Settings takes effect without a restart.
    Anything unrecognised (including ``""``) means auto.
    """
    try:
        from backend.config import settings as _settings

        mode = (_settings.load_settings().general.auth_mode or "").strip().lower()
    except Exception:  # noqa: BLE001 — settings must never break the request path
        return "auto"
    return mode if mode in ("on", "off", "auto") else "auto"


def effective_mode() -> str:
    """The user's chosen gate mode for display in Settings (``on``/``off``/``auto``).

    Reflects only the persisted preference, not env overrides — the UI select is
    bound to ``general.auth_mode`` and shows what the user picked.
    """
    return _auth_mode()


def auth_enabled() -> bool:
    """Whether the auth gate is active for this process (see module docstring).

    Precedence: the ``MINDFLOCK_AUTH`` env var (operator override) → the user's
    persisted ``general.auth_mode`` (on/off) → an explicit env token → the
    exposed-beyond-localhost heuristic.
    """
    forced = _truthy(os.environ.get("MINDFLOCK_AUTH"))
    if forced is not None:
        return forced
    mode = _auth_mode()
    if mode == "on":
        return True
    if mode == "off":
        return False
    if _env_token():  # an explicitly-provided env token opts in
        return True
    return _exposed_mode()


def get_token() -> str:
    """The active token, generating + persisting one on first use when auth is
    on but nothing is configured. Returns "" only if persistence itself fails."""
    tok = _configured_token()
    if tok:
        return tok
    # Generate once and persist to the settings store so it survives restarts.
    new = secrets.token_urlsafe(32)  # 256 bits — a network-facing capability
    try:
        from backend.config import settings as _settings

        _settings.update_settings(general={"auth_token": new})
        return new
    except Exception:  # noqa: BLE001
        # Couldn't persist — fall back to a process-lifetime token so the server
        # is still protected (it just rotates on restart).
        global _EPHEMERAL
        if not _EPHEMERAL:
            _EPHEMERAL = new
        return _EPHEMERAL


_EPHEMERAL = ""


def rotate_token() -> str:
    """Mint, persist, and return a NEW token — compromise recovery.

    Every previously issued credential (signed-in browser cookies, ``/m?token=``
    QR codes, tokens stored by paired MindFlock devices) stops working the
    moment this returns; the caller re-issues its own cookie from the return
    value. Raises ``RuntimeError`` when the token is pinned by the
    ``MINDFLOCK_AUTH_TOKEN`` env var (rotating the setting would be a silent
    no-op — the env always wins), and lets a settings-store failure propagate
    (a rotation that didn't persist hasn't rotated anything).
    """
    if _env_token():
        raise RuntimeError(
            "the access token is set via MINDFLOCK_AUTH_TOKEN — unset the "
            "env var (and restart) to manage the token here"
        )
    new = secrets.token_urlsafe(32)  # 256 bits — a network-facing capability
    from backend.config import settings as _settings

    _settings.update_settings(general={"auth_token": new})
    # A process-lifetime fallback token from an earlier failed persist (see
    # get_token) is dead now — the settings store is writable again.
    global _EPHEMERAL
    _EPHEMERAL = ""
    return new


def own_token_valid(candidate: Optional[str]) -> bool:
    """Constant-time compare ``candidate`` against THIS device's token only.

    What a route asks when the fleet key must not do: ``POST /api/fleet/adopt``
    hands this device to a fleet, so it takes the token the user pasted on the
    other device (proof they control this one), never a fleet key a member
    already holds."""
    if not candidate:
        return False
    tok = get_token()
    if not tok:
        return False
    # Bytes, not str: compare_digest raises TypeError on a non-ASCII str (a
    # header byte >= 0x80 arrives as one), which would be a 500, not a 401.
    return hmac.compare_digest(
        str(candidate).encode("utf-8", "surrogateescape"),
        str(tok).encode("utf-8", "surrogateescape"),
    )


def _fleet_key_valid(candidate: Optional[str]) -> bool:
    """Whether ``candidate`` is the fleet key (see :mod:`backend.web.core.fleet`).

    Imported lazily (the fleet store reads settings paths) and never raises —
    a broken fleet store must degrade to "own token only", not to a 500 on
    every request."""
    if not candidate:
        return False
    try:
        from backend.web.core import fleet as _fleet

        return bool(_fleet.key_valid(str(candidate)))
    except Exception:  # noqa: BLE001 — the request path must never break
        return False


def token_valid(candidate: Optional[str]) -> bool:
    """Whether ``candidate`` is a credential this device accepts: its own token
    or the fleet key every one of the owner's devices holds. Constant-time.

    The fleet key is a full credential on every member (holding it == being
    one of the owner's devices), so the bearer, the cookies, ``?token=`` and
    the websocket path all accept it through here."""
    return own_token_valid(candidate) or _fleet_key_valid(candidate)


def any_token_valid(candidates: Iterable[Optional[str]]) -> bool:
    """True when any of ``candidates`` is the active token (each compared in
    constant time; at most :data:`_MAX_CANDIDATES` are looked at)."""
    for i, cand in enumerate(candidates):
        if i >= _MAX_CANDIDATES:
            break
        if token_valid(cand):
            return True
    return False


def phone_pairing_on() -> bool:
    """Whether this device's gate takes paired phones' own sign-ins: the
    person's switch ``general.phone_pairing`` (Settings → Your phone, "Each
    phone signs in on its own"; default off, per device). Off, a paired
    phone's credential is not a credential at all — the gate is exactly what
    it was before phones could pair. Never raises (an unreadable store reads
    as off)."""
    try:
        from backend.config.settings import load_settings

        return load_settings().general.phone_pairing is True
    except Exception:  # noqa: BLE001
        return False


def phone_signed_in(candidates: Iterable[Optional[str]]) -> Optional[dict]:
    """The paired phone (its public record: ``id``, ``name``, ``kind``,
    ``can_type``…) whose own sign-in is one of ``candidates`` — the cookies
    and the ``Authorization: Bearer`` value — while :func:`phone_pairing_on`;
    else None. Deliberately NOT part of :func:`token_valid`: everything that
    hands out or forwards the access token (the ``?token=`` redirect,
    :func:`may_see_own_token`, the fleet routes) must keep refusing a phone's
    credential, which signs in that one phone and nothing else. Never
    raises (a broken store signs nobody in)."""
    cands = [c for c in candidates if c][:_MAX_CANDIDATES]
    if not cands or not phone_pairing_on():
        return None
    try:
        from backend.web.core import mobile_access as _mobile_access

        for c in cands:
            phone = _mobile_access.phone_for(c)
            if phone is not None:
                return phone
    except Exception:  # noqa: BLE001
        pass
    return None


def _public_pair_route(scope) -> bool:
    """The phone pairing routes (``GET /pair``, ``POST /api/mobile/pair``,
    ``GET /api/mobile/hello``) while phone pairing is on: the phone has no
    sign-in yet. See :func:`backend.web.core.mobile_pair.public_route`."""
    if scope.get("type") != "http":
        return False
    if scope.get("path") not in ("/pair", "/api/mobile/pair", "/api/mobile/hello"):
        return False
    try:
        from backend.web.core import mobile_pair as _mobile_pair

        return _mobile_pair.public_route(scope)
    except Exception:  # noqa: BLE001
        return False


def cookie_name_for(token: str) -> str:
    """The per-token cookie name (``mf_auth_<12 hex>``) — stable for a token,
    distinct across devices, and reveals nothing about the token itself."""
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]
    return "%s_%s" % (COOKIE_NAME, digest)


def _cookies_from(headers: list) -> List[str]:
    """Every ``mf_auth`` / ``mf_auth_<hash>`` cookie value, plain one first."""
    plain: List[str] = []
    keyed: List[str] = []
    for k, v in headers:
        if k == b"cookie":
            for part in v.decode("latin-1").split(";"):
                name, _, val = part.strip().partition("=")
                if name == COOKIE_NAME:
                    plain.append(val)
                elif name.startswith(COOKIE_NAME + "_"):
                    keyed.append(val)
    return (plain + keyed)[:_MAX_CANDIDATES]


def _bearer_from(headers: list) -> Optional[str]:
    for k, v in headers:
        if k == b"authorization":
            s = v.decode("latin-1")
            if s.lower().startswith("bearer "):
                return s[7:].strip()
    return None


def presented_token(scope) -> bool:
    """Whether the request itself carries a credential this device accepts —
    its token or the fleet key, as a cookie or a bearer header — regardless of
    whether the gate is on. What a route that hands out secrets (settings
    sync's export) asks: with the gate off any tailnet caller gets through the
    middleware, but only a credential holder may read credentials."""
    headers = scope.get("headers") or []
    cookies = _cookies_from(headers)
    bearer = _bearer_from(headers)
    if any_token_valid(cookies) or token_valid(bearer):
        return True
    # A paired phone's own sign-in, cookie or bearer — but not a phone the
    # person set to "answer and send": it may not change settings.
    phone = phone_signed_in(list(cookies) + [bearer])
    return phone is not None and phone.get("can_type") is not False


def tunneled(scope) -> bool:
    """Whether the request came through the device tunnel ("Reach my devices
    from anywhere", :mod:`backend.peer.fleet_tunnel`): another of the user's
    devices, which passed the tunnel's fleet-key handshake. It is held to
    the gate as if it were ON whatever the mode (local mode's gate-off
    shortcuts assume every caller is this machine) and is never "from this
    machine" (:class:`~backend.web.core.tailnet_trust.PeerCaptureMiddleware`
    marks it)."""
    if scope.get("mf_tunnel"):
        return True
    from backend.peer import tunnel_peers as _tunnel_peers

    return _tunnel_peers.is_tunneled(scope.get("mf_peer") or scope.get("client"))


def _from_this_machine(scope) -> bool:
    """Whether the request's TRANSPORT peer is this machine, unproxied.

    The peer is the one :class:`~backend.web.core.tailnet_trust.PeerCaptureMiddleware`
    recorded before any proxy-headers rewrite (``scope["client"]`` as the
    fallback when it isn't mounted). Loopback alone is not enough:
    ``tailscale serve`` delivers tailnet traffic from 127.0.0.1 as well,
    naming the real client in ``X-Forwarded-For`` — so any forwarding header
    disqualifies (fails closed: a local process that adds one just loses the
    shortcut and has to present the token)."""
    from backend.web.core import tailnet_trust as _tailnet_trust

    if tunneled(scope):
        return False  # another of the user's devices, not this machine
    peer = scope.get("mf_peer") or scope.get("client")
    if not peer:
        return False
    loopback = _tailnet_trust.is_loopback(peer[0])
    # The Host must name this machine as well: a page whose name re-resolves
    # to 127.0.0.1 (DNS rebinding) arrives from a loopback peer too, and in
    # an exposed mode host_ok can't refuse every such name — this is what
    # keeps it from counting as the person at this machine.
    host = _hostname(_header_value(scope.get("headers") or [], b"host"))
    return (
        loopback
        and _loopback_host(host)
        and not _tailnet_trust.has_forward_headers(scope)
    )


def may_see_own_token(scope, *, open_gate: bool = False) -> bool:
    """Whether a route may hand this request THIS device's own access token
    (Settings → Security's reveal, Settings → Your phone's QR, the answer to a
    rotate): the request presents that own token (cookie or bearer), or it
    comes straight from this machine and isn't relayed by another MindFlock.
    ``open_gate``: also yes while the gate is off and nothing beyond this
    machine can be the caller (:func:`_unexposed_direct`). NOT for an
    anonymous tailnet caller of a gate-off, reachable server: the token would
    make it :func:`privileged` — and :func:`may_configure` — on its next
    request, reopening the settings laundering path that check closes.

    NOT a caller that got past the gate with the fleet key — a member, or a
    phone signed in with the devices' key, must not be able to collect every
    device's own token, which would outlive its removal from the group.
    Never raises (fails closed)."""
    try:
        headers = scope.get("headers") or []
        relayed = any(k == _REMOTE_HEADER for k, _ in headers)
        if any(own_token_valid(c) for c in _cookies_from(headers)):
            return True
        if own_token_valid(_bearer_from(headers)):
            return True
        if relayed:
            return False
        if _from_this_machine(scope):
            return True
        return bool(open_gate) and not auth_enabled() and _unexposed_direct(scope)
    except Exception:  # noqa: BLE001
        return False


def _unexposed_direct(scope) -> bool:
    """Whether nothing beyond this machine can be this request's caller: not
    relayed, no proxy forwarding header (``tailscale serve`` fronting a
    local-mode server), a transport peer recorded, and the server not started
    beyond localhost — the gate-off localhost run (and the test suite's
    in-process client), where every direct caller already is this machine."""
    headers = scope.get("headers") or []
    if any(k == _REMOTE_HEADER for k, _ in headers):
        return False
    if tunneled(scope):
        return False
    from backend.web.core import tailnet_trust as _tailnet_trust

    if _tailnet_trust.has_forward_headers(scope):
        return False
    if not (scope.get("mf_peer") or scope.get("client")):
        return False
    return not _exposed_mode()


async def privileged(scope) -> bool:
    """Whether this request comes from the person AT this device — what the
    fleet's join/approve/remove routes require (a 403 otherwise).

    * Never when another MindFlock relays it (``X-MindFlock-Remote``): being
      allowed to drive this device is not being here, and a relayed approve
      would let anything that can drive this device enrol new computers into
      the user's devices.
    * Yes when it carries a credential (:func:`presented_token` — the token,
      or the fleet key a signed-in phone holds),
    * or comes straight from this machine (:func:`_from_this_machine` — the
      desktop app, a local browser; the same trust the gate-off localhost run
      already extends),
    * or from one of the user's trusted Tailscale devices
      (:func:`backend.web.core.tailnet_trust.request_trusted`).

    With the gate ON every request that reached a route already passed one of
    these, so this only narrows the gate-OFF case: an anonymous tailnet caller
    of an exposed gate-off server can still use the app, but not hand out the
    fleet key. Never raises."""
    try:
        headers = scope.get("headers") or []
        if any(k == _REMOTE_HEADER for k, _ in headers):
            return False
        if presented_token(scope) or _from_this_machine(scope):
            return True
        from backend.web.core import tailnet_trust as _tailnet_trust

        return bool(await _tailnet_trust.request_trusted(scope))
    except Exception:  # noqa: BLE001 — refuse rather than 500
        return False


#: What a refused :func:`may_configure` caller is told (the routes' 403).
#: The caller is usually a browser that reached a gate-off device from
#: elsewhere, where there is no sign-in prompt to answer — so it names what
#: works: that computer itself, one of the owner's devices (they hold the
#: devices' key), or the token from that computer's Settings → Security.
CONFIGURE_REFUSED = (
    "this changes how your computers run agents, so that computer only takes it "
    "from you: make the change on that computer itself or from one of your "
    "computers, or sign in with the access token shown there (Settings → "
    "Security)"
)


#: Until when (monotonic) this context works for a stranger; 0 = it doesn't.
_STRANGER_UNTIL: "contextvars.ContextVar[float]" = contextvars.ContextVar(
    "mf_stranger_until", default=0.0
)
#: How long work a stranger's request started stays theirs. It outlives the
#: request (a start goes on after its 202), but a loop that happens to begin
#: inside one must not work without the key for good.
_STRANGER_S = 600.0


def asked_by_stranger() -> bool:
    """Whether the running code answers someone this computer does not know:
    an anonymous caller from elsewhere, on a computer that asks for no
    sign-in. Such work goes to other computers without this one's key
    (``remote._headers_for``), so their own gates decide."""
    return time.monotonic() < _STRANGER_UNTIL.get()


def caller_vouched() -> None:
    """The route itself proved who asks (a computer named by the link): the
    rest of this request is not a stranger's."""
    _STRANGER_UNTIL.set(0.0)


async def may_configure(scope) -> bool:
    """Whether this request may change what runs on the owner's devices —
    agent launch flags and binaries, accounts, ticket sources, templates,
    custom agents, red zones, the access gate and bind, notification
    channels. A synced one of those spreads to every device that holds the
    fleet key, stamped as THIS device's edit, so an anonymous tailnet caller
    of a gate-off device would otherwise launder it into the gated ones.

    * Yes when :func:`privileged` (a credential, this machine, a trusted
      Tailscale account — never relayed by another MindFlock).
    * Otherwise only while nothing beyond this machine can be the caller:
      not relayed, no proxy forwarding header (``tailscale serve`` fronting a
      local-mode server), and the server not started beyond localhost. That
      is the gate-off localhost run (and the test suite), where every direct
      caller already is this machine.

    With the gate ON every caller that reached a route passed it with one of
    :func:`privileged`'s credentials, so this refuses only relayed requests
    then. Never raises (fails closed)."""
    try:
        if await privileged(scope):
            return True
        return _unexposed_direct(scope)
    except Exception:  # noqa: BLE001
        return False


async def configure_allowed(request: Request) -> bool:
    """:func:`may_configure` as a FastAPI dependency, so a plain ``def``
    route can ask it (``allowed: bool = Depends(auth.configure_allowed)``)."""
    return await may_configure(request.scope)


def configure_refused() -> JSONResponse:
    """The 403 a :func:`may_configure` refusal answers with."""
    return JSONResponse({"error": CONFIGURE_REFUSED}, status_code=403)


def _query_tokens(query_string: bytes) -> List[str]:
    """Every ``?token=`` value — the shared-link QR carries one per device."""
    if not query_string:
        return []
    vals = parse_qs(query_string.decode("latin-1")).get(QUERY_PARAM) or []
    return vals[:_MAX_CANDIDATES]


def set_auth_cookies(response, *, secure: bool = False, extra: Iterable[str] = ()):
    """Sign ``response``'s browser in: the plain ``mf_auth`` cookie plus one
    ``mf_auth_<hash>`` per token — this server's own and every ``extra`` one
    (the other devices' tokens from a shared-link QR).

    The plain cookie is what a single-device setup has always used; the keyed
    copies are what survive on the shared origin, where the plain one is
    overwritten by whichever device signed the browser in last. Only the
    caller's already-authenticated request gets here, and each extra token is
    held to :data:`_COOKIE_SAFE` before it is written into a header.
    """
    own = get_token()
    kwargs = {
        "httponly": True,
        "samesite": "lax",
        "secure": secure,
        "path": "/",
        "max_age": 60 * 60 * 24 * 365,
    }
    response.set_cookie(key=COOKIE_NAME, value=own, **kwargs)
    seen = set()
    for i, tok in enumerate([own, *extra]):
        if i >= _MAX_CANDIDATES or not tok or tok in seen:
            continue
        seen.add(tok)
        if not _COOKIE_SAFE.match(tok):
            continue
        response.set_cookie(key=cookie_name_for(tok), value=tok, **kwargs)
    return response


def set_guest_cookie(response, token: str, *, secure: bool = False):
    """Sign a guest link's browser in: that token's keyed ``mf_auth_<hash>``
    cookie and nothing else. The plain ``mf_auth`` cookie carries the OWNER's
    token (:func:`set_auth_cookies`), which a guest must never be handed."""
    if token and _COOKIE_SAFE.match(token):
        response.set_cookie(
            key=cookie_name_for(token),
            value=token,
            httponly=True,
            samesite="lax",
            secure=secure,
            path="/",
            max_age=60 * 60 * 24 * 365,
        )
    return response


def _guest_from(*groups: Iterable[Optional[str]]) -> Optional[dict]:
    """The guest link one of the presented credentials is the token of, or
    None. Skipped entirely while no link exists; never raises."""
    try:
        from backend.web.core import guests as _guests

        if not _guests.any_links():
            return None
        cands: List[Optional[str]] = []
        for g in groups:
            cands.extend(g or [])
        return _guests.guest_for_any(cands, limit=_MAX_CANDIDATES)
    except Exception:  # noqa: BLE001 — the request path must never break
        return None


#: How long a socket may outlive the credential it was opened with.
_SOCKET_RECHECK_S = 2.0
#: Checks in a row that could not be made before the socket is closed.
_SOCKET_CHECK_ERRORS = 5


async def _serve_owner_socket(app, still_ok, scope, receive, send) -> None:
    """Serve a websocket only while ``still_ok`` (async) says what it signed
    in with is still accepted: a new access token or devices' key, a phone
    signed out, or a Tailscale account no longer trusted closes it (4401)
    within :data:`_SOCKET_RECHECK_S`. Whoever still belongs reconnects."""
    from starlette.websockets import WebSocketDisconnect

    state = {
        "at": time.monotonic(),
        "cut": False,  # the credential is no longer accepted
        "closed": False,  # a close was sent, by us or by the app
        "gone": False,  # nothing left to watch
        "errors": 0,
    }
    lock = asyncio.Lock()

    async def _ok() -> bool:
        now = time.monotonic()
        if not state["cut"] and now - state["at"] >= _SOCKET_RECHECK_S:
            state["at"] = now
            try:
                if auth_enabled() or tunneled(scope):
                    state["cut"] = not await still_ok()
                state["errors"] = 0
            except Exception:  # noqa: BLE001 — asked again at the next check
                state["errors"] += 1
                state["cut"] = state["errors"] >= _SOCKET_CHECK_ERRORS
        return not state["cut"]

    async def _close() -> None:
        async with lock:
            if state["closed"]:
                return
            state["closed"] = True
            try:
                await send({"type": "websocket.close", "code": _WS_CLOSE_UNAUTHORIZED})
            except Exception:  # noqa: BLE001 — already gone
                pass

    async def _cut() -> None:
        await _close()
        raise WebSocketDisconnect(_WS_CLOSE_UNAUTHORIZED)

    async def guarded_receive():
        msg = await receive()
        if msg.get("type") == "websocket.disconnect":
            state["gone"] = True
        elif not await _ok():
            await _cut()
        return msg

    async def guarded_send(message):
        if message.get("type") != "websocket.close" and not await _ok():
            await _cut()
        async with lock:
            if message.get("type") == "websocket.close":
                if state["cut"] and state["closed"]:
                    return  # already closed with our code
                state["closed"] = True
            elif state["cut"]:
                raise WebSocketDisconnect(_WS_CLOSE_UNAUTHORIZED)
            await send(message)

    async def _watch() -> None:
        while not (state["closed"] or state["gone"]):
            await asyncio.sleep(_SOCKET_RECHECK_S)
            if not await _ok():
                await _close()
                return

    watcher = asyncio.ensure_future(_watch())
    try:
        await app(scope, guarded_receive, guarded_send)
    except WebSocketDisconnect:
        if not state["cut"]:
            raise
    finally:
        watcher.cancel()


def _guest_socket_guard(path: str, guest: dict, receive, send):
    """Wrap a guest websocket's ``receive``/``send`` so that a revoked (or
    narrowed) link closes the socket on its next frame either way — a
    terminal streams output constantly, so "next frame" is now. Without this
    Revoke / Kill would only bite at the guest's next page load while the
    open terminal kept typing."""
    from starlette.websockets import WebSocketDisconnect

    from backend.web.core import guests as _guests

    seen = _guests.revision()
    token = guest.get("_token")
    state = {"closed": False, "revoked": False}

    def _still_allowed() -> bool:
        nonlocal seen
        if state["revoked"]:
            return False  # once cut, cut: every later frame is refused too
        rev = _guests.revision()
        if rev == seen:
            return True
        seen = rev
        now = _guests.guest_for(token)
        ok = now is not None and _guests.path_allowed("GET", path, now)
        if not ok:
            state["revoked"] = True
        return ok

    async def _cut() -> None:
        if not state["closed"]:
            state["closed"] = True
            try:
                await send({"type": "websocket.close", "code": _WS_CLOSE_UNAUTHORIZED})
            except Exception:  # noqa: BLE001 — already gone
                pass
        raise WebSocketDisconnect(_WS_CLOSE_UNAUTHORIZED)

    async def guarded_receive():
        if not _still_allowed():
            await _cut()
        msg = await receive()
        if not _still_allowed():
            await _cut()
        return msg

    async def guarded_send(message):
        if message.get("type") == "websocket.close":
            state["closed"] = True
        elif not _still_allowed():
            await _cut()
        await send(message)

    return guarded_receive, guarded_send


def request_guest(request) -> Optional[dict]:
    """The guest link a request is signed in with (``{id, label, sessions}``),
    None for the owner. Takes a Request, a WebSocket or an ASGI scope."""
    from backend.web.core import guests as _guests

    return _guests.scope_guest(request)


def allow_fronted_host(host: str) -> None:
    """Accept ``host`` as this server's name in local mode (see
    :data:`_FRONTED_HOSTS`)."""
    h = _hostname(host)
    if h:
        _FRONTED_HOSTS.add(h)


def forget_fronted_host(host: str) -> None:
    _FRONTED_HOSTS.discard(_hostname(host))


def login_page_html() -> str:
    """A tiny self-contained login page (no external assets — a strict deploy
    could otherwise block them). Posts the token to ``/api/auth`` and reloads."""
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>MindFlock — sign in</title><style>"
        "body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;"
        "background:#0f1117;color:#d7dae3;font-family:ui-sans-serif,system-ui,-apple-system,sans-serif}"
        ".card{width:320px;max-width:calc(100vw - 32px);background:#171a24;border:1px solid #2a2f3c;"
        "border-radius:12px;padding:22px}"
        "h1{font-size:16px;margin:0 0 4px}p{font-size:12px;color:#8a90a2;margin:0 0 14px}"
        "input{width:100%;box-sizing:border-box;padding:10px;border-radius:8px;border:1px solid #2a2f3c;"
        "background:#0f1117;color:#d7dae3;font-size:16px}"
        "button{width:100%;margin-top:10px;padding:10px;border:0;border-radius:8px;background:#7d56f4;"
        "color:#fff;font-size:14px;cursor:pointer}"
        ".err{color:#de613e;font-size:12px;min-height:16px;margin-top:8px}"
        "</style></head><body><form class='card' id='f'>"
        "<h1>MindFlock</h1><p>On a phone, the easy way: on the computer running MindFlock "
        "open Settings → Your phone and scan its QR code with this phone — that signs it in.</p>"
        "<p>Or enter the access token: Settings → Security in a signed-in window, or run "
        "<code>mindflock token</code> on the computer running MindFlock.</p>"
        "<input id='t' type='password' autocomplete='current-password' placeholder='Access token' autofocus>"
        "<button type='submit'>Sign in</button><div class='err' id='e'></div></form>"
        "<script>document.getElementById('f').addEventListener('submit',async function(ev){"
        "ev.preventDefault();var t=document.getElementById('t').value.trim();if(!t)return;"
        "try{var r=await fetch('/api/auth',{method:'POST',headers:{'Content-Type':'application/json'},"
        "body:JSON.stringify({token:t})});if(r.ok){location.reload();return;}"
        "document.getElementById('e').textContent='Invalid token';}"
        "catch(e){document.getElementById('e').textContent='Network error';}});</script>"
        "</body></html>"
    )


def _wants_html(headers: list) -> bool:
    for k, v in headers:
        if k == b"accept" and b"text/html" in v.lower():
            return True
    return False


# --------------------------------------------------------------------------- #
# Browser-attack guards: Origin (cross-site WS hijack / CSRF) + Host
# (DNS rebinding). Enforced even when the token gate is OFF — the gate being
# off means "processes on this machine are trusted" (they can `tmux attach`
# to the agent sessions directly anyway), NOT "any webpage in the user's
# browser may drive the agents". WebSocket handshakes ignore CORS entirely,
# so without these checks a malicious page could open
# ``ws://127.0.0.1:8765/api/instances/<title>/terminal`` and type into a
# session with repo write access.
# --------------------------------------------------------------------------- #
def _header_value(headers: list, name: bytes) -> str:
    for k, v in headers:
        if k == name:
            return v.decode("latin-1")
    return ""


def _hostname(value: str) -> str:
    """Lowercased hostname of a ``host[:port]`` value or a URL origin (``""``
    when there's nothing parseable — e.g. the literal ``null`` Origin)."""
    v = (value or "").strip().lower()
    if v in ("", "null"):
        return ""
    if "://" in v:
        v = v.split("://", 1)[1]
    v = v.split("/", 1)[0]
    if v.startswith("["):  # bracketed IPv6 literal, e.g. [::1]:8765
        return v[1:].split("]", 1)[0]
    if v.count(":") == 1:  # host:port (a bare IPv6 literal is never valid here)
        return v.rsplit(":", 1)[0]
    return v


def _loopback_host(host: str) -> bool:
    """Whether a parsed ``Host`` (:func:`_hostname`) names this machine's
    loopback: ``localhost`` or a loopback address."""
    if not host:
        return False
    if host in _LOOPBACK_HOSTS:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_loopback


#: This node's own names and addresses for :func:`host_ok` in an exposed
#: mode, from the shared ``tailscale status`` snapshot: ``hosts`` (tailnet
#: IPs, MagicDNS name and its short form, OS hostname, cert domains),
#: ``lan`` (this machine's own hostname, for a server on every interface),
#: ``unbindable`` (none of those IPs can be bound here — tailscale mode fell
#: back to every interface) and when it was read. Refreshed off the request
#: path (:func:`_ensure_node_hosts`); a failed read keeps the last good set.
_NODE = {
    "hosts": frozenset(),
    "lan": frozenset(),
    "unbindable": False,
    "at": 0.0,
    "pending": False,
}
_NODE_LOCK = threading.Lock()
#: Seconds a :data:`_NODE` read is used before a background re-read.
NODE_HOSTS_TTL = 30.0
#: IP literal -> whether it is an address of this machine (a bind test).
_LOCAL_IPS: dict = {}
_BACKGROUND: set = set()


def _ip_text(raw) -> str:
    try:
        return str(ipaddress.ip_address(str(raw).strip().strip("[]")))
    except ValueError:
        return ""


def read_node_hosts() -> None:
    """Re-read :data:`_NODE` from ``tailscale status`` (blocking: run it off
    the event loop). Never raises."""
    hosts = set()
    unbindable = False
    ok = False
    try:
        from backend import tailscale_cli
        from backend.web.core import tailnet_bind

        data = tailscale_cli.status_json()
        if isinstance(data, dict):
            ok = True
            node = data.get("Self") if isinstance(data.get("Self"), dict) else {}
            ips = [
                t for t in (_ip_text(a) for a in node.get("TailscaleIPs") or []) if t
            ]
            hosts.update(ips)
            dns = str(node.get("DNSName") or "").strip().rstrip(".").lower()
            if dns:
                hosts.add(dns)
                hosts.add(dns.split(".", 1)[0])
            name = str(node.get("HostName") or "").strip().lower()
            if name:
                hosts.add(name)
            for cert in data.get("CertDomains") or []:
                if cert:
                    hosts.add(str(cert).strip().rstrip(".").lower())
            unbindable = bool(ips) and not any(tailnet_bind.bindable(ip) for ip in ips)
    except Exception:  # noqa: BLE001 — keep the last good set
        ok = False
    try:
        me = socket.gethostname().strip().lower()
    except Exception:  # noqa: BLE001
        me = ""
    short = me.split(".", 1)[0]
    lan = frozenset(h for h in (me, short, short + ".local" if short else "") if h)
    with _NODE_LOCK:
        _NODE["lan"] = lan
        if ok or not _NODE["hosts"]:
            _NODE["hosts"] = frozenset(h for h in hosts if h)
            _NODE["unbindable"] = unbindable
        _NODE["at"] = time.monotonic()
        _NODE["pending"] = False


async def _ensure_node_hosts() -> None:
    """Make :data:`_NODE` current enough for :func:`host_ok` in an exposed
    mode: the first request waits for a read; after that a stale set is used
    while a background thread re-reads it. Never raises."""
    if not _exposed_mode():
        return
    try:
        with _NODE_LOCK:
            at, pending = _NODE["at"], _NODE["pending"]
            stale = not at or time.monotonic() - at > NODE_HOSTS_TTL
            if stale and not pending:
                _NODE["pending"] = True
        if not at:
            await asyncio.to_thread(read_node_hosts)
        elif stale and not pending:
            task = asyncio.ensure_future(asyncio.to_thread(read_node_hosts))
            _BACKGROUND.add(task)
            task.add_done_callback(_BACKGROUND.discard)
    except Exception:  # noqa: BLE001
        with _NODE_LOCK:
            _NODE["pending"] = False


def _all_interfaces() -> bool:
    """Whether this tailscale-mode server listens on every interface (the
    LAN too): asked for (``MINDFLOCK_BIND_ALL``), or a fallback — tailscaled
    wasn't up at boot, or its addresses can't be bound here."""
    try:
        from backend.web.core import tailnet_bind

        if tailnet_bind.bind_all_requested():
            return True
        if os.environ.get(tailnet_bind.FALLBACK_ENV) == "1":
            return True
    except Exception:  # noqa: BLE001
        pass
    return bool(_NODE["unbindable"])


def _local_ip(host: str) -> bool:
    """Whether ``host`` is an IP literal that is an address of this machine
    (cached bind test)."""
    ip = _ip_text(host)
    if not ip:
        return False
    hit = _LOCAL_IPS.get(ip)
    if hit is None:
        try:
            from backend.web.core import tailnet_bind

            hit = tailnet_bind.bindable(ip)
        except Exception:  # noqa: BLE001
            hit = False
        if len(_LOCAL_IPS) < 256:
            _LOCAL_IPS[ip] = hit
    return hit


def origin_ok(scope) -> bool:
    """False for a browser request from a FOREIGN origin.

    Only requests carrying an ``Origin`` header are judged (browsers attach it
    to every WebSocket handshake and every cross-site/non-GET fetch; curl, the
    CLI, and other MindFlock servers send none). The origin's host must be this
    machine (loopback) or exactly the host the request was addressed to (the
    tailnet name/IP the UI was loaded from). The literal ``null`` origin —
    sandboxed iframes, opaque redirects — is refused.
    """
    headers = scope.get("headers") or []
    origin = _header_value(headers, b"origin")
    if not origin:
        return True
    ohost = _hostname(origin)
    if not ohost:
        return False
    if ohost in _LOOPBACK_HOSTS:
        return True
    return ohost == _hostname(_header_value(headers, b"host"))


def host_ok(scope) -> bool:
    """False for a DNS-rebinding request: a ``Host`` that isn't one of this
    server's own names means a page the browser thinks is some other domain
    has been pointed at this machine, so cross-origin protections no longer
    apply — refused outright, gate on or off.

    * Local mode (``CS_WEB_MODE=local``, bound to 127.0.0.1): loopback names
      only.
    * An exposed mode (tailscale): loopback, plus this node's own tailnet
      addresses and MagicDNS names (the phone, ``tailscale serve``, another
      member calling by IP or by name — :data:`_NODE`), plus — only while
      bound to every interface (``MINDFLOCK_BIND_ALL``, or a fallback) —
      this machine's LAN addresses and hostname.
    * Mode unset (bare uvicorn, the test suite): not enforced.

    A name in :data:`_FRONTED_HOSTS` passes in every mode: that is the shared
    phone link's ``tailscale serve`` hostname, a ``*.ts.net`` name only the
    tailnet resolves — no page can be rebound onto it.
    """
    mode = (os.environ.get("CS_WEB_MODE") or "").strip().lower()
    if not mode:
        return True
    host = _hostname(_header_value(scope.get("headers") or [], b"host"))
    if _loopback_host(host) or host in _FRONTED_HOSTS:
        return True
    if mode in ("local", "localhost"):
        return False
    if host and host in _NODE["hosts"]:
        return True
    if not _all_interfaces():
        return False
    return bool(host) and (host in _NODE["lan"] or _local_ip(host))


async def _deny(scope, receive, send, *, status, message, ws_code) -> None:
    """Reject a request on the security path: a JSON ``error`` for HTTP, or the
    accept-then-close handshake for a WebSocket (the client can't read a close
    code without the connect frame being accepted first)."""
    if scope["type"] == "http":
        await JSONResponse({"error": message}, status_code=status)(scope, receive, send)
    else:
        try:
            await receive()
            await send({"type": "websocket.close", "code": ws_code})
        except Exception:  # noqa: BLE001
            pass


def _member_fleet_route(scope) -> bool:
    """Whether ``scope`` is one of the member-to-member routes (see
    :data:`_MEMBER_FLEET_ROUTES`) — HTTP only, exact method and path."""
    if scope.get("type") != "http":
        return False
    method = str(scope.get("method") or "").upper()
    return (method, scope.get("path", "")) in _MEMBER_FLEET_ROUTES


def _public_fleet_route(scope) -> bool:
    """Whether ``scope`` is one of the public join routes (see
    :data:`_PUBLIC_FLEET_ROUTES`) — HTTP only, exact method and path."""
    if scope.get("type") != "http":
        return False
    method = str(scope.get("method") or "").upper()
    path = scope.get("path", "")
    if (method, path) in _PUBLIC_FLEET_ROUTES:
        return True
    if method == "POST":
        return _PUBLIC_FLEET_CANCEL.fullmatch(path) is not None
    return method == "GET" and _PUBLIC_FLEET_POLL.fullmatch(path) is not None


def _public_voice_act_route(scope) -> bool:
    """Whether ``scope`` is a dialog push's button being pressed (see
    :data:`_PUBLIC_VOICE_ACT`) — HTTP only, POST only, the exact token shape."""
    if scope.get("type") != "http":
        return False
    method = str(scope.get("method") or "").upper()
    return (
        method == "POST"
        and _PUBLIC_VOICE_ACT.fullmatch(scope.get("path", "")) is not None
    )


def _public_flight_hook_route(scope) -> bool:
    """Whether ``scope`` is a flight stop's hook (see
    :data:`_PUBLIC_FLIGHT_HOOK`) — HTTP only, POST to either shape, GET only
    to the ``/done`` page."""
    if scope.get("type") != "http":
        return False
    method = str(scope.get("method") or "").upper()
    m = _PUBLIC_FLIGHT_HOOK.fullmatch(scope.get("path", ""))
    if m is None:
        return False
    return method == "POST" or (method == "GET" and m.group(1) is not None)


def _public_flyway_hook_route(scope) -> bool:
    """Whether ``scope`` is a flyway's hook being fired (see
    :data:`_PUBLIC_FLYWAY_HOOK`) — HTTP only, POST only, the exact token shape."""
    if scope.get("type") != "http":
        return False
    method = str(scope.get("method") or "").upper()
    return (
        method == "POST"
        and _PUBLIC_FLYWAY_HOOK.fullmatch(scope.get("path", "")) is not None
    )


def _record_person(scope, headers: list) -> None:
    """Put the relaying device's person (``X-MindFlock-Person``, only beside
    the remote marker) on the request state as ``person`` — ``""`` for
    anything else. Read it with :func:`request_person`. Never raises."""
    pid = ""
    try:
        if any(k == _REMOTE_HEADER for k, _ in headers):
            from backend.config import settings as _settings

            pid = _settings.person_id(_header_value(headers, _PERSON_HEADER)[:64])
        state = scope.setdefault("state", {})
        if isinstance(state, dict):
            state["person"] = pid
    except Exception:  # noqa: BLE001 — never break a request over a label
        pass


def request_person(request) -> str:
    """Who a request is FOR: the person id another of the person's devices
    sent with it (:func:`_record_person`), else this device's own person —
    a browser or CLI here is this device's person. An identifier for
    stamping and display; it never authorizes anything. Takes a Request,
    a WebSocket or an ASGI scope. Never raises."""
    try:
        scope = getattr(request, "scope", request)
        state = scope.get("state") if isinstance(scope, dict) else None
        pid = state.get("person") if isinstance(state, dict) else ""
        if pid:
            return str(pid)
        from backend.web.core import person as _person

        return _person.known_id()
    except Exception:  # noqa: BLE001
        return ""


def _with_push_switch(scope, phone: dict, send):
    """``send`` that adds ``X-MindFlock-Push: on|off`` to the answer's head
    when this is an HTTP request from a paired phone of kind ``app``: every
    answer, refusals and streams too (relay/CONTRACT.md §6.4). The switch is
    read as the head goes out (:func:`push_pairs.header_value`, no file
    read). Never on a websocket, a browser phone or anyone else: ``send``
    comes back as it was."""
    if scope.get("type") != "http" or phone.get("kind") != "app":
        return send
    from backend.web.core import push_pairs as _push_pairs

    name = _push_pairs.HEADER.lower().encode("latin-1")

    async def with_switch(message) -> None:
        if message.get("type") == "http.response.start":
            value = _push_pairs.header_value()
            if value is not None:
                head = [
                    (k, v)
                    for k, v in (message.get("headers") or [])
                    if k.lower() != name
                ]
                head.append((name, value.encode("latin-1")))
                message = dict(message, headers=head)
        await send(message)

    return with_switch


class AuthMiddleware:
    """Pure-ASGI gate covering HTTP and websocket scopes alike."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        headers = scope.get("headers") or []
        _record_person(scope, headers)
        public = (
            path in _PUBLIC_PATHS
            or _public_fleet_route(scope)
            or _public_voice_act_route(scope)
            or _public_flight_hook_route(scope)
            or _public_flyway_hook_route(scope)
            or _public_pair_route(scope)
        )
        member_route = _member_fleet_route(scope)

        # Browser-attack guards (see origin_ok/host_ok): cross-origin pages and
        # DNS-rebinding hosts are refused before ANY other handling — public
        # paths and the token gate included (a cross-site POST /api/auth is
        # still a cross-site request).
        await _ensure_node_hosts()
        if not origin_ok(scope) or not host_ok(scope):
            await _deny(
                scope,
                receive,
                send,
                status=403,
                message="cross-origin request refused",
                ws_code=_WS_CLOSE_FORBIDDEN,
            )
            return

        # Remote-control permission gate — enforced even when the token gate is
        # off (a localhost-auth-off server on a tailnet must still be able to
        # refuse other MindFlock devices until the user opts in). It governs
        # devices paired with a pasted token that are NOT members of this
        # device's fleet: a member presenting the CURRENT fleet key passes —
        # membership is the permission (joining turned remote control on, and
        # roster gossip, key changes and settings sync must keep working even
        # if the toggle is switched off later).
        # A member route checks the key itself (see _MEMBER_FLEET_ROUTES) —
        # but this device's own token, relayed, is a paired non-member's.
        if (
            not public
            and any(k == _REMOTE_HEADER for k, _ in headers)
            and not _fleet_key_valid(_bearer_from(headers))
            and not (member_route and not own_token_valid(_bearer_from(headers)))
        ):
            from backend.web.core import remote as _remote

            if not _remote.remote_control_enabled():
                await _deny(
                    scope,
                    receive,
                    send,
                    status=403,
                    message="remote control is disabled on this computer",
                    ws_code=_WS_CLOSE_UNAUTHORIZED,
                )
                return

        if not auth_enabled() and not tunneled(scope):
            if public or member_route:
                # Each of these checks what it is asked with by itself.
                await self.app(scope, receive, send)
            else:
                await self._serve_open(scope, receive, send, headers)
            return
        if public:
            await self.app(scope, receive, send)
            return
        if member_route:
            # A member route's handler checks the fleet key or the owner's
            # token itself. A paired phone calling one (no fleet key, no
            # owner's token in a cookie or the bearer) still goes through the
            # phone branch, so what a phone is refused (phone_gate) holds here.
            mcookies = _cookies_from(headers)
            mbearer = _bearer_from(headers)
            phone = None
            if not (any_token_valid(mcookies) or token_valid(mbearer)):
                phone = phone_signed_in(list(mcookies) + [mbearer])
            if phone is not None:
                from backend.web.core import phone_gate as _phone_gate

                send = _with_push_switch(scope, phone, send)
                await _phone_gate.serve_phone(self.app, phone, scope, receive, send)
                return
            await self.app(scope, receive, send)
            return

        cookies = _cookies_from(headers)
        qtoks = _query_tokens(scope.get("query_string") or b"")
        bearer = _bearer_from(headers)

        if any_token_valid(cookies) or token_valid(bearer):
            if scope["type"] == "websocket":

                async def _signed_in() -> bool:
                    return any_token_valid(cookies) or token_valid(bearer)

                await _serve_owner_socket(self.app, _signed_in, scope, receive, send)
                return
            await self.app(scope, receive, send)
            return

        # A paired phone's own sign-in (Settings → Your phone, "Each phone
        # signs in on its own"): its cookie, or its bearer (what the iPhone
        # app's notification actions and widgets send), never ?token=, and
        # only while the switch is on (phone_pairing_on). What a phone
        # reaches is core.phone_gate's: an answer-only phone only its
        # allow-list, no phone a credential that outlives its sign-out.
        phone = phone_signed_in(list(cookies) + [bearer])
        if phone is not None:
            from backend.web.core import phone_gate as _phone_gate

            send = _with_push_switch(scope, phone, send)
            await _phone_gate.serve_phone(self.app, phone, scope, receive, send)
            return

        # A guest link (backend.web.core.guests): signed in, but only to the
        # sessions on the link. The owner's token above wins when a browser
        # holds both. A websocket may carry it as ?token= like any token.
        guest = _guest_from(
            cookies, [bearer], qtoks if scope["type"] == "websocket" else []
        )
        if guest is not None:
            from backend.web.core import guests as _guests

            if _guests.path_allowed(scope.get("method", ""), path, guest):
                state = scope.setdefault("state", {})
                if isinstance(state, dict):
                    state["guest"] = guest
                if scope["type"] == "websocket":
                    receive, send = _guest_socket_guard(path, guest, receive, send)
                await self.app(scope, receive, send)
                return
            await _deny(
                scope,
                receive,
                send,
                status=403,
                message=_guests.REFUSAL,
                ws_code=_WS_CLOSE_FORBIDDEN,
            )
            return

        # The user's own Tailscale devices (Settings → Security → Trusted
        # Tailscale accounts) need no token — see backend.web.core.tailnet_trust.
        from backend.web.core import tailnet_trust as _tailnet_trust

        if await _tailnet_trust.request_trusted(scope):
            if scope["type"] == "websocket":

                async def _trusted() -> bool:
                    return await _tailnet_trust.request_trusted(scope)

                await _serve_owner_socket(self.app, _trusted, scope, receive, send)
                return
            await self.app(scope, receive, send)
            return

        if scope["type"] == "http":
            await self._reject_unauthenticated_http(
                scope, receive, send, path, headers, qtoks
            )
            return

        # websocket: a valid ?token= is enough (browsers can't set headers on a
        # WS handshake, and the cookie may be absent on a cross-origin phone).
        if any_token_valid(qtoks):

            async def _token_good() -> bool:
                return any_token_valid(qtoks)

            await _serve_owner_socket(self.app, _token_good, scope, receive, send)
            return
        # Reject: accept the connect frame, then close with our code.
        await _deny(
            scope,
            receive,
            send,
            status=401,
            message="unauthorized",
            ws_code=_WS_CLOSE_UNAUTHORIZED,
        )

    async def _serve_open(self, scope, receive, send, headers: list) -> None:
        """This computer asks for no sign-in: serve the request, but mark a
        stranger's (:func:`asked_by_stranger`), and end a socket that has
        none once the person turns the sign-in on."""
        if scope["type"] == "websocket":
            creds = list(_cookies_from(headers)) + [_bearer_from(headers)]
            signed = len(creds)  # a phone's own sign-in is never a ?token=
            creds += _query_tokens(scope.get("query_string") or b"")

            async def _known() -> bool:
                from backend.web.core import tailnet_trust as _tailnet_trust

                if any(token_valid(c) for c in creds):
                    return True
                if phone_signed_in(creds[:signed]) is not None:
                    return True
                return await _tailnet_trust.request_trusted(scope)

            await _serve_owner_socket(self.app, _known, scope, receive, send)
            return
        # A hook's address is its own permission: the route it starts is the
        # person's (a wrong one starts nothing).
        hook = _public_flyway_hook_route(scope) or _public_flight_hook_route(scope)
        # presented_token: another of the owner's computers signs its request
        # with the shared key; it is relayed, but no stranger.
        if hook or presented_token(scope) or await may_configure(scope):
            await self.app(scope, receive, send)
            return
        mark = _STRANGER_UNTIL.set(time.monotonic() + _STRANGER_S)
        try:
            await self.app(scope, receive, send)
        finally:
            _STRANGER_UNTIL.reset(mark)

    async def _reject_unauthenticated_http(
        self, scope, receive, send, path: str, headers: list, qtoks: List[str]
    ) -> None:
        """Respond to an HTTP request that failed the cookie/bearer check: honor a
        valid ``?token=`` (QR path) with a cookie-setting redirect, serve the
        inline login page to a browser navigation, or 401 an API call."""
        # A valid ?token= (the QR path): set the cookie and redirect to the
        # same path without the token so it never lingers in history. The
        # shared-link QR carries one token per device; whichever device took
        # the scan stores them all, so the next request is signed in on any.
        if any_token_valid(qtoks):
            resp = RedirectResponse(url=path or "/", status_code=302)
            set_auth_cookies(
                resp,
                secure=scope.get("scheme") in ("https", "wss"),
                extra=qtoks,
            )
            await resp(scope, receive, send)
            return
        # A guest link's ?token= : the same redirect, but ONLY that token's
        # keyed cookie — never the plain mf_auth, which is the owner's token.
        guest_tok = next((t for t in qtoks if _guest_from([t]) is not None), None)
        if guest_tok is not None:
            resp = RedirectResponse(url=path or "/", status_code=302)
            set_guest_cookie(
                resp, guest_tok, secure=scope.get("scheme") in ("https", "wss")
            )
            await resp(scope, receive, send)
            return
        # A phone that was signed out on the computer: told so, in so many
        # words ("This iPhone was signed out"), and its dead cookie cleared.
        from backend.web.core import mobile_pair as _mobile_pair

        gone = _mobile_pair.signed_out_response(headers, _wants_html(headers))
        if gone is not None:
            await gone(scope, receive, send)
            return
        if _wants_html(headers):
            await HTMLResponse(login_page_html(), status_code=200)(scope, receive, send)
            return
        await _deny(
            scope,
            receive,
            send,
            status=401,
            message="unauthorized",
            ws_code=_WS_CLOSE_UNAUTHORIZED,
        )
