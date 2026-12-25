"""Phone pairing for 1.0 (T-151): backend/web/core/mobile_pair.py.

The pair call, the ``/pair`` page, the phone credential as a Bearer, the
identity challenge and the P-256 key the identity vouches for, "This iPhone
was signed out", the per-phone "answer only" switch, https for the phone in
Make reachable, and "on by default" for new installs. Every refusal has a
test. Scratch homes only: the suite's conftest points the settings, the
phone store and the peer identity at ``tmp_path``, and nothing here runs
the real ``tailscale``.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import stat

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.peer.identity import Identity
from backend.web import server
from backend.web.core import auth
from backend.web.core import mobile_access as ma
from backend.web.core import mobile_pair as mp
from backend.web.server import app

BROWSER = {"sec-fetch-site": "same-origin", "sec-fetch-mode": "cors"}
APP_UA = "MindFlock/1.0 CFNetwork/3826 Darwin/25.0.0"
OWNER = "OWNER-TOKEN-0123456789"


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PHONES_FILE", str(tmp_path / "phones.json"))
    monkeypatch.setenv("MINDFLOCK_PEER_HOME", str(tmp_path / "peer"))
    monkeypatch.setattr(ma, "_TICKETS", {})
    monkeypatch.setattr(ma, "_SEEN_WRITTEN", {})
    monkeypatch.setattr(
        ma,
        "_PHONES_CACHE",
        {"mtime": None, "path": "", "phones": {}, "revoked": {}, "meta": {}},
    )
    monkeypatch.setattr(mp, "_IDENT_CACHE", {"dir": None, "ident": None, "tls": None})
    monkeypatch.setattr(mp, "_HTTPS", {"on": False, "url": "", "error": "", "kind": ""})
    import collections

    monkeypatch.setattr(mp, "_RATE", collections.OrderedDict())
    monkeypatch.setattr(mp, "_RATE_TOTAL", {})
    monkeypatch.setattr(mp, "_ADDR_CACHE", {"at": None, "value": None})
    return tmp_path / "phones.json"


@pytest.fixture
def gate(monkeypatch):
    """The real gate with the sign-in gate on and phone pairing on (written
    the way Settings writes it), this computer reachable at a tailnet URL."""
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
    monkeypatch.setattr(server, "_mobile_svg", lambda d: "<svg/>")
    settings_store.update_settings(general={"phone_pairing": True})
    assert ma.pairing_live() is True


def _owner():
    c = TestClient(app)
    c.cookies.set("mf_auth", OWNER)
    return c


def _qr(owner) -> str:
    r = owner.post("/api/mobile/ticket", headers=BROWSER)
    assert r.status_code == 200, r.text
    return r.json()["url"]


def _ticket_of(url: str) -> str:
    return url.split("#", 1)[1].split(".", 1)[0]


def _pair_app(ticket: str, name: str = "Ethan's iPhone"):
    return TestClient(app).post(
        "/api/mobile/pair",
        json={"ticket": ticket, "name": name},
        headers={"user-agent": APP_UA},
    )


def _bearer(cred: str) -> dict:
    return {"authorization": "Bearer " + cred}


# --- the pairing link -------------------------------------------------------- #
def test_the_qr_holds_the_pair_page_with_the_ticket_in_the_fragment(gate):
    url = _qr(_owner())
    assert url.startswith("https://box.ts.net/pair#")
    ticket, fp = url.split("#", 1)[1].split(".")
    assert "?" not in url and "ticket=" not in url  # never in the query
    assert any(t["ticket"] == ticket for t in ma._TICKETS.values())
    assert fp == mp._identity().fingerprint().hex() and len(fp) == 32


def test_pair_link_keeps_the_host_and_drops_the_m_path():
    assert mp.pair_link("http://100.64.0.9:8765/m", "T" * 20).startswith(
        "http://100.64.0.9:8765/pair#" + "T" * 20 + "."
    )


# --- the pair call: the app ---------------------------------------------------- #
def test_the_app_pairs_and_gets_its_own_credential_and_the_identity(gate):
    url = _qr(_owner())
    r = _pair_app(_ticket_of(url))
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"].startswith("no-store")
    j = r.json()
    cred = j["credential"]
    assert cred and cred != OWNER and OWNER not in r.text
    assert "set-cookie" not in r.headers  # the app sets its cookie natively
    assert j["cookie"]["name"] == auth.cookie_name_for(cred)
    assert j["phone"] == {"id": j["phone_id"], "name": "Ethan's iPhone", "kind": "app"}
    assert j["can_type"] is True
    # The identity matches the fingerprint the QR carried.
    ident = j["identity"]
    pub = base64.b64decode(ident["pub"])
    assert hashlib.sha256(pub).digest()[:16].hex() == url.rsplit(".", 1)[1]
    # The P-256 key is vouched for by that identity.
    tk = ident["tls_key"]
    x963 = base64.b64decode(tk["x963"])
    assert Identity.verify(
        pub, base64.b64decode(tk["vouch"]), mp.TLS_KEY_CONTEXT + x963
    )
    # Only its hash is stored, and the phone is listed as the app.
    text = open(ma._phones_path()).read()
    assert cred not in text and ma._digest(cred) in text
    rows = ma.list_phones()
    assert rows[0]["kind"] == "app" and rows[0]["name"] == "Ethan's iPhone"


def test_the_credential_works_as_a_bearer_and_as_a_cookie(gate):
    cred = _pair_app(_ticket_of(_qr(_owner()))).json()["credential"]
    stranger = TestClient(app)
    assert stranger.get("/api/mobile/phones").status_code == 401
    assert stranger.get("/api/mobile/phones", headers=_bearer(cred)).status_code == 200
    c = TestClient(app)
    c.cookies.set(auth.cookie_name_for(cred), cred)
    assert c.get("/api/mobile/phones").status_code == 200
    # A bearer phone is a phone, not the owner: no token, no pairing, no
    # managing phones.
    shown = stranger.get("/api/settings/auth-token", headers=_bearer(cred)).json()
    assert shown.get("token") in (None, "")
    h = dict(BROWSER, **_bearer(cred))
    assert stranger.post("/api/mobile/ticket", headers=h).status_code == 403
    other = _pair_app(_ticket_of(_qr(_owner())), "Other").json()["phone_id"]
    assert (
        stranger.post("/api/mobile/phones/%s/revoke" % other, headers=h).status_code
        == 403
    )
    assert auth.token_valid(cred) is False


def test_two_phones_from_the_same_qr_screen_hold_different_credentials(gate):
    owner = _owner()
    first = _ticket_of(_qr(owner))
    a = _pair_app(first, "Phone A")
    assert a.status_code == 200
    # The second phone scans the same code: spent.
    late = _pair_app(first, "Phone B")
    assert late.status_code == 410 and late.json()["spent"] is True
    # The screen re-reads its QR (it does every few seconds): a new code.
    second = _ticket_of(_qr(owner))
    assert second != first
    b = _pair_app(second, "Phone B")
    assert b.status_code == 200
    ca, cb = a.json()["credential"], b.json()["credential"]
    assert ca != cb
    for cred in (ca, cb):
        assert (
            TestClient(app).get("/api/mobile/phones", headers=_bearer(cred)).status_code
            == 200
        )
    assert {r["name"] for r in ma.list_phones()} == {"Phone A", "Phone B"}


def test_a_name_is_cleaned_and_a_missing_one_falls_back(gate):
    j = _pair_app(_ticket_of(_qr(_owner())), "  My\x00\x1b  phone\n ").json()
    assert j["phone"]["name"] == "My phone"
    j = _pair_app(_ticket_of(_qr(_owner())), "").json()
    assert j["phone"]["name"]  # from the User-Agent


# --- the pair call: the /pair page's web path ---------------------------------- #
def test_the_web_path_sets_an_httponly_cookie_and_never_returns_the_credential(gate):
    ticket = _ticket_of(_qr(_owner()))
    phone = TestClient(app)
    r = phone.post("/api/mobile/pair", json={"ticket": ticket, "mode": "cookie"})
    assert r.status_code == 200, r.text
    assert "credential" not in r.json() and r.json()["next"] == "/m"
    cookie = r.headers["set-cookie"]
    assert cookie.startswith("mf_auth_") and "HttpOnly" in cookie
    cred = cookie.split("=", 1)[1].split(";", 1)[0]
    assert cred not in r.text
    assert phone.get("/api/mobile/phones").status_code == 200
    assert ma.list_phones()[0]["kind"] == "browser"


# --- the pair call: refusals -------------------------------------------------- #
def test_spent_expired_and_unknown_tickets_are_410(gate, monkeypatch):
    t = ma.mint_ticket()
    assert _pair_app(t["ticket"]).status_code == 200
    assert _pair_app(t["ticket"]).status_code == 410
    old = ma.mint_ticket(now=0)  # long expired
    r = _pair_app(old["ticket"])
    assert r.status_code == 410 and r.json()["error"] == mp.SPENT_LINE
    assert _pair_app("x" * 40).status_code == 410


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"[1, 2]",
        b"{}",
        b'{"ticket": 5}',
        b'{"ticket": "short"}',
        b'{"ticket": "has spaces in it ok?"}',
        b'{"ticket": "' + b"A" * 20 + b'", "mode": "token"}',
        b'{"ticket": "' + b"A" * 20 + b'", "name": ["x"]}',
    ],
)
def test_a_malformed_pair_call_is_400(gate, body):
    t = ma.mint_ticket()
    r = TestClient(app).post(
        "/api/mobile/pair", content=body, headers={"content-type": "application/json"}
    )
    assert r.status_code == 400
    assert any(v["ticket"] == t["ticket"] for v in ma._TICKETS.values())


def test_a_huge_pair_call_is_413(gate):
    r = TestClient(app).post(
        "/api/mobile/pair",
        content=b'{"ticket": "' + b"A" * 5000 + b'"}',
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 413


def test_the_pair_call_refuses_a_big_content_length_before_reading(gate, monkeypatch):
    """Item 5: a declared length over 4 KB is refused without reading a byte,
    and a stream with no length is cut off at the cap."""
    from starlette.requests import Request

    reads = []

    async def receive():
        reads.append(1)
        return {"type": "http.request", "body": b"x" * 1024, "more_body": True}

    def req(headers):
        return Request(
            {
                "type": "http",
                "method": "POST",
                "path": "/api/mobile/pair",
                "headers": headers,
            },
            receive,
        )

    got = asyncio.run(mp._read_capped(req([(b"content-length", b"999999999")]), 4096))
    assert got is None and reads == []
    got = asyncio.run(mp._read_capped(req([(b"content-length", b"nope")]), 4096))
    assert got is None and reads == []
    got = asyncio.run(mp._read_capped(req([]), 4096))  # endless chunked body
    assert got is None and len(reads) == 5  # stopped just past the cap


def test_a_relayed_pair_call_is_403(gate):
    t = ma.mint_ticket()
    r = TestClient(app).post(
        "/api/mobile/pair",
        json={"ticket": t["ticket"]},
        headers={"x-mindflock-remote": "1"},
    )
    assert r.status_code == 403
    assert any(v["ticket"] == t["ticket"] for v in ma._TICKETS.values())


def test_a_cross_origin_pair_call_is_refused_by_the_gate(gate):
    t = ma.mint_ticket()
    r = TestClient(app).post(
        "/api/mobile/pair",
        json={"ticket": t["ticket"], "mode": "cookie"},
        headers={"origin": "https://evil.example"},
    )
    assert r.status_code == 403
    assert any(v["ticket"] == t["ticket"] for v in ma._TICKETS.values())


def test_with_pairing_off_the_routes_are_not_public_and_nothing_is_spent(gate):
    from backend.config import settings as settings_store

    t = ma.mint_ticket()
    settings_store.update_settings(general={"phone_pairing": False})
    c = TestClient(app)
    assert c.post("/api/mobile/pair", json={"ticket": t["ticket"]}).status_code == 401
    assert c.get("/pair").status_code in (200, 401)  # the sign-in page, not /pair
    assert "Connect this phone" not in c.get("/pair").text
    assert c.get("/api/mobile/hello", params={"nonce": "n" * 20}).status_code == 401
    assert any(v["ticket"] == t["ticket"] for v in ma._TICKETS.values())


def test_with_the_gate_off_the_pair_call_is_409(monkeypatch):
    t = ma.mint_ticket()
    r = TestClient(app).post("/api/mobile/pair", json={"ticket": t["ticket"]})
    assert r.status_code == 409 and r.json()["pairing"] is False
    assert any(v["ticket"] == t["ticket"] for v in ma._TICKETS.values())


# --- signed out ----------------------------------------------------------------- #
def test_a_signed_out_phone_is_told_so_and_its_credential_is_dead(gate, store):
    owner = _owner()
    a = _pair_app(_ticket_of(_qr(owner))).json()
    b = _pair_app(_ticket_of(_qr(owner)), "Other phone").json()
    r = owner.post("/api/mobile/phones/%s/revoke" % a["phone_id"], headers=BROWSER)
    assert r.json() == {"ok": True}
    r = TestClient(app).get("/api/mobile/phones", headers=_bearer(a["credential"]))
    assert r.status_code == 401
    assert r.json() == {"error": "This iPhone was signed out", "signed_out": True}
    # Every call, not just the first; the other phone is untouched.
    r = TestClient(app).post(
        "/api/instances/x/send", json={}, headers=_bearer(a["credential"])
    )
    assert r.status_code == 401 and r.json()["signed_out"] is True
    assert (
        TestClient(app)
        .get("/api/mobile/phones", headers=_bearer(b["credential"]))
        .status_code
        == 200
    )
    # The store keeps a hash, never the credential.
    assert a["credential"] not in store.read_text()
    assert ma._digest(a["credential"]) in store.read_text()


def test_a_signed_out_browser_gets_the_page_and_its_cookie_cleared(gate):
    owner = _owner()
    ticket = _ticket_of(_qr(owner))
    phone = TestClient(
        app, headers={"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5)"}
    )
    phone.post("/api/mobile/pair", json={"ticket": ticket, "mode": "cookie"})
    pid = ma.list_phones()[0]["id"]
    owner.post("/api/mobile/phones/%s/revoke" % pid, headers=BROWSER)
    r = phone.get("/m", headers={"accept": "text/html"})
    assert r.status_code == 401
    assert "This iPhone was signed out" in r.text
    assert (
        "Max-Age=0" in r.headers["set-cookie"]
        or "expires=" in r.headers["set-cookie"].lower()
    )
    assert r.headers["cache-control"] == "no-store"


def test_an_unknown_credential_gets_the_plain_401():
    from backend.web.core import mobile_pair

    assert (
        mobile_pair.signed_out_response([(b"authorization", b"Bearer nope")], False)
        is None
    )


def test_signed_out_records_are_capped(monkeypatch):
    monkeypatch.setattr(ma, "MAX_REVOKED", 3)
    creds = []
    for i in range(5):
        c, p = ma.redeem_ticket(
            ma.mint_ticket(now=i * 1000)["ticket"], "", now=i * 1000 + 1
        )
        creds.append(c)
        assert ma.revoke_phone(p["id"], now=i * 1000 + 2)
    assert len(ma._PHONES_CACHE["revoked"]) == 3
    assert ma.signed_out_word([creds[0]], now=5000) is None  # forgotten, oldest first
    assert ma.signed_out_word([creds[4]], now=5000) == "phone"


def test_signed_out_word_for_kinds():
    c, p = ma.redeem_ticket(ma.mint_ticket()["ticket"], "x", kind="app", name="Mine")
    ma.revoke_phone(p["id"])
    assert ma.signed_out_word([c]) == "iPhone"
    c, p = ma.redeem_ticket(ma.mint_ticket(now=1)["ticket"], "Android 14 Chrome", now=2)
    ma.revoke_phone(p["id"], now=3)
    assert ma.signed_out_word([c], now=4) == "phone"
    assert ma.signed_out_word([], now=4) is None and ma.signed_out_word([None]) is None


# --- the identity challenge ------------------------------------------------------ #
def test_hello_signs_the_nonce_for_the_host_it_was_sent_to(gate):
    assert mp.ensure_keys()  # minting a pairing code does this
    nonce = "abcdefghijklmnop1234"
    r = TestClient(app).get(
        "/api/mobile/hello", params={"nonce": nonce}, headers={"host": "box.ts.net"}
    )
    assert r.status_code == 200, r.text  # public: no credential
    j = r.json()
    pub = base64.b64decode(j["identity"]["pub"])
    sig = base64.b64decode(j["sig"])
    assert j["host"] == "box.ts.net" and j["nonce"] == nonce
    assert j["v"] == 2 and j["addresses"] == []  # no https in the suite
    assert Identity.verify(pub, sig, mp.hello_message("box.ts.net", nonce, ()))
    # Bound to the host: the same signature doesn't verify for another name.
    assert not Identity.verify(pub, sig, mp.hello_message("evil.ts.net", nonce))
    assert j["identity"]["fingerprint"] == hashlib.sha256(pub).digest()[:16].hex()


def test_hello_and_pair_say_which_addresses_may_carry_the_credential(gate, monkeypatch):
    """Item 4: https origins are signed into the hello and listed apart from
    the plain-http ones, which are marked: the credential never goes there."""
    monkeypatch.setattr(
        mp,
        "addresses",
        lambda: (
            ["https://box.ts.net"],
            ["http://box.ts.net:8765", "http://100.64.0.9:8765"],
        ),
    )
    assert mp.ensure_keys()
    nonce = "n" * 20
    j = (
        TestClient(app)
        .get(
            "/api/mobile/hello",
            params={"nonce": nonce},
            headers={"host": "box.ts.net:8765"},
        )
        .json()
    )
    assert j["addresses"] == ["https://box.ts.net"]
    assert [a["origin"] for a in j["plain_http"]] == [
        "http://box.ts.net:8765",
        "http://100.64.0.9:8765",
    ]
    assert all(
        a["https"] is False and a["credential"] is False for a in j["plain_http"]
    )
    assert "Never send it over plain http" in j["credential_rule"]
    pub, sig = base64.b64decode(j["identity"]["pub"]), base64.b64decode(j["sig"])
    assert Identity.verify(
        pub, sig, mp.hello_message("box.ts.net:8765", nonce, ("https://box.ts.net",))
    )
    # A relay that drops the https origin breaks the signature.
    assert not Identity.verify(pub, sig, mp.hello_message("box.ts.net:8765", nonce, ()))
    a = _pair_app(_ticket_of(_qr(_owner()))).json()
    assert a["addresses"] == ["https://box.ts.net"]
    assert a["plain_http"][0] == {
        "origin": "http://box.ts.net:8765",
        "https": False,
        "credential": False,
    }


def test_hello_never_creates_a_key(gate):
    """Item 6: an anonymous hello before any pairing code: 503, no key files."""
    r = TestClient(app).get("/api/mobile/hello", params={"nonce": "n" * 20})
    assert r.status_code == 503
    assert not os.path.exists(
        os.path.join(mp._identity_dir(create=False), "ed25519.key")
    )
    assert not os.path.exists(
        os.path.join(mp._identity_dir(create=False), mp.PHONE_KEY_NAME)
    )
    _qr(_owner())  # minting a pairing code makes them
    assert os.path.exists(
        os.path.join(mp._identity_dir(create=False), mp.PHONE_KEY_NAME)
    )
    r = TestClient(app).get("/api/mobile/hello", params={"nonce": "n" * 20})
    assert r.status_code == 200


def test_the_boot_makes_the_keys_when_pairing_is_on(gate, monkeypatch):
    monkeypatch.setattr(mp, "_BOOT_PRIOR_USE", True)
    mp._boot()
    assert os.path.exists(
        os.path.join(mp._identity_dir(create=False), mp.PHONE_KEY_NAME)
    )


def test_hello_and_pair_are_throttled_per_caller(gate):
    """Item 6: 30 hellos and 10 pair calls a minute per caller address."""
    assert mp.ensure_keys()
    c = TestClient(app)
    codes = [
        c.get("/api/mobile/hello", params={"nonce": "n" * 20}).status_code
        for _ in range(31)
    ]
    assert codes[:30] == [200] * 30 and codes[30] == 429
    codes = [
        c.post("/api/mobile/pair", json={"ticket": "t" * 20}).status_code
        for _ in range(11)
    ]
    assert codes[:10] == [410] * 10 and codes[10] == 429
    r = c.post("/api/mobile/pair", json={"ticket": "t" * 20})
    assert r.headers["retry-after"] == "60" and r.headers["cache-control"] == "no-store"


def test_the_throttle_counts_each_address_and_window_apart():
    from starlette.requests import Request

    def req(ip):
        return Request({"type": "http", "headers": [], "client": (ip, 1)})

    for _ in range(10):
        assert mp.rate_limited("pair", req("100.64.0.1"), now=0.0) is False
    assert mp.rate_limited("pair", req("100.64.0.1"), now=1.0) is True
    assert mp.rate_limited("pair", req("100.64.0.2"), now=1.0) is False
    assert mp.rate_limited("pair", req("100.64.0.1"), now=61.0) is False


@pytest.mark.parametrize(
    "nonce", ["", "short", "x" * 129, "has space in it!!", "ünïcödé-ünïcödé-xx"]
)
def test_hello_refuses_a_bad_nonce(gate, nonce):
    assert mp.ensure_keys()
    r = TestClient(app).get("/api/mobile/hello", params={"nonce": nonce})
    assert r.status_code == 400


def test_phone_signatures_never_look_like_peer_link_ones():
    from backend.peer import transport

    for ctx in (mp.HELLO_CONTEXT, mp.TLS_KEY_CONTEXT):
        for peer in (
            transport.PAIR_CONTEXT,
            transport.AUTH_CONTEXT,
            transport.SAS_CONTEXT,
        ):
            assert not ctx.startswith(peer) and not peer.startswith(ctx)
        assert not ctx.startswith(
            b" "
        )  # TLS 1.3 CertificateVerify starts with 64 spaces


# --- the phone TLS key -------------------------------------------------------- #
def test_the_phone_tls_key_is_p256_kept_0600_and_stable(tmp_path):
    assert mp.ensure_keys()
    a = mp.tls_key()
    x963 = base64.b64decode(a["x963"])
    assert len(x963) == 65 and x963[0] == 4
    assert a["sha256"] == hashlib.sha256(x963).hexdigest()
    path = os.path.join(mp._identity_dir(), mp.PHONE_KEY_NAME)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    mp._IDENT_CACHE.update(dir=None, ident=None, tls=None)
    assert mp.tls_key()["x963"] == a["x963"]  # read back, not replaced


def test_an_unreadable_phone_tls_key_is_never_replaced():
    from backend.peer.identity import IdentityError

    assert mp.ensure_keys()
    path = os.path.join(mp._identity_dir(), mp.PHONE_KEY_NAME)
    with open(path, "w") as f:
        f.write("garbage")
    mp._IDENT_CACHE.update(dir=None, ident=None, tls=None)
    with pytest.raises(IdentityError):
        mp.tls_key()
    assert open(path).read() == "garbage"
    assert mp.identity_doc() is None  # the pair call answers identity: null
    assert mp.ensure_keys() is False and open(path).read() == "garbage"


# --- answer only --------------------------------------------------------------- #
def test_only_the_person_at_the_computer_sets_answer_only(gate):
    owner = _owner()
    j = _pair_app(_ticket_of(_qr(owner))).json()
    url = "/api/mobile/phones/%s/typing" % j["phone_id"]
    c = TestClient(app)
    # The phone itself, as a bearer or a cookie: no.
    assert (
        c.post(
            url,
            json={"can_type": True},
            headers=dict(BROWSER, **_bearer(j["credential"])),
        ).status_code
        == 403
    )
    phone = TestClient(app)
    phone.cookies.set(j["cookie"]["name"], j["credential"])
    assert phone.post(url, json={"can_type": False}, headers=BROWSER).status_code == 403
    # No browser marker, relayed, the owner's bearer (an agent): no.
    assert owner.post(url, json={"can_type": False}).status_code == 403
    assert (
        owner.post(
            url,
            json={"can_type": False},
            headers=dict(BROWSER, **{"x-mindflock-remote": "1"}),
        ).status_code
        == 403
    )
    assert (
        owner.post(
            url, json={"can_type": False}, headers=dict(BROWSER, **_bearer(OWNER))
        ).status_code
        == 403
    )
    assert owner.post(url, json={"can_type": "no"}, headers=BROWSER).status_code == 400
    assert (
        owner.post(
            "/api/mobile/phones/nope/typing", json={"can_type": False}, headers=BROWSER
        ).status_code
        == 404
    )
    r = owner.post(url, json={"can_type": False}, headers=BROWSER)
    assert r.status_code == 200 and r.json()["phone"]["can_type"] is False
    assert ma.list_phones()[0]["can_type"] is False


# --- the /pair page ------------------------------------------------------------ #
def test_the_pair_page_is_public_holds_no_secret_and_locks_itself_down(
    gate, monkeypatch
):
    monkeypatch.setattr(mp, "_computer_name", lambda: "<b>ethan</b>-laptop")
    t = ma.mint_ticket()
    r = TestClient(app).get("/pair", headers={"accept": "text/html"})
    assert r.status_code == 200
    body = r.text
    assert "Connect this phone to &lt;b&gt;ethan&lt;/b&gt;-laptop" in body
    assert "Open in the MindFlock app" in body and "Use the web page instead" in body
    assert t["ticket"] not in body and OWNER not in body
    csp = r.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "connect-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["cache-control"] == "no-store"
    nonce = csp.split("'nonce-", 1)[1].split("'", 1)[0]
    assert 'nonce="%s"' % nonce in body
    # Opening the page spends nothing.
    assert any(v["ticket"] == t["ticket"] for v in ma._TICKETS.values())


# --- on by default for new installs ------------------------------------------- #
@pytest.fixture
def home(tmp_path, monkeypatch):
    """A scratch MindFlock home (where state.json would live)."""
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("MINDFLOCK_HOME", str(h))
    return h


NO_TRUST = {"trusted_logins": False, "trusted_logins_note": ""}


def test_a_new_install_turns_pairing_on_once(home):
    from backend.config import settings as settings_store

    assert mp.prior_use() is False
    assert mp.decide_default() == "on"
    assert settings_store.load_settings().general.phone_pairing is True
    assert mp.pairing_extras() == dict(NO_TRUST, offer=False, default="on")
    # The person turns it off later: the choice is never made again.
    settings_store.update_settings(general={"phone_pairing": False})
    assert mp.decide_default(used_before=False) == "on"
    assert settings_store.load_settings().general.phone_pairing is False


def test_an_updating_install_keeps_its_setting_and_is_offered_the_switch(home):
    from backend.config import settings as settings_store

    settings_store.update_settings(general={"auth_token": "an-old-token-xyz"})
    assert mp.prior_use() is True
    assert mp.decide_default() == "kept"
    assert settings_store.load_settings().general.phone_pairing is False
    assert mp.pairing_extras() == dict(NO_TRUST, offer=True, default="kept")
    settings_store.update_settings(general={"phone_pairing": True})
    assert mp.pairing_extras()["offer"] is False


def test_a_paired_phone_counts_as_prior_use(store, home):
    ma.redeem_ticket(ma.mint_ticket()["ticket"], "")
    assert mp.prior_use() is True


def test_kept_sessions_count_as_prior_use_and_the_switch_stays_off(home):
    """Item 7: an install that always ran with the gate off (no token, no
    phones.json) but has state.json is an update: its switch is kept off."""
    from backend.config import settings as settings_store

    (home / "state.json").write_text("{}")
    assert mp.prior_use() is True
    assert mp.decide_default() == "kept"
    assert settings_store.load_settings().general.phone_pairing is False


def test_saved_settings_count_as_prior_use_and_the_switch_stays_off(home):
    """Item 7: settings.json with anything the person saved is an update."""
    from backend.config import settings as settings_store

    settings_store.update_settings(general={"auth_mode": "off"})
    assert mp.prior_use() is True
    assert mp.decide_default() == "kept"
    assert settings_store.load_settings().general.phone_pairing is False


def test_what_the_install_wizard_writes_is_still_a_new_install(home):
    """``mindflock init`` saves the picked folder before the first serve:
    that alone is not prior use (else no new install would get the default)."""
    from backend.config import settings as settings_store

    settings_store.update_settings(general={"last_repo_path": "/tmp/repo"})
    assert mp.prior_use() is False


def test_an_unreadable_settings_file_counts_as_prior_use(home):
    from backend.config.settings import settings_path

    path = settings_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write("{not json")
    assert mp.prior_use() is True


def test_the_pairing_state_route_carries_the_offer():
    j = TestClient(app).get("/api/mobile/pairing").json()
    assert j["offer"] is False and j["default"] == ""
    assert j["trusted_logins"] is False and j["trusted_logins_note"] == ""


def test_the_pairing_state_warns_when_trusted_logins_are_set(monkeypatch):
    """Item 3: a phone on a trusted Tailscale login gets in without its own
    credential, so Settings must be able to say the switches don't bind it."""
    from backend.web.core import tailnet_trust

    monkeypatch.setattr(tailnet_trust, "trusted_logins", lambda: ["me@example.com"])
    j = TestClient(app).get("/api/mobile/pairing").json()
    assert j["trusted_logins"] is True
    assert j["trusted_logins_note"].startswith("Trusted logins are set: a phone")


