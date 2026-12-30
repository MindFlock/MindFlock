"""Tailnet multi-device control — discovery, permission, and proxying.

Every MindFlock server stays standalone; the one the browser is looking at
acts as a *gateway* to the other MindFlock servers it can see on the same
Tailscale network. The moving parts:

* **Discovery.** A background loop shells out to ``tailscale status --json``,
  keeps the *online, non-mobile* peers (phones/tablets never count as
  controllable devices), and probes each for a MindFlock server by GETting
  ``/api/remote/hello`` (a tiny public identity endpoint) on a few candidate
  ports. Peers that answer become "devices" in :data:`_DEVICES`.

* **Permission.** Two-sided, both explicit:

  - the *target* must have ``general.remote_control = "on"`` — every request
    this gateway proxies carries the ``X-MindFlock-Remote`` header, and the
    target's auth middleware 403s remote-flagged requests while the toggle is
    off (see :mod:`backend.web.core.auth`);
  - the *controller* must hold the target's bearer token (entered once in the
    UI, validated against the target, then persisted to
    ``remote_devices.json`` next to the other state files — deliberately NOT
    in the settings document, so it never transits the settings GET) — or
    the target must be a member of this device's fleet ("Your devices",
    :mod:`backend.web.core.fleet`), whose shared key every member accepts.

* **Fleet peers.** :func:`fleet_devices` is the narrower list anything that
  ADOPTS another device's data uses: members that answer with this device's
  fleet id, never merely "connected" (a gate-off node needs no credential to
  be driven, and must not be able to push settings here).

* **Proxying.** Remote sessions are merged into ``GET /api/instances`` with
  their title namespaced as ``<device>::<title>`` (device = the MagicDNS
  short label — unique per tailnet, unlike hostnames, and can never contain
  ``:``). :class:`RemoteProxyMiddleware` then transparently forwards any HTTP
  *or websocket* request for ``/api/instances/<device>::<title>/…`` to that
  device with the stored token attached. Every per-session feature — live
  terminal, send, queue, diff, commit, push, PR — works on a remote session
  with no per-endpoint code.

* **Starting sessions elsewhere.** A session started from this browser can
  live on any connected device: ``/api/devices/<device>/fwd/<path>`` forwards
  a short allow-list (:data:`_FWD_ALLOWED` — the folder/agent probes behind
  the New Session dialog plus the create itself) to that device, so the
  dialog browses the TARGET's filesystem and the session is born there, a
  peer of the ones started on that device directly. The phone's Recently
  closed sheet rides the same relay: each device's list, and the reopen of
  one entry by id (:data:`_FWD_ALLOWED_ONE_ID`). The sidebar's Memory and
  Usage rows read another device's own numbers the same way, while one of its
  sessions is focused (:data:`_FWD_ALLOWED_GAUGES`, GET only).

* **One session, wherever it runs.** Every session carries a stable
  ``lineage_id`` (``Instance.LineageId``). A live move to another device
  (core.placement_handoff) creates the copy there with the same id and a
  ``moved`` record (:func:`move_kind`, :func:`carried_identity`), so what
  points at a session follows its ``lineage_id``, not the namespaced title
  (:func:`follow`). A remote row's ``moved`` gains its sentence
  (:func:`moved_label`, "on mac-mini · moved for memory"), and the copy a
  move is still making is left out of the merged rows while the original
  runs here (:func:`without_arriving_copies`), so the row stays in one
  place.

* **One hop only.** A device answering a remote-flagged ``GET
  /api/instances`` lists only its OWN sessions (never the ones it mirrors),
  and a remote-flagged request is never proxied onward — otherwise two
  paired devices would echo each other's sessions back as ``a::b::title``.

Everything here is best-effort: discovery failures mark devices unreachable
instead of raising, and a missing ``aiohttp``/``tailscale`` just means the
device list stays empty.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import socket
import time
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote

from starlette.responses import JSONResponse

from backend import log
from backend import tailscale_cli as _tailscale_cli
from backend.config import config
from backend.web.core import task_headlines as _task_headlines

try:
    import aiohttp
except Exception:  # noqa: BLE001 — engine-only installs have no web deps
    aiohttp = None  # type: ignore[assignment]

# Title namespace separator. Device keys are MagicDNS labels ([a-z0-9-]) so
# the FIRST "::" always splits device from title, even if a title contains it.
NS = "::"
HELLO_PATH = "/api/remote/hello"
# Header stamped on every proxied request so the target can tell "another
# MindFlock is driving me" apart from its own user's browser and apply the
# remote_control permission gate.
REMOTE_HEADER = "X-MindFlock-Remote"
# Beside the device key: the PERSON the sending device belongs to (docs/
# people.md) — an identifier the target records on the request, never a
# credential (the bearer below still decides everything).
PERSON_HEADER = "X-MindFlock-Person"


def _marker_headers() -> dict:
    """The remote marker (this device's key) plus, when known, the person."""
    headers = {REMOTE_HEADER: self_identity()["key"]}
    try:
        from backend.web.core import person as _person

        pid = _person.known_id()
    except Exception:  # noqa: BLE001 — a request never fails on this
        pid = ""
    if pid:
        headers[PERSON_HEADER] = pid
    return headers


# Mobile OSes never count as controllable devices (tailscale `status` OS names).
_MOBILE_OS = frozenset({"ios", "android", "ipados"})

_DISCOVERY_INTERVAL = 20.0  # s between tailnet sweeps
_INSTANCES_INTERVAL = 5.0  # s between remote /api/instances refreshes
_STALE_AFTER = 90.0  # keep a device visible through this many s of failed probes
#: A hello probe's whole budget. A tailnet link through a DERP relay (WSL2
#: behind Windows' NAT never gets a direct path) answers in ~0.1 s but now and
#: then stalls for a second or two; 2 s turned those stalls into "offline".
_PROBE_TIMEOUT = 4.0
#: Consecutive unanswered hello sweeps before a device that was reachable is
#: shown unreachable (2 = at least one whole sweep, ~20 s, of silence). One
#: dropped probe used to blank the device and all its sessions until the next
#: sweep: the flicker on a relayed link.
_PROBE_MISSES = 2
#: Consecutive /api/instances fetches that fail on the NETWORK (no answer at
#: all) before the device's last good session list stops being served (3 ≈
#: 15 s). An answer that is an error drops the list at once, as before.
_FETCH_MISSES = 3
_HTTP_TIMEOUT = 60.0
#: Forwarded routes that legitimately run longer than ``_HTTP_TIMEOUT``. The
#: session plan waits on a model turn the TARGET bounds at its own
#: ``session_plan.TIMEOUT_PLAN`` (75s) before answering with a fallback; giving
#: up at 60s turned every slow plan on another device into a bare
#: "unreachable" 502 instead of that fallback.
_SLOW_FWD_TIMEOUT = {("POST", "/api/session-plan"): 100.0}

# device key (MagicDNS label) -> mutable state dict; single event loop, no lock.
_DEVICES: Dict[str, dict] = {}
_SELF: dict = {}  # identity of this node (filled by the discovery loop)
_SERVER_PORT = 8765  # set by start-up (server passes its real port)

_HTTP: Optional["aiohttp.ClientSession"] = None
# Serializes _HTTP creation: two coroutines racing the check-then-create would
# each build a ClientSession and leak one (never closed by shutdown()).
_HTTP_LOCK = asyncio.Lock()
_TOKENS: Optional[Dict[str, str]] = None


# --------------------------------------------------------------------------- #
# Title namespacing
# --------------------------------------------------------------------------- #
def is_remote_title(title: str) -> bool:
    """True when ``title`` is namespaced to a remote device (``dev::title``)."""
    return NS in (title or "")


def join_title(device: str, title: str) -> str:
    """Namespace a device's session ``title`` under its key (``dev::title``)."""
    return device + NS + title


# --------------------------------------------------------------------------- #
# Settings / token store
# --------------------------------------------------------------------------- #
def remote_control_enabled() -> bool:
    """The *target-side* permission toggle (``general.remote_control``)."""
    try:
        from backend.config import settings as _settings

        return (
            _settings.load_settings().general.remote_control or ""
        ).strip().lower() == "on"
    except Exception:  # noqa: BLE001 — settings must never break the request path
        return False


def _tokens_path() -> str:
    return os.path.join(config.GetConfigDir(), "remote_devices.json")


def _tokens() -> Dict[str, str]:
    global _TOKENS
    if _TOKENS is None:
        try:
            with open(_tokens_path()) as f:
                d = json.load(f)
            _TOKENS = (
                {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
            )
        except (OSError, ValueError):
            _TOKENS = {}
    return _TOKENS


def _persist_tokens() -> None:
    path = _tokens_path()
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(_TOKENS or {}, f)
    except OSError as err:
        if log.ErrorLog is not None:
            log.ErrorLog.Printf("failed to save remote device tokens: %v", err)


def token_for(device: str) -> str:
    """The stored bearer token for ``device`` (``""`` when unpaired)."""
    return _tokens().get(device, "")


def paired_tokens() -> Dict[str, str]:
    """Every stored device token, ``{device: token}`` (a copy).

    The shared phone link's QR carries these alongside this server's own, so a
    phone that scans it here is signed in on whichever paired device Tailscale
    routes it to (see :mod:`backend.web.core.shared_link`)."""
    return {k: v for k, v in _tokens().items() if v}


def set_token(device: str, token: str) -> None:
    """Persist ``token`` as the credential for ``device``."""
    _tokens()[device] = token
    _persist_tokens()


def forget_device(device: str) -> None:
    """Drop ``device``'s token and clear its cached session snapshot (disconnect)."""
    _tokens().pop(device, None)
    _persist_tokens()
    dev = _DEVICES.get(device)
    if dev:
        dev["instances"] = []
        dev["instances_ok"] = False
        dev["error"] = ""


# --------------------------------------------------------------------------- #
# Tailscale peers
# --------------------------------------------------------------------------- #
def _dns_label(dns_name: str) -> str:
    return (dns_name or "").rstrip(".").split(".")[0].lower()


#: A loopback address a status document may name for a peer's server
#: (``MindFlockPreviewURL``): how a preview's fake devices are reached where
#: only 127.0.0.1 exists (macOS). Real ``tailscale status`` output never
#: carries the key, and nothing but a loopback URL is taken.
_PREVIEW_URL = re.compile(r"^http://127\.0\.0\.1:\d{1,5}$")


def _node_entry(node: dict) -> dict:
    ip4 = ""
    for a in node.get("TailscaleIPs") or []:
        if ":" not in a:
            ip4 = a
            break
    entry = {
        # Every tailnet address (v4 + v6): what a public join request claiming
        # to be this device must come from (backend.web.core.fleet).
        "ips": [str(a) for a in node.get("TailscaleIPs") or [] if a],
        "key": _dns_label(node.get("DNSName") or "")
        or (node.get("HostName") or "").lower(),
        "host": node.get("HostName") or "",
        "dns": (node.get("DNSName") or "").rstrip("."),
        "ip": ip4,
        "os": node.get("OS") or "",
        "online": bool(node.get("Online")),
        # ACL tags ("tag:mindflock") — tagged peers are listed first when
        # discovery says why one didn't answer.
        "tags": [str(t) for t in node.get("Tags") or [] if t],
        # When Tailscale last heard from it (epoch s, 0.0 unknown): "asleep,
        # Tailscale last saw it 2 h ago" for a peer that is offline.
        "ts_last_seen": _ts_time(node.get("LastSeen")),
    }
    url = str(node.get("MindFlockPreviewURL") or "")
    if _PREVIEW_URL.match(url):
        entry["base_url"] = url
    return entry


def _ts_time(raw) -> float:
    """A ``tailscale status`` RFC 3339 time as epoch seconds (0.0 unknown)."""
    try:
        t = _tailscale_cli._parse_time(raw)
    except Exception:  # noqa: BLE001
        return 0.0
    return t.timestamp() if t is not None else 0.0


#: Test/sandbox hook: when set, :func:`tailscale_nodes` reads this file (a
#: ``tailscale status --json`` document) instead of running the CLI — how an
#: end-to-end test stands up several servers on one machine and lets them
#: discover each other as "devices" without a real tailnet. Owned by
#: :mod:`backend.tailscale_cli` (every status reader honors it).
STATUS_FILE_ENV = _tailscale_cli.STATUS_FILE_ENV


def _tailscale_status() -> Optional[dict]:
    """The parsed ``tailscale status --json`` document, or None (the shared,
    briefly cached snapshot — :func:`backend.tailscale_cli.status_json`)."""
    return _tailscale_cli.status_json()


def tailscale_nodes() -> Tuple[Optional[dict], List[dict]]:
    """``(self_entry | None, [peer entries])`` from ``tailscale status --json``
    (or the :data:`STATUS_FILE_ENV` file).

    Peers are filtered to *online, non-mobile* nodes — a phone on the tailnet
    must never show up as a controllable device.
    """
    data = _tailscale_status()
    if data is None:
        _OFFLINE.clear()
        return None, []
    self_node = data.get("Self") or None
    self_entry = _node_entry(self_node) if self_node else None
    peers = []
    offline = {}
    for node in (data.get("Peer") or {}).values():
        entry = _node_entry(node)
        if entry["os"].strip().lower() in _MOBILE_OS:
            continue
        if not entry["online"] or not entry["ip"]:
            # Kept aside (not probed): "asleep, last seen …" when Settings →
            # Devices explains why a device doesn't show.
            if entry["key"]:
                offline[entry["key"]] = entry
            continue
        peers.append(entry)
    _OFFLINE.clear()
    _OFFLINE.update(offline)
    return self_entry, peers


#: The non-mobile peers the last :func:`tailscale_nodes` read found OFFLINE
#: (key -> node entry). Never probed; only ever used to say why a device
#: isn't answering.
_OFFLINE: Dict[str, dict] = {}


def self_identity() -> dict:
    """Identity advertised by ``/api/remote/hello`` (and shown as the local
    device group's header). Falls back to the OS hostname off-tailnet."""
    if _SELF:
        return dict(_SELF)
    host = socket.gethostname()
    return {
        "key": host.lower(),
        "host": host,
        "dns": "",
        "ip": "",
        "os": "",
        "online": True,
    }


#: Header the desktop shell's engine check sends to the local hello with its
#: own version (``electron/main.js`` ``fetchLocalJSON``).
SHELL_HEADER = "x-mindflock-shell"

#: The desktop app version last seen on this machine ("" = none seen): a
#: member's engine and its desktop shell update separately, so "Update all my
#: devices" says when the shell on one lags (it updates on its next launch).
#: ``at`` is when it last did (``self_update.managed_by_shell``: a desktop
#: app that stopped asking no longer drives this engine's updates).
_SHELL = {"version": "", "at": 0.0}

_SHELL_VERSION_RE = re.compile(r"^[0-9][0-9A-Za-z.+-]{0,31}$")


def note_shell_version(version: str) -> None:
    """Remember the desktop app version this machine's shell reported."""
    v = str(version or "").strip()
    if _SHELL_VERSION_RE.match(v):
        _SHELL["version"] = v
        _SHELL["at"] = time.time()


def _update_facts() -> dict:
    """``{commit, install, install_id}`` for the hello — the installed commit
    (so two builds that both say 0.7.4 can be told apart; a development
    checkout's HEAD at boot), how this engine is installed (``uv-tool`` ·
    ``editable`` · ``other``: whether "Update all my devices" can update it)
    and a fingerprint of where (``mindflock update``/``restart`` find the
    server of their own install by it). Never raises."""
    try:
        from backend.web.core import self_update as _su

        return {
            "commit": _su.installed_commit(),
            "install": _su.install_kind(),
            "install_id": _su.install_id(),
        }
    except Exception:  # noqa: BLE001 — the hello must never fail
        return {"commit": "", "install": "", "install_id": ""}


def hello_json() -> dict:
    """The identity + capability payload served at ``/api/remote/hello`` — what
    a probing gateway reads to decide this node is a controllable MindFlock."""
    from backend import __version__

    ident = self_identity()
    return {
        "app": "mindflock",
        "version": __version__,
        **_update_facts(),
        # The desktop app version on this machine, when its shell reported
        # one ("" otherwise — a headless server, or a browser-only setup).
        "shell_version": _SHELL["version"],
        "device": ident["key"],
        "host": ident["host"],
        "remote_control": remote_control_enabled(),
        "auth": _auth_enabled(),
        "shared_link": _shared_link_name(),
        # Whether THIS process answers the shared link right now (its
        # `tailscale serve` for it is up) — the phone-link host table on
        # Settings → Your devices ("hosted by mac-mini ✓, rig ✓ · laptop ⚠").
        "shared_link_live": _shared_link_live(),
        # "Your devices": which group this device belongs to ("" = none) and
        # the join protocol it speaks (0 = a MindFlock from before fleets — the
        # UI says "update MindFlock there" instead of offering to join it). The
        # id is not a secret: it names the group, the key is what admits.
        "fleet": _fleet_id(),
        "fleet_proto": FLEET_PROTO,
        # Signing in one of this computer's accounts from another of your
        # computers (core.remote_login): the protocol it speaks, 0 = not at
        # all (the other computer then says "Open <name>'s settings").
        "remote_login": _remote_login_proto(),
        # Whether THIS device runs PR review + issue handling for the group.
        "automation": _automation_here(),
        # How a session moves in here (MOVE_PROTO): what a sender may hand
        # over, and what it must say it can't before it sends.
        "moves": MOVE_PROTO,
        # Home (core.home_link): the protocol it speaks, absent = none (0.24
        # and older can't hold Home; their sessions still show in it).
        "home": HOME_PROTO,
    }


#: How Home's thread is shared between computers (``hello.home``; core.home_link).
HOME_PROTO = 1


#: How a session moves INTO this build (``hello.moves``). 2: its conversation
#: travels whole and its agent resumes it there (T-103). 0: a MindFlock from
#: before that (0.24.x, whose hello has no ``moves``): it starts the copy
#: from a summary and drops a conversation sent to it. Its version number
#: does not tell (the v1 line still said 0.24.2 when this came in).
MOVE_PROTO = 2


def takes_conversation(dev: Optional[dict]) -> bool:
    """Whether ``dev`` continues a moved session's own conversation."""
    try:
        return int((dev or {}).get("moves") or 0) >= MOVE_PROTO
    except (TypeError, ValueError):
        return False


def older_move_words(dev: Optional[dict]) -> str:
    """What a move to an older ``dev`` can't carry, in plain words ("" when
    it takes everything): said before the move and on the finished move."""
    if takes_conversation(dev):
        return ""
    name = str((dev or {}).get("host") or (dev or {}).get("key") or "it")
    return (
        "%s runs an older MindFlock: the conversation goes as a summary, not "
        "whole" % name
    )


def _remote_login_proto() -> int:
    try:
        from backend.web.core import remote_login as _remote_login

        return int(_remote_login.PROTO)
    except Exception:  # noqa: BLE001 — the hello must never fail
        return 0


def _automation_here() -> bool:
    try:
        from backend.web.core import settings_hooks as _hooks

        fn = getattr(_hooks, "automation_here", None)
        return bool(fn()) if fn is not None else True
    except Exception:  # noqa: BLE001 — the hello must never fail
        return False


#: The "Your devices" join protocol this build speaks (``hello.fleet_proto``).
FLEET_PROTO = 1


def _fleet():
    """:mod:`backend.web.core.fleet`, imported lazily — it calls back into this
    module, and discovery must work even before (or without) a fleet store."""
    from backend.web.core import fleet as _fleet_mod

    return _fleet_mod


def _fleet_id() -> str:
    """This device's fleet id (``""`` when not in one, or the store is broken)."""
    try:
        return str(_fleet().fleet_id() or "")
    except Exception:  # noqa: BLE001 — discovery must never break on the fleet store
        return ""


def _fleet_key() -> str:
    try:
        return str(_fleet().fleet_key() or "")
    except Exception:  # noqa: BLE001
        return ""


def _member_device(dev: Optional[dict]) -> bool:
    """Whether the discovered ``dev`` is a live member under the full MagicDNS
    name the roster recorded for it (not merely the same first label)."""
    try:
        return bool(dev) and bool(_fleet().member_device(dev))
    except Exception:  # noqa: BLE001
        return False


def _fleet_key_for(device: str) -> str:
    """The fleet key — when (and only when) it may go to ``device``: a live
    member under its recorded MagicDNS name, whose hello names this fleet,
    and that isn't known to be on another key epoch (then its pasted token,
    if any, is what still works). ``""`` otherwise."""
    dev = _DEVICES.get(device)
    if not dev or not _member_device(dev) or not _same_fleet(dev):
        return ""
    try:
        if _fleet().peer_on_other_epoch(device):
            return ""
    except Exception:  # noqa: BLE001
        pass
    return _fleet_key()


def fleet_key_for(device: str) -> str:
    """:func:`_fleet_key_for` for the fleet's own features outside this
    module (core.remote_login): the key only when it may go to ``device``."""
    return _fleet_key_for(device)


def _shared_link_name() -> str:
    """The service this device answers the shared phone link on (``""``)."""
    from backend.web.core import shared_link as _shared_link

    return _shared_link.configured_name()


def _shared_link_live() -> bool:
    try:
        from backend.web.core import shared_link as _shared_link

        return bool(_shared_link.advertised_url())
    except Exception:  # noqa: BLE001 — the hello must never fail
        return False


def listening() -> str:
    """Where this server listens, as far as other devices are concerned:
    ``"local"`` (bound to 127.0.0.1 — none of them can reach it), ``"tailnet"``
    (any other mode the launcher exported), ``""`` when unknown (a bare
    uvicorn run or a test, which export nothing)."""
    mode = (os.environ.get("CS_WEB_MODE") or "").strip().lower()
    if not mode:
        return ""
    return "local" if mode in ("local", "localhost") else "tailnet"


def _auth_enabled() -> bool:
    from backend.web.core import auth as _auth

    return _auth.auth_enabled()


# --------------------------------------------------------------------------- #
# Probing + background loops
# --------------------------------------------------------------------------- #
async def _http_session() -> "aiohttp.ClientSession":
    global _HTTP
    if _HTTP is None or _HTTP.closed:
        async with _HTTP_LOCK:
            if _HTTP is None or _HTTP.closed:
                # Tailnet connections carry the MSS clamp when this
                # machine's adapter MTU needs it (core/tailnet_mtu).
                from backend.web.core import tailnet_mtu as _tailnet_mtu

                _HTTP = aiohttp.ClientSession(connector=_tailnet_mtu.client_connector())
    return _HTTP


def _asked_by_stranger() -> bool:
    from backend.web.core import auth as _auth

    return _auth.asked_by_stranger()


def _headers_for(
    device: str, *, auth: bool = True, bearer: Optional[str] = None
) -> dict:
    """Headers for a request to ``device``: always the remote marker, plus the
    credential — an explicit ``bearer`` when given (the fleet's own routes
    pass the key they mean: gossip, rekey under the OLD key, token rotation;
    a join presenting the pasted token), else the fleet key when it may go
    to ``device`` (:func:`_fleet_key_for`: a member under its recorded
    MagicDNS name that says it is in this fleet), else the pasted token for
    it. ``auth=False`` sends no credential at all (the public join routes: a
    device that isn't a member yet must not spray its pasted token at an
    endpoint that doesn't need it). Nor does work done for a stranger
    (``auth.asked_by_stranger``): whichever route it came by, this device's
    key must not open the others to them."""
    headers = _marker_headers()
    tok = bearer
    if tok is None and auth and not _asked_by_stranger():
        tok = _fleet_key_for(device) or token_for(device)
    if tok:
        headers["Authorization"] = "Bearer " + tok
    return headers


def _candidate_bases(peer: dict) -> List[str]:
    """Base URLs worth probing for a peer's MindFlock server, best first:
    the port this server runs on (fleets usually share a config), the default
    web port, then HTTPS via MagicDNS (a peer fronted by ``tailscale serve``)."""
    if peer.get("base_url"):
        # A member found through "Reach my devices from anywhere": its local
        # tunnel proxy is the one address (core.devices_anywhere).
        return [str(peer["base_url"])]
    bases = []
    for port in dict.fromkeys((_SERVER_PORT, 8765)) if peer.get("ip") else ():
        bases.append("http://%s:%d" % (peer["ip"], port))
    if peer.get("dns"):
        bases.append("https://%s" % peer["dns"])
    return bases


#: What one probe of a peer found (``probe_outcome``), most telling first:
#: a peer that answered something beats one we couldn't reach at all.
_OUTCOME_RANK = {"ok": 9, "not_mindflock": 3, "tls": 2, "refused": 1, "timeout": 1}

#: Plain words for a connection error (remote errors shown to people used to
#: be raw aiohttp strings: "Cannot connect to host 100.x:8765 ssl:default
#: [Connect call failed ('100.x', 8765)]").
OUTCOME_TEXT = {
    "refused": "connection refused",
    "timeout": "timed out",
    "tls": "the HTTPS connection failed",
    "not_mindflock": "something else answers there",
    "unreachable": "unreachable",
}


def probe_outcome(err: BaseException) -> str:
    """Classify a failed request to another device: ``refused`` (nothing
    listens on that address — MindFlock isn't running, or it is local-only
    there), ``timeout`` (packets dropped — usually a tailnet policy that
    doesn't open the port), ``tls`` (the HTTPS front failed), or
    ``unreachable``. Never raises."""
    import errno as _errno
    import ssl as _ssl

    try:
        if aiohttp is not None:
            if isinstance(err, aiohttp.ClientSSLError):
                return "tls"
            if isinstance(err, aiohttp.ContentTypeError):
                return "not_mindflock"
        if isinstance(err, _ssl.SSLError):
            return "tls"
        if isinstance(err, (asyncio.TimeoutError, TimeoutError, socket.timeout)):
            return "timeout"
        os_err = getattr(err, "os_error", None) or err
        if isinstance(os_err, ConnectionRefusedError):
            return "refused"
        code = getattr(os_err, "errno", None)
        if code == _errno.ECONNREFUSED:
            return "refused"
        if code == _errno.ETIMEDOUT or isinstance(os_err, TimeoutError):
            return "timeout"
        if isinstance(err, ValueError):  # not JSON
            return "not_mindflock"
    except Exception:  # noqa: BLE001
        pass
    return "unreachable"


def plain_error(err: BaseException) -> str:
    """A request error as a few plain words (see :data:`OUTCOME_TEXT`)."""
    return OUTCOME_TEXT.get(probe_outcome(err), "unreachable")


def _better(cur: str, new: str) -> str:
    """Keep the first candidate's outcome (the tailnet IP and port — the
    address that says the most) unless a later one is more telling."""
    if not cur:
        return new

    def rank(o):
        return 3 if o.startswith("http_") else _OUTCOME_RANK.get(o, 0)

    return new if rank(new) > rank(cur) else cur


async def _probe_peer(peer: dict) -> Optional[Tuple[str, dict]]:
    """``(base_url, hello_dict)`` for the first candidate that answers, else
    None. What every candidate found is left on ``peer["probe"]`` (``ok``,
    ``refused``, ``timeout``, ``tls``, ``not_mindflock``, ``http_<n>``,
    ``unreachable``) — how Settings → Your devices says why a device isn't
    listed."""
    session = await _http_session()
    outcome = ""
    for base in _candidate_bases(peer):
        try:
            async with session.get(
                base + HELLO_PATH,
                timeout=aiohttp.ClientTimeout(
                    total=float(peer.get("timeout") or _PROBE_TIMEOUT)
                ),
            ) as resp:
                if resp.status != 200:
                    outcome = _better(outcome, "http_%d" % resp.status)
                    continue
                hello = await resp.json(content_type=None)
                if isinstance(hello, dict) and hello.get("app") == "mindflock":
                    peer["probe"] = "ok"
                    return base, hello
                outcome = _better(outcome, "not_mindflock")
        except Exception as err:  # noqa: BLE001 — closed port, timeout, TLS, not-JSON …
            outcome = _better(outcome, probe_outcome(err))
            continue
    peer["probe"] = outcome or "unreachable"
    return None


def _device_state(key: str) -> dict:
    return _DEVICES.setdefault(
        key,
        {
            "key": key,
            "host": "",
            "os": "",
            "ip": "",
            "dns": "",
            "base_url": "",
            "reachable": False,
            "remote_control": False,
            "auth": False,
            "version": "",
            # Its installed commit, install kind and desktop app version
            # (hello; "" from a MindFlock too old to say).
            "commit": "",
            "install": "",
            "shell_version": "",
            "shared_link": "",
            "shared_link_live": None,
            # What the last probe found ("ok", "refused", "timeout", … — see
            # _probe_peer) and its ACL tags.
            "probe": "",
            "tags": [],
            # Its hello's fleet id ("" = in none) and join protocol (0 = too
            # old to join) — what "Your devices" lists it by.
            "fleet": "",
            "fleet_proto": 0,
            # Its hello's remote sign-in protocol (0 = it can't take one).
            "remote_login": 0,
            # How a session moves into it (hello.moves, MOVE_PROTO; 0 = an
            # older MindFlock that takes only a summary).
            "moves": 0,
            "ips": [],
            # How it was reached: "tailnet", or "tunnel" (Reach my devices
            # from anywhere, core.devices_anywhere); "" before any answer.
            "via": "",
            # Its hello says it runs PR review + issue handling (None: its
            # MindFlock is too old to say).
            "automation": None,
            "last_seen": 0.0,
            # Unanswered hello sweeps / network-failed session-list fetches
            # in a row (see _PROBE_MISSES / _FETCH_MISSES).
            "misses": 0,
            "fetch_misses": 0,
            "instances": [],
            "instances_ok": False,
            "error": "",
        },
    )


def _apply_probe(
    dev: dict, hit: Optional[Tuple[str, dict]], now: float, grace: bool = True
) -> None:
    """Fold one :func:`_probe_peer` answer into ``dev`` (a miss only clears
    ``reachable`` — the rest is kept for the stale grace period).

    A reachable device rides out ``_PROBE_MISSES - 1`` unanswered sweeps in a
    row: one dropped packet on a relayed tailnet link is not the device going
    away, and blanking it hid every one of its sessions for a whole sweep.
    ``grace=False`` (an explicit re-probe, :func:`refresh_device`) takes a
    miss at its word."""
    if not hit:
        dev["misses"] = int(dev.get("misses") or 0) + 1
        if grace and dev.get("reachable") and dev["misses"] < _PROBE_MISSES:
            return
        # Its session list is no longer known: a device that comes back must
        # not show its pre-sleep rows as current until it is asked again.
        dev.update(reachable=False, instances_ok=False)
        return
    base, hello = hit
    dev["misses"] = 0
    dev["probe"] = "ok"
    try:
        proto = int(hello.get("fleet_proto") or 0)
    except (TypeError, ValueError):
        proto = 0
    try:
        login_proto = max(0, min(int(hello.get("remote_login") or 0), 99))
    except (TypeError, ValueError):
        login_proto = 0
    try:
        move_proto = max(0, min(int(hello.get("moves") or 0), 99))
    except (TypeError, ValueError):
        move_proto = 0
    dev.update(
        base_url=base,
        reachable=True,
        last_seen=now,
        remote_control=bool(hello.get("remote_control")),
        auth=bool(hello.get("auth")),
        version=str(hello.get("version") or ""),
        commit=str(hello.get("commit") or "")[:64],
        install=str(hello.get("install") or "")[:16],
        shell_version=str(hello.get("shell_version") or "")[:32],
        shared_link=str(hello.get("shared_link") or ""),
        # None: a MindFlock too old to say.
        shared_link_live=(
            hello["shared_link_live"]
            if isinstance(hello.get("shared_link_live"), bool)
            else None
        ),
        fleet=str(hello.get("fleet") or ""),
        fleet_proto=proto,
        remote_login=login_proto,
        moves=move_proto,
        home=(
            max(0, min(int(hello.get("home") or 0), 99))
            if isinstance(hello.get("home"), int)
            else 0
        ),
        automation=(
            hello["automation"] if isinstance(hello.get("automation"), bool) else None
        ),
    )


async def _probe_tunnel_peers(peers: List[dict], results: list) -> None:
    """Members the tailnet paths didn't answer for, tried through "Reach my
    devices from anywhere" (core.devices_anywhere) — Tailscale/direct first,
    the tunnel last. A tunnel answer replaces the tailnet miss for the same
    device; ``peers``/``results`` are updated in place. A no-op while the
    switch is off; never raises."""
    try:
        from backend.web.core import devices_anywhere as _anywhere

        if not _anywhere.enabled():
            return
        me = self_identity()["key"]
        reached = {p["key"] for p, h in zip(peers, results) if h}
        extra = await _anywhere.candidates(exclude=reached | {me})
        hits = list(await asyncio.gather(*(_probe_peer(p) for p in extra)))
        at = {p["key"]: i for i, p in enumerate(peers)}
        via_tunnel = set()
        for peer, hit in zip(extra, hits):
            if hit:
                via_tunnel.add(peer["key"])
                reached.add(peer["key"])
            i = at.get(peer["key"])
            if i is None:
                peers.append(peer)
                results.append(hit)
            elif hit:
                peers[i], results[i] = peer, hit
        _anywhere.note_sweep(reached, via_tunnel)
    except Exception:  # noqa: BLE001 — discovery must never fail on it
        pass


def forget_via(via: str) -> None:
    """Drop every device last reached ``via`` this path (``"tunnel"``: Reach
    my devices from anywhere was turned off) — unreachable, no base_url, so
    nothing is sent to a local port that is about to be freed."""
    for dev in _DEVICES.values():
        if dev.get("via") == via:
            dev.update(reachable=False, base_url="", instances_ok=False, via="")


async def _discover_once() -> None:
    global _SELF
    self_entry, peers = await asyncio.to_thread(tailscale_nodes)
    if self_entry:
        _SELF = self_entry
    results = list(await asyncio.gather(*(_probe_peer(p) for p in peers)))
    await _probe_tunnel_peers(peers, results)
    now = time.time()
    seen = set()
    for peer, hit in zip(peers, results):
        key = peer["key"]
        if key == self_identity()["key"]:
            continue  # never list ourselves as a remote device
        seen.add(key)
        dev = _device_state(key)
        dev.update(
            host=peer["host"],
            os=peer["os"],
            ip=peer["ip"],
            dns=peer.get("dns", ""),
            ips=list(peer.get("ips") or []),
            tags=list(peer.get("tags") or []),
        )
        if hit:
            dev["via"] = str(peer.get("via") or "tailnet")
        _apply_probe(dev, hit, now)
        if not hit:
            dev["probe"] = str(peer.get("probe") or "unreachable")
        _note_probe(peer, dev["probe"], now)
    for key, peer in list(_OFFLINE.items()):
        if key != self_identity()["key"]:
            _note_probe(peer, "asleep", now)
    # Drop devices that left the tailnet / stopped answering for a while.
    for key in list(_DEVICES):
        dev = _DEVICES[key]
        if key not in seen and now - dev.get("last_seen", 0) > _STALE_AFTER:
            _SEEN[key] = max(_SEEN.get(key, 0.0), float(dev.get("last_seen") or 0.0))
            del _DEVICES[key]
    for key in list(_PROBES):
        if key not in seen and key not in _OFFLINE:
            del _PROBES[key]  # left the tailnet


#: Every non-mobile tailnet peer the last sweep looked at (online and
#: offline), with what its probe found — the "why isn't it listed" answer
#: Settings → Your devices and ``mindflock devices list`` give per peer.
_PROBES: Dict[str, dict] = {}
#: When MindFlock last answered on a device that discovery has since dropped
#: (key -> epoch s): kept so a member row can still say "last seen 3 h ago".
_SEEN: Dict[str, float] = {}


def _note_probe(peer: dict, outcome: str, now: float) -> None:
    key = peer.get("key") or ""
    if not key:
        return
    _PROBES[key] = {
        "device": key,
        "host": peer.get("host") or key,
        "dns": peer.get("dns") or "",
        "os": peer.get("os") or "",
        "online": bool(peer.get("online")),
        "tags": list(peer.get("tags") or []),
        "ts_last_seen": float(peer.get("ts_last_seen") or 0.0),
        "outcome": outcome,
        "at": now,
    }


def probes() -> List[dict]:
    """Snapshots of :data:`_PROBES`, tagged peers first, then by name."""
    return sorted(
        (dict(p) for p in _PROBES.values()),
        key=lambda p: (not p["tags"], p["host"].lower()),
    )


def last_seen(key: str) -> float:
    """When MindFlock last answered on ``key`` (epoch s, 0.0 never)."""
    dev = _DEVICES.get(key) or {}
    return max(float(dev.get("last_seen") or 0.0), _SEEN.get(key, 0.0))


def _connected(dev: dict) -> bool:
    """Can we actually drive this device right now? Reachable, remote control
    on there, and — when its gate is on — a credential for it: a pasted token,
    or the fleet key (it opens every member, see :func:`_fleet_key_for`)."""
    return bool(
        dev.get("reachable")
        and dev.get("remote_control")
        and (not dev.get("auth") or token_for(dev["key"]) or _fleet_key_for(dev["key"]))
    )


def connected_devices() -> List[dict]:
    """Snapshots of the devices this server can drive right now."""
    return [dict(d) for d in _DEVICES.values() if _connected(d)]


#: Apostrophe/quote look-alikes folded before a name is compared ("Ethan’s
#: Mac mini" typed with a straight one).
_QUOTES = str.maketrans({c: "'" for c in "‘’‚‛′ʼ＇`´"})


def name_key(name: str) -> str:
    """How a device name compares: case-folded, curly quotes made straight,
    then every character that isn't a letter or digit dropped — so
    ``ML-Rig-2023``, ``ml rig 2023`` and ``ml_rig_2023`` are one name, and
    ``Ethan’s Mac mini`` is ``ethans-mac-mini`` (its MagicDNS label)."""
    import unicodedata

    text = unicodedata.normalize("NFKC", str(name or "")).translate(_QUOTES)
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def device_names(dev: dict) -> List[str]:
    """Every name a person or an agent may call ``dev`` by: its key (the
    MagicDNS label), its host name and its full tailnet name."""
    out = []
    for raw in (dev.get("key"), dev.get("host"), dev.get("dns")):
        val = str(raw or "").strip().rstrip(".")
        if val and val not in out:
            out.append(val)
    return out


def match_devices(name: str) -> List[dict]:
    """Snapshots of the discovered devices ``name`` may mean, best first —
    usually one. A device matches when ``name`` is its key, host name or
    tailnet name, compared by :func:`name_key` (case, punctuation, spaces vs
    hyphens and curly vs straight quotes don't matter).

    One of the person's LINKED devices (:func:`is_linked`) always wins over
    an unlinked tailnet machine with a similar name — the case where the
    linked one's MagicDNS label got a ``-1`` because an older node already
    held the plain name. Among the rest an exact (case-insensitive) key
    match wins, then an exact host name. More than one left = ambiguous: the
    caller lists them ("did you mean …")."""
    raw = str(name or "").strip()
    want = name_key(raw)
    if not want:
        return []
    hits = [
        dict(d)
        for d in list(_DEVICES.values())
        if any(name_key(n) == want for n in device_names(d))
        or name_key(_dns_label(str(d.get("dns") or ""))) == want
    ]
    if len(hits) <= 1:
        return hits
    linked = [d for d in hits if is_linked(d)]
    if len(linked) == 1:
        return linked
    pool = linked or hits
    low = raw.lower()
    for field in ("key", "host"):
        exact = [d for d in pool if str(d.get(field) or "").lower() == low]
        if len(exact) == 1:
            return exact
    return sorted(pool, key=lambda d: (not is_linked(d), str(d.get("key") or "")))


def find_device(name: str) -> Optional[dict]:
    """A snapshot of THE discovered device called ``name`` (see
    :func:`match_devices`), or None when none — or more than one — matches."""
    hits = match_devices(name)
    return hits[0] if len(hits) == 1 else None


def describe_device(dev: dict) -> str:
    """``ML-Rig-2023 (ml-rig-2023-1)`` — the name to type and the key, or
    just one when they are the same name."""
    key = str(dev.get("key") or "")
    host = str(dev.get("host") or "")
    if host and name_key(host) != name_key(key):
        return "%s (%s)" % (host, key)
    return host or key


def device_for_ip(ip: str) -> str:
    """The key of the discovered device whose tailnet address ``ip`` is, or
    ``""``. A tailnet source address is bound to its node's WireGuard key,
    so this names the sender by what the LINK says, not what it claims."""
    ip = str(ip or "").strip()
    if not ip:
        return ""
    for dev in list(_DEVICES.values()):
        known = {a for a in [dev.get("ip")] + list(dev.get("ips") or []) if a}
        if ip in known:
            return str(dev.get("key") or "")
    return ""


def is_connected(dev: dict) -> bool:
    """:func:`_connected` for a snapshot: drivable from here right now."""
    return _connected(dev)


def is_linked(dev: dict) -> bool:
    """Whether ``dev`` is one of the person's OWN linked devices: on this
    device's "Your devices" roster and saying so itself, or paired by a
    pasted token. A gate-off MindFlock that merely shares the tailnet is
    drivable (:func:`_connected`) but not linked — what carries a session's
    work across asks for this."""
    key = str(dev.get("key") or "")
    return bool(token_for(key)) or (_member_device(dev) and _same_fleet(dev))


async def refresh_instances(key: str) -> None:
    """Re-read device ``key``'s session list now (after a create there), so
    the next ``GET /api/instances`` already lists ``<device>::<title>``.
    Best-effort: the mirror poll catches up otherwise."""
    dev = _DEVICES.get(key)
    if dev is None or aiohttp is None or not dev.get("base_url"):
        return
    try:
        await _fetch_instances(dev)
    except Exception:  # noqa: BLE001
        pass


def _same_fleet(dev: dict) -> bool:
    """Whether ``dev``'s hello names this device's fleet (both non-empty)."""
    mine = _fleet_id()
    return bool(mine) and str(dev.get("fleet") or "") == mine


def fleet_devices() -> List[dict]:
    """Snapshots of the reachable devices that are members of this device's
    fleet AND say so themselves (their hello carries the same fleet id).

    The ONLY peers anything that adopts data from another device may talk to
    (settings sync, the fleet's roster gossip). Unlike :func:`connected_devices`
    this is about identity, not drivability: a gate-off tailnet node counts as
    "connected" with no credential at all, which is exactly who must never be
    able to push settings here. Remote control is deliberately not required —
    a member that turned it off answers 403, which surfaces as its error."""
    if not _fleet_id():
        return []
    return [
        dict(d)
        for d in _DEVICES.values()
        if d.get("reachable") and _member_device(d) and _same_fleet(d)
    ]


async def _read_json(resp) -> object:
    """``resp``'s body as JSON, or None when it isn't any."""
    try:
        return await resp.json(content_type=None)
    except Exception:  # noqa: BLE001 — empty / HTML error page / truncated
        return None


async def get_json(
    dev: dict,
    path: str,
    timeout: float = 3.0,
    *,
    auth: bool = True,
    bearer: Optional[str] = None,
) -> Tuple[int, object]:
    """``(status, body)`` for ``GET <path>`` on a device, with this device's
    credential for it (see :func:`_headers_for` for ``auth``/``bearer``);
    ``(0, None)`` when it can't be reached. The body is parsed for a 200 only.
    The fan-out primitive for features that ask every device something
    (:mod:`backend.web.core.fleet_claims`, settings sync, the fleet)."""
    if aiohttp is None or not dev.get("base_url"):
        return 0, None
    session = await _http_session()
    try:
        async with session.get(
            dev["base_url"] + path,
            headers=_headers_for(dev["key"], auth=auth, bearer=bearer),
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as resp:
            body = await resp.json(content_type=None) if resp.status == 200 else None
            return resp.status, body
    except Exception:  # noqa: BLE001 — unreachable / timeout / not JSON
        return 0, None


async def post_json(
    dev: dict,
    path: str,
    body: object,
    timeout: float = 10.0,
    *,
    auth: bool = True,
    bearer: Optional[str] = None,
) -> Tuple[int, object]:
    """``(status, body)`` for ``POST <path>`` with a JSON ``body`` on a device
    (credentials as :func:`get_json`); ``(0, None)`` when it can't be reached.

    The response is parsed as JSON whatever the status, so a refusal carries
    its ``{"error": …}`` back to the user ("that code is wrong or expired")
    instead of a bare number."""
    if aiohttp is None or not dev.get("base_url"):
        return 0, None
    session = await _http_session()
    try:
        async with session.post(
            dev["base_url"] + path,
            json=body,
            headers=_headers_for(dev["key"], auth=auth, bearer=bearer),
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as resp:
            return resp.status, await _read_json(resp)
    except Exception:  # noqa: BLE001 — unreachable / timeout
        return 0, None


async def put_bytes(
    dev: dict, path: str, data: bytes, timeout: float = 60.0
) -> Tuple[int, object]:
    """``(status, body)`` for ``PUT <path>`` with a raw ``data`` body on a
    device, with this device's credential for it (as :func:`post_json`);
    ``(0, None)`` when it can't be reached. One chunk of a file transfer
    (:mod:`backend.web.core.send_files`) — the same authenticated link every
    other device call rides."""
    if aiohttp is None or not dev.get("base_url"):
        return 0, None
    session = await _http_session()
    headers = _headers_for(dev["key"])
    headers["Content-Type"] = "application/octet-stream"
    try:
        async with session.put(
            dev["base_url"] + path,
            data=data,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as resp:
            return resp.status, await _read_json(resp)
    except Exception:  # noqa: BLE001 — unreachable / timeout
        return 0, None


async def refresh_device(key: str) -> Optional[dict]:
    """Re-probe ``key``'s hello NOW (instead of on the next sweep) and return
    its snapshot; None for a device discovery never found.

    After a join the joined device's hello names the new fleet at once, and
    :func:`fleet_devices` — which requires that — would otherwise not include
    it for up to a discovery interval."""
    dev = _DEVICES.get(key)
    if dev is None:
        return None
    if aiohttp is not None and dev.get("via") == "tunnel" and dev.get("base_url"):
        # Reached through "Reach my devices from anywhere": its local tunnel
        # proxy is its one address (its tailnet name, if the roster has one,
        # isn't answering — that's why the tunnel was used).
        from backend.web.core import devices_anywhere as _anywhere

        peer = {"base_url": dev["base_url"], "timeout": _anywhere.PROBE_TIMEOUT}
        hit = await _probe_peer(peer)
        _apply_probe(dev, hit, time.time(), grace=False)
        if not hit and peer.get("probe"):
            dev["probe"] = peer["probe"]
        return dict(dev)
    if aiohttp is not None and (dev.get("ip") or dev.get("dns")):
        peer = {"ip": dev.get("ip", ""), "dns": dev.get("dns", "")}
        # A preview's fake device answers only on its loopback URL, as its
        # discovery found it (MindFlockPreviewURL; never on a real tailnet).
        if _PREVIEW_URL.match(str(dev.get("base_url") or "")):
            peer["base_url"] = dev["base_url"]
        hit = await _probe_peer(peer)
        _apply_probe(dev, hit, time.time(), grace=False)
        if not hit and peer.get("probe"):
            dev["probe"] = peer["probe"]
    return dict(dev)


async def discover_now() -> None:
    """One tailnet sweep right now (Settings → Your devices' Refresh button)."""
    if aiohttp is None:
        return
    await _discover_once()


async def _fetch_instances(dev: dict) -> None:
    if _asked_by_stranger():
        return  # asked without the key, the answer is not the owner's list
    session = await _http_session()
    try:
        async with session.get(
            dev["base_url"] + "/api/instances",
            headers=_headers_for(dev["key"]),
            timeout=aiohttp.ClientTimeout(total=_PROBE_TIMEOUT * 2),
        ) as resp:
            if resp.status == 401:
                dev.update(instances=[], instances_ok=False, error="invalid token")
                return
            if resp.status == 403:
                dev.update(
                    instances=[],
                    instances_ok=False,
                    error="remote control is off on that computer",
                )
                return
            data = await resp.json(content_type=None) if resp.status == 200 else None
            if isinstance(data, list):
                dev.update(
                    instances=data,
                    instances_ok=True,
                    error="",
                    fetch_misses=0,
                    instances_at=time.time(),
                )
            else:
                # An error page / unexpected body: the last good list is no
                # longer this device's state — never serve it as current.
                dev.update(
                    instances=[],
                    instances_ok=False,
                    error=(
                        "answered HTTP %d" % resp.status
                        if resp.status != 200
                        else "answered something other than its session list"
                    ),
                )
    except Exception as err:  # noqa: BLE001
        # No answer at all (timeout, reset): a blip on the link, not news
        # about the device. Keep serving its last good list through a few in
        # a row — dropping it at once made its sessions blink out and back.
        dev["fetch_misses"] = int(dev.get("fetch_misses") or 0) + 1
        if dev.get("instances_ok") and dev["fetch_misses"] < _FETCH_MISSES:
            return
        dev.update(instances_ok=False, error=plain_error(err))


async def discovery_loop(server_port: int) -> None:
    """Sweep the tailnet for MindFlock devices every ``_DISCOVERY_INTERVAL`` s."""
    global _SERVER_PORT
    _SERVER_PORT = server_port
    if aiohttp is None:
        return
    while True:
        try:
            await _discover_once()
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 — the loop must never die
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("device discovery failed: %v", err)
        await asyncio.sleep(_DISCOVERY_INTERVAL)


async def instances_loop() -> None:
    """Refresh connected devices' session snapshots (feeds the merged sidebar)."""
    if aiohttp is None:
        return
    while True:
        try:
            devs = [d for d in _DEVICES.values() if _connected(d)]
            if devs:
                await asyncio.gather(*(_fetch_instances(d) for d in devs))
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("remote instances refresh failed: %v", err)
        await asyncio.sleep(_INSTANCES_INTERVAL)


async def shutdown() -> None:
    """Close the shared HTTP session on server shutdown (best-effort)."""
    global _HTTP
    if _HTTP is not None and not _HTTP.closed:
        try:
            await _HTTP.close()
        except Exception:  # noqa: BLE001
            pass
    _HTTP = None


# --------------------------------------------------------------------------- #
# Identity across devices (SPEC §13.1 "Identity")
# --------------------------------------------------------------------------- #
#: The words after "on <device> · " for each ``moved.reason``
#: (session.instance.MOVE_REASONS; docs/vocabulary.md "moved for memory").
_MOVED_WORDS = {
    "memory": "moved for memory",
    "cpu": "moved for CPU",
    "short": "moved to free %(from)s",
    "you": "moved by you",
    "back": "brought back",
}


def move_kind(reason: str = "", auto: bool = False, kind: str = "") -> str:
    """Why a move happens, as one of ``session.instance.MOVE_REASONS``.
    ``kind`` when the caller names one; else read from the move's ``reason``
    text: a move back is ``back``, a move nobody automated is ``you``, and an
    automatic one is ``memory`` or ``cpu`` when its reason names which, else
    ``short`` (the computer ran short, cause not given)."""
    from backend.session.instance import MOVE_REASONS

    if kind in MOVE_REASONS:
        return kind
    text = (reason or "").lower()
    if "moved back" in text or "brought back" in text or "bring back" in text:
        return "back"
    if not auto:
        return "you"
    if "memory" in text:
        return "memory"
    if "cpu" in text or "busy" in text:
        return "cpu"
    return "short"


def carried_identity(
    payload: dict, placed: Optional[dict], now: Optional[float] = None
) -> Tuple[str, dict]:
    """``(lineage_id, moved)`` for a create, from its payload: the identity
    a session moved here keeps. Only a handoff (``payload["handoff"]``) that
    came over the device link (``placed``: the link's ``{device, ...}``, as
    session_create's ``_PLACED_FROM`` holds it) carries one; any other
    create is a new session: ``("", {})``. ``moved.from`` is the device the
    LINK names, never the payload's claim; the reason is ``placed["kind"]``
    (the sender's word) or read from its reason text (:func:`move_kind`)."""
    from backend.session.instance import clean_lineage_id, clean_moved

    if not isinstance(payload, dict) or payload.get("handoff") is None:
        return "", {}
    if not isinstance(placed, dict) or not placed.get("device"):
        return "", {}
    lineage = clean_lineage_id(payload.get("lineage_id"))
    moved = clean_moved(
        {
            "from": str(placed.get("device") or ""),
            "reason": move_kind(
                str(placed.get("reason") or ""),
                bool(placed.get("auto")),
                str(placed.get("kind") or ""),
            ),
            "at": time.time() if now is None else now,
        }
    )
    return lineage, moved


def moved_label(moved: Optional[dict], device_label: str) -> str:
    """The row's sentence for a session that moved to ``device_label``: "on
    mac-mini · moved for memory". "" when ``moved`` says nothing."""
    if not isinstance(moved, dict):
        return ""
    words = _MOVED_WORDS.get(str(moved.get("reason") or ""))
    if not words:
        return ""
    src = str(moved.get("from") or "") or "another computer"
    words = words % {"from": src} if "%(" in words else words
    return "on %s · %s" % (device_label, words) if device_label else words


def _arriving(row: dict) -> bool:
    """A row that is the copy a move is still making (its ``handoff`` says
    receiving): the original still runs where it came from."""
    h = row.get("handoff")
    return isinstance(h, dict) and bool(h.get("receiving"))


def follow(lineage_id: str, rows: List[dict]) -> Optional[dict]:
    """The row ``lineage_id`` lives in now, among ``rows`` (this device's
    and the merged ones): what a thing that pointed at a session (a Needs
    you card, a work-box target, an idea's "Running in", a bell entry, a
    History entry) opens after the session moved. The original wins over a
    copy a move is still making; None when no row has it."""
    if not lineage_id:
        return None
    found = None
    for r in rows:
        if not isinstance(r, dict) or r.get("lineage_id") != lineage_id:
            continue
        if not _arriving(r):
            return r
        found = found or r
    return found


def _lineages_here(here) -> set:
    """The lineage ids of this device's live sessions (``here``: Instances
    or rows)."""
    out = set()
    for x in here or ():
        lid = x.get("lineage_id") if isinstance(x, dict) else None
        if lid is None:
            lid = getattr(x, "LineageId", "")
        if isinstance(lid, str) and lid:
            out.add(lid)
    return out


def without_arriving_copies(rows: List[dict], here) -> List[dict]:
    """``rows`` (merged rows of other devices) without the copies a move is
    still making of a session that runs HERE (``here``: this device's
    Instances or rows, matched by ``lineage_id``): until the move closes the
    original here, the session's row is the original's, in its place."""
    local = _lineages_here(here)
    if not local:
        return list(rows)
    return [
        r
        for r in rows
        if not (isinstance(r, dict) and r.get("lineage_id") in local and _arriving(r))
    ]


# --------------------------------------------------------------------------- #
# API payloads
# --------------------------------------------------------------------------- #
def quiet(dev: dict) -> bool:
    """Its last two asks went unanswered (session list or hello), inside the
    grace that keeps its rows listed. Its rows are then what it said when last
    heard, not what it does now. One miss is a blip: rows that flipped from
    Working and back on each would only flicker."""
    return max(int(dev.get("fetch_misses") or 0), int(dev.get("misses") or 0)) >= 2


def merged_instances() -> List[dict]:
    """Connected devices' sessions, title-namespaced for the merged snapshot.

    Each row carries ``device_heard`` (when its computer last sent its
    session list, epoch s) and, while that computer's last two asks went
    unanswered (:func:`quiet`), ``device_quiet: true``: the row is then
    what it said when last heard, so no page shows it as Working as if that
    were known (judge 8 daily, finding 4)."""
    out: List[dict] = []
    for dev in _DEVICES.values():
        if not _connected(dev) or not dev.get("instances_ok"):
            continue
        heard = float(dev.get("instances_at") or 0.0) or last_seen(dev["key"])
        hushed = quiet(dev)
        for inst in dev["instances"]:
            if not isinstance(inst, dict) or not inst.get("title"):
                continue
            # A row the device itself mirrors from a THIRD device (or from us)
            # — an older peer still echoes them. Each device's sessions come
            # from that device, once.
            if inst.get("device") or is_remote_title(str(inst["title"])):
                continue
            entry = dict(inst)
            entry["device"] = dev["key"]
            entry["device_label"] = dev["host"] or dev["key"]
            entry["device_heard"] = heard
            entry["device_quiet"] = hushed
            entry["display_title"] = entry["title"]
            entry["title"] = join_title(dev["key"], entry["title"])
            _namespace_refs(entry, dev["key"])
            if isinstance(entry.get("moved"), dict):
                entry["moved"] = dict(
                    entry["moved"],
                    label=moved_label(entry["moved"], entry["device_label"]),
                )
            if "task_headline" not in entry:
                # A device that predates the field: read its prompt here.
                (
                    entry["task_headline"],
                    entry["task_headline_prompt"],
                ) = _task_headlines.for_session(
                    entry["title"],
                    entry.get("last_prompt_full"),
                    entry.get("last_prompt"),
                    entry.get("task"),
                )
            out.append(entry)
    return out


def _namespace_refs(entry: dict, device: str) -> None:
    """Namespace the fields of a remote row that name ANOTHER session on the
    same device, the way its own ``title`` is. A bare ``parent`` would point at
    a local session (or at nothing), so the rail could never nest a remote
    worker under its orchestrator nor name the right one in its ``↳`` line."""

    def ref(t):
        if isinstance(t, str) and t and not is_remote_title(t):
            return join_title(device, t)
        return t

    if entry.get("parent"):
        entry["parent"] = ref(entry["parent"])
    order = entry.get("order")
    if isinstance(order, dict) and isinstance(order.get("after"), list):
        entry["order"] = dict(order, after=[ref(t) for t in order["after"]])
    lane = entry.get("lane")
    if isinstance(lane, dict) and lane.get("owner"):
        entry["lane"] = dict(lane, owner=ref(lane["owner"]))


def devices_json() -> dict:
    """The ``GET /api/devices`` payload: this node's identity, the target-side
    remote-control toggle, and every discovered device with its pairing state."""
    ident = self_identity()
    devices = []
    for dev in sorted(_DEVICES.values(), key=lambda d: d["key"]):
        # Only devices where MindFlock has actually answered count — an online
        # peer that merely EXISTS on the tailnet (e.g. this laptop's own
        # Windows-side node) is noise, not a controllable device. last_seen is
        # only ever set by a successful hello, so a device that answered once
        # stays listed (as unreachable) through the 90s stale grace.
        if not dev["reachable"] and not dev.get("last_seen"):
            continue
        member = _member_device(dev)
        devices.append(
            {
                "device": dev["key"],
                "host": dev["host"] or dev["key"],
                "os": dev["os"],
                "ip": dev["ip"],
                "version": dev["version"],
                "shared_link": dev.get("shared_link", ""),
                "reachable": bool(dev["reachable"]),
                # "tunnel": reached through Reach my devices from anywhere.
                "via": dev.get("via", "") if dev["reachable"] else "",
                "remote_control": bool(dev["remote_control"]),
                "auth": bool(dev["auth"]),
                "has_token": bool(token_for(dev["key"])),
                # A fleet member is opened by the fleet key — no token to paste.
                "needs_token": bool(
                    dev["reachable"]
                    and dev["remote_control"]
                    and dev["auth"]
                    and not token_for(dev["key"])
                    and not _fleet_key_for(dev["key"])
                ),
                "connected": _connected(dev) and bool(dev.get("instances_ok")),
                "error": dev.get("error", ""),
                "sessions": len(dev.get("instances") or []) if _connected(dev) else 0,
                # "Your devices": on this device's roster; the join protocol it
                # speaks; whether it is in ANY fleet; whether in this one.
                "member": member,
                "fleet_proto": int(dev.get("fleet_proto") or 0),
                # What a move there can't carry ("" = everything): an older
                # MindFlock takes the conversation only as a summary.
                "moves": int(dev.get("moves") or 0),
                "move_note": older_move_words(dev) if dev.get("version") else "",
                # It can run a sign-in of its own accounts for this computer
                # (core.remote_login): a member, on this key, that says so.
                "remote_login": bool(
                    int(dev.get("remote_login") or 0) >= _remote_login_proto()
                    and _remote_login_proto() > 0
                    and _fleet_key_for(dev["key"])
                ),
                "in_fleet": bool(dev.get("fleet")),
                "same_fleet": _same_fleet(dev),
            }
        )
    return {
        "self": {"device": ident["key"], "host": ident["host"], "os": ident["os"]},
        "remote_control": remote_control_enabled(),
        "devices": devices,
    }


async def connect_device(device: str, token: str) -> Tuple[bool, str]:
    """Validate ``token`` against the device and persist it. ``(ok, error)``."""
    dev = _DEVICES.get(device)
    if aiohttp is None or dev is None or not dev.get("reachable"):
        return False, "computer not reachable"
    headers = _marker_headers()
    if token:
        headers["Authorization"] = "Bearer " + token
    session = await _http_session()
    try:
        async with session.get(
            dev["base_url"] + "/api/instances",
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=_PROBE_TIMEOUT * 2),
        ) as resp:
            if resp.status == 401:
                return False, "invalid token"
            if resp.status == 403:
                return False, "remote control is off on that computer"
            if resp.status != 200:
                return False, "computer answered HTTP %d" % resp.status
            data = await resp.json(content_type=None)
    except Exception as err:  # noqa: BLE001
        return False, plain_error(err)
    if token:
        set_token(device, token)
    if isinstance(data, list):
        dev.update(
            instances=data, instances_ok=True, error="", instances_at=time.time()
        )
    return True, ""


# --------------------------------------------------------------------------- #
# The transparent proxy
# --------------------------------------------------------------------------- #
_INSTANCES_PREFIX = "/api/instances/"

# WebSocket close codes used when proxying fails (RFC 6455 §7.4.1): 1011 for an
# unexpected/internal condition (target unreachable, relay handshake failed),
# 1000 for a normal close once the peer stream ends.
_WS_CLOSE_INTERNAL_ERROR = 1011
_WS_CLOSE_NORMAL = 1000


def _split_proxy_path(path: str) -> Optional[Tuple[str, str]]:
    """``(device, rewritten_path)`` when ``path`` targets a namespaced title."""
    if not path.startswith(_INSTANCES_PREFIX):
        return None
    rest = path[len(_INSTANCES_PREFIX) :]
    seg, slash, tail = rest.partition("/")
    if NS not in seg:
        return None
    device, _, bare = seg.partition(NS)
    return device, _INSTANCES_PREFIX + quote(bare, safe="") + (
        slash + tail if slash else ""
    )


_ENCODED_DOT_OR_SLASH = re.compile(r"%(2e|2f|5c)", re.IGNORECASE)


def _unsafe_tail(tail: str) -> bool:
    """Whether a forwarded path tail could climb out of the route it names:
    a ``.``/``..`` segment (the HTTP client collapses them, so
    ``<title>/../../fleet/rekey`` would land on ``/api/fleet/rekey``), a
    backslash, or a dot/slash still percent-encoded after the server decoded
    the path once (double encoding — never legitimate here)."""
    if "\\" in tail or _ENCODED_DOT_OR_SLASH.search(tail):
        return True
    return any(seg in (".", "..") for seg in tail.split("/"))


def _unsafe_proxy_path(path: str) -> bool:
    """:func:`_unsafe_tail` for a namespaced-session or ``fwd/`` path (the
    title itself may not be ``.``/``..`` either)."""
    if path.startswith(_INSTANCES_PREFIX):
        seg, _, tail = path[len(_INSTANCES_PREFIX) :].partition("/")
        bare = seg.partition(NS)[2]
        return bare in (".", "..") or _unsafe_tail(tail)
    hit = _split_fwd_path(path)
    return bool(hit) and _unsafe_tail(hit[1])


_DEVICES_PREFIX = "/api/devices/"
_FWD_SEG = "fwd/"

# What ``/api/devices/<device>/fwd/…`` may reach on the target: exactly what
# the New Session dialog asks while it is aimed at another device, plus the
# phone's Recently closed sheet (list every device's closed sessions, and
# reopen one where it was closed — a closed session has no live namespaced
# title to ride). Per-session routes don't need it (they ride the namespaced
# title); settings writes, token rotation, restarts, forgetting a closed
# session … are deliberately not here.
_FWD_ALLOWED = frozenset(
    {
        ("GET", "/api/recently-closed"),
        ("GET", "/api/config"),
        ("GET", "/api/settings"),
        ("GET", "/api/templates"),
        ("GET", "/api/providers"),
        ("GET", "/api/providers/manage"),
        ("GET", "/api/repos/suggest"),
        ("GET", "/api/repos/search"),
        ("GET", "/api/repos/check"),
        ("GET", "/api/repos/branches"),
        ("GET", "/api/browse"),
        ("POST", "/api/mkdir"),
        ("POST", "/api/session-plan"),
        # The dialog's pre-selected place (core.repo_guess): read-only.
        ("POST", "/api/repo-guess"),
        ("POST", "/api/instances"),
        # Shared files across your devices (core.hub_remote): the list THIS
        # device offers your other devices — read-only, its own store only.
        ("GET", "/api/hub/offer"),
    }
)


# Allowed fwd routes with one id segment: ``(method, prefix, suffix)``, the id
# being everything between — a single segment (:data:`_FWD_ID`), never a
# path. The Recently closed reopen (``…/forget`` and the rest stay off), and
# one offered shared file's bytes and thumbnail.
_FWD_ALLOWED_ONE_ID = (
    ("POST", "/api/recently-closed/", "/reopen"),
    # One offered shared file's bytes (a range of them) and its thumbnail —
    # GET only, by id; never a path, never a write (core.hub_remote).
    ("GET", "/api/hub/offer/", "/raw"),
    ("GET", "/api/hub/offer/", "/thumb"),
)
# The gauges for another of your devices (core.remote "Gauges"): when the
# person focuses one of its sessions, the sidebar's Memory and Usage rows read
# THAT device's numbers — what the target answers about itself. GET only,
# read-only, no ids. Kept apart from the New Session/Recently closed set
# above. A relayed ``/api/memory`` (and its history) answers without other
# processes' command lines (routes.memory), which can carry secrets.
_FWD_ALLOWED_GAUGES = frozenset(
    {
        ("GET", "/api/usage"),
        ("GET", "/api/memory"),
        ("GET", "/api/memory/history"),
        ("GET", "/api/system/memory"),
    }
)


# One segment of printable text: no slash or backslash, no ``%`` (the path
# arrives decoded, so a ``%`` left in it was double-encoded), no ``?``/``#``,
# no control characters. A closed-session id is ``<title>-<ms>``.
_FWD_ID = re.compile(r"[^/\\%?#\x00-\x1f\x7f]{1,256}")


def _fwd_target(method: str, path: str) -> Optional[str]:
    """The path to send the target for an allowed ``fwd/`` request, else None:
    an exact :data:`_FWD_ALLOWED` pair as is, or a :data:`_FWD_ALLOWED_ONE_ID`
    route whose id is one safe segment — re-quoted, like a namespaced title."""
    if (method, path) in _FWD_ALLOWED or (method, path) in _FWD_ALLOWED_GAUGES:
        return path
    for m, prefix, suffix in _FWD_ALLOWED_ONE_ID:
        if method != m or len(path) <= len(prefix) + len(suffix):
            continue
        if not (path.startswith(prefix) and path.endswith(suffix)):
            continue
        ident = path[len(prefix) : len(path) - len(suffix)]
        if not _FWD_ID.fullmatch(ident) or not ident.strip(". "):
            continue
        return prefix + quote(ident, safe="") + suffix
    return None


def _split_fwd_path(path: str) -> Optional[Tuple[str, str]]:
    """``(device, target_path)`` for ``/api/devices/<device>/fwd/api/…``."""
    if not path.startswith(_DEVICES_PREFIX):
        return None
    device, slash, rest = path[len(_DEVICES_PREFIX) :].partition("/")
    if not device or not slash or not rest.startswith(_FWD_SEG):
        return None
    return device, rest[len(_FWD_SEG) - 1 :]


def _is_flock_toggle(scope, target_path: str) -> bool:
    """Whether a namespaced-session request is ``POST …/<title>/flock``
    (routes.flock), ``POST …/<title>/route/<verb>`` (routes.flights) or
    ``POST …/<title>/rename`` (core.rename) — the per-session writes whose
    answer waits for the device's rows to be re-read."""
    if scope.get("type") != "http" or scope.get("method") != "POST":
        return False
    if not target_path.startswith(_INSTANCES_PREFIX):
        return False
    seg, slash, tail = target_path[len(_INSTANCES_PREFIX) :].partition("/")
    # …/flock, and a route moved on from here (…/route/<verb>,
    # core.session_route): the card must read the device's new state at
    # once, not a mirror poll later.
    # A rename there: the next listing here must already carry the new
    # title, or the row would come back under its old name for a poll.
    return (
        bool(seg)
        and bool(slash)
        and (tail in _REFRESH_TAILS or tail.startswith("route/"))
    )


def _has_remote_header(scope) -> bool:
    return any(
        k == REMOTE_HEADER.lower().encode() for k, _ in scope.get("headers") or []
    )


#: Per-session writes whose row must not come back old: a session just woken
#: that still reads asleep here drops its terminal and asks to be woken again.
_REFRESH_TAILS = frozenset(
    ("flock", "rename", "wake", "sleep", "restart", "pause", "resume")
)


def from_remote(request) -> bool:
    """True when ``request`` was sent by another MindFlock (not a browser)."""
    try:
        return REMOTE_HEADER in request.headers
    except Exception:  # noqa: BLE001
        return False


def _refresh_before_done(send, dev: dict):
    """Wrap ``send`` so a successful create re-reads ``dev``'s sessions BEFORE
    the response finishes: the browser's next ``GET /api/instances`` then
    already lists the new session, instead of waiting out the mirror poll."""
    status = {"code": 0}

    async def wrapped(msg) -> None:
        if msg.get("type") == "http.response.start":
            status["code"] = msg.get("status", 0)
        elif (
            msg.get("type") == "http.response.body"
            and not msg.get("more_body")
            and 200 <= status["code"] < 300  # a create answers 202
        ):
            try:
                await _fetch_instances(dev)
            except Exception:  # noqa: BLE001 — the poll will catch up
                pass
        await send(msg)

    return wrapped


async def may_lend_credential(scope) -> bool:
    """Whether a proxied request may carry THIS device's credential for the
    target (the fleet key, or the token pasted for it): when this device's
    own gate is on (the caller already proved itself to get here), or the
    caller is :func:`~backend.web.core.auth.privileged` — this machine, a
    credential holder such as the phone with the fleet-key cookie, a trusted
    Tailscale account. Otherwise — an anonymous caller of a gate-off device —
    the request goes out bare, and the target's own gate decides: holding
    the fleet key must not let this device launder a stranger into a gated
    one. Never raises (fails closed)."""
    try:
        from backend.web.core import auth as _auth

        if _auth.auth_enabled():
            return True
        return bool(await _auth.privileged(scope))
    except Exception:  # noqa: BLE001
        return False


def _note_fwd_create(dev: dict, body: bytes) -> None:
    """A forwarded create that names its origin session (``origin:
    {session, by: "agent"}``, a live session HERE): remember that this
    session started it there, so that device's reports about it are
    accepted back (core.remote_origin). Never raises."""
    try:
        data = json.loads(body.decode("utf-8")) if body else {}
        origin = data.get("origin") if isinstance(data, dict) else None
        title = str(data.get("title") or "") if isinstance(data, dict) else ""
        if not isinstance(origin, dict) or origin.get("by", "agent") != "agent":
            return
        session = str(origin.get("session") or "")
        from backend.web import server as _server

        if title and session and session in _server.ENGINE.instances:
            from backend.web.core import remote_origin as _remote_origin

            _remote_origin.note_started(str(dev.get("key") or ""), title, session)
    except Exception:  # noqa: BLE001 — bookkeeping, never the create
        pass


def _device_by_name(name: str) -> Optional[dict]:
    """The LIVE state of the device a forwarded path names: its key, else
    the one device its host or tailnet name means (:func:`match_devices`) —
    ``/api/devices/ML-Rig-2023/fwd/…`` reaches ``ml-rig-2023-1``."""
    dev = _DEVICES.get(name)
    if dev is not None:
        return dev
    hit = find_device(name)
    return _DEVICES.get(str(hit.get("key") or "")) if hit else None


#: Paths a person's open MindFlock window polls (the rail's list, the event
#: stream): one of them from THIS machine says the person sits at it.
_SEAT_PATHS = frozenset({"/api/instances", "/api/events"})
_MOBILE_UA = ("iphone", "ipad", "android", "mobile")


def _note_seat(scope, path: str) -> None:
    """Placement's "the device the person is sitting at" (core.placement_caps
    ``seat``): a request of this machine's own UI — from loopback, not
    another device's (no remote marker), not a phone's user agent. Never
    raises; costs a dict lookup for every other request."""
    if path not in _SEAT_PATHS:
        return
    try:
        client = scope.get("client") or ("", 0)
        if str(client[0]) not in ("127.0.0.1", "::1", "localhost"):
            return
        ua = ""
        for k, v in scope.get("headers") or []:
            if k == b"x-mindflock-remote":
                return
            if k == b"user-agent":
                ua = v.decode("latin-1").lower()
        if any(m in ua for m in _MOBILE_UA) or not ua:
            return
        from backend.web.core import placement_caps as _caps

        _caps.note_seat_request()
    except Exception:  # noqa: BLE001
        pass


class RemoteProxyMiddleware:
    """Forward ``/api/instances/<device>::<title>/…`` (HTTP + websocket) to the
    device that owns the session. Mounted INSIDE the auth gate, so the local
    token is checked first; the target's token is attached on the way out —
    only for a caller this device vouches for (:func:`may_lend_credential`)."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        _note_seat(scope, path)
        hit = _split_proxy_path(path)
        fwd = None if hit else _split_fwd_path(path)
        if hit is None and fwd is None:
            await self.app(scope, receive, send)
            return
        if _has_remote_header(scope):
            # One hop only: a device never relays another device's request.
            await self._reject(
                scope, receive, send, "remote requests are not relayed", 400
            )
            return
        if _unsafe_proxy_path(path):
            # The tail is forwarded verbatim: a dot segment would let a caller
            # of this device reach ANY route on the target (fleet roster, key
            # changes, settings sync) with this device's credential attached.
            await self._reject(scope, receive, send, "bad path", 400)
            return
        if fwd is not None:
            method = scope.get("method", "GET") if scope["type"] == "http" else "WS"
            target = _fwd_target(method, fwd[1])
            if target is None:
                await self._reject(
                    scope,
                    receive,
                    send,
                    "%s %s is not forwarded" % (method, fwd[1]),
                    404,
                )
                return
            hit = (fwd[0], target)
            # A create or a reopen: the session it makes is listed before the
            # answer lands.
            if method == "POST" and (
                target == "/api/instances" or target.endswith("/reopen")
            ):
                dev = _device_by_name(fwd[0])
                if dev is not None:
                    send = _refresh_before_done(send, dev)
                if target == "/api/instances":
                    scope = dict(scope, mf_fwd_create=True)
        elif _is_flock_toggle(scope, hit[1]):
            # Flock mode on another device's session: re-read that device's
            # rows before the answer lands, so the next listing already
            # carries the new ``flock`` flag (the mirror otherwise lags a
            # poll, and the control would snap back for a tick).
            dev = _device_by_name(hit[0])
            if dev is not None:
                send = _refresh_before_done(send, dev)
        device, target_path = hit
        dev = _device_by_name(device)
        if aiohttp is None or dev is None or not _connected(dev):
            await self._reject_not_connected(scope, receive, send, device)
            return
        qs = (scope.get("query_string") or b"").decode("latin-1")
        url = dev["base_url"] + target_path + (("?" + qs) if qs else "")
        lend = await may_lend_credential(scope)
        if scope["type"] == "http":
            # The person's words to a session there, or a New window's
            # prompt: a path to a file HERE is carried there first
            # (core.paste_paths) — the one place that decides, every door.
            from backend.web.core import paste_paths as _paste_paths

            paste = _paste_paths.proxied_fields(scope, target_path, fwd is not None)
            if paste:
                got = await _paste_paths.proxy_door(scope, receive, send, dev, paste)
                if got is None:
                    return  # refused: answered, nothing forwarded
                receive, send = got
            await self._proxy_http(
                scope,
                receive,
                send,
                dev,
                url,
                timeout=_SLOW_FWD_TIMEOUT.get(
                    (scope.get("method", "GET"), target_path), _HTTP_TIMEOUT
                ),
                lend=lend,
            )
        else:
            await self._proxy_ws(receive, send, dev, url, lend=lend)

    async def _reject_not_connected(self, scope, receive, send, device: str) -> None:
        """Tell the caller the target device isn't reachable/paired."""
        await self._reject(
            scope, receive, send, "computer '%s' is not connected" % device, 502
        )

    async def _reject(self, scope, receive, send, message: str, status: int) -> None:
        """A JSON error for HTTP, or the accept-then-close handshake for a
        websocket (a WS client can't read a close code without the connect
        frame arriving first)."""
        if scope["type"] == "http":
            await JSONResponse({"error": message}, status_code=status)(
                scope, receive, send
            )
        else:
            try:
                await receive()  # websocket.connect
                await send(
                    {"type": "websocket.close", "code": _WS_CLOSE_INTERNAL_ERROR}
                )
            except Exception:  # noqa: BLE001
                pass

    async def _proxy_http(
        self,
        scope,
        receive,
        send,
        dev: dict,
        url: str,
        timeout: float = _HTTP_TIMEOUT,
        lend: bool = False,
    ) -> None:
        body = b""
        while True:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                return
            body += msg.get("body", b"")
            if not msg.get("more_body"):
                break
        headers = _headers_for(dev["key"], auth=lend)
        for k, v in scope.get("headers") or []:
            if k == b"content-type":
                headers["Content-Type"] = v.decode("latin-1")
        session = await _http_session()
        started = False
        try:
            async with session.request(
                scope["method"],
                url,
                data=body or None,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=timeout),
                # A device's 3xx is its answer, never somewhere this device
                # then goes (a hostile device could point it at any URL).
                allow_redirects=False,
            ) as resp:
                if scope.get("mf_fwd_create") and resp.status in (200, 201, 202):
                    _note_fwd_create(dev, body)
                ctype = resp.headers.get("Content-Type", "application/json")
                await send(
                    {
                        "type": "http.response.start",
                        "status": resp.status,
                        "headers": [(b"content-type", ctype.encode("latin-1"))],
                    }
                )
                started = True
                async for chunk in resp.content.iter_chunked(65536):
                    await send(
                        {"type": "http.response.body", "body": chunk, "more_body": True}
                    )
                await send(
                    {"type": "http.response.body", "body": b"", "more_body": False}
                )
        except Exception as err:  # noqa: BLE001
            if not started:
                # A timeout's str() is empty, which used to read as the
                # meaningless "device 'x' unreachable: ".
                why = str(err) or (
                    "no answer within %ds" % int(timeout)
                    if isinstance(err, asyncio.TimeoutError)
                    else type(err).__name__
                )
                await JSONResponse(
                    {"error": "computer '%s' unreachable: %s" % (dev["key"], why)},
                    status_code=502,
                )(scope, receive, send)

    async def _proxy_ws(
        self, receive, send, dev: dict, url: str, lend: bool = False
    ) -> None:
        msg = await receive()
        if msg["type"] != "websocket.connect":
            return
        scheme = "wss" if url.startswith("https") else "ws"
        ws_url = scheme + url[url.index("://") :]
        session = await _http_session()
        try:
            async with session.ws_connect(
                ws_url,
                headers=_headers_for(dev["key"], auth=lend),
                heartbeat=30,
            ) as peer:
                await send({"type": "websocket.accept"})

                async def client_to_peer() -> None:
                    while True:
                        m = await receive()
                        if m["type"] == "websocket.disconnect":
                            await peer.close()
                            return
                        if m["type"] != "websocket.receive":
                            continue
                        if m.get("text") is not None:
                            await peer.send_str(m["text"])
                        elif m.get("bytes") is not None:
                            await peer.send_bytes(m["bytes"])

                async def peer_to_client() -> None:
                    async for pm in peer:
                        if pm.type == aiohttp.WSMsgType.TEXT:
                            await send({"type": "websocket.send", "text": pm.data})
                        elif pm.type == aiohttp.WSMsgType.BINARY:
                            await send({"type": "websocket.send", "bytes": pm.data})
                        else:
                            break
                    try:
                        await send(
                            {"type": "websocket.close", "code": _WS_CLOSE_NORMAL}
                        )
                    except Exception:  # noqa: BLE001 — client already gone
                        pass

                done, pending = await asyncio.wait(
                    {
                        asyncio.create_task(client_to_peer()),
                        asyncio.create_task(peer_to_client()),
                    },
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for t in pending:
                    t.cancel()
        except Exception:  # noqa: BLE001 — handshake with the device failed
            try:
                await send(
                    {"type": "websocket.close", "code": _WS_CLOSE_INTERNAL_ERROR}
                )
            except Exception:  # noqa: BLE001
                pass
