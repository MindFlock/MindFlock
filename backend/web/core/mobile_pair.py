"""Phone pairing for 1.0: the pair call, the identity check, https for the phone.

What a phone (the MindFlock iPhone app, or a browser) needs from this
computer beyond the paired-phone store in :mod:`backend.web.core.mobile_access`
(SPEC §11.1, ``notes/iphone-spikes.md``):

* **The pairing link** (:func:`pair_link`): the QR on Settings › Your phone
  holds ``https://<host>/pair#<ticket>.<fingerprint>``, or
  ``https://<host>/pair#<ticket>.<fingerprint>.<push secret>``. The ticket is
  the store's one-time ticket (one phone, once, ten minutes) and rides in the
  fragment, so no server log, proxy or ``Referer`` ever carries it. The
  fingerprint is this computer's peer identity (``backend/peer/identity.py``,
  ``sha256(ed25519 pub)[:16]`` in hex), so the app can check it reached the
  computer whose screen it scanned. The push secret (64 lowercase hex, 32
  random bytes made with the ticket and kept with it in memory only,
  :func:`backend.web.core.mobile_access.push_secret_for`) lets the app and
  this computer check each other's push keys (``relay/CONTRACT.md`` §2.6).
  It is added only when the person at this computer itself asked for the QR
  (:func:`at_this_computer`), the link is https on this computer's own
  tailnet name (:func:`own_https_url`, never the shared link or plain http)
  and the fingerprint is there; otherwise the link has two parts (one with
  no identity), as before. On doubt: no secret.
* **``GET /pair``** (:func:`pair_page`): what the Camera app opens. A small
  page with no secret of its own: **Open in the MindFlock app** hands the
  whole fragment to the app (``mindflock://pair?origin=…#<ticket>.<fp>[.<push
  secret>]``), **Use the web page instead** spends the ticket for this
  browser, sends only the ticket and clears the app link. Nothing is spent
  until one of them is chosen.
* **``POST /api/mobile/pair``** (:func:`pair`): ``{ticket, name, mode}``. The
  app (``mode: "app"``, the default) gets ``{phone_id, credential, cookie,
  computer, addresses, identity}`` in the body and keeps the credential in
  its Keychain; a browser (``mode: "cookie"``) gets it only as an
  ``HttpOnly`` cookie, never in the body. ``Cache-Control: no-store``.
  The app's push fields (``phone_uid``, ``push_public_key``,
  ``push_key_proof``, ``push_contract``) go through relay/CONTRACT.md
  §2.7's table (:func:`backend.web.core.push_e2e.computer_pair`) after the
  ticket is spent and before any credential exists: a proof that does not
  match the QR is 403 ``{"error": "pair_refused"}`` and makes nothing; row
  9's keys go to :mod:`backend.web.core.push_pairs`, replacing a pairing
  with the same checked ``phone_uid``.
* **``POST /api/mobile/push/registered``, ``/push/none``**: a paired
  phone's own word about push (§4.1, §2.7), for itself only.
* **``GET /api/mobile/hello?nonce=…``** (:func:`hello`): the identity
  challenge. The identity key signs ``"mfphone-hello-v2\\n" + host + "\\n" +
  nonce + "\\n" + N`` and each of the N https origins with its length
  (:func:`hello_message`), so before the app sends its credential to a new
  address it can check the signature against the fingerprint it stored at
  pairing. An empty https list: the app sends the credential nowhere.
* **The phone's TLS key** (:func:`tls_key`): iOS's TLS client does not
  offer Ed25519 (spike 3), so a pinned connection needs a second key, P-256,
  kept beside the identity (``identity/phone-p256.key``, 0600). The identity
  vouches for it: it signs ``"mfphone-tlskey-v1\\n" + <X9.63 public key>``,
  and the pair answer and the hello carry the key, its SHA-256 and that
  signature. Nothing serves TLS with it yet (the no-Tailscale path is the
  release after 1.0); the app can store the pin now.
* **What a phone's sign-in reaches** is :mod:`backend.web.core.phone_gate`'s:
  an answer-only phone only its allow-list, no phone a credential that would
  outlive its sign-out.
* **HTTPS for the phone** (:func:`phone_https_on`): *Make reachable* also
  runs ``tailscale serve --https=443`` for this port, which gives the phone a
  normal certificate on the ``ts.net`` name: the only way the app needs no
  transport exception (spike 1). Only with the sign-in gate on, never over
  another ``tailscale serve`` setup on port 443, never under the test suite.
* **On by default for new installs** (:func:`decide_default`): once, at the
  first start of this version. A computer that was used before (an access
  token exists, or a phone was paired) keeps its setting and Settings ›
  Your phone offers the switch in one line (``offer`` in
  ``GET /api/mobile/pairing``).

Every signature uses a context string of its own (``mfphone-…``), disjoint
from the peer link's ``mfpeer-…`` transcripts and from TLS 1.3's
CertificateVerify input, so a phone-facing signature can never be replayed
as a peer-link one. No credential is logged anywhere here.
"""

from __future__ import annotations

import base64
import collections
import contextlib
import hashlib
import html
import json
import os
import re
import secrets
import subprocess
import threading
import time
from typing import Optional
from urllib.parse import quote, urlsplit, urlunsplit

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from backend.web.core import auth as _auth
from backend.web.core import mobile_access as _ma
from backend.web.core import push_e2e as _push_e2e
from backend.web.core import push_pairs as _push_pairs

#: Context strings of the two things the identity key signs for phones.
HELLO_CONTEXT = b"mfphone-hello-v2\n"
TLS_KEY_CONTEXT = b"mfphone-tlskey-v1\n"
#: The phone TLS key's file, in the peer identity directory.
PHONE_KEY_NAME = "phone-p256.key"
#: A hello nonce: what the app sends, URL-safe, 16 to 128 characters.
_NONCE_RE = re.compile(r"[A-Za-z0-9_-]{16,128}")
#: A ticket as the store mints them (``secrets.token_urlsafe``).
_TICKET_RE = re.compile(r"[A-Za-z0-9_-]{16,128}")
#: Largest pair-call body read.
MAX_PAIR_BODY = 4096
#: What the app's link scheme is called.
APP_SCHEME = "mindflock"

#: What a spent or expired code answers (410), in the app and on the page.
SPENT_LINE = (
    "This code was already used, or it expired. On your computer, open "
    "Settings, then Your phone, and scan the new code."
)
_LOCK = threading.Lock()


def _under_pytest() -> bool:
    from backend.web.core import restart as _restart

    return _restart._under_pytest()


# --------------------------------------------------------------------------- #
# The identity, and the P-256 key it vouches for
# --------------------------------------------------------------------------- #
_IDENT_CACHE: dict = {"dir": None, "ident": None, "tls": None}


def _identity_dir(create: bool = True) -> str:
    from backend.peer import paths as _paths

    if create:
        _paths.ensure_dir(_paths.peer_root())
    return _paths.identity_dir()


def _identity(create: bool = False):
    """This computer's peer identity. Cached per identity directory.

    ``create`` makes it (and the phone TLS key) when missing, as peer links
    and *Reach my devices from anywhere* do; only the owner's own actions
    pass it (minting a pairing code, the boot with pairing on): an anonymous
    request (the hello, the pair call) never creates a key. Raises
    :class:`backend.peer.identity.IdentityError` when the key is missing
    (without ``create``) or exists but can't be used (never replaced
    silently)."""
    from backend.peer import identity as _id

    directory = _identity_dir(create)
    with _LOCK:
        if _IDENT_CACHE["dir"] == directory and _IDENT_CACHE["ident"] is not None:
            return _IDENT_CACHE["ident"]
        if not create and not (
            os.path.exists(os.path.join(directory, _id.KEY_NAME))
            and os.path.exists(os.path.join(directory, PHONE_KEY_NAME))
        ):
            raise _id.IdentityError("no identity yet: make a pairing code first")
        ident = _id.load_or_create(directory)
        _IDENT_CACHE.update(dir=directory, ident=ident, tls=None)
    if create:
        _load_or_create_p256(directory)
    return ident