# --- https for the phone (Make reachable) ----------------------------------- #
@pytest.fixture
def tailscale(monkeypatch, gate):
    """A fake ``tailscale`` CLI: records commands, answers serve status."""
    from backend import tailscale_cli

    calls: list = []
    serve: dict = {"status": {}}

    def run(args):
        calls.append(list(args))
        if args[:3] == ["tailscale", "serve", "status"]:
            return 0, json.dumps(serve["status"])
        return serve.get("rc", 0), serve.get("out", "")

    monkeypatch.setattr(mp, "_run", run)
    monkeypatch.setattr(tailscale_cli, "tailscale_bin", lambda: "/fake/tailscale")
    monkeypatch.setattr(server, "_tailscale_info", lambda: ("box.ts.net", "100.64.0.9"))
    return calls, serve


def _serve_cmds(calls):
    return [c for c in calls if c[:3] != ["tailscale", "serve", "status"]]


def test_https_is_turned_on_for_this_port(tailscale):
    calls, _ = tailscale
    st = mp.phone_https_on(8765)
    assert st == {"on": True, "url": "https://box.ts.net", "error": "", "kind": ""}
    assert _serve_cmds(calls) == [
        ["tailscale", "serve", "--bg", "--yes", "--https=443", "http://127.0.0.1:8765"]
    ]


