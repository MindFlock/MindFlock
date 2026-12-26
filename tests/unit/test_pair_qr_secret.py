"""The push secret in the pairing QR (relay/CONTRACT.md §2.6).

``https://<host>/pair#<ticket>.<fingerprint>.<push secret>``: 32 random bytes
made with the ticket (``mobile_access.mint_ticket``), kept with it in memory
only, added to the link only for the person at this computer itself
(``mobile_pair.at_this_computer``) on this computer's own https address
(``mobile_pair.own_https_url``) with a fingerprint. The ``/pair`` page hands
the whole fragment to the app and only the ticket to the web path. Every
condition has a test of its own; the look-alike loopback requests (``tailscale
serve``, a shared link, a reverse proxy, another MindFlock, the device tunnel)
get no secret. Scratch homes only; nothing here runs the real ``tailscale``.
"""

from __future__ import annotations

import collections
import json
import logging
import os
import re
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import auth
from backend.web.core import mobile_access as ma
from backend.web.core import mobile_pair as mp
from backend.web.server import app

BROWSER = {"sec-fetch-site": "same-origin", "sec-fetch-mode": "cors"}
APP_UA = "MindFlock/1.0 CFNetwork/3826 Darwin/25.0.0"
OWNER = "OWNER-TOKEN-0123456789"
HERE = "http://127.0.0.1:8765"
LOOPBACK = ("127.0.0.1", 50123)
#: The link forms the app reads.
LINK_RE = re.compile(
    r"^https://box\.ts\.net/pair#([A-Za-z0-9_-]{16,128})\.([0-9a-f]{32})"
    r"(?:\.([0-9a-f]{64}))?$"
)


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PHONES_FILE", str(tmp_path / "phones.json"))
    monkeypatch.setenv("MINDFLOCK_PEER_HOME", str(tmp_path / "peer"))
    monkeypatch.setattr(ma, "_TICKETS", {})
    monkeypatch.setattr(ma, "_SPENT_PUSH", {})
    monkeypatch.setattr(ma, "_SEEN_WRITTEN", {})
    monkeypatch.setattr(
        ma,
        "_PHONES_CACHE",
        {"mtime": None, "path": "", "phones": {}, "revoked": {}, "meta": {}},
    )
    monkeypatch.setattr(mp, "_IDENT_CACHE", {"dir": None, "ident": None, "tls": None})
    monkeypatch.setattr(mp, "_RATE", collections.OrderedDict())
    monkeypatch.setattr(mp, "_RATE_TOTAL", {})
    monkeypatch.setattr(mp, "_ADDR_CACHE", {"at": None, "value": None})
    return tmp_path / "phones.json"


@pytest.fixture
def gate(monkeypatch):
    """The real gate on, phone pairing on, this computer at
    ``https://box.ts.net/m`` with port 443 on that name proxying to this
    server (what Make reachable sets up)."""
    from backend.config import settings as settings_store
    from backend.web.core import tailnet_trust

    monkeypatch.setattr(auth, "auth_enabled", lambda: True)
    monkeypatch.setattr(auth, "get_token", lambda: OWNER)
    monkeypatch.setattr(auth, "_configured_token", lambda: OWNER)

    async def untrusted(scope):
        return False

    monkeypatch.setattr(tailnet_trust, "request_trusted", untrusted)
    monkeypatch.setattr(ma._shared_link, "advertised_url", lambda: None)
    monkeypatch.setattr(ma, "tailnet_url", lambda: ("https://box.ts.net/m", True))
    monkeypatch.setattr(mp, "addresses", lambda: (["https://box.ts.net"], []))
    monkeypatch.setattr(server, "_mobile_svg", lambda d: "<svg>%s</svg>" % d)
    settings_store.update_settings(general={"phone_pairing": True})
    assert ma.pairing_live() is True


def _here(**kw) -> TestClient:
    """The person's browser on this computer: a loopback socket, ``Host``
    127.0.0.1, signed in with this computer's own token."""
    c = TestClient(
        app, base_url=kw.pop("base_url", HERE), client=kw.pop("client", LOOPBACK)
    )
    c.cookies.set("mf_auth", OWNER)
    return c


def _qr(client, headers=None) -> str:
    r = client.post("/api/mobile/ticket", headers=dict(BROWSER, **(headers or {})))
    assert r.status_code == 200, r.text
    return r.json()["url"]


