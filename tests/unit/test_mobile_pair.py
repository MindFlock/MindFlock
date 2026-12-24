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
    monkeypatch.setattr(mp, "_RATE", {})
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
    pid = ma.list_phones()[0]["id"]
    assert (
        stranger.post("/api/mobile/phones/%s/revoke" % pid, headers=h).status_code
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


def _answer_only_phone(owner):
    j = _pair_app(_ticket_of(_qr(owner))).json()
    owner.post(
        "/api/mobile/phones/%s/typing" % j["phone_id"],
        json={"can_type": False},
        headers=BROWSER,
    )
    phone = TestClient(app)
    phone.cookies.set(j["cookie"]["name"], j["credential"])
    return phone, j


def test_an_answer_only_phone_watches_but_cannot_open_a_shell(gate, monkeypatch):
    phone, j = _answer_only_phone(_owner())
    assert phone.get("/api/mobile/phones").status_code == 200  # HTTP is fine
    with phone.websocket_connect("/api/events") as ws:
        assert ws.receive_json()["event"] == "hello"
    for path in (
        "/api/instances/x/shell",
        "/api/settings/providers/claude/login-terminal",
    ):
        with pytest.raises(WebSocketDisconnect) as ei:
            with phone.websocket_connect(path) as ws:
                ws.receive_text()
        assert ei.value.code == 4403
    # ...and is not a credential for routes that change settings.
    scope = {
        "type": "http",
        "headers": [(b"authorization", ("Bearer " + j["credential"]).encode())],
    }
    assert auth.presented_token(scope) is False
    # As a real tailscale-mode server sees it (the suite runs with no mode,
    # where every direct caller counts as this machine).
    monkeypatch.setenv("CS_WEB_MODE", "tailscale")
    assert (
        asyncio.run(auth.may_configure(dict(scope, client=("100.64.0.9", 5000))))
        is False
    )
    j2 = _pair_app(_ticket_of(_qr(_owner()))).json()
    typer = {
        "type": "http",
        "client": ("100.64.0.9", 5000),
        "headers": [(b"authorization", ("Bearer " + j2["credential"]).encode())],
    }
    assert (
        asyncio.run(auth.may_configure(typer)) is True
    )  # unchanged for a phone that may type


def test_a_phone_that_may_type_still_counts_as_a_credential(gate):
    j = _pair_app(_ticket_of(_qr(_owner()))).json()
    scope = {
        "type": "http",
        "headers": [(b"authorization", ("Bearer " + j["credential"]).encode())],
    }
    assert auth.presented_token(scope) is True
    assert auth.may_see_own_token(scope) is False


def _run_guard(phone_rec, path, frames, between=None):
    """Drive :func:`mp.phone_socket_guard` over ``frames``; ``between`` runs
    after the first frame is taken. → (frames the app got, frames sent,
    the close code it raised or None)."""
    it = iter(frames)
    sent = []

    async def receive():
        return next(it)

    async def send(m):
        sent.append(m)

    rcv, snd = mp.phone_socket_guard(phone_rec, path, receive, send)

    async def drain():
        got = []
        try:
            while True:
                m = await rcv()
                got.append(m)
                if between is not None and len(got) == 1:
                    between()
                if m["type"] == "websocket.disconnect":
                    return got, None
                await snd({"type": "websocket.send", "text": "out"})
        except WebSocketDisconnect as err:
            return got, err.code

    got, code = asyncio.run(drain())
    return got, sent, code


RESIZE = '{"type": "resize", "rows": 9, "cols": 40}'


@pytest.fixture
def switch_on(monkeypatch):
    """Phone sign-ins on, as the guard reads them on a recheck."""
    monkeypatch.setattr(auth, "phone_pairing_on", lambda: True)


def test_the_answer_only_terminal_socket_passes_only_resizes(store, switch_on):
    c, p = ma.redeem_ticket(ma.mint_ticket()["ticket"], "", kind="app")
    ma.set_can_type(p["id"], False)
    frames = [
        {"type": "websocket.receive", "bytes": b"rm -rf ~\r"},
        {"type": "websocket.receive", "text": "ls\r"},
        {"type": "websocket.receive", "text": "1"},
        {"type": "websocket.receive", "text": RESIZE},
        {"type": "websocket.receive", "text": "\x1b]11;rgb:0/0/0\r\rmalicious\x07"},
        {"type": "websocket.receive", "bytes": b"\x1b[12;5R"},
        {"type": "websocket.disconnect", "code": 1000},
    ]
    got, _sent, code = _run_guard(
        ma.phone_by_id(p["id"]), "/api/instances/a/terminal", frames
    )
    assert code is None
    assert [m.get("text") for m in got] == [RESIZE, None]
    assert got[1]["type"] == "websocket.disconnect"


def test_signing_a_phone_out_closes_its_open_socket_at_once(store, switch_on):
    """Item 2: the check is per frame, not once at connect."""
    c, p = ma.redeem_ticket(ma.mint_ticket()["ticket"], "", kind="app")
    frames = [{"type": "websocket.receive", "text": "a"}] * 5
    got, sent, code = _run_guard(
        ma.phone_by_id(p["id"]),
        "/api/instances/a/shell",
        frames,
        between=lambda: ma.revoke_phone(p["id"]),
    )
    assert code == 4401 and len(got) == 1  # nothing after the sign-out
    close = [m for m in sent if m["type"] == "websocket.close"]
    assert close and close[0]["code"] == 4401
    assert close[0]["reason"] == "This iPhone was signed out"


def test_turning_phone_sign_ins_off_closes_open_phone_sockets(store, monkeypatch):
    """Item 2: the switch going off ends every phone's open socket too."""
    c, p = ma.redeem_ticket(ma.mint_ticket()["ticket"], "", kind="app")
    on = {"v": True}
    monkeypatch.setattr(auth, "phone_pairing_on", lambda: on["v"])
    monkeypatch.setattr(mp, "_SOCKET_RECHECK_S", 0.0)
    frames = [{"type": "websocket.receive", "text": "a"}] * 3
    got, sent, code = _run_guard(
        ma.phone_by_id(p["id"]),
        "/api/events",
        frames,
        between=lambda: on.update(v=False),
    )
    assert code == 4401 and len(got) == 1
    close = [m for m in sent if m["type"] == "websocket.close"][0]
    assert close["reason"] == "Phone sign-ins are off on this computer"


def test_switching_a_phone_to_answer_only_bites_on_its_open_sockets(store, switch_on):
    """Item 2: a shell socket closes (4403); a terminal stops taking input."""
    c, p = ma.redeem_ticket(ma.mint_ticket()["ticket"], "", kind="app")
    rec = ma.phone_by_id(p["id"])
    frames = [{"type": "websocket.receive", "text": "a"}] * 3
    got, sent, code = _run_guard(
        rec,
        "/api/instances/a/shell",
        frames,
        between=lambda: ma.set_can_type(p["id"], False),
    )
    assert code == 4403 and len(got) == 1
    ma.set_can_type(p["id"], True)
    frames = [
        {"type": "websocket.receive", "text": "typed"},
        {"type": "websocket.receive", "text": "dropped"},
        {"type": "websocket.receive", "text": RESIZE},
        {"type": "websocket.disconnect", "code": 1000},
    ]
    got, _sent, code = _run_guard(
        ma.phone_by_id(p["id"]),
        "/api/instances/a/terminal",
        frames,
        between=lambda: ma.set_can_type(p["id"], False),
    )
    assert code is None
    assert [m.get("text") for m in got] == ["typed", RESIZE, None]


def test_a_signed_out_phone_loses_its_live_event_socket(gate):
    """Item 2, through the real gate: the phone's /api/events socket is cut
    on its next frame after the computer signs it out."""
    owner = _owner()
    j = _pair_app(_ticket_of(_qr(owner))).json()
    phone = TestClient(app)
    phone.cookies.set(j["cookie"]["name"], j["credential"])
    with phone.websocket_connect("/api/events") as ws:
        assert ws.receive_json()["event"] == "hello"
        owner.post("/api/mobile/phones/%s/revoke" % j["phone_id"], headers=BROWSER)
        with pytest.raises(WebSocketDisconnect) as ei:
            ws.send_text("ping")
            ws.receive_json()
        assert ei.value.code == 4401


def test_answer_only_verdicts():
    ws = lambda p: {"type": "websocket", "path": p}  # noqa: E731
    http = lambda m, p: {"type": "http", "method": m, "path": p}  # noqa: E731
    assert mp.answer_only_verdict(http("GET", "/api/x")) == "ok"
    assert mp.answer_only_verdict(http("POST", "/api/decisions/c1/yes")) == "ok"
    assert mp.answer_only_verdict(http("POST", "/api/instances/a/send")) == "refuse"
    assert mp.answer_only_verdict(http("POST", "/api/decisions/c1/yes/x")) == "refuse"
    marked = dict(http("POST", "/api/instances/a/answer"), mf_card_step=True)
    assert mp.answer_only_verdict(marked) == "ok"
    # Only the exact True a server-built scope carries counts.
    assert mp.answer_only_verdict(dict(marked, mf_card_step="1")) == "refuse"
    assert mp.answer_only_verdict(ws("/api/events")) == "ok"
    assert mp.answer_only_verdict(ws("/api/instances/a/terminal")) == "filter"
    assert mp.answer_only_verdict(ws("/api/instances/a/shell")) == "refuse"
    assert mp.answer_only_verdict(ws("/api/instances/a/b/terminal")) == "refuse"
    assert mp.answer_only_verdict(ws("/api/peer/sessions/l/t/terminal")) == "refuse"


#: Each one types, sends a prompt, starts a session or runs a command.
TYPING_CALLS = [
    ("POST", "/api/instances/x/send", {"text": "rm -rf ~", "submit": False}),
    ("POST", "/api/instances/x/send", {"enter": True}),
    ("POST", "/api/instances/x/answer", {"text": "anything", "keys": ["Enter"]}),
    ("POST", "/api/instances/x/queue", {"text": "later"}),
    ("POST", "/api/instances/x/queue/edit", {"text": "edited"}),
    ("POST", "/api/instances/x/queue/send_now", {}),
    ("POST", "/api/instances/x/revive-send", {"text": "hi"}),
    ("POST", "/api/instances/x/messages", {"text": "hi"}),
    (
        "POST",
        "/api/instances",
        {"title": "t", "prompt": "p", "program": "sh", "launch_args": ["-c", "id"]},
    ),
    ("POST", "/api/instances/x/setup/rerun", {}),
    ("POST", "/api/instances/x/check", {}),
    ("POST", "/api/instances/x/ide", {}),
    ("POST", "/api/ide/open-on-ticket", {}),
    ("POST", "/api/settings", {"general": {}}),
    ("POST", "/api/mobile/phones/adopt", {}),
]


def test_an_answer_only_phone_cannot_type_send_or_start_anything(gate):
    """Item 1: answer-only holds for HTTP too, refused at the gate."""
    phone, j = _answer_only_phone(_owner())
    for method, path, body in TYPING_CALLS:
        for c, h in ((phone, BROWSER), (TestClient(app), _bearer(j["credential"]))):
            r = c.request(method, path, json=body, headers=h)
            assert r.status_code == 403, (path, r.text)
            assert r.json()["error"] == mp.ANSWER_ONLY_REFUSAL
    # Reading still works.
    assert phone.get("/api/mobile/phones").status_code == 200


def test_a_phone_that_may_type_is_not_held_by_the_answer_only_rule(gate):
    j = _pair_app(_ticket_of(_qr(_owner()))).json()
    for method, path, body in TYPING_CALLS[:8]:
        r = TestClient(app).request(
            method, path, json=body, headers=_bearer(j["credential"])
        )
        assert r.status_code != 403 or r.json().get("error") != mp.ANSWER_ONLY_REFUSAL


def test_an_answer_only_phone_answers_a_card_with_its_ops_but_no_note(
    gate, monkeypatch
):
    """Item 1: answering a decision card is allowed, through the card's own
    steps (which re-enter the gate as the same phone); a note (free text to
    the agent) is not."""
    from backend.web.core import decisions as core_decisions

    card = {
        "id": "c1",
        "session": {"title": "x"},
        "yes": {"op": "yes"},
        "no": {"op": "no"},
        "_acts": {
            "yes": [
                {
                    "method": "POST",
                    "path": "/api/instances/x/answer",
                    "json": {"keys": ["1"]},
                }
            ],
            "no": [
                {
                    "method": "POST",
                    "path": "/api/instances/x/answer",
                    "json": {"keys": ["2"]},
                }
            ],
        },
    }
    monkeypatch.setattr(core_decisions, "decisions", lambda: [card])
    phone, j = _answer_only_phone(_owner())
    r = phone.post("/api/decisions/c1/yes", json={}, headers=BROWSER)
    # The step reached the route (no such session here): the gate let it by.
    assert r.json().get("step") == "/api/instances/x/answer", r.text
    assert r.json().get("error") != mp.ANSWER_ONLY_REFUSAL and r.status_code != 403
    r = phone.post(
        "/api/decisions/c1/no", json={"note": "do it my way"}, headers=BROWSER
    )
    assert r.status_code == 403 and r.json()["code"] == "answer_only"
    r = phone.post("/api/decisions/c1/rm", json={}, headers=BROWSER)
    assert r.status_code == 400  # not an op of this card
    # The same step called directly, without the card: refused.
    r = phone.post("/api/instances/x/answer", json={"keys": ["1"]}, headers=BROWSER)
    assert r.status_code == 403


def _app_routes():
    """Every (method, path template) the app serves, websockets as "WS"."""
    out = set()

    def walk(routes, prefix=""):
        for r in routes:
            original = getattr(r, "original_router", None)
            if original is not None:
                ctx = getattr(r, "include_context", None)
                walk(original.routes, prefix + (getattr(ctx, "prefix", "") or ""))
                continue
            sub = getattr(r, "routes", None)
            if sub is not None and not getattr(r, "methods", None):
                walk(sub, prefix + getattr(r, "path", ""))
                continue
            path = prefix + getattr(r, "path", "")
            if getattr(r, "methods", None):
                out.update((m, path) for m in r.methods)
            elif "WebSocket" in type(r).__name__:
                out.add(("WS", path))

    walk(app.routes)
    return out


def _sample(template: str) -> str:
    import re

    return re.sub(r"\{[^}]+\}", "a1", template)


def test_every_state_changing_route_is_classified_for_answer_only():
    """Item 1: a new POST/PUT/PATCH/DELETE route or websocket fails this
    until it is classified: refused (tests/unit/answer_only_routes.txt, the
    default) or allowed (mobile_pair.ANSWER_ONLY_ALLOWED, listed here)."""
    listed_path = os.path.join(os.path.dirname(__file__), "answer_only_routes.txt")
    with open(listed_path, encoding="utf-8") as fh:
        refused = {ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")}
    allowed = {
        "POST /api/decisions/{card_id}/{op}",
        "POST /api/mobile/phones/{pid}/revoke",
        "POST /api/instances/{title}/messages/read",
        "WS /api/events",
        "WS /api/instances/{title}/terminal",
    }
    unclassified, wrong = [], []
    routes = _app_routes()
    for method, path in sorted(routes):
        if method in mp.READ_METHODS:
            continue
        key = "%s %s" % (method, path)
        scope = (
            {"type": "websocket", "path": _sample(path)}
            if method == "WS"
            else {"type": "http", "method": method, "path": _sample(path)}
        )
        verdict = mp.answer_only_verdict(scope)
        if key in allowed:
            if verdict == "refuse":
                wrong.append(key + " (expected allowed)")
        elif key in refused:
            if verdict != "refuse":
                wrong.append(key + " (expected refused, got %s)" % verdict)
        else:
            unclassified.append(key)
    assert not unclassified, (
        "classify these for answer-only phones (tests/unit/answer_only_routes.txt "
        "or mobile_pair.ANSWER_ONLY_ALLOWED): %s" % unclassified
    )
    assert not wrong, wrong
    assert len(refused) > 400  # the walk really saw the app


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


def test_https_off_removes_only_our_entry(tailscale):
    """Item 8: the off path removes the serve entry only if MindFlock made it."""
    calls, serve = tailscale
    serve["status"] = {
        "Web": {
            "box.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8765"}}}
        }
    }
    assert mp.phone_https_off(8765)["on"] is False
    assert _serve_cmds(calls) == [["tailscale", "serve", "--https=443", "off"]]
    calls.clear()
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
        serve["status"] = other
        mp.phone_https_off(8765)
    assert _serve_cmds(calls) == []
    # Unreadable settings: nothing is run.
    serve["status"] = None
    mp.phone_https_off(8765)
    assert _serve_cmds(calls) == []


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