def ensure_keys() -> bool:
    """Make the identity and the phone TLS key if they are missing (the
    owner minted a pairing code, or the server booted with pairing on).
    False when they can't be made or used. Never raises."""
    try:
        _identity(create=True)
        tls_key()
        return True
    except Exception:  # noqa: BLE001
        return False


def _load_or_create_p256(directory: str, create: bool = True):
    """The phone TLS key (P-256, PKCS8 PEM, 0600) in ``directory``, made on
    first use without clobbering a key another process wrote first. Reuses
    the identity module's private-file rules (owner, mode, no symlinks)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    from backend.peer import identity as _id

    path = os.path.join(directory, PHONE_KEY_NAME)
    data = _id._read_private_file(path)
    if data is None and not create:
        raise _id.IdentityError("no phone TLS key yet")
    if data is None:
        sk = ec.generate_private_key(ec.SECP256R1())
        pem = sk.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        tmp = _id._write_new(path, pem, 0o600)
        try:
            os.link(tmp, path)
        except FileExistsError:
            pass
        finally:
            os.unlink(tmp)
        data = _id._read_private_file(path)
        if data is None:
            raise _id.IdentityError("phone TLS key vanished while being created")
    try:
        sk = serialization.load_pem_private_key(data, password=None)
    except Exception:
        raise _id.IdentityError(
            "phone TLS key %s is unreadable; delete it to make a new one "
            "(paired phones then need pairing again for the pinned path)" % path
        ) from None
    if not isinstance(sk, ec.EllipticCurvePrivateKey) or not isinstance(
        sk.curve, ec.SECP256R1
    ):
        raise _id.IdentityError("phone TLS key is not a P-256 key")
    return sk


def _b64(data: bytes) -> str:
    return base64.b64encode(bytes(data)).decode("ascii")


def tls_key() -> dict:
    """The phone TLS key, vouched for by the identity: ``{alg: "p256", x963,
    sha256, spki_sha256, vouch}``. ``x963`` is the uncompressed public point
    (65 bytes, base64 — what iOS's ``SecKeyCopyExternalRepresentation`` and
    CryptoKit's ``x963Representation`` give), ``sha256`` its SHA-256 in hex,
    ``spki_sha256`` the SHA-256 of its SubjectPublicKeyInfo (base64, the
    usual pin form), ``vouch`` the identity's Ed25519 signature over
    ``TLS_KEY_CONTEXT + x963`` (base64). Raises like :func:`_identity`."""
    from cryptography.hazmat.primitives import serialization

    ident = _identity()
    with _LOCK:
        cached = _IDENT_CACHE.get("tls")
        if cached is not None:
            return dict(cached)
    sk = _load_or_create_p256(_identity_dir(create=False), create=False)
    pub = sk.public_key()
    x963 = pub.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    spki = pub.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    doc = {
        "alg": "p256",
        "x963": _b64(x963),
        "sha256": hashlib.sha256(x963).hexdigest(),
        "spki_sha256": _b64(hashlib.sha256(spki).digest()),
        "vouch": _b64(ident.sign(TLS_KEY_CONTEXT + x963)),
    }
    with _LOCK:
        _IDENT_CACHE["tls"] = dict(doc)
    return doc


def identity_doc() -> Optional[dict]:
    """``{alg: "ed25519", pub, fingerprint, tls_key}`` — what the pair answer
    and the hello say about who this computer is — or None when the identity
    can't be loaded (the QR then carries no fingerprint either). Never
    raises."""
    try:
        ident = _identity()
        return {
            "alg": "ed25519",
            "pub": _b64(ident.pub),
            "fingerprint": ident.fingerprint().hex(),
            "tls_key": tls_key(),
        }
    except Exception:  # noqa: BLE001 — pairing still works, unpinned
        return None


def fingerprint_hex() -> str:
    """The identity fingerprint the QR carries, or ``""``. Called when the
    owner mints a pairing code, so it makes the keys if they are missing.
    Never raises."""
    try:
        ensure_keys()
        return _identity().fingerprint().hex()
    except Exception:  # noqa: BLE001
        return ""


def hello_message(host: str, nonce: str, https: tuple = ()) -> bytes:
    """The bytes the identity signs for a hello (also what the app rebuilds
    to verify it)::

        "mfphone-hello-v2\n" + host + "\n" + nonce + "\n" + str(len(https))
        then, for each https origin: "\n" + str(len(origin bytes)) + ":" + origin

    The context names the version, so no v2 signature is ever a v1 one; the
    count and the length prefixes make the origin list unambiguous (dropping,
    adding or splitting an origin changes the bytes). Signing the origins lets
    the app tell a plain-http path from the https one even through a relay
    that forwards the hello to the real computer."""
    out = HELLO_CONTEXT + host.encode("utf-8") + b"\n" + nonce.encode("ascii")
    out += b"\n" + str(len(https)).encode("ascii")
    for origin in https:
        raw = str(origin).encode("utf-8")
        out += b"\n" + str(len(raw)).encode("ascii") + b":" + raw
    return out


# --------------------------------------------------------------------------- #
# The pairing link
# --------------------------------------------------------------------------- #
def own_https_url(url: str) -> bool:
    """Whether ``url`` is https on this computer's own tailnet name, served
    by this MindFlock: its origin is one of :func:`addresses`' https origins
    (port 443 on this node's name proxies ``/`` to this server, the strict
    :func:`serves_https_root`). Never the shared link (another computer may
    answer it), a tunnel, another port or plain http. Blocking (it may run
    ``tailscale``, cached a few seconds). Never raises (no is the answer on
    doubt)."""
    try:
        parts = urlsplit(str(url or ""))
        host = (parts.hostname or "").rstrip(".").lower()
        if (
            parts.scheme != "https"
            or not host
            or parts.username is not None
            or parts.password is not None
            or parts.port not in (None, HTTPS_PORT)
        ):
            return False
        shared = _ma._shared_link.advertised_url()
        if shared and (urlsplit(shared).hostname or "").rstrip(".").lower() == host:
            return False
        https, _plain = addresses()
        return ("https://%s" % host) in {str(o).rstrip("/").lower() for o in https}
    except Exception:  # noqa: BLE001
        return False


def pair_link(url: str, ticket: str, push_secret: Optional[bytes] = None) -> str:
    """``url`` (a phone URL, ``…/m``) as the pairing link for ``ticket``:
    ``<scheme>://<host>/pair#<ticket>.<fingerprint>`` (no ``.<fingerprint>``
    when the identity can't be loaded). The ticket never goes in the query.

    ``push_secret`` (the ticket's 32 bytes, given only when the person at
    this computer asked, :func:`at_this_computer`) is added as a third part,
    64 lowercase hex, only when the fingerprint is there and ``url`` is https
    on this computer's own name (:func:`own_https_url`); otherwise it is
    left out and the link is as it was."""
    parts = urlsplit(url)
    path = parts.path
    if path.endswith("/m"):
        path = path[:-2]
    path = path.rstrip("/") + "/pair"
    fp = fingerprint_hex()
    frag = quote(str(ticket), safe="") + ("." + fp if fp else "")
    if (
        fp
        and isinstance(push_secret, bytes)
        and len(push_secret) == 32
        and own_https_url(url)
    ):
        frag += "." + push_secret.hex()
    return urlunsplit((parts.scheme, parts.netloc, path, "", frag))


#: Headers that mean something stands between the person and this server:
#: ``tailscale serve`` (the phone's https, a shared link's Tailscale Service:
#: ``X-Forwarded-*``, ``Tailscale-User-*``), a reverse proxy or CDN, another
#: MindFlock relaying. Any one of them, and the request is not the person at
#: this computer for :func:`at_this_computer`.
_NOT_DIRECT_HEADERS = frozenset(
    (
        b"x-forwarded-for",
        b"x-forwarded-host",
        b"x-forwarded-proto",
        b"x-forwarded-port",
        b"x-forwarded-server",
        b"x-forwarded-prefix",
        b"forwarded",
        b"x-real-ip",
        b"via",
        b"x-mindflock-remote",
        b"cf-connecting-ip",
        b"true-client-ip",
        b"x-client-ip",
        b"x-original-forwarded-for",
    )
)


def at_this_computer(scope) -> bool:
    """Whether a request is the person at this computer itself, asking from a
    browser here with nothing in between: what a pairing link needs before it
    may carry the push secret. All must hold:

    * a browser's own fetch with no bearer and not relayed
      (``server._phone_link_person``: no ``Authorization``, no
      ``X-MindFlock-Remote``, ``Sec-Fetch-Site: same-origin|none``);
    * straight from this machine (``auth._from_this_machine``: a loopback
      transport peer, a ``Host`` naming loopback, no forwarding header, not
      through the device tunnel), and the socket's peer and ASGI client are
      both loopback;
    * no header any proxy, ``tailscale serve`` (``Tailscale-*``), a shared
      link or another MindFlock adds (:data:`_NOT_DIRECT_HEADERS`);
    * an ``Origin``, when sent, naming loopback too.

    A cookie with this computer's own token is not enough (a phone or a
    browser elsewhere can hold it). Never raises (False on doubt)."""
    try:
        from backend.web import server as _server
        from backend.web.core import tailnet_trust as _tailnet_trust

        if scope.get("type") != "http":
            return False
        headers = scope.get("headers") or []
        for k, _v in headers:
            key = bytes(k).lower()
            if key in _NOT_DIRECT_HEADERS or key.startswith(b"tailscale-"):
                return False
        if not _server._phone_link_person(scope):
            return False
        if not _auth._from_this_machine(scope):
            return False
        for peer in (scope.get("mf_peer"), scope.get("client")):
            if not peer or not _tailnet_trust.is_loopback(str(peer[0])):
                return False
        origins = [v for k, v in headers if bytes(k).lower() == b"origin"]
        for v in origins:
            host = _auth._hostname(bytes(v).decode("latin-1"))
            if not _auth._loopback_host(host):
                return False
        return True
    except Exception:  # noqa: BLE001
        return False


def _computer_name() -> str:
    """This computer's name as a person reads it ("studio-laptop")."""
    try:
        from backend.web.core import remote as _remote

        host = str(_remote.self_identity().get("host") or "")
    except Exception:  # noqa: BLE001
        host = ""
    if not host:
        import socket

        host = socket.gethostname()
    return host.split(".")[0][:63] or "this computer"


