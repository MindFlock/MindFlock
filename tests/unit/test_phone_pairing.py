"""Paired phones: a one-time ticket in the phone link, a sign-in per phone.

backend/web/core/mobile_access.py (the store) and the routes beside ``/m``
in server.py. The auth gate's half (accepting a phone credential, letting
the pair call through) lives in core/auth.py behind the person's
switch ``general.phone_pairing`` (``auth.phone_pairing_on``); :func:`hooked`
below turns it on through the settings store, so the whole round trip —
scan, sign in, use, revoke — runs through the real gate end to end.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from backend.web import server
from backend.web.core import auth
from backend.web.core import mobile_access as ma
from backend.web.core import mobile_pair as mp
from backend.web.server import app

REAL_PAIRING_LIVE = ma.pairing_live
BROWSER = {"sec-fetch-site": "same-origin", "sec-fetch-mode": "cors"}
IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
)


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PHONES_FILE", str(tmp_path / "phones.json"))
    monkeypatch.setattr(ma, "_TICKETS", {})
    monkeypatch.setattr(ma, "_SEEN_WRITTEN", {})
    monkeypatch.setattr(ma, "_PHONES_CACHE", {"mtime": None, "path": "", "phones": {}})
    monkeypatch.setattr(mp, "_RATE", {})
    return tmp_path / "phones.json"


def _redeem(client, ticket: str, ua: str = IPHONE):
    """The ``/pair`` page's web button: trade the ticket for this browser's
    own sign-in (an ``HttpOnly`` cookie on ``client``)."""
    return client.post(
        "/api/mobile/pair",
        json={"ticket": ticket, "mode": "cookie"},
        headers={"user-agent": ua},
    )


# --- the store --------------------------------------------------------------- #
def test_a_ticket_signs_in_one_phone_once():
    t = ma.mint_ticket(now=1000)
    got = ma.redeem_ticket(t["ticket"], IPHONE, now=1001)
    assert got is not None
    cred, phone = got
    assert phone["name"] == "iPhone · Safari" and phone["via"] == "ticket"
    assert ma.phone_credential_valid(cred, now=1002)
    # Spent: the same link gets nothing the second time.
    assert ma.redeem_ticket(t["ticket"], IPHONE, now=1003) is None
    # The credential is not the ticket, and neither is the access token.
    assert cred != t["ticket"]


def test_a_ticket_dies_after_ten_minutes_and_a_dead_one_is_retired():
    t = ma.mint_ticket(now=0)
    assert t["expires_at"] == ma.TICKET_TTL_S == 600
    assert ma.redeem_ticket(t["ticket"], "", now=600) is None
    assert ma._TICKETS == {}


def test_a_fresh_ticket_is_shown_again_rather_than_minted_anew():
    a = ma.mint_ticket(now=0)
    assert ma.mint_ticket(now=500)["ticket"] == a["ticket"]  # 100 s left
    b = ma.mint_ticket(now=541)  # under a minute left: a new one
    assert b["ticket"] != a["ticket"]
    # Both still work until spent or expired.
    assert ma.redeem_ticket(a["ticket"], "", now=590) is not None
    assert ma.redeem_ticket(b["ticket"], "", now=590) is not None


def test_unknown_or_silly_tickets_get_nothing():
    assert ma.redeem_ticket("", "") is None
    assert ma.redeem_ticket("x" * 500, "") is None
    assert ma.redeem_ticket("not-a-ticket", "") is None


def test_revoking_one_phone_leaves_the_others_signed_in(store):
    c1, p1 = ma.redeem_ticket(ma.mint_ticket(now=0)["ticket"], IPHONE, now=1)
    c2, p2 = ma.redeem_ticket(
        ma.mint_ticket(now=200)["ticket"], "Android Chrome", now=201
    )
    assert {p["id"] for p in ma.list_phones()} == {p1["id"], p2["id"]}
    assert ma.revoke_phone(p1["id"])
    assert not ma.phone_credential_valid(c1)
    assert ma.phone_credential_valid(c2)
    assert not ma.revoke_phone(p1["id"])
    # Only hashes on disk.
    text = store.read_text()
    assert c2 not in text and ma._digest(c2) in text


def test_rename_and_last_seen_listing():
    c1, p1 = ma.redeem_ticket(ma.mint_ticket(now=0)["ticket"], IPHONE, now=10)
    c2, p2 = ma.redeem_ticket(
        ma.mint_ticket(now=100)["ticket"], "Android Chrome", now=110
    )
    assert ma.rename_phone(p1["id"], "  Work   phone ")["name"] == "Work phone"
    assert ma.rename_phone(p1["id"], "   ") is None
    assert ma.rename_phone("nope", "x") is None
    ma.phone_credential_valid(c1, now=5000)  # seen most recently
    rows = ma.list_phones()
    assert [r["id"] for r in rows] == [p1["id"], p2["id"]]
    assert rows[0]["last_seen"] == 5000 and rows[0]["name"] == "Work phone"


def test_last_seen_reaches_disk_at_most_once_a_minute(store):
    c, p = ma.redeem_ticket(ma.mint_ticket(now=0)["ticket"], "", now=0)
    ma.phone_credential_valid(c, now=30)
    assert '"last_seen": 0' in store.read_text().replace(".0", "")
    ma.phone_credential_valid(c, now=61)
    assert "61" in store.read_text()


def test_two_servers_on_one_store_see_each_others_revokes(store):
    c, p = ma.redeem_ticket(ma.mint_ticket(now=0)["ticket"], "", now=0)
    # Another server rewrites the file without this phone.
    import json
    import os
    import time

    store.write_text(json.dumps({"phones": {}}))
    os.utime(store, ns=(time.time_ns() + 10**9, time.time_ns() + 10**9))
    assert not ma.phone_credential_valid(c)


def test_phone_names_from_the_browser():
    assert (
        ma.phone_name("Mozilla/5.0 (Linux; Android 14) Chrome/126 Mobile")
        == "Android · Chrome"
    )
    assert ma.phone_name("Mozilla/5.0 (iPad; CPU OS 17_0) CriOS/126") == "iPad · Chrome"
    assert ma.phone_name("SamsungBrowser/25 Android") == "Android · Samsung Internet"
    assert ma.phone_name("") == "Phone"


def test_a_corrupt_store_reads_as_no_phones(store):
    store.write_text("{not json")
    assert ma.list_phones() == []
    store.write_text('{"phones": {"a": {"hash": "short"}, "b": "x"}}')
    assert ma.list_phones() == []


# --- the QR and the banner --------------------------------------------------- #
def test_the_settings_qr_carries_the_ticket_not_the_token(monkeypatch):
    monkeypatch.setattr(ma, "_signin_tokens", lambda shared: ["OWNER-TOKEN"])
    monkeypatch.setattr(ma._shared_link, "advertised_url", lambda: None)
    monkeypatch.setattr(ma._shared_link, "status", lambda login: {})
    monkeypatch.setattr(server, "_local_only_mode", lambda: False)
    monkeypatch.setattr(server, "_tailscale_info", lambda: ("box.ts.net", None))
    monkeypatch.setattr(server, "_tailscale_serves_port", lambda p: False)
    monkeypatch.setattr(server, "_mobile_svg", lambda d: "<svg/>")
    monkeypatch.setattr(ma, "_phone_app", lambda inc: {})
    t = ma.mint_ticket()
    info = ma._mobile_info(include_tokens=True, ticket=t)
    # T-151: the ticket rides in the /pair page's fragment, never the query.
    assert info["qr_target"].startswith("http://box.ts.net:")
    assert "/pair#" in info["qr_target"]
    assert _ticket_of(info["qr_target"]) == t["ticket"]
    assert "?" not in info["qr_target"]
    assert "OWNER-TOKEN" not in info["qr_target"]
    assert info["ticket"]["expires_at"] == t["expires_at"]
    # Without a ticket: today's QR, token and all.
    plain = ma._mobile_info(include_tokens=True)
    assert plain["qr_target"].endswith("?token=OWNER-TOKEN") and plain["ticket"] is None


def test_pairing_is_dormant_until_the_person_turns_it_on(monkeypatch):
    from backend.config import settings as settings_store

    monkeypatch.setattr(auth, "auth_enabled", lambda: True)
    assert auth.phone_pairing_on() is False  # the default
    assert ma.pairing_live() is False
    settings_store.update_settings(general={"phone_pairing": True})
    assert ma.pairing_live() is True
    monkeypatch.setattr(auth, "auth_enabled", lambda: False)
    assert ma.pairing_live() is False  # gate off: a link carries no secret


def test_tickets_are_kept_out_of_the_request_log():
    q = "ticket=abc&layout=classic&token=t1"
    assert server._LOG_TOKEN_RE.sub(r"\1<redacted>", q) == (
        "ticket=<redacted>&layout=classic&token=<redacted>"
    )


# --- the routes (gate off, as the suite runs) ------------------------------- #
@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(ma, "pairing_live", lambda: True)
    monkeypatch.setattr(ma._shared_link, "advertised_url", lambda: None)
    monkeypatch.setattr(ma, "tailnet_url", lambda: ("http://box.ts.net:9000/m", True))
    monkeypatch.setattr(server, "_mobile_svg", lambda d: "<svg>%s</svg>" % d)


def test_minting_needs_a_persons_browser(live):
    c = TestClient(app)
    # A bearer call is what the MCP tools, the CLI and agents make.
    r = c.post("/api/mobile/ticket", headers=dict(BROWSER, authorization="Bearer x"))
    assert r.status_code == 403
    # No browser fetch marker (curl, urllib): refused.
    assert c.post("/api/mobile/ticket").status_code == 403
    # Relayed by another MindFlock: refused.
    r = c.post(
        "/api/mobile/ticket", headers=dict(BROWSER, **{"x-mindflock-remote": "1"})
    )
    assert r.status_code == 403
    r = c.post("/api/mobile/ticket", headers=BROWSER)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["url"].startswith("http://box.ts.net:9000/pair#")
    assert ma._TICKETS and _ticket_of(j["url"])
    assert j["ttl_s"] == 600 and "<svg>" in j["qr_svg"]


def test_minting_is_409_while_dormant(monkeypatch):
    monkeypatch.setattr(ma, "pairing_live", lambda: False)
    r = TestClient(app).post("/api/mobile/ticket", headers=BROWSER)
    assert r.status_code == 409 and r.json()["pairing"] is False


def test_no_mcp_tool_or_cli_command_mints_a_ticket():
    import pathlib

    root = pathlib.Path(server.__file__).resolve().parents[2]
    for sub in ("backend/mcp", "backend/cli.py"):
        p = root / sub
        files = [p] if p.is_file() else list(p.rglob("*.py"))
        for f in files:
            assert "/api/mobile/ticket" not in f.read_text(encoding="utf-8"), f
            assert "/api/mobile/phones" not in f.read_text(encoding="utf-8"), f


def test_the_web_pair_call_signs_the_phone_in_and_spends_the_ticket(live):
    t = ma.mint_ticket()
    phone = TestClient(app)
    r = _redeem(phone, t["ticket"])
    assert r.status_code == 200 and r.json()["next"] == "/m"
    cookie = r.headers["set-cookie"]
    assert cookie.startswith("mf_auth_") and "HttpOnly" in cookie
    cred = cookie.split("=", 1)[1].split(";", 1)[0]
    assert ma.phone_credential_valid(cred)
    assert [p["name"] for p in ma.list_phones()] == ["iPhone · Safari"]
    assert _redeem(phone, t["ticket"]).status_code == 410  # spent


def test_m_never_takes_a_ticket_from_its_address(live):
    """Item 9: ``/m?ticket=`` redeemed nothing since T-151 minted only
    ``/pair#`` links (tickets live 10 minutes, in memory): it is gone. The
    page loads as itself; the ticket is not spent and no cookie is set."""
    t = ma.mint_ticket()
    r = TestClient(app).get(
        "/m", params={"ticket": t["ticket"]}, follow_redirects=False
    )
    assert r.status_code == 200 and "set-cookie" not in r.headers
    assert any(v["ticket"] == t["ticket"] for v in ma._TICKETS.values())
    assert ma.list_phones() == []
    assert not hasattr(server, "_mobile_ticket_answer")
    assert not hasattr(ma, "TICKET_PARAM") and not hasattr(ma, "TICKET_SPENT_HTML")


def _ticket_of(url: str) -> str:
    """The ticket in a pairing link (``…/pair#<ticket>.<fingerprint>``)."""
    return url.split("#", 1)[1].split(".", 1)[0]


def _request(path: str, query: str, headers=None) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": path,
            "query_string": query.encode(),
            "headers": [(k.encode(), v.encode()) for k, v in (headers or {}).items()],
            "scheme": "https",
            "server": ("box", 443),
            "client": ("100.64.0.9", 5000),
        }
    )