def test_https_already_ours_runs_nothing(tailscale):
    calls, serve = tailscale
    serve["status"] = {
        "TCP": {"443": {"HTTPS": True}},
        "Web": {
            "box.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8765"}}}
        },
    }
    assert mp.phone_https_on(8765)["on"] is True
    assert _serve_cmds(calls) == []


@pytest.mark.parametrize(
    "status",
    [
        {
            "Web": {
                "box.ts.net:443": {
                    "Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}
                }
            }
        },
        {"Web": {"box.ts.net:443": {"Handlers": {"/": {"Path": "/srv"}}}}},
        {
            "Web": {
                "box.ts.net:443": {
                    "Handlers": {
                        "/": {"Proxy": "http://127.0.0.1:8765"},
                        "/grafana": {"Proxy": "http://127.0.0.1:3000"},
                    }
                }
            }
        },
        {"TCP": {"443": {"TCPForward": "127.0.0.1:22"}}},
    ],
)
def test_https_never_touches_someone_elses_serve_setup(tailscale, status):
    calls, serve = tailscale
    serve["status"] = status
    st = mp.phone_https_on(8765)
    assert st["on"] is False and st["kind"] == "busy"
    assert _serve_cmds(calls) == []


def test_https_needs_the_gate_on(tailscale, monkeypatch):
    calls, _ = tailscale
    monkeypatch.setattr(auth, "auth_enabled", lambda: False)
    assert mp.phone_https_on(8765)["kind"] == "gate"
    assert mp.on_make_reachable(8765) is None
    assert calls == []