#: What the pair and hello answers tell the app about where its credential
#: may go (the rule for the app, docs/web-api.md "Paired phones").
CREDENTIAL_RULE = (
    "Send the credential only to an origin in https (the tailscale serve name, "
    "whose certificate the phone checks) or over the pinned P-256 connection. "
    "Never send it over plain http, whatever the hello says: the hello proves "
    "who signed, not who you are talking to."
)


#: How long the address answer is reused (it shells out to ``tailscale``).
ADDRESSES_TTL_S = 5.0
_ADDR_CACHE: dict = {"at": None, "value": None}
#: Held while the answer is worked out: callers that arrive meanwhile wait
#: and take that answer (one ``tailscale`` run per interval, however many ask).
_ADDR_LOCK = threading.Lock()


def serves_https_root(name: str, port: int) -> bool:
    """Whether ``https://<name>`` (port 443 on this node's own name) is
    MindFlock: one root handler proxying to this server's port, read from
    ``tailscale serve status --json`` (:func:`https_owner` "ours"). Another
    app on 443, MindFlock on another port or path, or a shared link's
    Tailscale Service never count. The strict test, for the https origins a
    phone may send its credential to; the exposure warnings keep the broad
    one (``mobile_access._tailscale_serves_port``). Blocking."""
    return bool(name) and https_owner(_serve_status(), name, port) == "ours"


def _addresses_uncached() -> tuple:
    https: list = []
    plain: list = []
    try:
        srv = _ma._server()
        port = srv._server_port()
        name, ip = srv._tailscale_info()
        # https://<name> only when port 443 on this node's own name is
        # MindFlock's (serves_https_root).
        if name and serves_https_root(name, port):
            https.append("https://%s" % name)
        if not srv._local_only_mode():
            if name:
                plain.append("http://%s:%d" % (name, port))
            if ip:
                plain.append("http://%s:%d" % (ip, port))
    except Exception:  # noqa: BLE001
        pass
    return list(dict.fromkeys(https)), list(dict.fromkeys(plain))


def addresses() -> tuple:
    """``(https, plain_http)``: the origins a paired phone can reach THIS
    computer at. ``https`` is the ``tailscale serve`` name when its 443 entry
    is MindFlock's own (a certificate the phone checks); ``plain_http`` the
    tailnet name and address over http (only when the server listens beyond
    127.0.0.1), where the credential must not be sent. Never the shared link:
    another computer may answer it, and the credential is this computer's
    alone. Reused for :data:`ADDRESSES_TTL_S` (it runs ``tailscale``).
    Blocking. Never raises."""
    with _ADDR_LOCK:
        at, value = _ADDR_CACHE["at"], _ADDR_CACHE["value"]
        now = time.monotonic()
        if at is None or value is None or now - at >= ADDRESSES_TTL_S:
            value = _addresses_uncached()
            _ADDR_CACHE.update(at=time.monotonic(), value=value)
    return list(value[0]), list(value[1])


def _addresses_doc() -> dict:
    """The pair and hello answers' address fields: ``addresses`` (https
    origins only), ``plain_http`` (each marked ``credential: false``) and the
    rule in words."""
    https, plain = addresses()
    return {
        "addresses": https,
        "plain_http": [
            {"origin": o, "https": False, "credential": False} for o in plain
        ],
        "credential_rule": CREDENTIAL_RULE,
    }


# --------------------------------------------------------------------------- #
# The gate's helpers (called from core/auth.py)
# --------------------------------------------------------------------------- #
def public_route(scope) -> bool:
    """The pairing routes a phone reaches before it has a sign-in: ``GET
    /pair``, ``POST /api/mobile/pair``, ``GET /api/mobile/hello``. HTTP
    only, exact method and path, and only while phone pairing is on (off,
    they sit behind the gate like everything else)."""
    if scope.get("type") != "http":
        return False
    method = scope.get("method", "GET")
    path = scope.get("path", "")
    hit = (
        (path == "/pair" and method in ("GET", "HEAD"))
        or (path == "/api/mobile/pair" and method == "POST")
        or (path == "/api/mobile/hello" and method == "GET")
    )
    return hit and _auth.phone_pairing_on()


def signed_out_line(word: str) -> str:
    return "This %s was signed out" % (word or "phone")


def signed_out_response(headers: list, wants_html: bool):
    """The answer to a request that carries a signed-out phone's credential
    (a cookie or the bearer), or None. 401 with ``{error: "This iPhone was
    signed out", signed_out: true}`` (a page for a browser navigation), and
    the dead cookie is cleared. Never raises."""
    try:
        cookies = _auth._cookies_from(headers)
        bearer = _auth._bearer_from(headers)
        word = _ma.signed_out_word(list(cookies) + [bearer])
        if word is None:
            return None
        line = signed_out_line(word)
        if wants_html:
            resp = HTMLResponse(_signed_out_html(word), status_code=401)
        else:
            resp = JSONResponse({"error": line, "signed_out": True}, status_code=401)
        resp.headers["Cache-Control"] = "no-store"
        for c in cookies:
            if _ma.signed_out_word([c]) is not None:
                resp.delete_cookie(
                    _auth.cookie_name_for(c), path="/", httponly=True, samesite="lax"
                )
        return resp
    except Exception:  # noqa: BLE001 — the plain 401 still goes out
        return None


