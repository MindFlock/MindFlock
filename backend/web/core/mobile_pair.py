"""Phone pairing for 1.0: the pair call, the identity check, https for the phone.

What a phone (the MindFlock iPhone app, or a browser) needs from this
computer beyond the paired-phone store in :mod:`backend.web.core.mobile_access`
(SPEC §11.1, ``notes/iphone-spikes.md``):

* **The pairing link** (:func:`pair_link`): the QR on Settings › Your phone
  holds ``https://<host>/pair#<ticket>.<fingerprint>``. The ticket is the
  store's one-time ticket (one phone, once, ten minutes) and rides in the
  fragment, so no server log, proxy or ``Referer`` ever carries it. The
  fingerprint is this computer's peer identity (``backend/peer/identity.py``,
  ``sha256(ed25519 pub)[:16]`` in hex), so the app can check it reached the
  computer whose screen it scanned.
* **``GET /pair``** (:func:`pair_page`): what the Camera app opens. A small
  page with no secret of its own: **Open in the MindFlock app** hands the
  fragment to the app (``mindflock://pair?origin=…#<ticket>.<fp>``), **Use the
  web page instead** spends the ticket for this browser. Nothing is spent until
  one of them is chosen.
* **``POST /api/mobile/pair``** (:func:`pair`): ``{ticket, name, mode}``. The
  app (``mode: "app"``, the default) gets ``{phone_id, credential, cookie,
  computer, addresses, identity}`` in the body and keeps the credential in
  its Keychain; a browser (``mode: "cookie"``) gets it only as an
  ``HttpOnly`` cookie, never in the body. ``Cache-Control: no-store``.
* **``GET /api/mobile/hello?nonce=…``** (:func:`hello`): the identity
  challenge. The identity key signs ``"mfphone-hello-v1\\n" + host + "\\n" +
  nonce``, so before the app sends its credential to a new address it can
  check the signature against the fingerprint it stored at pairing.
* **The phone's TLS key** (:func:`tls_key`): iOS's TLS client does not
  offer Ed25519 (spike 3), so a pinned connection needs a second key, P-256,
  kept beside the identity (``identity/phone-p256.key``, 0600). The identity
  vouches for it: it signs ``"mfphone-tlskey-v1\\n" + <X9.63 public key>``,
  and the pair answer and the hello carry the key, its SHA-256 and that
  signature. Nothing serves TLS with it yet (the no-Tailscale path is the
  release after 1.0); the app can store the pin now.
* **Answer only** (:func:`answer_only_verdict`): a phone the person set to
  "answer and send" may not type in terminals. The gate refuses its shell
  and login-terminal sockets, drops everything it sends on a session's
  terminal socket except resize frames, and does not
  count it as a credential for routes that change settings.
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

#: Context strings of the two things the identity key signs for phones.
HELLO_CONTEXT = b"mfphone-hello-v1\n"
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
#: Refusal for an answer-only phone that tries to type.
ANSWER_ONLY_REFUSAL = (
    "this phone can answer and send, but not type in terminals; change it "
    "on your computer in Settings, Your phone"
)

_LOCK = threading.Lock()


def _under_pytest() -> bool:
    from backend.web.core import restart as _restart

    return _restart._under_pytest()


# --------------------------------------------------------------------------- #
# The identity, and the P-256 key it vouches for
# --------------------------------------------------------------------------- #
_IDENT_CACHE: dict = {"dir": None, "ident": None, "tls": None}


def _identity_dir() -> str:
    from backend.peer import paths as _paths

    _paths.ensure_dir(_paths.peer_root())
    return _paths.identity_dir()


def _identity():
    """This computer's peer identity (created on first use, as peer links
    and *Reach my devices from anywhere* do). Cached per identity directory.
    Raises :class:`backend.peer.identity.IdentityError` when the key exists
    but can't be used (never replaced silently)."""
    from backend.peer import identity as _id

    directory = _identity_dir()
    with _LOCK:
        if _IDENT_CACHE["dir"] == directory and _IDENT_CACHE["ident"] is not None:
            return _IDENT_CACHE["ident"]
        ident = _id.load_or_create(directory)
        _IDENT_CACHE.update(dir=directory, ident=ident, tls=None)
        return ident