def test_https_unreadable_serve_settings_runs_nothing(tailscale, monkeypatch):
    calls, _ = tailscale
    monkeypatch.setattr(mp, "_serve_status", lambda: None)
    assert mp.phone_https_on(8765)["kind"] == "other"
    assert _serve_cmds(calls) == []


def test_https_says_why_it_failed(tailscale):
    _, serve = tailscale
    serve.update(rc=1, out="error: HTTPS is not enabled for this tailnet; certificates")
    st = mp.phone_https_on(8765)
    assert (
        st["on"] is False and st["kind"] == "certs" and "admin console" in st["error"]
    )
    serve.update(rc=1, out="Access denied: serve config denied")
    assert mp.phone_https_on(8765)["kind"] == "operator"


def test_https_needs_a_tailnet_name(tailscale, monkeypatch):
    calls, _ = tailscale
    monkeypatch.setattr(server, "_tailscale_info", lambda: (None, "100.64.0.9"))
    assert mp.phone_https_on(8765)["kind"] == "name"
    assert _serve_cmds(calls) == []


def test_https_refuses_when_funnel_is_on_for_the_name(tailscale):
    """Item 8: turning https on must never make the server public."""
    calls, serve = tailscale
    serve["status"] = {"AllowFunnel": {"box.ts.net:443": True}}
    st = mp.phone_https_on(8765)
    assert st["on"] is False and st["kind"] == "funnel"
    assert "public internet" in st["error"]
    assert _serve_cmds(calls) == []
    # Even when the entry is already ours, Funnel on is reported, not "on".
    serve["status"] = {
        "AllowFunnel": {"box.ts.net:443": True},
        "Web": {
            "box.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8765"}}}
        },
    }
    assert mp.phone_https_on(8765)["kind"] == "funnel"
    # Funnel for another name or port: not this one's business.
    serve["status"] = {
        "AllowFunnel": {"other.ts.net:443": True, "box.ts.net:8443": True}
    }
    assert mp.phone_https_on(8765)["on"] is True