# --------------------------------------------------------------------------- #
# On by default for new installs
# --------------------------------------------------------------------------- #
#: What ``mindflock init`` (the install wizard) may write to settings.json
#: before the very first serve: a settings file holding only these is still
#: a new install.
_FIRST_RUN_SETTINGS = {"general": {"last_repo_path"}}


def _settings_used() -> bool:
    """Whether settings.json exists with anything in it beyond what the
    install wizard writes before the first serve. An unreadable one counts
    as used."""
    from backend.config.settings import settings_path

    path = settings_path()
    if not os.path.exists(path):
        return False
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
    except Exception:  # noqa: BLE001
        return True
    if not isinstance(doc, dict):
        return True
    for section, value in doc.items():
        allowed = _FIRST_RUN_SETTINGS.get(section)
        if allowed is None:
            if value in ({}, None):
                continue
            return True
        if not isinstance(value, dict) or set(value) - allowed:
            return True
    return False


def _state_exists() -> bool:
    from backend.config.config import GetConfigDir
    from backend.config.state import StateFileName

    return os.path.exists(os.path.join(GetConfigDir(), StateFileName))


def prior_use() -> bool:
    """Whether this MindFlock home was used before this version: an access
    token exists (the gate was on, so phones may hold links with it), a phone
    was ever paired, sessions were kept (state.json) or settings were saved
    (settings.json with more than the install wizard writes). Read only.
    Never raises (unknown reads as used, the side that changes nothing)."""
    try:
        if _auth._env_token():
            return True
        from backend.config.settings import load_settings_strict

        if (load_settings_strict().general.auth_token or "").strip():
            return True
        return _ma.store_exists() or _state_exists() or _settings_used()
    except Exception:  # noqa: BLE001
        return True


#: Captured when the module is imported by a real server, before anything
#: in this process could mint the access token (the start-up banner does).
_BOOT_PRIOR_USE: Optional[bool] = None if _under_pytest() else prior_use()


def decide_default(used_before: Optional[bool] = None) -> str:
    """Once per MindFlock home: turn "each phone signs in on its own" on for
    a new install (``"on"``), or keep an updating one's setting and offer the
    switch (``"kept"``). The choice is recorded in ``phones.json`` and never
    made again; a later switch by the person always wins. Returns the
    recorded choice (``""`` when it couldn't be made or saved)."""
    from backend.config import settings as _settings

    meta = _ma.pairing_meta()
    if meta.get("default") in ("on", "kept"):
        return str(meta["default"])
    used = prior_use() if used_before is None else bool(used_before)
    try:
        current = _settings.load_settings_strict().general.phone_pairing is True
        if current:
            choice = "on"
        elif used:
            choice = "kept"
        else:
            _settings.update_settings(general={"phone_pairing": True})
            choice = "on"
    except Exception:  # noqa: BLE001 — settings.json unreadable: decide later
        return ""
    if not _ma.set_pairing_meta(default=choice, decided_at=time.time()):
        return ""
    return choice


#: Shown next to the per-phone switches when trusted Tailscale logins are set.
TRUSTED_LOGINS_NOTE = (
    "Trusted logins are set: a phone on one of them is not limited by these "
    "switches. It gets in without its own sign-in, so signing it out or "
    "making it answer only does not hold it."
)


def pairing_extras() -> dict:
    """What ``GET /api/mobile/pairing`` adds: ``offer`` (an updating install
    whose switch is off: Settings › Your phone shows one line offering it),
    ``default`` (the recorded choice, ``""`` before it was made) and
    ``trusted_logins`` (Settings › Security's trusted Tailscale logins are
    set: a phone on one gets full access without its own credential, so
    sign-out and answer-only don't bind it; ``trusted_logins_note`` says so
    in words, ``""`` when none are set)."""
    try:
        choice = str(_ma.pairing_meta().get("default") or "")
        offer = choice == "kept" and not _auth.phone_pairing_on()
    except Exception:  # noqa: BLE001
        choice, offer = "", False
    try:
        from backend.web.core import tailnet_trust as _tt

        trusted = bool(_tt.trusted_logins())
    except Exception:  # noqa: BLE001
        trusted = False
    return {
        "offer": offer,
        "default": choice,
        "trusted_logins": trusted,
        "trusted_logins_note": TRUSTED_LOGINS_NOTE if trusted else "",
    }


# --------------------------------------------------------------------------- #
# HTTPS for the phone (part of Make reachable)
# --------------------------------------------------------------------------- #
HTTPS_PORT = 443
_HTTPS_TIMEOUT = 20
_HTTPS: dict = {"on": False, "url": "", "error": "", "kind": ""}
#: None = automatic: on in a real server, OFF under pytest (it changes the
#: machine's Tailscale serve settings). Tests replace :func:`_run` instead.
HTTPS_ENABLED: Optional[bool] = None


def _https_allowed() -> bool:
    if HTTPS_ENABLED is not None:
        return bool(HTTPS_ENABLED)
    return not _under_pytest()