def _load_or_create_p256(directory: str):
    """The phone TLS key (P-256, PKCS8 PEM, 0600) in ``directory``, made on
    first use without clobbering a key another process wrote first. Reuses
    the identity module's private-file rules (owner, mode, no symlinks)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    from backend.peer import identity as _id

    path = os.path.join(directory, PHONE_KEY_NAME)
    data = _id._read_private_file(path)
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
    sk = _load_or_create_p256(_identity_dir())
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
    """The identity fingerprint the QR carries, or ``""``. Never raises."""
    try:
        return _identity().fingerprint().hex()
    except Exception:  # noqa: BLE001
        return ""


def hello_message(host: str, nonce: str) -> bytes:
    """The bytes the identity signs for a hello (also what the app rebuilds
    to verify it)."""
    return HELLO_CONTEXT + host.encode("utf-8") + b"\n" + nonce.encode("ascii")


# --------------------------------------------------------------------------- #
# The pairing link
# --------------------------------------------------------------------------- #
def pair_link(url: str, ticket: str) -> str:
    """``url`` (a phone URL, ``…/m``) as the pairing link for ``ticket``:
    ``<scheme>://<host>/pair#<ticket>.<fingerprint>`` (no ``.<fingerprint>``
    when the identity can't be loaded). The ticket never goes in the query."""
    parts = urlsplit(url)
    path = parts.path
    if path.endswith("/m"):
        path = path[:-2]
    path = path.rstrip("/") + "/pair"
    fp = fingerprint_hex()
    frag = quote(str(ticket), safe="") + ("." + fp if fp else "")
    return urlunsplit((parts.scheme, parts.netloc, path, "", frag))


def _computer_name() -> str:
    """This computer's name as a person reads it ("ethan-laptop")."""
    try:
        from backend.web.core import remote as _remote

        host = str(_remote.self_identity().get("host") or "")
    except Exception:  # noqa: BLE001
        host = ""
    if not host:
        import socket

        host = socket.gethostname()
    return host.split(".")[0][:63] or "this computer"


def addresses() -> list:
    """The origins a paired phone can reach THIS computer at, best first:
    the ``tailscale serve`` https name, then the tailnet name and address
    over http (only when the server listens beyond 127.0.0.1). Never the
    shared link: another computer may answer it, and the credential is this
    computer's alone. Never raises."""
    out: list = []
    try:
        srv = _ma._server()
        port = srv._server_port()
        name, ip = srv._tailscale_info()
        if name and srv._tailscale_serves_port(port):
            out.append("https://%s" % name)
        if not srv._local_only_mode():
            if name:
                out.append("http://%s:%d" % (name, port))
            if ip:
                out.append("http://%s:%d" % (ip, port))
    except Exception:  # noqa: BLE001
        pass
    return list(dict.fromkeys(out))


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


_TERMINAL_WS = re.compile(r"/api/instances/[^/]+/terminal")


def answer_only_verdict(scope) -> str:
    """What the gate does with a request from an answer-only phone:
    ``"ok"`` (HTTP, and the event stream), ``"filter"`` (a session's terminal
    socket: watch, never type) or ``"refuse"`` (every other socket — the
    shell, sign-in and install terminals, another computer's sessions)."""
    if scope.get("type") != "websocket":
        return "ok"
    path = scope.get("path", "")
    if path == "/api/events":
        return "ok"
    if _TERMINAL_WS.fullmatch(path):
        return "filter"
    return "refuse"