OURS = {
    "Web": {"box.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8765"}}}}
}


def test_https_off_removes_only_the_entry_mindflock_made(tailscale):
    """Item 8 / F: the off path runs only when phones.json records that
    MindFlock made the entry AND it is still that entry."""
    calls, serve = tailscale
    # Made by MindFlock: recorded, then removed and the record dropped.
    assert mp.phone_https_on(8765)["on"] is True
    assert mp.https_created() == "box.ts.net:8765"
    serve["status"] = OURS
    calls.clear()
    assert mp.phone_https_off(8765)["on"] is False
    assert _serve_cmds(calls) == [["tailscale", "serve", "--https=443", "off"]]
    assert mp.https_created() == ""


def test_a_hand_made_entry_that_looks_like_ours_is_used_but_never_recorded(tailscale):
    """Round 4, 3: an existing 443 entry proxying "/" to this port is used
    (https is on) but not recorded, so turning reachability off never
    removes the person's own configuration."""
    calls, serve = tailscale
    serve["status"] = OURS
    assert mp.phone_https_on(8765)["on"] is True
    assert _serve_cmds(calls) == []  # nothing run to turn it on
    assert mp.https_created() == ""
    mp.phone_https_off(8765)
    assert _serve_cmds(calls) == []


def test_an_entry_mindflock_recorded_stays_recorded_when_found_again(tailscale):
    """One MindFlock made (recorded) and finds again at the next start: the
    record is kept, so it still goes away later."""
    calls, serve = tailscale
    mp.phone_https_on(8765)  # made here: recorded
    serve["status"] = OURS
    calls.clear()
    assert mp.phone_https_on(8765)["on"] is True and _serve_cmds(calls) == []
    assert mp.https_created() == "box.ts.net:8765"
    mp.phone_https_off(8765)
    assert _serve_cmds(calls) == [["tailscale", "serve", "--https=443", "off"]]