def _run(args: list):
    """``(returncode, output)`` of a ``tailscale …`` command; ``(-1, why)``
    when it couldn't run. Never runs under the test suite."""
    from backend import tailscale_cli as _tailscale_cli

    if not _https_allowed():
        return -1, "tailscale is not run here"
    try:
        cp = _tailscale_cli.run(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=_HTTPS_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return -1, "timed out: %s" % " ".join(args)
    except OSError as err:
        return -1, str(err)
    return cp.returncode, cp.stdout.decode("utf-8", "replace").strip()


def _serve_status() -> Optional[dict]:
    """``tailscale serve status --json`` (None when it can't be read)."""
    rc, out = _run(["tailscale", "serve", "status", "--json"])
    if rc != 0:
        return None
    try:
        data = json.loads(out or "{}")
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _proxy_is(target: str, port: int) -> bool:
    t = str(target or "").strip().lower().rstrip("/")
    return t in (
        "http://127.0.0.1:%d" % port,
        "http://localhost:%d" % port,
        "127.0.0.1:%d" % port,
        "localhost:%d" % port,
    )


def https_owner(serve: Optional[dict], name: str, port: int) -> str:
    """Who holds ``https://<name>`` (port 443) in Tailscale's serve settings:
    ``"free"``, ``"ours"`` (proxies ``/`` to this server's port) or
    ``"other"`` (anything else, which is left alone). ``"unknown"`` when the
    settings couldn't be read."""
    if serve is None:
        return "unknown"
    web = serve.get("Web") or {}
    tcp = serve.get("TCP") or {}
    entry = web.get("%s:%d" % (name, HTTPS_PORT))
    if isinstance(entry, dict):
        handlers = entry.get("Handlers") or {}
        root = handlers.get("/") if isinstance(handlers, dict) else None
        if (
            isinstance(handlers, dict)
            and len(handlers) == 1
            and isinstance(root, dict)
            and _proxy_is(root.get("Proxy", ""), port)
        ):
            return "ours"
        return "other"
    if str(HTTPS_PORT) in tcp or any(
        k.endswith(":%d" % HTTPS_PORT) for k in web if isinstance(k, str)
    ):
        return "other"
    return "free"


def funnel_on(serve: Optional[dict], name: str) -> bool:
    """Whether Tailscale Funnel (the public internet) is allowed for
    ``<name>:443``. Unreadable settings count as on (refuse rather than risk
    making the server public)."""
    if serve is None:
        return True
    allow = serve.get("AllowFunnel") or {}
    if not isinstance(allow, dict):
        return True
    return bool(allow.get("%s:%d" % (name, HTTPS_PORT)))


def _explain(output: str):
    low = (output or "").lower()
    if "https" in low and ("certificate" in low or "not enabled" in low):
        return "certs", (
            "HTTPS certificates are off for your Tailscale network. Turn on "
            "HTTPS in the Tailscale admin console (the DNS page), then try "
            "again."
        )
    from backend.web.core import shared_link as _shared_link

    return _shared_link._explain(output)


def https_state() -> dict:
    """``{on, url, error, kind}``: whether ``tailscale serve`` gives this
    computer's phone page https, as far as this process knows."""
    with _LOCK:
        return dict(_HTTPS)


def _set_https(**fields) -> dict:
    with _LOCK:
        _HTTPS.update(on=False, url="", error="", kind="")
        _HTTPS.update(fields)
        return dict(_HTTPS)


def phone_https_on(port: int) -> dict:
    """Make ``https://<this computer's tailnet name>`` serve this server's
    port (``tailscale serve --bg --https=443 http://127.0.0.1:<port>``).
    Does nothing to a serve setup it didn't make: when something else holds
    port 443 on this name, it says so instead. Only while the sign-in gate is
    on. Blocking (call it off the event loop). Returns :func:`https_state`."""
    from backend import tailscale_cli as _tailscale_cli

    if not _auth.auth_enabled():
        return _set_https(
            kind="gate",
            error="Turn the sign-in gate on first: https makes this computer "
            "reachable on your Tailscale network.",
        )
    if _tailscale_cli.tailscale_bin() is None:
        return _set_https(kind="missing", error="Tailscale is not installed.")
    name, _ip = _ma._server()._tailscale_info()
    if not name:
        return _set_https(
            kind="name",
            error="Tailscale has no name for this computer. Turn on MagicDNS "
            "in the Tailscale admin console (the DNS page), then try again.",
        )
    serve = _serve_status()
    owner = https_owner(serve, name, port)
    if serve is not None and funnel_on(serve, name):
        return _set_https(
            kind="funnel",
            error="Tailscale Funnel is on for https://%s, which would put this "
            "computer on the public internet. MindFlock left it as it is: turn "
            "Funnel off for it (tailscale funnel status), then try again." % name,
        )
    if owner == "ours":
        # Already there: used, but recorded only if MindFlock recorded making
        # it before. An entry the person made by hand that happens to proxy
        # "/" to this port is never recorded, so it is never taken away.
        return _set_https(on=True, url="https://%s" % name)
    if owner == "other":
        return _set_https(
            kind="busy",
            error="Tailscale already serves something else at https://%s. "
            "MindFlock left it as it is; the phone uses http on your "
            "Tailscale network instead." % name,
        )
    if owner == "unknown":
        return _set_https(
            kind="other", error="Couldn't read Tailscale's serve settings."
        )
    rc, out = _run(
        [
            "tailscale",
            "serve",
            "--bg",
            "--yes",
            "--https=%d" % HTTPS_PORT,
            "http://127.0.0.1:%d" % port,
        ]
    )
    if rc != 0:
        kind, error = _explain(out)
        return _set_https(kind=kind, error=error)
    # Only an entry this call made is ever taken away again (phone_https_off).
    _ma.set_pairing_meta(**{HTTPS_CREATED_KEY: _created_mark(name, port)})
    return _set_https(on=True, url="https://%s" % name)


#: ``phones.json`` meta key: ``"<name>:<port>"`` of the serve entry MindFlock
#: made (absent: it made none, or took it away again).
HTTPS_CREATED_KEY = "https_created"


def _created_mark(name: str, port: int) -> str:
    return "%s:%d" % (name, int(port))


def https_created() -> str:
    """The serve entry MindFlock recorded making (``"<name>:<port>"``), or ``""``."""
    try:
        return str(_ma.pairing_meta().get(HTTPS_CREATED_KEY) or "")
    except Exception:  # noqa: BLE001
        return ""


def phone_https_off(port: int) -> dict:
    """Remove the https serve entry for this computer's name, only when
    MindFlock recorded making it (``phones.json`` meta, :func:`phone_https_on`)
    AND it is still that entry (one root handler proxying to this server's
    port). A hand-made entry that looks the same, or one changed since, is
    left as it is (and the record is dropped). Blocking. Returns
    :func:`https_state`."""
    created = https_created()
    if not created:
        return _set_https()
    name, _ip = _ma._server()._tailscale_info()
    if not name:
        return _set_https()
    serve = _serve_status()
    if serve is None:
        return _set_https()  # unreadable: try again another time
    if created != _created_mark(name, port) or https_owner(serve, name, port) != "ours":
        _ma.set_pairing_meta(**{HTTPS_CREATED_KEY: None})
        return _set_https()
    rc, out = _run(["tailscale", "serve", "--https=%d" % HTTPS_PORT, "off"])
    if rc != 0:
        kind, error = _explain(out)
        return _set_https(kind=kind, error=error)
    _ma.set_pairing_meta(**{HTTPS_CREATED_KEY: None})
    return _set_https()


#: How often the server retries taking away a recorded https entry while
#: tailscale mode or the gate is off (tailscaled may not be up at boot, or
#: the off call may have failed when the switch was turned).
RECONCILE_EVERY_S = 60.0


def reconcile_https() -> Optional[dict]:
    """At boot, and every :data:`RECONCILE_EVERY_S` after: when MindFlock
    recorded making the phone's https entry but tailscale mode or the sign-in
    gate is off now, take it away (:func:`phone_https_off`). None when there
    was nothing to do. Never under the test suite (``_run``'s guard). Never
    raises."""
    try:
        if not _https_allowed() or not https_created():
            return None
        if _auth.auth_enabled() and _ma._serve_mode_setting() == "tailscale":
            return None
        return phone_https_off(_ma._server()._server_port())
    except Exception:  # noqa: BLE001
        return None


def on_reachability_off(port: int) -> Optional[dict]:
    """The settings save calls this when tailscale mode is turned off, and the
    gate switch when the sign-in gate is turned off: the phone's https entry
    goes with it (only if MindFlock made it). None when it did not try."""
    if not _https_allowed():
        return None
    try:
        return phone_https_off(port)
    except Exception:  # noqa: BLE001 — never fail the settings save
        return None


def on_make_reachable(port: int) -> Optional[dict]:
    """The settings save calls this when *Make reachable* (or the tailscale
    mode switch) turns tailscale mode on: https for the phone comes with it,
    as long as the sign-in gate is on too. None when it did not try."""
    if not _https_allowed() or not _auth.auth_enabled():
        return None
    try:
        return phone_https_on(port)
    except Exception:  # noqa: BLE001 — never fail the settings save
        return None


# --------------------------------------------------------------------------- #
# Pages
# --------------------------------------------------------------------------- #
_PAGE_STYLE = """
:root{color-scheme:light dark;--bg:#111214;--fg:#e8e9ec;--muted:#a3a7b0;
--line:#2a2c31;--btn:#e8e9ec;--btn-fg:#111214}
@media (prefers-color-scheme:light){:root{--bg:#f4f4f5;--fg:#18191b;
--muted:#5c6068;--line:#d9dadd;--btn:#18191b;--btn-fg:#f4f4f5}}
body{font:16px/1.45 system-ui,-apple-system,sans-serif;background:var(--bg);
color:var(--fg);margin:0;display:flex;min-height:100vh;align-items:center;
justify-content:center}
main{max-width:26em;padding:24px;width:100%;box-sizing:border-box}
h1{font-size:20px;margin:0 0 16px}p{margin:0 0 12px;color:var(--muted)}
a.b,button.b{display:block;width:100%;box-sizing:border-box;text-align:center;
padding:14px 16px;border-radius:10px;font:inherit;font-weight:600;
text-decoration:none;margin:0 0 12px;cursor:pointer}
a.b{background:var(--btn);color:var(--btn-fg);border:0}
button.b{background:transparent;color:var(--fg);border:1px solid var(--line)}
[hidden]{display:none!important}
"""


def _page_headers(nonce: str) -> dict:
    return {
        "Content-Security-Policy": (
            "default-src 'none'; script-src 'nonce-%s'; style-src 'nonce-%s'; "
            "connect-src 'self'; base-uri 'none'; form-action 'none'; "
            "frame-ancestors 'none'" % (nonce, nonce)
        ),
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }


_PAIR_SCRIPT = """
(function(){
  var h = location.hash.replace(/^#/, "");
  // The code leaves the address bar (and history) at once.
  try { history.replaceState(null, "", location.pathname); } catch (e) {}
  // <ticket>[.<fingerprint: 32 hex>[.<push secret: 64 hex>]]
  var ok = /^[A-Za-z0-9_-]{16,128}(\\.[0-9a-f]{32}(\\.[0-9a-f]{64})?)?$/.test(h);
  var ticket = ok ? h.split(".")[0] : "";
  var $ = function(id){ return document.getElementById(id); };
  if (!ok) {
    h = "";
    $("choose").hidden = true; $("nocode").hidden = false; return;
  }
  // The whole fragment goes to the app and nowhere else.
  $("app").href = "%(scheme)s://pair?origin=" +
    encodeURIComponent(location.origin) + "#" + h;
  h = "";
  $("web").addEventListener("click", function(){
    // The web page needs only the ticket: the app link (and the push
    // secret in it) leaves the page.
    $("app").removeAttribute("href");
    $("app").hidden = true;
    $("web").disabled = true;
    fetch("/api/mobile/pair", {
      method: "POST", credentials: "same-origin", cache: "no-store",
      headers: {"content-type": "application/json"},
      body: JSON.stringify({ticket: ticket, mode: "cookie"})
    }).then(function(r){
      if (r.ok) { location.replace("/m"); return; }
      $("choose").hidden = true; $("spent").hidden = false;
    }).catch(function(){
      $("web").disabled = false; $("neterr").hidden = false;
    });
  });
})();
"""


def _pair_html(computer: str, nonce: str) -> str:
    name = html.escape(computer)
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,'
        'viewport-fit=cover"><meta name="referrer" content="no-referrer">'
        "<title>MindFlock: connect this phone</title>"
        '<style nonce="%(n)s">%(style)s</style></head><body><main>'
        "<h1>Connect this phone to %(name)s</h1>"
        '<div id="choose">'
        '<a class="b" id="app" href="#">Open in the MindFlock app</a>'
        '<button class="b" id="web" type="button">Use the web page '
        "instead</button>"
        '<p id="neterr" hidden>Couldn\'t reach %(name)s. Check this phone is '
        "on the same network or on Tailscale, then try again.</p>"
        "</div>"
        '<div id="spent" hidden><p>%(spent)s</p></div>'
        '<div id="nocode" hidden><p>This page needs the code from your '
        "computer. On your computer, open Settings, then Your phone, and scan "
        "the code there.</p></div>"
        '<script nonce="%(n)s">%(script)s</script>'
        "</main></body></html>\n"
    ) % {
        "n": nonce,
        "style": _PAGE_STYLE,
        "name": name,
        "spent": html.escape(SPENT_LINE),
        "script": _PAIR_SCRIPT % {"scheme": APP_SCHEME},
    }