def test_the_phone_list_marks_this_phone(live):
    t = ma.mint_ticket()
    phone = TestClient(app)
    assert _redeem(phone, t["ticket"]).status_code == 200
    j = phone.get("/api/mobile/phones").json()
    assert j["pairing"] is True and j["this"] == j["phones"][0]["id"]
    assert j["phones"][0]["this"] is True
    other = TestClient(app).get("/api/mobile/phones").json()
    assert other["this"] is None and other["phones"][0]["this"] is False


def test_rename_and_revoke_need_a_persons_browser(live):
    _, p = ma.redeem_ticket(ma.mint_ticket()["ticket"], "")
    c = TestClient(app)
    url = "/api/mobile/phones/%s" % p["id"]
    assert c.post(url + "/rename", json={"name": "x"}).status_code == 403
    assert (
        c.post(
            url + "/revoke", headers=dict(BROWSER, authorization="Bearer t")
        ).status_code
        == 403
    )
    r = c.post(url + "/rename", json={"name": "Kitchen tablet"}, headers=BROWSER)
    assert r.status_code == 200 and r.json()["phone"]["name"] == "Kitchen tablet"
    assert c.post(url + "/revoke", headers=BROWSER).json() == {"ok": True}
    assert c.post(url + "/revoke", headers=BROWSER).status_code == 404
    assert ma.list_phones() == []