def _parts(url: str):
    m = LINK_RE.match(url)
    assert m, url
    return m.group(1), m.group(2), m.group(3)


def _secret_of(url: str) -> str:
    return _parts(url)[2]


def _scope(headers=None, client=LOOPBACK, host="127.0.0.1:8765", **extra) -> dict:
    h = [(b"host", host.encode())] if host else []
    h += [(b"sec-fetch-site", b"same-origin")]
    h += [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    scope = {"type": "http", "method": "GET", "path": "/api/mobile", "headers": h}
    if client is not None:
        scope["client"] = client
        scope["mf_peer"] = client
    scope.update(extra)
    return scope


# --- the store: made with the ticket, in memory, same life ---------------------- #
def test_each_ticket_is_made_with_its_own_32_byte_secret_in_its_entry():
    a = ma.mint_ticket(now=0)
    entry = next(iter(ma._TICKETS.values()))
    assert isinstance(entry["push_secret"], bytes) and len(entry["push_secret"]) == 32
    # Never in what mint_ticket hands out.
    assert set(a) == {"ticket", "expires_at"}
    assert ma.push_secret_for(a["ticket"], now=1) == entry["push_secret"]
    b = ma.mint_ticket(now=545)  # under a minute left on a: a new ticket
    assert b["ticket"] != a["ticket"]
    assert ma.push_secret_for(b["ticket"], now=546) != entry["push_secret"]


def test_a_ticket_shown_again_keeps_its_secret_and_both_die_together():
    a = ma.mint_ticket(now=0)
    s = ma.push_secret_for(a["ticket"], now=0)
    assert ma.mint_ticket(now=500)["ticket"] == a["ticket"]
    assert ma.push_secret_for(a["ticket"], now=500) == s
    assert ma.push_secret_for(a["ticket"], now=600) is None  # expired with it
    assert ma.push_secret_for("", now=0) is None
    assert ma.push_secret_for("x" * 500, now=0) is None
    assert ma.push_secret_for("unknown-ticket-123456", now=0) is None


def test_the_pair_call_that_spends_the_ticket_can_still_reach_its_secret():
    t = ma.mint_ticket(now=0)
    s = ma.push_secret_for(t["ticket"], now=0)
    assert ma.redeem_ticket(t["ticket"], APP_UA, now=10) is not None
    # Retired as before: no second redeem, no reuse by a new QR...
    assert ma.redeem_ticket(t["ticket"], APP_UA, now=11) is None
    assert ma._TICKETS == {}
    # ...but the secret is there for that pair call until the ticket's expiry.
    assert ma.push_secret_for(t["ticket"], now=11) == s
    assert ma.push_secret_for(t["ticket"], now=600) is None
    assert ma._SPENT_PUSH == {}


def test_a_new_qr_after_the_old_code_was_used_has_a_new_ticket_and_secret(gate):
    here = _here()
    first = _qr(here)
    ticket, _fp, secret = _parts(first)
    assert secret
    r = TestClient(app).post(
        "/api/mobile/pair", json={"ticket": ticket}, headers={"user-agent": APP_UA}
    )
    assert r.status_code == 200, r.text
    second = _qr(here)
    t2, _fp2, s2 = _parts(second)
    assert t2 != ticket and s2 and s2 != secret
    # The pair call can reach the spent ticket's secret, the one the QR held.
    assert ma.push_secret_for(ticket).hex() == secret


# --- rule 2: the link forms, and when each is served ----------------------------- #
def test_the_person_at_this_computer_gets_the_third_part(gate):
    url = _qr(_here())
    ticket, fp, secret = _parts(url)
    assert secret == ma.push_secret_for(ticket).hex()
    assert fp == mp._identity().fingerprint().hex()
    assert "?" not in url  # fragment only, never the query


def test_the_settings_screen_qr_carries_it_too_and_only_in_the_link_and_svg(
    gate, monkeypatch
):
    monkeypatch.setattr(ma, "_signin_tokens", lambda shared: [OWNER])
    monkeypatch.setattr(ma._shared_link, "status", lambda login: {})
    monkeypatch.setattr(server, "_local_only_mode", lambda: False)
    monkeypatch.setattr(server, "_tailscale_info", lambda: ("box.ts.net", None))
    monkeypatch.setattr(server, "_tailscale_serves_port", lambda p: True)
    monkeypatch.setattr(ma, "_phone_app", lambda inc: {})
    r = _here().get("/api/mobile", headers=BROWSER)
    assert r.status_code == 200, r.text
    j = r.json()
    secret = _secret_of(j["qr_target"])
    assert secret and secret in j["qr_svg"]
    rest = {k: v for k, v in j.items() if k not in ("qr_target", "qr_svg")}
    assert secret not in json.dumps(rest)
    # The same screen read from elsewhere with the same cookie: no secret.
    r = _here(client=("100.64.0.7", 5000), base_url="https://box.ts.net").get(
        "/api/mobile", headers=BROWSER
    )
    j = r.json()
    assert j["qr_target"] and _secret_of(j["qr_target"]) is None


def test_an_answer_with_the_link_is_never_cached(gate):
    here = _here()
    for resp in (
        here.post("/api/mobile/ticket", headers=BROWSER),
        here.get("/api/mobile", headers=BROWSER),
    ):
        assert resp.status_code == 200
        assert resp.headers["cache-control"] == "no-store"


def test_a_cookie_with_the_own_token_from_elsewhere_is_not_enough(gate):
    c = TestClient(app)  # the test client: not loopback
    c.cookies.set("mf_auth", OWNER)
    assert _secret_of(_qr(c)) is None


@pytest.mark.parametrize(
    "headers",
    [
        {"x-forwarded-for": "100.64.0.7"},  # tailscale serve, a reverse proxy
        {"x-forwarded-proto": "https"},
        {"x-forwarded-host": "box.ts.net"},
        {"forwarded": "for=100.64.0.7"},
        {"x-real-ip": "100.64.0.7"},
        {"via": "1.1 proxy"},
        {"tailscale-user-login": "ethan@example.com"},  # tailscale serve / shared link
        {"tailscale-headers-info": "https://tailscale.com/s/serve-headers"},
        {"cf-connecting-ip": "203.0.113.5"},  # a tunnel in front
        {"x-mindflock-remote": "1"},  # another MindFlock relaying
    ],
    ids=lambda h: next(iter(h)),
)
def test_a_loopback_request_through_something_gets_no_secret(gate, headers):
    """Each looks like the person at this computer (loopback socket, Host
    127.0.0.1, own cookie) but something stands in between."""
    r = _here().post("/api/mobile/ticket", headers=dict(BROWSER, **headers))
    if r.status_code == 200:
        assert _secret_of(r.json()["url"]) is None
    else:
        assert r.status_code == 403
    assert mp.at_this_computer(_scope(headers)) is False


def test_a_loopback_socket_with_the_tailnet_host_gets_no_secret(gate):
    """``tailscale serve`` keeps the phone's Host (box.ts.net); a DNS
    rebinding page names its own host."""
    for base in ("https://box.ts.net", "http://evil.example:8765"):
        r = _here(base_url=base).post("/api/mobile/ticket", headers=BROWSER)
        if r.status_code == 200:
            assert _secret_of(r.json()["url"]) is None
    assert mp.at_this_computer(_scope(host="box.ts.net")) is False
    assert mp.at_this_computer(_scope(host="evil.example:8765")) is False
    assert mp.at_this_computer(_scope(host="")) is False


def test_the_device_tunnel_is_not_this_computer(gate, monkeypatch):
    assert mp.at_this_computer(_scope(mf_tunnel=True)) is False
    from backend.peer import tunnel_peers

    monkeypatch.setattr(tunnel_peers, "is_tunneled", lambda peer: True)
    assert mp.at_this_computer(_scope()) is False
    assert _secret_of(_qr(_here())) is None


def test_the_socket_and_client_must_both_be_loopback():
    assert mp.at_this_computer(_scope()) is True  # the baseline
    assert mp.at_this_computer(_scope(client=("100.64.0.7", 5))) is False
    s = _scope()
    s["client"] = ("100.64.0.7", 5)  # rewritten after the socket was recorded
    assert mp.at_this_computer(s) is False
    s = _scope()
    s["mf_peer"] = ("100.64.0.7", 5)
    assert mp.at_this_computer(s) is False
    assert mp.at_this_computer(_scope(client=None)) is False


def test_a_bearer_an_agent_or_a_websocket_is_not_the_persons_browser():
    assert mp.at_this_computer(_scope({"authorization": "Bearer x"})) is False
    s = _scope()
    s["headers"] = [h for h in s["headers"] if h[0] != b"sec-fetch-site"]
    assert mp.at_this_computer(s) is False  # curl, urllib
    assert mp.at_this_computer(_scope({"sec-fetch-site": "cross-site"})) is False
    assert mp.at_this_computer(_scope(type="websocket")) is False


def test_an_origin_elsewhere_is_not_this_computer():
    assert mp.at_this_computer(_scope({"origin": "http://127.0.0.1:8765"})) is True
    assert mp.at_this_computer(_scope({"origin": "https://box.ts.net"})) is False
    assert mp.at_this_computer(_scope({"origin": "null"})) is False


def test_at_this_computer_never_raises():
    assert mp.at_this_computer({}) is False
    assert mp.at_this_computer({"type": "http", "headers": None}) is False


def test_plain_http_gets_no_secret(gate, monkeypatch):
    monkeypatch.setattr(ma, "tailnet_url", lambda: ("http://box.ts.net:8765/m", True))
    url = _qr(_here())
    assert url.startswith("http://box.ts.net:8765/pair#")
    assert len(url.split("#", 1)[1].split(".")) == 2


def test_https_not_served_by_this_mindflock_gets_no_secret(gate, monkeypatch):
    # tailscale serve answers https://box.ts.net, but not as MindFlock's own
    # root (another app, another port or path): addresses() lists no https.
    monkeypatch.setattr(mp, "addresses", lambda: ([], ["http://box.ts.net:8765"]))
    assert _secret_of(_qr(_here())) is None


def test_own_https_url_is_this_computers_name_only(gate, monkeypatch):
    assert mp.own_https_url("https://box.ts.net/m") is True
    assert mp.own_https_url("https://BOX.ts.net./m") is True
    assert mp.own_https_url("https://box.ts.net:443/m") is True
    assert mp.own_https_url("http://box.ts.net/m") is False
    assert mp.own_https_url("https://box.ts.net:8443/m") is False
    assert mp.own_https_url("https://other.ts.net/m") is False
    assert mp.own_https_url("https://u:p@box.ts.net/m") is False
    assert mp.own_https_url("https://box.ts.net.evil.example/m") is False
    assert mp.own_https_url("") is False
    # The shared link's name (a Tailscale Service another device may answer).
    monkeypatch.setattr(
        ma._shared_link, "advertised_url", lambda: "https://box.ts.net/m"
    )
    assert mp.own_https_url("https://box.ts.net/m") is False


def test_the_shared_link_never_carries_a_ticket_or_secret(gate, monkeypatch):
    monkeypatch.setattr(
        ma._shared_link, "advertised_url", lambda: "https://mindflock.tail.ts.net/m"
    )
    r = _here().post("/api/mobile/ticket", headers=BROWSER)
    assert r.status_code == 409


def test_no_fingerprint_no_secret(gate, monkeypatch):
    monkeypatch.setattr(mp, "fingerprint_hex", lambda: "")
    url = _qr(_here())
    frag = url.split("#", 1)[1]
    assert "." not in frag and re.fullmatch(r"[A-Za-z0-9_-]{16,128}", frag)


def test_pair_link_adds_only_a_32_byte_secret():
    url = "https://box.ts.net/m"
    with pytest.MonkeyPatch.context() as m:
        m.setattr(mp, "fingerprint_hex", lambda: "ab" * 16)
        m.setattr(mp, "own_https_url", lambda u: True)
        assert mp.pair_link(url, "T" * 20).count(".") == 3  # box.ts + fp
        assert mp.pair_link(url, "T" * 20, b"\x01" * 31).count(".") == 3
        assert mp.pair_link(url, "T" * 20, "01" * 32).count(".") == 3
        got = mp.pair_link(url, "T" * 20, b"\x01" * 32)
        assert got == "https://box.ts.net/pair#%s.%s.%s" % (
            "T" * 20,
            "ab" * 16,
            "01" * 32,
        )


def test_the_start_up_banner_never_carries_the_secret(gate, monkeypatch):
    seen = []
    srv = type("S", (), {"_qr_lines": staticmethod(lambda d: seen.append(d) or "QR")})
    ma._banner_ticket(srv, "https://box.ts.net/m", OWNER)
    assert seen and all(d.count(".") <= 3 for d in seen)
    (entry,) = ma._TICKETS.values()
    assert entry["push_secret"].hex() not in seen[0]


# --- rule 4: the pair call checks push fields before it pairs (T-151) ------------ #
def _proved(secret_hex: str, uid: bytes = b"\x2a" * 16) -> dict:
    """A phone's push fields with a real proof for ``secret_hex`` (§2.6.2)."""
    import hashlib
    import hmac

    from backend.web.core import push_e2e

    pub = push_e2e.public_bytes(push_e2e.new_private())
    mac = hmac.new(
        bytes.fromhex(secret_hex),
        b"mindflock-push/v2|phone key|" + pub + uid,
        hashlib.sha256,
    ).hexdigest()
    return {
        "phone_uid": uid.hex(),
        "push_public_key": pub.hex(),
        "push_key_proof": mac,
        "push_contract": 3,
    }


def test_the_pair_call_refuses_push_fields_that_do_not_match_the_qr(gate):
    """Until T-151 the pair call ignored push fields; now a key and proof
    that do not match the QR's secret refuse the whole pairing (relay/
    CONTRACT.md §2.7 row 7): 403 with exactly ``{"error": "pair_refused"}``,
    no credential, nothing echoed."""
    ticket, _fp, secret = _parts(_qr(_here()))
    pub, proof = "ab" * 32, "cd" * 32
    r = TestClient(app).post(
        "/api/mobile/pair",
        json={
            "ticket": ticket,
            "name": "Ethan's iPhone",
            "phone_uid": "2a" * 16,
            "push_public_key": pub,
            "push_key_proof": proof,
            "push_contract": 3,
        },
        headers={"user-agent": APP_UA},
    )
    assert r.status_code == 403, r.text
    assert r.content == b'{"error":"pair_refused"}'
    assert ma.list_phones() == []
    assert pub not in r.text and proof not in r.text and secret not in r.text


# --- the secret goes nowhere else ------------------------------------------------- #
def test_the_secret_is_in_no_log_store_or_other_answer(gate, store, caplog):
    from backend.config.settings import settings_path

    caplog.set_level(logging.DEBUG)
    here = _here()
    ticket, _fp, secret = _parts(_qr(here))
    raw = ma.push_secret_for(ticket)
    answers = []
    r = here.get("/api/mobile/pairing", headers=BROWSER)
    answers.append(r.text)
    r = TestClient(app).post(
        "/api/mobile/pair",
        json={"ticket": ticket, **_proved(secret)},
        headers={"user-agent": APP_UA},
    )
    assert r.status_code == 200
    assert r.json()["push_contract"] == 3 and "push_key_proof" in r.json()
    answers.append(r.text)
    cred = r.json()["credential"]
    r = here.get("/api/mobile/phones", headers=BROWSER)
    assert r.status_code == 200, r.text
    answers.append(r.text)
    r = TestClient(app).get(
        "/api/mobile/hello?nonce=" + "n" * 24,
        headers={"authorization": "Bearer " + cred},
    )
    assert r.status_code == 200, r.text
    answers.append(r.text)
    r = here.get("/api/mobile/pairing", headers=BROWSER)
    answers.append(r.text)
    for text in answers:
        assert secret not in text and secret.upper() not in text
    from backend.web.core import push_pairs

    files = [store, settings_path(), push_pairs.path()]
    assert os.path.exists(push_pairs.path())  # the pairing's keys are there
    for path in files:
        try:
            data = open(path, "rb").read()
        except FileNotFoundError:
            continue
        assert secret.encode() not in data and raw not in data
    logged = caplog.text + "".join(str(rec.__dict__) for rec in caplog.records)
    assert secret not in logged and repr(raw) not in logged


# --- rule 3: the /pair page ------------------------------------------------------ #
_PAGE_HARNESS = r"""
const vm = require('node:vm')
const cfg = JSON.parse(process.argv[process.argv.length - 1])
const els = {}
function el(id) {
  if (!els[id]) els[id] = { id, hidden: false, disabled: false, handlers: {},
    attrs: {}, set href(v) { this.attrs.href = String(v) },
    get href() { return this.attrs.href },
    removeAttribute(n) { delete this.attrs[n] },
    addEventListener(ev, fn) { this.handlers[ev] = fn } }
  return els[id]
}
el('app').href = '#'
el('nocode').hidden = true  // as the page's HTML has it
const out = { replaced: [], fetches: [], console: [], storage: [] }
const spy = (name) => (...a) => out.console.push([name, a.map(String)])
const store = (name) => new Proxy({}, { get: (_t, k) => (...a) => { out.storage.push([name, String(k)]) } })
const ctx = {
  location: { hash: cfg.hash, pathname: '/pair', origin: 'https://box.ts.net',
    replace: (u) => { out.next = u } },
  history: { replaceState: (_s, _t, u) => out.replaced.push([u, ctx.location.hash]) },
  document: { getElementById: el, cookie: '' },
  console: { log: spy('log'), info: spy('info'), warn: spy('warn'), error: spy('error'), debug: spy('debug') },
  localStorage: store('local'), sessionStorage: store('session'),
  encodeURIComponent, JSON, Promise,
  fetch: (url, opts) => { out.fetches.push([url, opts.body]);
    return Promise.resolve({ ok: cfg.ok !== false }) },
}
vm.runInNewContext(cfg.script, ctx)
out.afterLoad = { href: el('app').attrs.href || null, nocode: el('nocode').hidden,
  choose: el('choose').hidden }
;(async () => {
  if (cfg.click && el('web').handlers.click) {
    el('web').handlers.click()
    await new Promise((r) => setImmediate(r))
    await new Promise((r) => setImmediate(r))
  }
  out.afterClick = { href: el('app').attrs.href || null, appHidden: el('app').hidden }
  process.stdout.write(JSON.stringify(out))
})()
"""

TICKET = "tK3_-abcdefghijklmnopqrstu"  # pragma: allowlist secret
FP = "0123456789abcdef" * 2
SECRET = "fedcba9876543210" * 4  # pragma: allowlist secret


def _page(hash_: str, click: bool = False) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    cfg = {
        "script": mp._PAIR_SCRIPT % {"scheme": mp.APP_SCHEME},
        "hash": hash_,
        "click": click,
    }
    r = subprocess.run(
        [node, "-e", _PAGE_HARNESS, json.dumps(cfg)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


APP_LINK = "mindflock://pair?origin=https%3A%2F%2Fbox.ts.net#"


@pytest.mark.parametrize(
    "frag",
    [TICKET, TICKET + "." + FP, TICKET + "." + FP + "." + SECRET],
    ids=["ticket", "ticket.fp", "ticket.fp.secret"],
)
def test_the_page_takes_one_two_or_three_parts(frag):
    out = _page("#" + frag, click=True)
    # The fragment leaves the address bar at once.
    assert out["replaced"] and out["replaced"][0][0] == "/pair"
    # The whole fragment goes to the app, nothing else.
    assert out["afterLoad"]["href"] == APP_LINK + frag
    assert out["afterLoad"]["nocode"] is True
    # The web path sends only the ticket, and the app link leaves the page.
    assert out["fetches"] == [
        [
            "/api/mobile/pair",
            json.dumps({"ticket": TICKET, "mode": "cookie"}, separators=(",", ":")),
        ]
    ]
    assert out["afterClick"]["href"] is None and out["afterClick"]["appHidden"] is True
    assert out["next"] == "/m"
    # Never logged or stored.
    assert out["console"] == [] and out["storage"] == []


@pytest.mark.parametrize(
    "frag",
    [
        TICKET + "." + SECRET,  # a secret without a fingerprint
        TICKET + "." + FP + "." + SECRET[:-1],  # 63 hex
        TICKET + "." + FP + "." + SECRET + "0",  # 65 hex
        TICKET + "." + FP + "." + SECRET.upper(),  # not lowercase
        TICKET + "." + FP + "." + SECRET[:-1] + "g",  # not hex
        TICKET + "." + FP + ".",  # empty third part
        TICKET + "." + FP + "." + SECRET + "." + FP,  # four parts
        TICKET + ".." + SECRET,
        "",
    ],
    ids=["no-fp", "63", "65", "upper", "non-hex", "empty", "four", "gap", "none"],
)
def test_the_page_refuses_a_malformed_fragment(frag):
    out = _page("#" + frag, click=True)
    assert out["afterLoad"]["nocode"] is False  # "needs the code" is shown
    assert out["afterLoad"]["href"] == "#"  # nothing handed to the app
    assert out["afterLoad"]["choose"] is True
    assert out["fetches"] == [] and out["console"] == [] and out["storage"] == []
    assert out["replaced"] and out["replaced"][0][0] == "/pair"


def test_the_page_served_holds_the_three_part_pattern(gate):
    r = TestClient(app).get("/pair", headers={"accept": "text/html"})
    assert r.status_code == 200
    assert r"(\.[0-9a-f]{32}(\.[0-9a-f]{64})?)?$" in r.text