def _signed_out_html(word: str) -> str:
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>MindFlock: signed out</title><style>%(style)s</style></head>"
        "<body><main><h1>%(line)s</h1><p>It was signed out on your computer. "
        "To use it again, open Settings on your computer, then Your phone, and "
        "scan the code there.</p></main></body></html>\n"
    ) % {"style": _PAGE_STYLE, "line": html.escape(signed_out_line(word))}


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
def boot_https() -> Optional[dict]:
    """At start-up: with the sign-in gate on and tailscale mode on, give the
    phone https (:func:`phone_https_on`). *Make reachable* saves both
    switches, but the gate only takes effect when the server restarts, so
    the save itself could not (``on_make_reachable`` needs the gate on in
    this process); this is where it happens. Otherwise take away an entry
    MindFlock made (:func:`reconcile_https`). Never under the test suite.
    Never raises."""
    try:
        if not _https_allowed():
            return None
        if _auth.auth_enabled() and _ma._serve_mode_setting() == "tailscale":
            return phone_https_on(_ma._server()._server_port())
        return reconcile_https()
    except Exception:  # noqa: BLE001
        return None


def _boot() -> None:
    """Make the one-time "on by default" choice, then, with pairing on, the
    identity and phone TLS keys (so no anonymous request ever creates them),
    then the phone's https: turned on when the gate and tailscale mode are
    on, taken away (if MindFlock made it) when either went off while the
    server was down (:func:`boot_https`)."""
    decide_default(_BOOT_PRIOR_USE)
    if _auth.phone_pairing_on():
        ensure_keys()
    boot_https()


async def reconcile_loop(every: float = RECONCILE_EVERY_S) -> None:
    """Retry :func:`reconcile_https` every ``every`` seconds for the life of
    the server (it does nothing without a record, or with the gate and
    tailscale mode on). Cancelled at shutdown."""
    import asyncio

    while True:
        await asyncio.sleep(every)
        try:
            await asyncio.to_thread(reconcile_https)
        except Exception:  # noqa: BLE001 — try again next time
            pass


@contextlib.asynccontextmanager
async def _lifespan(_app):
    """Boot: :func:`_boot`, then :func:`reconcile_loop` (neither under
    pytest: they write the settings store and the key files, and may run
    ``tailscale``)."""
    import asyncio

    loop_task = None
    if not _under_pytest():
        try:
            await asyncio.to_thread(_boot)
        except Exception:  # noqa: BLE001 — never block startup on it
            pass
        loop_task = asyncio.ensure_future(reconcile_loop())
    try:
        yield
    finally:
        if loop_task is not None:
            loop_task.cancel()


# --------------------------------------------------------------------------- #
# Throttle for the routes anyone can reach (per caller address)
# --------------------------------------------------------------------------- #
#: route -> (most calls, per seconds) for one caller address.
RATE_LIMITS = {"pair": (10, 60.0), "hello": (30, 60.0)}
#: route -> most calls per window from ALL callers together: what holds when
#: many addresses (or one that can pick its own) call.
RATE_TOTALS = {"pair": 30, "hello": 120}
#: (route, address) -> [window start, calls]; the oldest dropped past
#: :data:`_RATE_MAX_KEYS`.
_RATE: "collections.OrderedDict" = collections.OrderedDict()
_RATE_MAX_KEYS = 4096
#: route -> [window start, calls] from every caller: its own map, so no
#: number of addresses can push a total out.
_RATE_TOTAL: dict = {}


def _caller_address(request: Request) -> str:
    """The address a throttle counts against: the socket's own peer, never a
    forwarding header (a local process may set any ``X-Forwarded-For``).
    Behind ``tailscale serve`` every phone is ``127.0.0.1`` and shares one
    count, which the per-route total caps anyway. No lookup, no blocking."""
    client = request.scope.get("client") or ("", 0)
    return str(client[0] or "")


def _tick(table: dict, key, per: float, now: float) -> int:
    """One more call in ``key``'s fixed window of ``table`` → the window's
    count. Call under the lock."""
    win = table.get(key)
    if win is None or now - win[0] >= per:
        win = [now, 0]
        table.pop(key, None)
        table[key] = win
    win[1] += 1
    return win[1]