def test_a_phone_signs_only_itself_out_and_renames_no_phone(hooked):
    """Item 9: a phone credential (typing or answer only) may sign ITSELF out;
    renaming any phone, or signing out another, is for the person at the
    computer (this computer's own sign-in)."""
    owner = TestClient(app)
    owner.cookies.set("mf_auth", OWNER)
    phone, other = _pair(owner), _pair(owner)
    mine = phone.get("/api/mobile/phones").json()["this"]
    theirs = other.get("/api/mobile/phones").json()["this"]
    url = "/api/mobile/phones/%s/"
    for target in (mine, theirs):
        r = phone.post(url % target + "rename", json={"name": "x"}, headers=BROWSER)
        assert r.status_code == 403
    assert phone.post(url % theirs + "revoke", headers=BROWSER).status_code == 403
    assert {p["id"] for p in ma.list_phones()} == {mine, theirs}
    # The owner renames; the phone signs itself out.
    r = owner.post(url % theirs + "rename", json={"name": "Desk"}, headers=BROWSER)
    assert r.status_code == 200
    assert phone.post(url % mine + "revoke", headers=BROWSER).json() == {"ok": True}
    assert [p["id"] for p in ma.list_phones()] == [theirs]


def test_adopt_is_409_when_this_browser_has_no_old_link(live):
    r = TestClient(app).post("/api/mobile/phones/adopt", headers=BROWSER)
    assert r.status_code == 409 and r.json()["moved"] is False


