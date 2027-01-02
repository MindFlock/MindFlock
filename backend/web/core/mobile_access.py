"""Phone access to this server: tailnet URL discovery, QR codes, the banner.

Owns everything behind "how do I reach MindFlock from my phone?":

* sniffing the port the server is bound to (:func:`_server_port`),
* Tailscale node discovery (:func:`_tailscale_info`) and whether
  ``tailscale serve`` fronts this port (:func:`_tailscale_serves_port`),
* QR rendering — terminal half-blocks for the startup banner
  (:func:`_qr_lines`) and inline SVG for Settings → Your phone (:func:`_mobile_svg`),
* the startup banner text (:func:`_mobile_banner`) and the ``/api/mobile``
  payload (:func:`_mobile_info`), which mirror each other: both encode the best
  URL a phone on the tailnet can actually reach, with the access token baked
  into the QR (``?token=…``) when the auth gate is on.

When the shared phone link is up (:mod:`backend.web.core.shared_link`), all
three advertise IT instead of this device's own URL — one URL for the whole
fleet — and the QR carries every paired device's token, not just this one's,
so the scan signs the phone in on whichever device Tailscale routes it to.

Split out of ``backend.web.server`` (which re-imports these names — tests and
the routes reference them through the server namespace).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Optional, Tuple

from backend import tailscale_cli as _tailscale_cli
from backend.web.core import auth as _auth
from backend.web.core import shared_link as _shared_link


def _server():
    """The ``backend.web.server`` module, imported lazily (it imports this
    module at startup, so a top-level import would be circular)."""
    from backend.web import server

    return server


def _server_port() -> int:
    """Best-effort port this server is bound to (for the banner only).

    uvicorn doesn't hand the app its bound port, so we sniff it from the env
    (``UVICORN_PORT`` / ``PORT``) and the ``--port`` CLI arg, defaulting to the
    8765 used in the module docstring's run command.
    """
    return server_port_known() or 8765


def server_port_known() -> Optional[int]:
    """The port this server was told to bind — ``UVICORN_PORT`` (``run.py``
    always exports the one it resolved), ``PORT`` or ``--port`` — or None
    when nothing says (no 8765 guess: a caller that must not be wrong, like
    the device tunnel's origin, refuses instead)."""
    for var in ("UVICORN_PORT", "PORT"):
        v = os.environ.get(var, "")
        if v.isdigit():
            return int(v)
    argv = sys.argv
    for i, a in enumerate(argv):
        if a == "--port" and i + 1 < len(argv) and argv[i + 1].isdigit():
            return int(argv[i + 1])
        if a.startswith("--port="):
            tail = a.split("=", 1)[1]
            if tail.isdigit():
                return int(tail)
    return None


def _tailscale_info() -> tuple:
    """``(magicdns_name | None, ipv4 | None)`` for this node if Tailscale is up.

    No name while the tailnet has MagicDNS switched off: the name wouldn't
    resolve on a phone, so the QR and URLs lead with the IP instead."""
    data = _tailscale_cli.status_json()
    if data is None:
        return None, None
    self_ = data.get("Self") or {}
    name = (self_.get("DNSName") or "").rstrip(".") or None
    if (data.get("CurrentTailnet") or {}).get("MagicDNSEnabled") is False:
        name = None
    return name, _tailscale_cli.self_ipv4(data) or None


def _tailscale_serves_port(port: int) -> bool:
    """True if ``tailscale serve`` is proxying HTTPS to this server's port
    (any entry that names it: the node's own, a path, a shared link's
    service). Broad on purpose: the exposure warnings and the advertised URL
    want "something fronts this port". The signed https list the phone may
    send its credential to uses the strict test instead
    (:func:`backend.web.core.mobile_pair.serves_https_root`)."""
    if _tailscale_cli.tailscale_bin() is None:
        return False
    try:
        cp = _tailscale_cli.run(
            ["tailscale", "serve", "status"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except (subprocess.TimeoutExpired, OSError):
        return False
    if cp.returncode != 0:
        return False
    out = cp.stdout.decode("utf-8", "replace")
    return any(
        s in out for s in (":%d" % port, "localhost:%d" % port, "127.0.0.1:%d" % port)
    )


def tailnet_url() -> Tuple[Optional[str], bool]:
    """``(the phone URL for this machine, whether it works right now)``.

    The same "best URL a phone on the tailnet can reach" the banner and the
    Settings → Your phone QR advertise — but deliberately **without** ``?token=``:
    this one is handed to a third party (the ntfy push in
    :mod:`backend.web.core.mobile_announce`), and the access token is not
    theirs to store. Same call ``ntfy.strip_token_param`` makes for the
    tap-to-open URL.

    ``(None, False)`` when Tailscale isn't up — there is no phone URL to give,
    and inventing one would just be wrong. The second element is False when the
    URL is *right but not live yet*: uvicorn is still bound to 127.0.0.1
    (``mindflock serve local``), so the tailnet address only starts answering
    after a restart in tailscale mode.
    """
    shared = _shared_link.advertised_url()
    if shared:
        # One URL for every device, answered by whichever is up — the one to
        # hand out. Live as soon as this device advertises it (`tailscale
        # serve` fronts 127.0.0.1, so local mode doesn't matter).
        return shared, True
    srv = _server()
    port = srv._server_port()
    name, ip = srv._tailscale_info()
    if name and srv._tailscale_serves_port(port):
        # `tailscale serve` fronts localhost with HTTPS, so this URL works even
        # while uvicorn stays bound to 127.0.0.1 — local mode is not a caveat.
        return "https://%s/m" % name, True
    host = name or ip
    if not host:
        return None, False
    return "http://%s:%d/m" % (host, port), not srv._local_only_mode()


def _signin_tokens(shared: bool) -> list:
    """The tokens a phone QR carries: this server's own (when the auth gate is
    on), then the fleet key when this device is one of "Your devices" (every
    member accepts it — but the sign-in cookie belongs to the origin scanned,
    so a per-device QR signs the phone in on THIS device only; the shared
    link, one origin answered by any member, is what reaches all of them),
    plus — for the shared link — every paired device's, so whichever device
    answers the scan finds its own among them. ``[]`` with the gate off.
    """
    try:
        if not _auth.auth_enabled():
            return []
        own = _auth.get_token()
    except Exception:  # noqa: BLE001
        return []
    tokens = [own] if own else []
    try:
        from backend.web.core import fleet as _fleet

        key = _fleet.fleet_key() if _fleet.in_fleet() else ""
        if key and key not in tokens:
            tokens.append(key)
    except Exception:  # noqa: BLE001 — the own token still works here
        pass
    if shared:
        try:
            from backend.web.core import remote as _remote

            for tok in _remote.paired_tokens().values():
                if tok not in tokens:
                    tokens.append(tok)
        except Exception:  # noqa: BLE001 — the own token still works here
            pass
    return tokens


def _with_tokens(url: str, tokens: list) -> str:
    """``url`` with one ``token=`` per entry of ``tokens`` appended."""
    if not tokens:
        return url
    from urllib.parse import quote

    sep = "&" if "?" in url else "?"
    return url + sep + "&".join("token=%s" % quote(t, safe="") for t in tokens)


def _qr_lines(data: str):
    """``data`` as a terminal QR code (str), or None if ``segno`` isn't installed.

    Uses half-block compact rendering so the code is short enough to fit a
    terminal and still scans from a phone camera.
    """
    try:
        import io

        import segno
    except Exception:  # noqa: BLE001 — segno is an optional dep
        return None
    try:
        qr = segno.make(data, error="m")
        buf = io.StringIO()
        try:
            qr.terminal(buf, compact=True, border=2)
        except TypeError:  # older segno without `compact`
            qr.terminal(buf, border=2)
        return buf.getvalue()
    except Exception:  # noqa: BLE001
        return None


def _local_only_mode() -> bool:
    """True when the server was started in local mode (bound to 127.0.0.1).

    ``mindflock serve local`` / run.py export the resolved mode as
    ``CS_WEB_MODE`` so the banner knows tailnet URLs can't work (F7)."""
    return (os.environ.get("CS_WEB_MODE") or "").strip().lower() in (
        "local",
        "localhost",
    )


def _serve_mode_setting() -> str:
    """The persisted Settings → Your phone serve mode (``general.serve_mode``),
    normalized to ``"tailscale"`` / ``"local"`` / ``""``. Never raises."""
    try:
        from backend.config.settings import load_settings

        s = (load_settings().general.serve_mode or "").strip().lower()
        return s if s in ("local", "tailscale") else ""
    except Exception:  # noqa: BLE001 — advisory only
        return ""


#: What the banner says in place of the access token, and of the sign-in QR
#: (which *encodes* ``?token=…``), wherever it is not a person's terminal.
TOKEN_ELSEWHERE = (
    "  Access token: not shown here — run `mindflock token`,"
    " or see Settings → Security"
)
QR_ELSEWHERE = "  Sign-in QR: not shown here — see Settings → Your phone"


def console_is_terminal(stream=None) -> bool:
    """Whether ``stream`` (default: stdout) is a person's terminal. False for
    a pipe, a file, the desktop app's server log, a service's journal, and a
    closed stdout. Never raises."""
    stream = sys.stdout if stream is None else stream
    try:
        return bool(stream is not None and stream.isatty())
    except Exception:  # noqa: BLE001 — a stream without a tty answers no
        return False


def console_banner() -> str:
    """The startup banner for stdout: the full one (token + QR) only on a
    person's terminal; the copy without them anywhere else stdout goes (the
    login service's journal, the desktop app's server log, a pipe, a
    file)."""
    srv = _server()
    return srv._mobile_banner(
        for_log=srv._under_login_service() or not console_is_terminal()
    )


def _mobile_banner(*, for_log: bool = False) -> str:
    """The startup banner. ``for_log=True`` builds the copy for anywhere
    but a person's terminal (the log file, a service's journal, a pipe):
    no access token and no QR — the QR *encodes* ``?token=…``, so block-art
    there would still be a scannable copy of the secret. That copy says
    where to get each instead (``mindflock token``, Settings → Security,
    Settings → Your phone). ``mindflock.log`` is served back out by
    ``GET /api/logs``."""
    srv = _server()
    port = srv._server_port()
    shared = _shared_link.advertised_url()
    if not shared and srv._local_only_mode():
        # Bound to 127.0.0.1: no phone can reach this server, and a boxed /m
        # address opened on the desktop lands on the phone UI with no setup —
        # the serve banner's boxed browser address is the one to open. One
        # line says how to get phone access instead.
        return "  Phone: mindflock serve tailscale"
    lines = [
        "",
        "  ┌─ MindFlock mobile view ──────────────────────────────────",
        "  │  Local:      http://127.0.0.1:%d/m" % port,
    ]
    if shared:
        # The fleet-wide link: the same URL whichever device is up, so it's
        # the only one worth a QR. Works in local mode too (tailscale serve
        # fronts 127.0.0.1).
        lines.append("  │  Shared:     %s   (any of your computers)" % shared)
        lines.append("  └────────────────────────────────────────────────────────")
        return "\n".join(lines + _banner_signin(srv, shared, for_log, shared=True))
    name, ip = srv._tailscale_info()
    # The URL we encode in the QR — the best one a phone on the tailnet can use.
    qr_url = None
    if name and srv._tailscale_serves_port(port):
        # `tailscale serve` fronts localhost with HTTPS, so this is the only
        # URL that works (uvicorn stays on 127.0.0.1); don't show the others.
        qr_url = "https://%s/m" % name
        lines.append("  │  Tailscale:  %s   (via `tailscale serve`)" % qr_url)
    elif name or ip:
        # Direct access — requires tailscale mode (uvicorn bound to this
        # node's Tailscale addresses too, not just 127.0.0.1).
        if name:
            qr_url = "http://%s:%d/m" % (name, port)
            lines.append("  │  Tailscale:  %s" % qr_url)
        if ip:
            ip_url = "http://%s:%d/m" % (ip, port)
            lines.append("  │  Tailscale:  %s" % ip_url)
            qr_url = qr_url or ip_url
    else:
        lines.append("  │  Tailscale:  not detected — run `tailscale up`, then reach")
        lines.append("  │             this host's 100.x.y.z IP at :%d/m" % port)
    lines.append("  └────────────────────────────────────────────────────────")
    return "\n".join(lines + _banner_signin(srv, qr_url, for_log, shared=False))


def _banner_signin(srv, qr_url, for_log: bool, *, shared: bool) -> list:
    """The banner's sign-in tail: the access token and the QR for ``qr_url``.

    Auth: show the token and bake it into the QR (?token=…) so a phone lands
    signed in from one scan. Only when the gate is actually on. For the shared
    link the QR carries every paired device's token too (:func:`_signin_tokens`).
    """
    lines: list = []
    tokens = _signin_tokens(shared)
    token = tokens[0] if tokens else ""
    if token and not for_log and not shared and qr_url and pairing_live():
        # Paired phones: the QR carries a one-time ticket, never the token.
        return _banner_ticket(srv, qr_url, token)
    if token:
        lines.append("")
        if for_log:
            lines.append(TOKEN_ELSEWHERE)
        else:
            lines.append("  Access token (enter it on the sign-in page): %s" % token)
    qr_target = qr_url
    if qr_url and token:
        if for_log:
            qr_target = None  # the QR encodes ?token=… — never log it
            lines.append(QR_ELSEWHERE)
        else:
            qr_target = _with_tokens(qr_url, tokens)

    if qr_target:
        qr = srv._qr_lines(qr_target)
        if qr:
            lines.append("")
            lines.append(
                "  Scan from a phone on your tailnet"
                + (" (signs in automatically):" if token else ":")
            )
            lines.append(qr)
        else:
            lines.append("  (pip install segno  for a scannable QR code here)")
    lines.append("")
    return lines


def _banner_ticket(srv, qr_url: str, token: str) -> list:
    """The banner's sign-in tail once phones pair by ticket: the token for
    the sign-in page, and a QR whose link holds a one-time ticket."""
    t = mint_ticket()
    lines = ["", "  Access token (enter it on the sign-in page): %s" % token]
    qr = srv._qr_lines(_with_ticket(qr_url, t["ticket"]))
    if qr:
        lines.append("")
        lines.append(
            "  Scan from a phone on your tailnet (one phone, within 10 minutes;"
            " Settings → Your phone makes a new code):"
        )
        lines.append(qr)
    else:
        lines.append("  (pip install segno  for a scannable QR code here)")
    lines.append("")
    return lines


def qr_svg(data: str):
    """``data`` as an inline, scannable SVG QR (dark-on-white), or None.

    The one QR renderer any settings screen shares — Settings → Your phone's phone
    URL and the notify addon's ntfy subscribe URL both come through here.
    """
    try:
        import io

        import segno
    except Exception:  # noqa: BLE001 — segno is optional
        return None
    try:
        import re

        qr = segno.make(data, error="m")
        buf = io.BytesIO()
        # xmldecl=False: drop the <?xml?> prolog so the string is a bare <svg>
        # that renders when injected via innerHTML in the settings screen.
        qr.save(
            buf,
            kind="svg",
            scale=4,
            border=2,
            dark="#0f1117",
            light="#ffffff",
            xmldecl=False,
        )
        svg = buf.getvalue().decode("utf-8")
        # segno emits fixed width/height with NO viewBox, so any CSS size larger
        # than that intrinsic size leaves the QR pinned top-left with dead space
        # around it (visible on the Settings → Your phone card, esp. on phones).
        # Replace the fixed dimensions with a viewBox so the QR scales to fill
        # whatever box the CSS gives it. Match on the <svg …> open tag only.
        m = re.match(r"(<svg\b)([^>]*)>", svg)
        if m:
            attrs = m.group(2)
            w = re.search(r'\bwidth="([\d.]+)"', attrs)
            h = re.search(r'\bheight="([\d.]+)"', attrs)
            if w and h:
                attrs = re.sub(r'\s*\b(width|height)="[\d.]+"', "", attrs)
                attrs += f' viewBox="0 0 {w.group(1)} {h.group(1)}"'
                svg = m.group(1) + attrs + ">" + svg[m.end() :]
        return svg
    except Exception:  # noqa: BLE001
        return None


#: Historical name, kept because server.py re-exports it (and _mobile_info calls
#: it back through the server module).
_mobile_svg = qr_svg


def _mobile_info(
    include_tokens: bool = True, ticket: Optional[dict] = None, push: bool = False
) -> dict:
    """Mobile (/m) URLs + a scannable QR + access token for Settings → Your phone.

    Mirrors the startup banner (:func:`_mobile_banner`): the QR encodes the best
    tailnet URL a phone can actually reach (with ``?token=`` baked in when the
    auth gate is on), and is omitted in local-only mode where no phone URL works.
    Without ``include_tokens`` (a caller that may not see this device's own
    token — see :func:`backend.web.core.auth.may_see_own_token`) no token goes
    anywhere: ``token`` is None and the QR is the bare URL.

    ``ticket`` (:func:`mint_ticket`, only for the person at a browser — see
    the ``/api/mobile`` route): the QR's link carries that one-time ticket
    instead of any token, and ``ticket`` says when it dies. Not on the shared
    link, whose scan another device may answer. ``push``: the link may carry
    the ticket's push secret as well (see :func:`_with_ticket`).
    """
    srv = _server()
    port = srv._server_port()
    local_url = "http://127.0.0.1:%d/m" % port
    urls = [{"label": "Local", "url": local_url}]
    note = None
    qr_url = None
    serve_mode = _serve_mode_setting()
    # The owner's login goes into the policy snippet only for a caller that
    # may see it (the same rule as the phone-app step's login).
    shared = _shared_link.status(_shared_link.owner_login() if include_tokens else "")
    shared_url = _shared_link.advertised_url()
    if shared.get("enabled"):
        shared["devices"] = _shared_link_devices(shared["name"])
    if shared_url:
        # The fleet-wide link leads, and is what the QR encodes: it keeps
        # working when this device is off. This device's own URLs stay listed
        # below it (labelled as such) for when you want this machine exactly.
        urls.append({"label": "Shared link", "url": shared_url})
        qr_url = shared_url
    if srv._local_only_mode():
        if serve_mode == "tailscale":
            # The user already flipped the toggle; only the restart is missing.
            note = "Tailscale mode is on — restart the server to apply it."
        else:
            note = "Local mode — turn on tailscale mode for phone access."
    else:
        name, ip = srv._tailscale_info()
        own = "This computer" if shared_url else "Tailscale"
        if name and srv._tailscale_serves_port(port):
            dev_url = "https://%s/m" % name
            urls.append({"label": own, "url": dev_url})
            qr_url = qr_url or dev_url
        elif name or ip:
            if name:
                dev_url = "http://%s:%d/m" % (name, port)
                urls.append({"label": own, "url": dev_url})
                qr_url = qr_url or dev_url
            if ip:
                ip_url = "http://%s:%d/m" % (ip, port)
                urls.append({"label": own + " (IP)", "url": ip_url})
                qr_url = qr_url or ip_url
        else:
            note = "Tailscale not detected — run `tailscale up` for phone access."
    if shared_url:
        note = None  # the shared link works whatever this server is bound to

    tokens = _signin_tokens(bool(shared_url)) if include_tokens else []
    token = (tokens[0] if tokens else "") if include_tokens else None

    qr_target = qr_url  # only tailnet URLs are reachable from a phone
    ticket_out = None
    if qr_target and ticket and not shared_url and tokens:
        qr_target = _with_ticket(qr_target, ticket["ticket"], push=push)
        ticket_out = {"expires_at": ticket["expires_at"], "ttl_s": TICKET_TTL_S}
    elif qr_target and tokens:
        qr_target = _with_tokens(qr_target, tokens)

    return {
        "urls": urls,
        "qr_target": qr_target,
        "qr_svg": srv._mobile_svg(qr_target) if qr_target else None,
        "token": token,
        "local_only": srv._local_only_mode(),
        "serve_mode": serve_mode,
        "note": note,
        "shared": shared,
        "phone_app": _phone_app(bool(include_tokens)),
        "ticket": ticket_out,
        "pairing": pairing_live(),
    }


#: Where a phone gets Tailscale (the page sends iOS/Android to their store).
PHONE_APP_URL = "https://tailscale.com/download"


def _tailscale_login() -> str:
    """The Tailscale account the phone should sign in as: this device's own
    login, else — on a tagged device, which belongs to no login — the one
    person owning the tailnet's untagged devices. ``""`` when unclear."""
    try:
        from backend.web.core import tailnet_trust as _trust

        h = _tailscale_cli.health()
        if h.get("user"):
            return h["user"]
        logins = _trust.status().get("logins") or []
        return logins[0] if len(logins) == 1 else ""
    except Exception:  # noqa: BLE001 — copy only
        return ""


_PHONE_APP_QR: list = []


def _phone_app(include_login: bool) -> dict:
    """Step 1 of phone setup: Tailscale on the phone, signed in to the same
    account — without it the MindFlock QR opens a URL that just hangs."""
    if not _PHONE_APP_QR:
        _PHONE_APP_QR.append(_server()._mobile_svg(PHONE_APP_URL) or "")
    return {
        "url": PHONE_APP_URL,
        "qr_svg": _PHONE_APP_QR[0],
        "login": _tailscale_login() if include_login else "",
    }


def _shared_link_devices(name: str) -> list:
    """The other devices that say they answer the same shared link (from the
    remote-control discovery hello) — the failover set, as far as this device
    can see it. ``[{device, host, reachable}]``."""
    try:
        from backend.web.core import remote as _remote

        return [
            {"device": d["device"], "host": d["host"], "reachable": d["reachable"]}
            for d in _remote.devices_json().get("devices", [])
            if d.get("shared_link") == name
        ]
    except Exception:  # noqa: BLE001
        return []


# --------------------------------------------------------------------------- #
# Paired phones: a one-time ticket in the link, a sign-in of its own per phone
# --------------------------------------------------------------------------- #
# Until now the phone link carried the access token itself (``/m?token=…``):
# whoever saw the QR or the link held the same key as the desktop, and the
# only way to cut one phone off was to rotate the token and sign every
# browser and device out. Here the link carries a TICKET instead: random,
# spent on first use, dead after :data:`TICKET_TTL_S`. Opening it trades the
# ticket for a credential of the phone's own (a keyed ``mf_auth_<hash>``
# cookie, the same shape a guest link's sign-in has), recorded here with a
# name and a last-seen time, and revocable alone.
#
# The auth gate (``core/auth.py``) accepts a phone credential only while the
# person's switch is on (``general.phone_pairing``, Settings → Your phone,
# "Each phone signs in on its own"; ``auth.phone_pairing_on``) and the gate
# itself is on. Otherwise :func:`pairing_live` is False and everything here
# stays dormant: the QR keeps carrying ``?token=`` as before, so no phone can
# be handed a link the gate would refuse.
#
# Stored as ``<config dir>/phones.json`` (``MINDFLOCK_PHONES_FILE`` overrides),
# credentials only as their SHA-256: ``{"phones": {id: {name, hash, created,
# last_seen, via, ua, kind, can_type}}, "revoked": {hash: {word, at}},
# "meta": {...}}``. ``revoked`` remembers a signed-out phone's credential hash
# so its next call can be told "This iPhone was signed out" rather than a bare
# 401 (:func:`signed_out_word`); ``meta`` holds the one-time "on by default"
# decision (:mod:`backend.web.core.mobile_pair`). Tickets live in this
# process's memory only — a restart retires every outstanding one, which is
# what a ten-minute ticket should do anyway.

import hashlib as _hashlib
import secrets as _secrets
import threading as _threading
import time as _time

#: A ticket's life: scanned and opened within ten minutes, or it is dead.
TICKET_TTL_S = 600
#: A ticket with at least this much life left is shown again rather than a
#: new one minted (Settings re-reads its QR every few seconds).
TICKET_REUSE_MIN_S = 60
#: Outstanding tickets kept at most (the oldest go first).
MAX_TICKETS = 20
#: Paired phones kept at most; pairing one more forgets the longest unseen.
MAX_PHONES = 50
#: A phone's last-seen time is written to disk at most this often.
LAST_SEEN_WRITE_S = 60
#: Longest phone name.
MAX_PHONE_NAME = 40
#: Signed-out phones remembered (for "This iPhone was signed out"); the
#: oldest are forgotten first, and none is kept longer than REVOKED_TTL_S.
MAX_REVOKED = 200
REVOKED_TTL_S = 180 * 24 * 3600
#: A phone's kind: "app" paired through the MindFlock app's pair call,
#: "browser" through a link opened in a browser.
PHONE_KINDS = ("app", "browser")

_PHONES_LOCK = _threading.Lock()
#: sha256(ticket) -> {"ticket", "created", "expires", "push_secret"}
_TICKETS: dict = {}
#: sha256(ticket) -> {"push_secret", "expires"} of a ticket a pair call spent,
#: so that pair call can still reach the ticket's push secret
#: (:func:`push_secret_for`). Memory only, dies with the ticket's expiry.
_SPENT_PUSH: dict = {}
_PHONES_CACHE: dict = {
    "mtime": None,
    "path": "",
    "phones": {},
    "revoked": {},
    "meta": {},
}
_SEEN_WRITTEN: dict = {}  # phone id -> when its last_seen last went to disk
#: Bumped whenever this process sees the store change (its own writes, or a
#: re-read of a file another process wrote): what an open phone socket's
#: guard watches (:func:`revision`).
_REVISION = [0]


def revision() -> int:
    """A number that changes whenever this process saw the store change."""
    return _REVISION[0]


def _phones_path() -> str:
    env = os.environ.get("MINDFLOCK_PHONES_FILE", "").strip()
    if env:
        return env
    from backend import config as _config

    return os.path.join(_config.GetConfigDir(), "phones.json")


def _digest(secret: str) -> str:
    return _hashlib.sha256(str(secret).encode("utf-8", "surrogateescape")).hexdigest()


def _clean_phones(doc) -> dict:
    out: dict = {}
    phones = (doc or {}).get("phones") if isinstance(doc, dict) else None
    if not isinstance(phones, dict):
        return out
    for pid, rec in phones.items():
        if not isinstance(rec, dict):
            continue
        h = str(rec.get("hash") or "")
        if len(h) != 64:
            continue
        out[str(pid)] = {
            "name": str(rec.get("name") or "Phone")[:MAX_PHONE_NAME],
            "hash": h,
            "created": float(rec.get("created") or 0),
            "last_seen": float(rec.get("last_seen") or 0),
            "via": "old-link" if rec.get("via") == "old-link" else "ticket",
            "ua": str(rec.get("ua") or "")[:200],
            "kind": "app" if rec.get("kind") == "app" else "browser",
            # Absent (a phone paired before the switch existed) = may type.
            "can_type": rec.get("can_type") is not False,
        }
    return out


def _clean_revoked(doc) -> dict:
    out: dict = {}
    rev = (doc or {}).get("revoked") if isinstance(doc, dict) else None
    if not isinstance(rev, dict):
        return out
    for h, rec in rev.items():
        if not isinstance(h, str) or len(h) != 64 or not isinstance(rec, dict):
            continue
        out[h] = {
            "word": _device_word(str(rec.get("word") or "")),
            "at": float(rec.get("at") or 0),
        }
    return out


def _clean_meta(doc) -> dict:
    meta = (doc or {}).get("meta") if isinstance(doc, dict) else None
    if not isinstance(meta, dict):
        return {}
    # Only plain JSON scalars, short: nothing in here is a secret.
    return {
        str(k)[:40]: v
        for k, v in list(meta.items())[:20]
        if isinstance(v, (str, int, float, bool)) and len(str(v)) <= 200
    }


def _load_phones() -> dict:
    """The paired phones, re-read when the file changed (two servers on one
    config dir see each other's pairings and revokes). Call under the lock.
    ``{}`` when the store can't be resolved (the test suite's home guard)."""
    try:
        path = _phones_path()
        mtime = os.stat(path).st_mtime_ns
    except FileNotFoundError:
        _PHONES_CACHE.update(mtime=None, path=path, phones={}, revoked={}, meta={})
        return _PHONES_CACHE["phones"]
    except OSError:
        return {}
    if _PHONES_CACHE["path"] != path or _PHONES_CACHE["mtime"] != mtime:
        from backend.fsutil import read_json

        doc = read_json(path, {}, expect=dict)
        _REVISION[0] += 1
        _PHONES_CACHE.update(
            mtime=mtime,
            path=path,
            phones=_clean_phones(doc),
            revoked=_clean_revoked(doc),
            meta=_clean_meta(doc),
        )
    return _PHONES_CACHE["phones"]


def _save_phones(
    phones: dict, revoked: Optional[dict] = None, meta: Optional[dict] = None
) -> bool:
    """Write the store (call under the lock, after :func:`_load_phones`).
    ``revoked`` / ``meta`` left None keep what the store holds. False when it
    couldn't."""
    from backend.fsutil import atomic_write_json

    if revoked is None:
        revoked = dict(_PHONES_CACHE.get("revoked") or {})
    if meta is None:
        meta = dict(_PHONES_CACHE.get("meta") or {})
    try:
        path = _phones_path()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        atomic_write_json(
            path,
            {"phones": phones, "revoked": revoked, "meta": meta},
            indent=None,
            mode=0o600,
        )
        _PHONES_CACHE.update(
            mtime=os.stat(path).st_mtime_ns,
            path=path,
            phones=phones,
            revoked=revoked,
            meta=meta,
        )
        _REVISION[0] += 1
        return True
    except OSError:
        return False


def pairing_live() -> bool:
    """Whether phone links carry tickets: the auth gate is on AND the person
    turned phone pairing on (``auth.phone_pairing_on``). With the gate off a
    link carries no secret at all, so there is nothing to trade a ticket
    for."""
    try:
        return _auth.phone_pairing_on() and _auth.auth_enabled()
    except Exception:  # noqa: BLE001
        return False


def _drop_expired(now: float) -> None:
    """Forget dead tickets and the push secrets of spent ones. Call under
    the lock."""
    for table in (_TICKETS, _SPENT_PUSH):
        for k in [k for k, t in table.items() if t["expires"] <= now]:
            del table[k]


def mint_ticket(now: Optional[float] = None) -> dict:
    """A ticket for one phone link: ``{"ticket", "expires_at"}``. One that
    still has :data:`TICKET_REUSE_MIN_S` to live is handed out again (so a
    screen that re-reads its QR doesn't mint a pile of them).

    Each ticket is made with a push secret (32 random bytes) that lives in
    the same in-memory entry, dies with it, and is never in the answer: only
    the pairing link may carry it (:func:`push_secret_for`,
    :func:`backend.web.core.mobile_pair.pair_link`). A ticket handed out
    again keeps its secret."""
    now = _time.time() if now is None else now
    with _PHONES_LOCK:
        _drop_expired(now)
        fresh = sorted(_TICKETS.values(), key=lambda t: t["created"])
        if fresh and fresh[-1]["expires"] - now >= TICKET_REUSE_MIN_S:
            t = fresh[-1]
            return {"ticket": t["ticket"], "expires_at": t["expires"]}
        while len(_TICKETS) >= MAX_TICKETS:
            oldest = min(_TICKETS, key=lambda k: _TICKETS[k]["created"])
            del _TICKETS[oldest]
        ticket = _secrets.token_urlsafe(24)
        _TICKETS[_digest(ticket)] = {
            "ticket": ticket,
            "created": now,
            "expires": now + TICKET_TTL_S,
            "push_secret": _secrets.token_bytes(32),
        }
        return {"ticket": ticket, "expires_at": now + TICKET_TTL_S}


def push_secret_for(ticket: str, now: Optional[float] = None) -> Optional[bytes]:
    """The 32-byte push secret made with ``ticket`` (relay/CONTRACT.md §2.6),
    or None when the ticket is unknown or expired. Still there after the
    pair call spent the ticket, until the ticket would have expired, so that
    pair call can check the phone's push key (a later ticket). Never log or
    return it in an answer of its own."""
    if not ticket or len(str(ticket)) > 128:
        return None
    now = _time.time() if now is None else now
    with _PHONES_LOCK:
        _drop_expired(now)
        d = _digest(ticket)
        t = _TICKETS.get(d) or _SPENT_PUSH.get(d)
        return None if t is None else t.get("push_secret")


def phone_name(user_agent: str) -> str:
    """A phone's default name from its browser's User-Agent: "iPhone ·
    Safari", "Android · Chrome", … (renamed by the person if they like)."""
    ua = str(user_agent or "")
    if "iPad" in ua:
        dev = "iPad"
    elif "iPhone" in ua:
        dev = "iPhone"
    elif "Android" in ua:
        dev = "Android"
    elif "Mac OS X" in ua or "Macintosh" in ua:
        dev = "Mac"
    elif "Windows" in ua:
        dev = "Windows"
    elif "Linux" in ua:
        dev = "Linux"
    else:
        dev = "Phone"
    if "SamsungBrowser" in ua:
        app = "Samsung Internet"
    elif "Firefox" in ua or "FxiOS" in ua:
        app = "Firefox"
    elif "EdgA" in ua or "Edg/" in ua or "EdgiOS" in ua:
        app = "Edge"
    elif "CriOS" in ua or "Chrome" in ua:
        app = "Chrome"
    elif "Safari" in ua:
        app = "Safari"
    else:
        app = ""
    return (dev + " · " + app) if app else dev


def clean_phone_name(name) -> str:
    """A person-given phone name: control characters read as spaces,
    whitespace collapsed, at most :data:`MAX_PHONE_NAME` long. ``""`` when
    nothing is left."""
    text = "".join(ch if ch.isprintable() else " " for ch in str(name or ""))
    return " ".join(text.split())[:MAX_PHONE_NAME]


def _add_phone(
    phones: dict,
    credential: str,
    user_agent: str,
    via: str,
    now: float,
    kind: str = "browser",
    name: str = "",
    evicted: Optional[list] = None,
) -> dict:
    """Record a new phone (call under the lock); the longest unseen goes when
    the store is full (its id appended to ``evicted``, whose push record the
    caller forgets once the store is saved: :func:`_forget_push`). Returns
    its public record."""
    while len(phones) >= MAX_PHONES:
        stale = min(
            phones, key=lambda k: phones[k]["last_seen"] or phones[k]["created"]
        )
        del phones[stale]
        if evicted is not None:
            evicted.append(stale)
    pid = _secrets.token_hex(6)
    phones[pid] = {
        "name": clean_phone_name(name) or phone_name(user_agent),
        "hash": _digest(credential),
        "created": now,
        "last_seen": now,
        "via": via,
        "ua": str(user_agent or "")[:200],
        "kind": kind if kind in PHONE_KINDS else "browser",
        "can_type": True,
    }
    _SEEN_WRITTEN[pid] = now
    return _public_phone(pid, phones[pid])


def _forget_push(pids) -> None:
    """Phones that are no longer paired lose their push record in the same
    action (:func:`backend.web.core.push_pairs.delete`, which hands a record
    with keys to the unregister hook once). Call with no lock held."""
    if not pids:
        return
    from backend.web.core import push_pairs as _push_pairs

    for pid in pids:
        _push_pairs.delete(pid)


def spend_ticket(ticket: str, now: Optional[float] = None) -> Optional[dict]:
    """Retire ``ticket`` for good and return ``{"push_secret": bytes|None}``,
    or None when it is unknown, spent or expired. One call wins a ticket:
    a second (concurrent or later) gets None. Its push secret stays
    reachable (:func:`push_secret_for`) until the ticket would have expired.
    The pair call spends the ticket BEFORE it checks the push proof, so a
    refused attempt has used the code up (no guessing at one code)."""
    if not ticket or len(str(ticket)) > 128:
        return None
    now = _time.time() if now is None else now
    with _PHONES_LOCK:
        t = _TICKETS.pop(_digest(ticket), None)
        if t is None or t["expires"] <= now:
            return None
        if t.get("push_secret") is not None:
            _SPENT_PUSH[_digest(ticket)] = {
                "push_secret": t["push_secret"],
                "expires": t["expires"],
            }
            while len(_SPENT_PUSH) > MAX_TICKETS:
                oldest = min(_SPENT_PUSH, key=lambda k: _SPENT_PUSH[k]["expires"])
                del _SPENT_PUSH[oldest]
        return {"push_secret": t.get("push_secret")}


def add_ticket_phone(
    user_agent: str = "",
    now: Optional[float] = None,
    *,
    kind: str = "browser",
    name: str = "",
):
    """Record a phone that spent a ticket (:func:`spend_ticket`) and make
    its credential: ``(credential, phone)``, or None when the store can't be
    written."""
    now = _time.time() if now is None else now
    evicted: list = []
    with _PHONES_LOCK:
        phones = dict(_load_phones())
        credential = _secrets.token_urlsafe(32)
        phone = _add_phone(
            phones,
            credential,
            user_agent,
            "ticket",
            now,
            kind=kind,
            name=name,
            evicted=evicted,
        )
        if not _save_phones(phones):
            return None
    _forget_push(evicted)
    return credential, phone


def redeem_ticket(
    ticket: str,
    user_agent: str = "",
    now: Optional[float] = None,
    *,
    kind: str = "browser",
    name: str = "",
):
    """Trade ``ticket`` for a phone credential: ``(credential, phone)``, or
    None when it is unknown, spent or expired. The ticket is retired either
    way — a second open of the same link gets nothing. ``kind`` / ``name``:
    what the pair call (:mod:`backend.web.core.mobile_pair`) says the phone
    is; a browser link leaves them to the User-Agent."""
    now = _time.time() if now is None else now
    if spend_ticket(ticket, now) is None:
        return None
    return add_ticket_phone(user_agent, now, kind=kind, name=name)


def adopt_old_link(user_agent: str = "", now: Optional[float] = None):
    """Move a phone signed in with the shared access token (an old
    ``/m?token=`` link) onto a credential of its own: ``(credential,
    phone)``, or None when the store can't be written."""
    now = _time.time() if now is None else now
    evicted: list = []
    with _PHONES_LOCK:
        phones = dict(_load_phones())
        credential = _secrets.token_urlsafe(32)
        phone = _add_phone(
            phones, credential, user_agent, "old-link", now, evicted=evicted
        )
        if not _save_phones(phones):
            return None
    _forget_push(evicted)
    return credential, phone


def _phone_id_for(credential: str, phones: dict) -> Optional[str]:
    if not credential or len(str(credential)) > 256:
        return None
    h = _digest(credential)
    for pid, rec in phones.items():
        if _hmac_eq(rec["hash"], h):
            return pid
    return None


def _hmac_eq(a: str, b: str) -> bool:
    import hmac

    return hmac.compare_digest(
        a.encode("ascii", "replace"), b.encode("ascii", "replace")
    )


def phone_for(candidate, now: Optional[float] = None) -> Optional[dict]:
    """The paired phone whose credential ``candidate`` is — its public record
    (``id``, ``name``, ``kind``, ``can_type``…) — or None. What the auth gate
    asks for each cookie and the bearer. Notes the phone as seen (written to
    disk at most every :data:`LAST_SEEN_WRITE_S`). Never raises."""
    if not candidate:
        return None
    try:
        now = _time.time() if now is None else now
        with _PHONES_LOCK:
            phones = _load_phones()
            pid = _phone_id_for(str(candidate), phones)
            if pid is None:
                return None
            phones[pid]["last_seen"] = now
            if now - _SEEN_WRITTEN.get(pid, 0) >= LAST_SEEN_WRITE_S:
                _SEEN_WRITTEN[pid] = now
                _save_phones(dict(phones))
            return _public_phone(pid, phones[pid])
    except Exception:  # noqa: BLE001 — the request path must never break
        return None


def phone_by_id(pid: str) -> Optional[dict]:
    """Phone ``pid``'s public record, re-read from the store, or None when it
    is not (or no longer) paired. Never raises."""
    try:
        with _PHONES_LOCK:
            phones = _load_phones()
            rec = phones.get(str(pid))
            return _public_phone(str(pid), rec) if rec else None
    except Exception:  # noqa: BLE001
        return None


def phone_credential_valid(candidate, now: Optional[float] = None) -> bool:
    """Whether ``candidate`` is a paired phone's credential
    (:func:`phone_for`). Never raises."""
    return phone_for(candidate, now) is not None


def phones_from_cookies(headers) -> list:
    """The ids of the paired phones whose credential this request's cookies
    carry (one browser is one phone; usually zero or one)."""
    try:
        cands = _auth._cookies_from(headers or [])
    except Exception:  # noqa: BLE001
        return []
    with _PHONES_LOCK:
        phones = _load_phones()
        found = []
        for c in cands:
            pid = _phone_id_for(c, phones)
            if pid and pid not in found:
                found.append(pid)
        return found


def _public_phone(pid: str, rec: dict) -> dict:
    return {
        "id": pid,
        "name": rec["name"],
        "created": rec["created"],
        "last_seen": rec["last_seen"],
        "via": rec["via"],
        "kind": rec.get("kind", "browser"),
        "can_type": rec.get("can_type", True) is not False,
    }


def paired_ids() -> Optional[set]:
    """The ids of the phones paired now, from the file itself; None when it
    is missing or can't be read (that says nothing about who is paired: a
    phone is paired by writing it, and the last one signing out leaves an
    empty list). For the push sender: a phone that is not in it gets no
    card, and None sends nothing and deletes nothing."""
    try:
        with open(_phones_path(), "rb") as f:
            doc = json.loads(f.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 - missing, unreadable, damaged, no path
        return None
    return set(_clean_phones(doc)) if isinstance(doc, dict) else None


def list_phones() -> list:
    """Every paired phone, most recently seen first."""
    with _PHONES_LOCK:
        phones = _load_phones()
        rows = [_public_phone(pid, rec) for pid, rec in phones.items()]
    rows.sort(key=lambda r: -(r["last_seen"] or r["created"]))
    return rows


def rename_phone(pid: str, name: str) -> Optional[dict]:
    """Give phone ``pid`` a name; its record, or None when unknown/unsaved."""
    name = clean_phone_name(name)
    if not name:
        return None
    with _PHONES_LOCK:
        phones = dict(_load_phones())
        if pid not in phones:
            return None
        phones[pid] = dict(phones[pid], name=name)
        if not _save_phones(phones):
            return None
        return _public_phone(pid, phones[pid])


def set_can_type(pid: str, on: bool) -> Optional[dict]:
    """Phone ``pid`` may type in terminals (``on``) or only answer and send;
    its record, or None when unknown/unsaved."""
    with _PHONES_LOCK:
        phones = dict(_load_phones())
        if pid not in phones:
            return None
        phones[pid] = dict(phones[pid], can_type=bool(on))
        if not _save_phones(phones):
            return None
        return _public_phone(pid, phones[pid])


def _device_word(word: str) -> str:
    return word if word in ("iPhone", "iPad") else "phone"


def _word_for(rec: dict) -> str:
    """ "iPhone" / "iPad" / "phone": what the signed-out line calls it."""
    text = "%s %s" % (rec.get("ua") or "", rec.get("name") or "")
    if rec.get("kind") == "app" or "iPhone" in text:
        return "iPad" if "iPad" in text else "iPhone"
    return "iPad" if "iPad" in text else "phone"


def revoke_phone(pid: str, now: Optional[float] = None) -> bool:
    """Forget phone ``pid``: its credential stops working on its next
    request, and that request is told the phone was signed out
    (:func:`signed_out_word`). The other phones are untouched. Its push
    record goes in the same action (:func:`_forget_push`: the unregister
    hook once, then the keys). False when unknown/unsaved."""
    now = _time.time() if now is None else now
    if not _revoke_phone(pid, now):
        return False
    _forget_push([pid])
    return True


def _revoke_phone(pid: str, now: float) -> bool:
    with _PHONES_LOCK:
        phones = dict(_load_phones())
        if pid not in phones:
            return False
        rec = phones.pop(pid)
        _SEEN_WRITTEN.pop(pid, None)
        revoked = {
            h: r
            for h, r in (_PHONES_CACHE.get("revoked") or {}).items()
            if now - r["at"] < REVOKED_TTL_S
        }
        revoked[rec["hash"]] = {"word": _word_for(rec), "at": now}
        while len(revoked) > MAX_REVOKED:
            del revoked[min(revoked, key=lambda h: revoked[h]["at"])]
        return _save_phones(phones, revoked=revoked)


def signed_out_word(candidates, now: Optional[float] = None) -> Optional[str]:
    """``"iPhone"`` / ``"iPad"`` / ``"phone"`` when one of ``candidates`` (the
    cookies and bearer a refused request carried) is the credential of a
    phone that was signed out on the computer, else None. Each stored hash is
    compared in constant time. Never raises."""
    try:
        cands = [str(c) for c in candidates if c and len(str(c)) <= 256][:8]
        if not cands:
            return None
        now = _time.time() if now is None else now
        with _PHONES_LOCK:
            _load_phones()
            revoked = dict(_PHONES_CACHE.get("revoked") or {})
        hashes = [_digest(c) for c in cands]
        word = None
        for h_stored, rec in revoked.items():
            if now - rec["at"] >= REVOKED_TTL_S:
                continue
            for h in hashes:
                if _hmac_eq(h_stored, h) and word is None:
                    word = rec["word"]
        return word
    except Exception:  # noqa: BLE001
        return None


def pairing_meta() -> dict:
    """The store's ``meta`` (the one-time default decision). A copy."""
    with _PHONES_LOCK:
        _load_phones()
        return dict(_PHONES_CACHE.get("meta") or {})


def store_exists() -> bool:
    """Whether ``phones.json`` exists (a phone was ever paired here)."""
    try:
        return os.path.exists(_phones_path())
    except Exception:  # noqa: BLE001
        return False


def set_pairing_meta(**fields) -> bool:
    """Merge ``fields`` into the store's ``meta``. False when unsaved."""
    with _PHONES_LOCK:
        phones = dict(_load_phones())
        meta = dict(_PHONES_CACHE.get("meta") or {})
        meta.update(fields)
        return _save_phones(phones, meta=_clean_meta({"meta": meta}))


def _with_ticket(url: str, ticket: str, push: bool = False) -> str:
    """The pairing link for ``ticket`` on the phone URL ``url`` (``…/m``):
    ``…/pair#<ticket>.<fingerprint>``, the secret in the fragment so it never
    reaches a server log or a proxy (:func:`backend.web.core.mobile_pair.pair_link`).
    ``push``: the caller is the person at this computer itself
    (:func:`backend.web.core.mobile_pair.at_this_computer`), so the link may
    also carry the ticket's push secret; ``pair_link`` adds it only on this
    computer's own https address."""
    from backend.web.core import mobile_pair as _mobile_pair

    secret = push_secret_for(ticket) if push else None
    return _mobile_pair.pair_link(url, ticket, push_secret=secret)


def phone_link(ticket: dict, push: bool = False) -> Optional[dict]:
    """The QR for a ticket on this device's own phone URL: ``{"url",
    "qr_svg", "expires_at"}``, or None when no phone can reach this server
    (local mode, no tailnet). Never the shared link: a ticket is good on the
    device that minted it, and the shared link may be answered by another.
    ``push``: see :func:`_with_ticket`."""
    if _shared_link.advertised_url():
        return None
    url, live = tailnet_url()
    if not url or not live:
        return None
    target = _with_ticket(url, ticket["ticket"], push=push)
    return {
        "url": target,
        "qr_svg": _server()._mobile_svg(target),
        "expires_at": ticket["expires_at"],
    }