def rate_limited(route: str, request: Request, now: Optional[float] = None) -> bool:
    """Count one call to ``route`` from this caller; True when it is over its
    own limit or over the route's total (the call is then refused with 429).
    Fixed windows, in memory."""
    most, per = RATE_LIMITS[route]
    now = time.monotonic() if now is None else now
    with _LOCK:
        total = _tick(_RATE_TOTAL, route, per, now)
        mine = _tick(_RATE, (route, _caller_address(request)), per, now)
        while len(_RATE) > _RATE_MAX_KEYS:
            _RATE.popitem(last=False)  # the oldest window, never all of them
    return mine > most or total > RATE_TOTALS[route]


def _too_many(per: float) -> JSONResponse:
    return JSONResponse(
        {"error": "Too many tries. Wait a minute, then try again."},
        status_code=429,
        headers={"Retry-After": str(int(per)), "Cache-Control": "no-store"},
    )


async def _read_capped(request: Request, cap: int) -> Optional[bytes]:
    """The request body, or None when it is (or says it is) over ``cap``
    bytes. A ``Content-Length`` over the cap is refused before a byte is
    read; the stream is read with the cap either way."""
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            if int(declared) > cap:
                return None
        except ValueError:
            return None
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > cap:
            return None
    return bytes(buf)


router = APIRouter(lifespan=_lifespan)


def _relayed(request: Request) -> bool:
    return any(k == _auth._REMOTE_HEADER for k, _ in request.scope.get("headers") or [])


@router.get("/pair")
def pair_page(request: Request) -> HTMLResponse:
    """What the Camera app opens from the QR: **Open in the MindFlock app**
    or **Use the web page instead**. The page holds no secret; the code is
    in the address's fragment, which the browser never sends here."""
    nonce = secrets.token_urlsafe(16)
    return HTMLResponse(
        _pair_html(_computer_name(), nonce), headers=_page_headers(nonce)
    )


def _no_store(resp):
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Pragma"] = "no-cache"
    return resp


@router.post("/api/mobile/pair")
async def pair(request: Request) -> JSONResponse:
    """Trade a one-time ticket for this phone's own sign-in.

    ``{ticket, name?, mode?}``: ``mode: "app"`` (the default) answers
    ``{ok, phone_id, phone, credential, cookie: {name}, computer: {name},
    addresses, identity, can_type}``; ``mode: "cookie"`` (the ``/pair`` page
    in a browser) sets the credential as an ``HttpOnly`` cookie and answers
    ``{ok, phone, next}`` with no credential in the body. The ticket is
    retired whatever happens. 400 a malformed body, 403 relayed by another
    MindFlock, 409 while this computer doesn't take phone sign-ins, 410 a
    spent, expired or unknown ticket, 413 a body over 4 KB."""
    if _relayed(request):
        return JSONResponse({"error": "not through another computer"}, status_code=403)
    if rate_limited("pair", request):
        return _too_many(RATE_LIMITS["pair"][1])
    if not _ma.pairing_live():
        return _no_store(
            JSONResponse(
                {
                    "error": "This computer doesn't take phone sign-ins. On your "
                    "computer, turn on Each phone signs in on its own in "
                    "Settings, Your phone.",
                    "pairing": False,
                },
                status_code=409,
            )
        )
    raw = await _read_capped(request, MAX_PAIR_BODY)
    if raw is None:
        return JSONResponse({"error": "too large"}, status_code=413)
    try:
        body = json.loads(raw.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        body = None
    if not isinstance(body, dict):
        return JSONResponse({"error": "send a JSON object"}, status_code=400)
    ticket = body.get("ticket")
    if not isinstance(ticket, str) or not _TICKET_RE.fullmatch(ticket):
        return JSONResponse({"error": "a ticket is required"}, status_code=400)
    mode = body.get("mode", "app")
    if mode not in ("app", "cookie"):
        return JSONResponse({"error": "mode is app or cookie"}, status_code=400)
    name = body.get("name") if mode == "app" else ""
    if name is not None and not isinstance(name, str):
        return JSONResponse({"error": "name must be text"}, status_code=400)
    # The ticket is spent first, whatever comes next: one call wins it, and
    # a refused push proof has used the code up (no guessing at one code).
    spent = _ma.spend_ticket(ticket)
    if spent is None:
        return _no_store(
            JSONResponse({"error": SPENT_LINE, "spent": True}, status_code=410)
        )
    # relay/CONTRACT.md §2.7, before any credential exists. Only the app does
    # push; the /pair page in a browser sends the ticket alone.
    decision = (
        _push_e2e.computer_pair(spent.get("push_secret"), body)
        if mode == "app"
        else None
    )
    if decision is not None and decision.outcome == _push_e2e.REFUSE:
        return _no_store(
            JSONResponse(
                dict(_push_e2e.PAIR_REFUSED), status_code=_push_e2e.PAIR_REFUSED_STATUS
            )
        )
    got = _ma.add_ticket_phone(
        request.headers.get("user-agent", ""),
        kind="app" if mode == "app" else "browser",
        name=name or "",
    )
    if got is None:
        return _no_store(
            JSONResponse({"error": SPENT_LINE, "spent": True}, status_code=410)
        )
    credential, phone = got
    public = {"id": phone["id"], "name": phone["name"], "kind": phone["kind"]}
    if mode == "cookie":
        resp = JSONResponse({"ok": True, "phone": public, "next": "/m"})
        _auth.set_guest_cookie(resp, credential, secure=request.url.scheme == "https")
        return _no_store(resp)
    import asyncio

    push_fields = await asyncio.to_thread(_keep_push, decision, phone["id"])

    def facts() -> dict:  # tailscale and key files: off the event loop
        return {
            "computer": {"name": _computer_name()},
            **_addresses_doc(),
            "identity": identity_doc(),
        }

    about = await asyncio.to_thread(facts)
    resp = JSONResponse(
        {
            "ok": True,
            "phone_id": phone["id"],
            "phone": public,
            "credential": credential,
            "cookie": {"name": _auth.cookie_name_for(credential)},
            **about,
            "can_type": phone["can_type"],
            **push_fields,
        }
    )
    switch = _push_pairs.header_value()
    if switch is not None:
        resp.headers[_push_pairs.HEADER] = switch
    return _no_store(resp)


def _keep_push(decision, phone_id: str) -> dict:
    """The push fields of the pair answer for ``decision`` (§2.7), after
    keeping what it made: row 9's keys in :mod:`push_pairs` (replacing, and
    signing out, any pairing with the same checked ``phone_uid``: §2.9), the
    version message for rows 4 and 6. Keys that can't be saved turn the
    answer into the no-push one: never a key the computer does not hold."""
    if decision is None:
        return {}
    if decision.outcome != _push_e2e.PUSH:
        if decision.message:
            _push_pairs.note_version(phone_id)
        return dict(decision.answer)
    try:
        _rec, replaced = _push_pairs.add(
            phone_id,
            phone_uid=decision.phone_uid,
            private=decision.private,
            keys=decision.keys,
        )
    except Exception as err:  # noqa: BLE001
        _push_pairs._log(
            "phone push: keys for a new pairing not saved (%v); paired without push",
            type(err).__name__,
        )
        return _push_e2e.no_push_answer()
    for old in replaced:
        _ma.revoke_phone(old.phone_id)  # its record is gone: no second hook
    return dict(decision.answer)


@router.get("/api/mobile/hello")
def hello(request: Request, nonce: str = "") -> JSONResponse:
    """The identity challenge: ``?nonce=<16–128 URL-safe chars>`` →
    ``{v: 2, host, nonce, computer, identity, addresses, plain_http,
    credential_rule, sig}``, ``sig`` the identity's Ed25519 signature
    (base64) over :func:`hello_message` for the ``Host`` this request was
    sent to and the https ``addresses``. A hello proves who signed, not that
    this channel is safe: the app sends its credential only over https or
    the pinned connection (``credential_rule``). 400 a missing or malformed
    nonce, 429 too many from this address, 503 when the identity can't be
    loaded (it is made when a pairing code is, never by this call)."""
    if rate_limited("hello", request):
        return _too_many(RATE_LIMITS["hello"][1])
    if not _NONCE_RE.fullmatch(nonce or ""):
        return JSONResponse(
            {"error": "nonce: 16 to 128 letters, digits, - or _"}, status_code=400
        )
    host = (request.headers.get("host") or "").strip().lower()[:255]
    try:
        ident = _identity()  # never created here (503 before any pairing code)
        identity = identity_doc()
        if identity is None:
            raise ValueError("no identity")
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "identity unavailable"}, status_code=503)
    doc = _addresses_doc()  # only now: it may run tailscale (cached a few seconds)
    sig = ident.sign(hello_message(host, nonce, tuple(doc["addresses"])))
    return _no_store(
        JSONResponse(
            {
                "v": 2,
                "host": host,
                "nonce": nonce,
                "computer": {"name": _computer_name()},
                "identity": identity,
                **doc,
                "sig": _b64(sig),
            }
        )
    )