# --- end to end, with the gate's hook played -------------------------------- #
@pytest.fixture
def hooked(monkeypatch, live):
    """The real gate (core/auth.py) with the sign-in gate on and the person's
    switch on: ``general.phone_pairing`` in the test's own settings.json,
    written the way Settings writes it."""
    from backend.config import settings as settings_store

    monkeypatch.setattr(ma, "pairing_live", REAL_PAIRING_LIVE)  # live() faked it
    monkeypatch.setattr(auth, "auth_enabled", lambda: True)
    monkeypatch.setattr(auth, "get_token", lambda: OWNER)
    monkeypatch.setattr(auth, "_configured_token", lambda: OWNER)
    from backend.web.core import tailnet_trust

    async def untrusted(scope):
        return False

    monkeypatch.setattr(tailnet_trust, "request_trusted", untrusted)
    settings_store.update_settings(general={"phone_pairing": True})
    assert auth.phone_pairing_on() is True


OWNER = "OWNER-TOKEN-0123456789"


def test_scan_sign_in_use_and_revoke_one_phone(hooked):
    owner = TestClient(app)
    owner.cookies.set("mf_auth", OWNER)
    link = owner.post("/api/mobile/ticket", headers=BROWSER)
    assert link.status_code == 200, link.text
    ticket = _ticket_of(link.json()["url"])

    stranger = TestClient(app)
    assert stranger.get("/api/mobile/phones").status_code == 401

    phone, other = TestClient(app), TestClient(app)
    assert _redeem(phone, ticket).status_code == 200
    assert phone.get("/api/mobile/phones").status_code == 200
    # The phone holds its own credential, never the owner's token.
    assert "OWNER-TOKEN" not in "".join(phone.cookies.values())
    # The same link a second time: spent, and this browser isn't signed in.
    assert _redeem(stranger, ticket).status_code == 410
    assert stranger.get("/api/mobile/phones").status_code == 401

    t2 = _ticket_of(owner.post("/api/mobile/ticket", headers=BROWSER).json()["url"])
    assert _redeem(other, t2, ua="Android Chrome").status_code == 200
    rows = owner.get("/api/mobile/phones").json()["phones"]
    assert len(rows) == 2
    mine = phone.get("/api/mobile/phones").json()["this"]
    assert owner.post(
        "/api/mobile/phones/%s/revoke" % mine, headers=BROWSER
    ).json() == {"ok": True}
    assert phone.get("/api/mobile/phones").status_code == 401
    assert other.get("/api/mobile/phones").status_code == 200