def answer_only_receive(receive):
    """``receive`` for an answer-only phone's terminal socket: only resize
    frames pass; every other frame is dropped. That includes what looks like
    the terminal emulator's own replies (``terminal.is_terminal_reply``):
    an OSC or DCS reply may carry free text, Enter included, and tmux
    answers the session's own terminal queries itself."""

    async def guarded():
        while True:
            msg = await receive()
            if msg.get("type") != "websocket.receive":
                return msg
            if msg.get("bytes") is None:
                text = msg.get("text")
                if text is None:
                    return msg
                try:
                    j = json.loads(text)
                except (ValueError, TypeError):
                    j = None
                if isinstance(j, dict) and j.get("type") == "resize":
                    return msg
            # Anything else (a keystroke, a paste, a terminal reply): dropped.

    return guarded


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
def prior_use() -> bool:
    """Whether this MindFlock home was used before this version: an access
    token exists (the gate was on, so phones may hold links with it) or a
    phone was ever paired. Read only. Never raises (unknown reads as used,
    the side that changes nothing)."""
    try:
        if _auth._env_token():
            return True
        from backend.config.settings import load_settings_strict

        if (load_settings_strict().general.auth_token or "").strip():
            return True
        return _ma.store_exists()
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


def pairing_extras() -> dict:
    """What ``GET /api/mobile/pairing`` adds: ``offer`` (an updating install
    whose switch is off: Settings › Your phone shows one line offering it)
    and ``default`` (the recorded choice, ``""`` before it was made)."""
    try:
        choice = str(_ma.pairing_meta().get("default") or "")
        offer = choice == "kept" and not _auth.phone_pairing_on()
    except Exception:  # noqa: BLE001
        choice, offer = "", False
    return {"offer": offer, "default": choice}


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
    owner = https_owner(_serve_status(), name, port)
    if owner == "ours":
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
    return _set_https(on=True, url="https://%s" % name)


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
  var ok = /^[A-Za-z0-9_-]{16,128}(\\.[0-9a-f]{32})?$/.test(h);
  var ticket = ok ? h.split(".")[0] : "";
  var $ = function(id){ return document.getElementById(id); };
  if (!ok) { $("choose").hidden = true; $("nocode").hidden = false; return; }
  $("app").href = "%(scheme)s://pair?origin=" +
    encodeURIComponent(location.origin) + "#" + h;
  $("web").addEventListener("click", function(){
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
@contextlib.asynccontextmanager
async def _lifespan(_app):
    """Boot: make the one-time "on by default" choice (not under pytest:
    it writes the settings store)."""
    if not _under_pytest():
        try:
            import asyncio

            await asyncio.to_thread(decide_default, _BOOT_PRIOR_USE)
        except Exception:  # noqa: BLE001 — never block startup on it
            pass
    yield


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
    raw = await request.body()
    if len(raw) > MAX_PAIR_BODY:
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
    got = _ma.redeem_ticket(
        ticket,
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
    return _no_store(
        JSONResponse(
            {
                "ok": True,
                "phone_id": phone["id"],
                "phone": public,
                "credential": credential,
                "cookie": {"name": _auth.cookie_name_for(credential)},
                "computer": {"name": _computer_name()},
                "addresses": addresses(),
                "identity": identity_doc(),
                "can_type": phone["can_type"],
            }
        )
    )


@router.get("/api/mobile/hello")
def hello(request: Request, nonce: str = "") -> JSONResponse:
    """The identity challenge: ``?nonce=<16–128 URL-safe chars>`` →
    ``{v: 1, host, nonce, computer, identity, sig}``, ``sig`` the identity's
    Ed25519 signature (base64) over :func:`hello_message` for the ``Host``
    this request was sent to. 400 a missing or malformed nonce, 503 when the
    identity can't be loaded."""
    if not _NONCE_RE.fullmatch(nonce or ""):
        return JSONResponse(
            {"error": "nonce: 16 to 128 letters, digits, - or _"}, status_code=400
        )
    host = (request.headers.get("host") or "").strip().lower()[:255]
    try:
        ident = _identity()
        sig = ident.sign(hello_message(host, nonce))
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "identity unavailable"}, status_code=503)
    return _no_store(
        JSONResponse(
            {
                "v": 1,
                "host": host,
                "nonce": nonce,
                "computer": {"name": _computer_name()},
                "identity": identity_doc(),
                "sig": _b64(sig),
            }
        )
    )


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