def _boot_world(monkeypatch, tailscale, gate_on, mode):
    """The fake tailscale's serve command really makes the entry, and the
    process sees the gate and serve mode as a restart would."""
    calls, serve = tailscale
    real_run = mp._run

    def run(args):
        out = real_run(args)
        if args[:3] == ["tailscale", "serve", "--bg"]:
            serve["status"] = OURS
        return out

    monkeypatch.setattr(mp, "_run", run)
    monkeypatch.setattr(auth, "auth_enabled", lambda: gate_on)
    monkeypatch.setattr(ma, "_serve_mode_setting", lambda: mode)
    monkeypatch.setattr(server, "_server_port", lambda: 8765)
    monkeypatch.setattr(server, "_local_only_mode", lambda: mode != "tailscale")
    monkeypatch.setattr(mp, "HTTPS_ENABLED", True)
    return calls, serve


def test_make_reachable_then_a_restart_gives_the_phone_https(tailscale, monkeypatch):
    """Round 4, 2: local -> Make reachable (the gate is still off in this
    process, so the save can't) -> restart -> the boot turns https on and
    the pair/hello addresses list the https origin."""
    calls, serve = _boot_world(monkeypatch, tailscale, gate_on=False, mode="local")
    assert mp.addresses()[0] == []
    # Make reachable: the save turns tailscale mode and the gate on, but the
    # gate only takes effect at the restart.
    monkeypatch.setattr(ma, "_serve_mode_setting", lambda: "tailscale")
    assert mp.on_make_reachable(8765) is None
    assert _serve_cmds(calls) == []
    # The restart.
    monkeypatch.setattr(auth, "auth_enabled", lambda: True)
    monkeypatch.setattr(server, "_local_only_mode", lambda: False)
    mp._ADDR_CACHE.update(at=None, value=None)
    mp._boot()
    assert _serve_cmds(calls) == [
        ["tailscale", "serve", "--bg", "--yes", "--https=443", "http://127.0.0.1:8765"]
    ]
    assert mp.https_created() == "box.ts.net:8765"
    https, plain = mp.addresses()
    assert https == ["https://box.ts.net"]
    assert "http://box.ts.net:8765" in plain


@pytest.mark.parametrize("gate_on,mode", [(False, "tailscale"), (True, "local")])
def test_the_boot_never_turns_https_on_without_the_gate_and_tailscale_mode(
    tailscale, monkeypatch, gate_on, mode
):
    calls, _serve = _boot_world(monkeypatch, tailscale, gate_on, mode)
    mp.boot_https()
    assert _serve_cmds(calls) == []


def test_the_boot_https_never_runs_under_the_test_suite(monkeypatch):
    ran = []
    monkeypatch.setattr(mp, "phone_https_on", lambda port: ran.append(port))
    monkeypatch.setattr(auth, "auth_enabled", lambda: True)
    monkeypatch.setattr(ma, "_serve_mode_setting", lambda: "tailscale")
    assert mp.boot_https() is None and ran == []


def test_an_entry_never_found_by_make_reachable_is_never_removed(tailscale):
    """F: no record (Make reachable never ran or never saw it): left alone,
    whatever its shape."""
    calls, serve = tailscale
    serve["status"] = OURS
    mp.phone_https_off(8765)
    assert _serve_cmds(calls) == []


def test_an_entry_changed_since_mindflock_made_it_is_left_alone(tailscale):
    calls, serve = tailscale
    mp.phone_https_on(8765)
    for other in (
        {
            "Web": {
                "box.ts.net:443": {
                    "Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}
                }
            }
        },
        {"TCP": {"443": {"HTTPS": True}}},
        {},
    ):
        ma.set_pairing_meta(https_created="box.ts.net:8765")
        serve["status"] = other
        calls.clear()
        mp.phone_https_off(8765)
        assert _serve_cmds(calls) == [], other
        assert mp.https_created() == ""  # no longer ours: the record goes
    # Unreadable settings: nothing run, the record kept for next time.
    ma.set_pairing_meta(https_created="box.ts.net:8765")
    serve["status"] = None
    mp.phone_https_off(8765)
    assert _serve_cmds(calls) == [] and mp.https_created() == "box.ts.net:8765"


@pytest.mark.parametrize(
    "gate_on,mode,removes",
    [
        (False, "tailscale", True),
        (True, "local", True),
        (True, "tailscale", False),
    ],
)
def test_the_boot_takes_away_an_entry_left_behind(
    tailscale, monkeypatch, gate_on, mode, removes
):
    """F: at boot, with the record set and the gate or tailscale mode off,
    the entry goes; with both on it stays."""
    calls, serve = tailscale
    mp.phone_https_on(8765)
    serve["status"] = OURS
    calls.clear()
    monkeypatch.setattr(auth, "auth_enabled", lambda: gate_on)
    monkeypatch.setattr(ma, "_serve_mode_setting", lambda: mode)
    monkeypatch.setattr(server, "_server_port", lambda: 8765)
    monkeypatch.setattr(mp, "HTTPS_ENABLED", True)
    mp.reconcile_https()
    assert (
        _serve_cmds(calls) == [["tailscale", "serve", "--https=443", "off"]]
    ) is removes


def test_the_boot_reconcile_never_runs_under_the_test_suite(monkeypatch):
    ran = []
    monkeypatch.setattr(mp, "phone_https_off", lambda port: ran.append(port))
    ma.set_pairing_meta(https_created="box.ts.net:8765")
    assert mp.reconcile_https() is None and ran == []


def test_turning_reachability_or_the_gate_off_takes_https_away(monkeypatch):
    """Item 8: the settings save calls the off path when tailscale mode goes
    off, or the sign-in gate does (and not otherwise)."""
    from backend.config import settings as settings_store
    from backend.web.addons import settings as settings_addon

    called = []
    monkeypatch.setattr(
        mp, "on_reachability_off", lambda port: called.append(port) or {"on": False}
    )
    monkeypatch.setattr(mp, "on_make_reachable", lambda port: None)
    monkeypatch.setattr(
        settings_addon.restart, "auto_restart_for_tailscale", lambda **k: False
    )
    monkeypatch.setattr(
        settings_addon.mobile_announce, "announce_soon", lambda *a: None
    )
    monkeypatch.setattr(
        auth,
        "auth_enabled",
        lambda: settings_store.load_settings().general.auth_mode == "on",
    )
    monkeypatch.setattr(auth, "get_token", lambda: OWNER)
    monkeypatch.setattr(auth, "_configured_token", lambda: OWNER)
    settings_store.update_settings(
        general={"serve_mode": "tailscale", "auth_mode": "on"}
    )
    c = _owner()

    def save(general):
        r = c.post("/api/settings", json={"general": general}, headers=BROWSER)
        assert r.status_code == 200, r.text
        return r.json()

    j = save({"serve_mode": "local"})
    assert len(called) == 1 and j["phone_https"] == {"on": False}
    save({"serve_mode": "local"})  # already off: not again
    assert len(called) == 1
    save({"auth_mode": "off"})
    assert len(called) == 2
    save({"auth_mode": "off"})
    assert len(called) == 2