def test_a_paired_phone_cannot_mint_a_ticket_for_another(hooked):
    owner = TestClient(app)
    owner.cookies.set("mf_auth", OWNER)
    ticket = _ticket_of(owner.post("/api/mobile/ticket", headers=BROWSER).json()["url"])
    phone = TestClient(app)
    assert _redeem(phone, ticket).status_code == 200
    assert phone.post("/api/mobile/ticket", headers=BROWSER).status_code == 403


# --- the switch (Settings → Your phone) ----------------------------------- #
def _pair(owner):
    ticket = _ticket_of(owner.post("/api/mobile/ticket", headers=BROWSER).json()["url"])
    phone = TestClient(app)
    assert _redeem(phone, ticket).status_code == 200
    return phone


def test_switching_off_stops_phone_sign_ins_and_on_brings_them_back(hooked):
    owner = TestClient(app)
    owner.cookies.set("mf_auth", OWNER)
    phone = _pair(owner)
    assert phone.get("/api/mobile/phones").status_code == 200
    off = owner.put("/api/mobile/pairing", json={"enabled": False}, headers=BROWSER)
    assert off.status_code == 200 and off.json()["enabled"] is False
    assert off.json()["phones"] == 1  # the list is kept
    assert phone.get("/api/mobile/phones").status_code == 401
    # Off: a ticket link is no public path any more (and mints nothing).
    assert owner.post("/api/mobile/ticket", headers=BROWSER).status_code == 409
    on = owner.put("/api/mobile/pairing", json={"enabled": True}, headers=BROWSER)
    assert on.json()["enabled"] is True and on.json()["live"] is True
    assert phone.get("/api/mobile/phones").status_code == 200