#: Bodies of the two push routes are tiny.
MAX_PUSH_BODY = 1024
PUSH_REASONS = ("version", "no_key")
_NOT_A_PHONE = "only a paired phone may say this, for itself"


def _calling_phone(request: Request) -> str:
    """The id of the paired phone whose own credential (Bearer or cookie)
    made this request, as the auth gate's phone branch noted it; ``""`` for
    anyone else (the person at the computer, a guest, another device, a
    request relayed by another MindFlock)."""
    if _relayed(request):
        return ""
    state = request.scope.get("state")
    pid = state.get("phone") if isinstance(state, dict) else None
    return str(pid) if pid else ""


async def _push_body(request: Request):
    raw = await _read_capped(request, MAX_PUSH_BODY)
    if raw is None:
        return None, JSONResponse({"error": "too large"}, status_code=413)
    try:
        body = json.loads(raw.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        body = None
    if not isinstance(body, dict):
        return None, JSONResponse({"error": "send a JSON object"}, status_code=400)
    return body, None


@router.post("/api/mobile/push/registered")
async def push_registered(request: Request) -> JSONResponse:
    """The phone's word after every relay register answered 200
    (relay/CONTRACT.md §4.1): ``{"proven": true|false}`` → ``{"ok": true}``.
    Ends a hold after a 410 and restarts the 30 days; ``false`` also makes
    a proving ``clear`` due at once. Safe to repeat. 400 a malformed body,
    403 not a paired phone's own credential, 409 ``code: "no_push"`` when
    this pairing has no push keys here (the phone stops telling it)."""
    pid = _calling_phone(request)
    if not pid:
        return JSONResponse({"error": _NOT_A_PHONE}, status_code=403)
    body, bad = await _push_body(request)
    if bad is not None:
        return bad
    proven = body.get("proven")
    if not isinstance(proven, bool):
        return JSONResponse({"error": "proven must be true or false"}, status_code=400)
    try:
        rec = _push_pairs.registered(pid, proven)
    except OSError:
        return JSONResponse({"error": "could not save; try again"}, status_code=503)
    if rec is None:
        return JSONResponse(
            {"error": "this pairing has no notifications here", "code": "no_push"},
            status_code=409,
        )
    _push_pairs.call_word(pid)
    return JSONResponse({"ok": True})


@router.post("/api/mobile/push/none")
async def push_none(request: Request) -> JSONResponse:
    """The phone says "no push" for this pairing (relay/CONTRACT.md §2.7):
    ``{"reason": "version" | "no_key"}`` → ``{"ok": true}``, also when there
    were no keys. Deletes the pairing's push keys and token; the pairing
    itself stays signed in. ``version`` also makes the computer show the
    version message. 400 a malformed body, 403 not a paired phone's own
    credential."""
    pid = _calling_phone(request)
    if not pid:
        return JSONResponse({"error": _NOT_A_PHONE}, status_code=403)
    body, bad = await _push_body(request)
    if bad is not None:
        return bad
    reason = body.get("reason")
    if reason not in PUSH_REASONS:
        return JSONResponse({"error": "reason is version or no_key"}, status_code=400)
    try:
        _push_pairs.no_push(pid, reason)
    except OSError:
        return JSONResponse({"error": "could not save; try again"}, status_code=503)
    return JSONResponse({"ok": True})


def signs_itself_out(scope, pid: str) -> bool:
    """Whether this request is phone ``pid`` itself, so it may sign itself
    out (and nothing else): its Bearer is that phone's own credential (the
    iPhone app), or one of its cookies is and it is a browser's own
    same-origin fetch (the page; a cookie alone could be a cross-site post).
    Never relayed by another MindFlock. Never raises."""
    try:
        headers = scope.get("headers") or []
        if not pid or any(k == _auth._REMOTE_HEADER for k, _ in headers):
            return False
        bearer = _auth._bearer_from(headers)
        if bearer:
            rec = _ma.phone_for(bearer)
            return bool(rec) and secrets.compare_digest(str(rec.get("id")), str(pid))
        from backend.web import server as _server

        return _server._phone_link_person(scope) and pid in _ma.phones_from_cookies(
            headers
        )
    except Exception:  # noqa: BLE001
        return False


def _person_at_computer(request: Request) -> bool:
    """The person at their own browser, holding this computer's own sign-in
    (never a paired phone, a bearer call or a relay): who may change what a
    phone can do."""
    from backend.web import server as _server

    return _server._phone_link_person(request.scope) and _auth.may_see_own_token(
        request.scope, open_gate=True
    )


@router.post("/api/mobile/phones/{pid}/typing")
def phone_typing(pid: str, request: Request, payload: dict = None) -> JSONResponse:
    """``{can_type: true|false}``: this phone may type in terminals, or only
    answer and send. → ``{ok, phone}``. 400 a non-boolean, 403 not the
    person at a browser with this computer's own sign-in (a phone can't
    change its own), 404 unknown."""
    if not _person_at_computer(request):
        return JSONResponse(
            {"error": "only you can change this, from MindFlock on your computer"},
            status_code=403,
        )
    on = (payload or {}).get("can_type")
    if not isinstance(on, bool):
        return JSONResponse(
            {"error": "can_type must be true or false"}, status_code=400
        )
    got = _ma.set_can_type(pid, on)
    if got is None:
        return JSONResponse({"error": "no such phone"}, status_code=404)
    return JSONResponse({"ok": True, "phone": got})


@router.get("/api/mobile/https")
def get_phone_https() -> JSONResponse:
    """``{on, url, error, kind}``: https for the phone (``tailscale serve``)."""
    return JSONResponse(https_state())


@router.post("/api/mobile/https")
async def post_phone_https(request: Request) -> JSONResponse:
    """Turn https for the phone on now (what *Make reachable* does with its
    save). The person at a browser who may change settings only; 409 while
    tailscale mode is off. → :func:`https_state`."""
    import asyncio

    from backend.web import server as _server

    if not _server._phone_link_person(request.scope):
        return JSONResponse({"error": _server._PHONE_LINK_REFUSED}, status_code=403)
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    if _ma._serve_mode_setting() != "tailscale":
        return JSONResponse({"error": "turn on Make reachable first"}, status_code=409)
    state = await asyncio.to_thread(phone_https_on, _ma._server()._server_port())
    return JSONResponse(state)