def test_tailscale_never_runs_under_the_test_suite():
    assert mp.HTTPS_ENABLED is None and mp._https_allowed() is False
    assert mp._run(["tailscale", "serve", "status", "--json"])[0] == -1
    assert mp.on_make_reachable(8765) is None


def test_the_https_route_is_for_the_person_only(gate, tailscale, monkeypatch):
    from backend.config import settings as settings_store

    owner = _owner()
    assert owner.post("/api/mobile/https").status_code == 403  # no browser marker
    assert (
        owner.post(
            "/api/mobile/https", headers=dict(BROWSER, **_bearer(OWNER))
        ).status_code
        == 403
    )
    assert (
        owner.post("/api/mobile/https", headers=BROWSER).status_code == 409
    )  # not reachable yet
    settings_store.update_settings(general={"serve_mode": "tailscale"})
    r = owner.post("/api/mobile/https", headers=BROWSER)
    assert r.status_code == 200 and r.json()["on"] is True
    assert owner.get("/api/mobile/https").json()["url"] == "https://box.ts.net"


def test_the_boot_choice_runs_when_the_router_is_included(monkeypatch):
    """The router's lifespan makes the one-time choice at a real boot (and
    is skipped under the test suite, where it would write settings)."""
    from fastapi import FastAPI

    seen = []
    monkeypatch.setattr(
        mp, "decide_default", lambda used=None: seen.append(used) or "on"
    )
    monkeypatch.setattr(mp, "_BOOT_PRIOR_USE", True)
    probe = FastAPI()
    probe.include_router(mp.router)
    with TestClient(probe):
        pass
    assert seen == []  # under pytest: skipped
    monkeypatch.setattr(mp, "_under_pytest", lambda: False)
    with TestClient(probe):
        pass
    assert seen == [True]  # what the import saw, before the banner could mint a token


# --- second review (letters A-I) ------------------------------------------------ #
def test_hello_v2_never_signs_what_v1_did_and_counts_its_origins():
    """E: a v2 context, a count and length prefixes: an empty list, a dropped
    origin, or two origins run together never give the same bytes."""
    assert mp.HELLO_CONTEXT == b"mfphone-hello-v2\n"
    v1 = b"mfphone-hello-v1\n" + b"box.ts.net\n" + b"n" * 20
    assert mp.hello_message("box.ts.net", "n" * 20, ()) != v1
    assert mp.hello_message("h", "n" * 20, ()).endswith(b"\n0")
    a = mp.hello_message("h", "n" * 20, ("https://a", "https://b"))
    b = mp.hello_message("h", "n" * 20, ("https://a\n10:https://b",))
    assert a != b
    assert a.endswith(b"\n2\n9:https://a\n9:https://b")


def test_hello_does_no_tailscale_work_before_the_identity_and_caches_addresses(
    gate, monkeypatch
):
    """H: a hello with no identity (503) runs no tailscale; with one, the
    addresses are worked out once per few seconds."""
    runs = []
    monkeypatch.setattr(mp, "_addresses_uncached", lambda: runs.append(1) or ([], []))
    c = TestClient(app)
    assert c.get("/api/mobile/hello", params={"nonce": "n" * 20}).status_code == 503
    assert runs == []
    assert mp.ensure_keys()
    for _ in range(3):
        assert c.get("/api/mobile/hello", params={"nonce": "n" * 20}).status_code == 200
    assert runs == [1]


def test_the_throttle_ignores_forwarded_for_and_has_a_total(monkeypatch):
    """I: a local process can't get fresh windows by choosing
    X-Forwarded-For, and many callers together hit the route's total."""
    from starlette.requests import Request

    def req(ip, fwd=None):
        h = [(b"x-forwarded-for", fwd.encode())] if fwd else []
        return Request({"type": "http", "headers": h, "client": (ip, 1)})

    for i in range(10):
        assert (
            mp.rate_limited("pair", req("127.0.0.1", "100.64.0.%d" % i), now=0.0)
            is False
        )
    assert mp.rate_limited("pair", req("127.0.0.1", "100.64.9.9"), now=0.0) is True
    mp._RATE.clear()
    mp._RATE_TOTAL.clear()
    got = [mp.rate_limited("pair", req("100.64.1.%d" % i), now=0.0) for i in range(31)]
    assert got[:30] == [False] * 30 and got[30] is True  # RATE_TOTALS["pair"] = 30


def test_the_throttle_evicts_the_oldest_window_not_all_of_them(monkeypatch):
    from starlette.requests import Request

    monkeypatch.setattr(mp, "_RATE_MAX_KEYS", 5)
    monkeypatch.setitem(mp.RATE_TOTALS, "pair", 10**6)

    def req(ip):
        return Request({"type": "http", "headers": [], "client": (ip, 1)})

    for _ in range(10):
        mp.rate_limited("pair", req("100.64.0.1"), now=0.0)
    assert mp.rate_limited("pair", req("100.64.0.1"), now=0.0) is True
    for i in range(3):  # a few other callers: the busy one keeps its window
        mp.rate_limited("pair", req("100.64.2.%d" % i), now=0.0)
    assert len(mp._RATE) <= 5
    assert mp.rate_limited("pair", req("100.64.0.1"), now=0.0) is True