def test_only_the_person_at_a_browser_flips_the_switch(hooked):
    c = TestClient(app)
    c.cookies.set("mf_auth", OWNER)
    url = "/api/mobile/pairing"
    bearer = dict(BROWSER, authorization="Bearer " + OWNER)
    assert c.put(url, json={"enabled": False}, headers=bearer).status_code == 403
    assert c.put(url, json={"enabled": False}).status_code == 403  # no browser fetch
    relayed = dict(BROWSER, **{"x-mindflock-remote": "1"})
    assert c.put(url, json={"enabled": False}, headers=relayed).status_code == 403
    assert c.put(url, json={"enabled": "yes"}, headers=BROWSER).status_code == 400
    assert auth.phone_pairing_on() is True
    assert c.get(url).json()["enabled"] is True


def test_a_phone_sign_in_is_never_the_access_token(hooked):
    owner = TestClient(app)
    owner.cookies.set("mf_auth", OWNER)
    phone = _pair(owner)
    cred = [v for k, v in phone.cookies.items() if k.startswith("mf_auth_")][0]
    # Not the token: no ?token= redirect, no bearer, no token reveal.
    assert auth.token_valid(cred) is False
    r = TestClient(app).get("/m", params={"token": cred}, follow_redirects=False)
    assert r.status_code != 302
    # T-151: the phone's own credential works as a bearer too (the iPhone
    # app's notification actions send it that way) — for that one phone,
    # still not as the access token.
    assert (
        TestClient(app)
        .get("/api/mobile/phones", headers={"authorization": "Bearer " + cred})
        .status_code
        == 200
    )
    shown = phone.get("/api/settings/auth-token").json()
    assert shown.get("token") in (None, "")
    # ...but it is a credential the request presents (for routes that ask).
    scope = {"type": "http", "headers": [(b"cookie", ("mf_auth_x=" + cred).encode())]}
    assert auth.presented_token(scope) is True
    assert auth.may_see_own_token(scope) is False


@pytest.mark.parametrize("switch", [False, True])
def test_a_ticket_in_the_m_address_is_never_a_public_path(live, monkeypatch, switch):
    from backend.config import settings as settings_store

    monkeypatch.setattr(ma, "pairing_live", REAL_PAIRING_LIVE)
    monkeypatch.setattr(auth, "auth_enabled", lambda: True)
    monkeypatch.setattr(auth, "get_token", lambda: OWNER)
    monkeypatch.setattr(auth, "_configured_token", lambda: OWNER)
    settings_store.update_settings(general={"phone_pairing": switch})
    t = ma.mint_ticket()
    r = TestClient(app).get(
        "/m",
        params={"ticket": t["ticket"]},
        headers={"accept": "application/json"},
        follow_redirects=False,
    )
    assert r.status_code == 401
    # Not spent by a refused request.
    assert any(v["ticket"] == t["ticket"] for v in ma._TICKETS.values())


def test_the_switch_is_this_devices_own_never_synced():
    from backend.web.core import settings_sync

    assert "phone_pairing" in settings_sync.LOCAL["general"]
    assert "phone_pairing" not in settings_sync.SYNCED.get("general", ())


def test_a_paired_phone_opens_its_websockets_with_its_cookie(hooked):
    from starlette.websockets import WebSocketDisconnect

    owner = TestClient(app)
    owner.cookies.set("mf_auth", OWNER)
    phone = _pair(owner)
    with phone.websocket_connect("/api/events") as ws:
        assert ws.receive_json()["event"] == "hello"
    # ...but not with it as ?token= (that is the access token's door).
    cred = [v for k, v in phone.cookies.items() if k.startswith("mf_auth_")][0]
    with pytest.raises(WebSocketDisconnect) as ei:
        with TestClient(app).websocket_connect("/api/events?token=" + cred):
            pass
    assert ei.value.code == 4401


def test_generic_settings_save_cannot_flip_the_switch():
    """POST /api/settings is open to bearer callers (an agent, the CLI): it
    must not reach the sign-in gate's switch. Only PUT /api/mobile/pairing does."""
    from backend.config.settings import load_settings
    from backend.web.addons import settings as settings_addon

    wrote = settings_addon._apply_post(
        {"general": {"phone_pairing": True, "last_repo_path": "/tmp/x"}}
    )
    assert "general.phone_pairing" not in wrote
    assert load_settings().general.phone_pairing is False