def test_no_number_of_addresses_pushes_the_total_out(monkeypatch):
    """6: the totals live outside the evicted map: 5000 fresh addresses
    (past the 4096 kept windows) still hit the route's total."""
    from starlette.requests import Request

    def req(ip):
        return Request({"type": "http", "headers": [], "client": (ip, 1)})

    got = [
        mp.rate_limited("hello", req("10.%d.%d.1" % (i // 250, i % 250)), now=0.0)
        for i in range(5000)
    ]
    assert got.count(False) == mp.RATE_TOTALS["hello"]
    assert len(mp._RATE) <= mp._RATE_MAX_KEYS
    assert mp._RATE_TOTAL["hello"][1] == 5000


def test_the_pair_call_derives_the_address_without_any_lookup(monkeypatch):
    """H: no netstat/ps on the event loop: the address is the socket peer."""
    from starlette.requests import Request

    from backend.web.core import tailnet_trust

    monkeypatch.setattr(
        tailnet_trust, "peer_ip", lambda scope: pytest.fail("looked up")
    )
    r = Request(
        {
            "type": "http",
            "headers": [(b"x-forwarded-for", b"100.64.0.5")],
            "client": ("127.0.0.1", 5),
        }
    )
    assert mp._caller_address(r) == "127.0.0.1"


def test_a_bearer_phone_signs_itself_out_and_nothing_else(gate):
    """G: the iPhone app (a Bearer, no browser markers) may revoke its own
    id; never another phone's; never rename."""
    owner = _owner()
    a = _pair_app(_ticket_of(_qr(owner))).json()
    b = _pair_app(_ticket_of(_qr(owner)), "Other").json()
    c = TestClient(app)
    url = "/api/mobile/phones/%s/"
    assert (
        c.post(
            url % b["phone_id"] + "revoke", headers=_bearer(a["credential"])
        ).status_code
        == 403
    )
    assert (
        c.post(
            url % a["phone_id"] + "rename",
            json={"name": "x"},
            headers=_bearer(a["credential"]),
        ).status_code
        == 403
    )
    relayed = dict(_bearer(a["credential"]), **{"x-mindflock-remote": "1"})
    assert c.post(url % a["phone_id"] + "revoke", headers=relayed).status_code in (
        400,
        403,
    )
    r = c.post(url % a["phone_id"] + "revoke", headers=_bearer(a["credential"]))
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert [p["id"] for p in ma.list_phones()] == [b["phone_id"]]
    # The owner's own token as a bearer (an agent) still manages nothing.
    assert (
        c.post(url % b["phone_id"] + "revoke", headers=_bearer(OWNER)).status_code
        == 403
    )


def test_signs_itself_out_needs_a_browser_fetch_for_a_cookie(store):
    c, p = ma.redeem_ticket(ma.mint_ticket()["ticket"], "")
    cookie = [(b"cookie", ("%s=%s" % (auth.cookie_name_for(c), c)).encode())]
    assert mp.signs_itself_out({"headers": cookie}, p["id"]) is False  # no fetch marker
    same = cookie + [(b"sec-fetch-site", b"same-origin")]
    assert mp.signs_itself_out({"headers": same}, p["id"]) is True
    assert mp.signs_itself_out({"headers": same}, "someone-else") is False


def test_the_lifespan_is_a_context_manager_and_boot_a_plain_function():
    """I: the decorator sits on the lifespan, not on _boot."""
    import inspect

    assert not inspect.isasyncgenfunction(mp._boot) and not hasattr(
        mp._boot, "__wrapped__"
    )
    assert hasattr(mp._lifespan, "__wrapped__")
    assert inspect.isasyncgenfunction(mp._lifespan.__wrapped__)


def test_the_lifespan_starts_no_loop_under_the_test_suite(monkeypatch):
    started = []
    monkeypatch.setattr(mp, "reconcile_loop", lambda *a: started.append(1))

    async def run():
        async with mp._lifespan(None):
            pass

    asyncio.run(run())
    assert started == []


def test_the_reconcile_retries_on_a_timer(monkeypatch):
    """6: tailscaled may not be up at boot: the off-reconcile runs again and
    again until the loop is cancelled (at shutdown)."""
    ran = []
    monkeypatch.setattr(mp, "reconcile_https", lambda: ran.append(1))

    async def run():
        task = asyncio.ensure_future(mp.reconcile_loop(0.01))
        await asyncio.sleep(0.08)
        task.cancel()

    asyncio.run(run())
    assert len(ran) >= 3


def test_the_reconcile_takes_away_a_recorded_entry_once_tailscale_answers(
    tailscale, monkeypatch
):
    """6: the first tries find tailscale unreadable (not up): nothing run,
    the record kept; a later try removes it."""
    calls, serve = tailscale
    mp.phone_https_on(8765)
    monkeypatch.setattr(auth, "auth_enabled", lambda: False)
    monkeypatch.setattr(server, "_server_port", lambda: 8765)
    monkeypatch.setattr(mp, "HTTPS_ENABLED", True)
    serve["status"] = None
    calls.clear()
    mp.reconcile_https()
    assert _serve_cmds(calls) == [] and mp.https_created() == "box.ts.net:8765"
    serve["status"] = OURS
    mp.reconcile_https()
    assert _serve_cmds(calls) == [["tailscale", "serve", "--https=443", "off"]]
    assert mp.https_created() == ""


@pytest.mark.parametrize(
    "status,ours",
    [
        (OURS, True),
        # Another app on 443, MindFlock somewhere else: not ours.
        (
            {
                "Web": {
                    "box.ts.net:443": {
                        "Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}
                    },
                    "box.ts.net:8443": {
                        "Handlers": {"/": {"Proxy": "http://127.0.0.1:8765"}}
                    },
                }
            },
            False,
        ),
        # MindFlock on a path under another app: not ours.
        (
            {
                "Web": {
                    "box.ts.net:443": {
                        "Handlers": {
                            "/": {"Proxy": "http://127.0.0.1:3000"},
                            "/mf": {"Proxy": "http://127.0.0.1:8765"},
                        }
                    }
                }
            },
            False,
        ),
        # The shared link's Tailscale Service proxying to this port.
        (
            {
                "Services": {
                    "svc:mindflock": {
                        "Web": {
                            "mindflock.tail.ts.net:443": {
                                "Handlers": {"/": {"Proxy": "http://127.0.0.1:8765"}}
                            }
                        }
                    }
                }
            },
            False,
        ),
        ({}, False),
        (None, False),
    ],
)
def test_the_signed_https_origin_is_only_mindflocks_own_443(tailscale, status, ours):
    """D: the strict test, from ``serve status --json``."""
    _calls, serve = tailscale
    serve["status"] = status
    assert mp.serves_https_root("box.ts.net", 8765) is ours
    assert mp.serves_https_root("", 8765) is False


def test_the_exposure_warning_keeps_the_broad_serve_check(monkeypatch):
    """5: any ``tailscale serve`` entry fronting the port counts for the
    gate-off warning (a path, the shared link's service), not only the
    strict 443-root one the phone's https list uses."""
    import subprocess as sp

    from backend import tailscale_cli

    monkeypatch.setattr(tailscale_cli, "tailscale_bin", lambda: "/fake/tailscale")
    text = "https://mindflock.tail.ts.net (tailnet only)\n|-- / proxy http://127.0.0.1:8765\n"
    monkeypatch.setattr(
        tailscale_cli,
        "run",
        lambda args, **kw: sp.CompletedProcess(args, 0, text.encode(), b""),
    )
    assert ma._tailscale_serves_port(8765) is True
    assert ma._tailscale_serves_port(9999) is False


def test_the_address_answer_is_worked_out_once_however_many_ask(monkeypatch):
    """6: single-flight: callers that arrive while it is being worked out
    wait for that answer instead of running tailscale again."""
    import threading

    runs = []
    gate_ev = threading.Event()

    def slow():
        runs.append(1)
        gate_ev.wait(1.0)
        return (["https://box.ts.net"], [])

    monkeypatch.setattr(mp, "_addresses_uncached", slow)
    out = []
    threads = [
        threading.Thread(target=lambda: out.append(mp.addresses())) for _ in range(5)
    ]
    for t in threads:
        t.start()
    gate_ev.set()
    for t in threads:
        t.join(2.0)
    assert runs == [1] and len(out) == 5
