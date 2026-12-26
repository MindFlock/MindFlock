"""Phone pairing with push keys, the computer's half (T-151, relay/CONTRACT.md
§2.7-§2.9, LANE3-PHONE-API §1-§4).

A reference phone (``relay/mindflock_relay/e2e.py``: ``phone_request`` and
``phone_pair``) pairs against the real ``POST /api/mobile/pair`` for every row
of §2.7's table; a refused proof leaves nothing behind but a spent ticket; only
row 9 replaces a pairing by ``phone_uid``; signing out deletes the push record
after the unregister hook; the two push routes; and ``X-MindFlock-Push`` on
every HTTP answer to an app phone and nobody else. Scratch homes only, no
network.
"""

from __future__ import annotations

import collections
import json
import sys
import threading
from pathlib import Path

import pytest
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import auth
from backend.web.core import mobile_access as ma
from backend.web.core import mobile_pair as mp
from backend.web.core import push_pairs as pp
from backend.web.server import app

RELAY_DIR = Path(__file__).resolve().parents[2] / "relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))

from mindflock_relay import e2e as ref  # noqa: E402

BROWSER = {"sec-fetch-site": "same-origin", "sec-fetch-mode": "cors"}
APP_UA = "MindFlock/1.0 CFNetwork/3826 Darwin/25.0.0"
OWNER = "OWNER-TOKEN-0123456789"
HERE = "http://127.0.0.1:8765"
LOOPBACK = ("127.0.0.1", 50123)
HEADER = "x-mindflock-push"
REFUSED_BODY = b'{"error":"pair_refused"}'


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PHONES_FILE", str(tmp_path / "phones.json"))
    monkeypatch.delenv("MINDFLOCK_PHONE_PUSH_FILE", raising=False)
    monkeypatch.setenv("MINDFLOCK_PEER_HOME", str(tmp_path / "peer"))
    monkeypatch.setattr(ma, "_TICKETS", {})
    monkeypatch.setattr(ma, "_SPENT_PUSH", {})
    monkeypatch.setattr(ma, "_SEEN_WRITTEN", {})
    monkeypatch.setattr(
        ma,
        "_PHONES_CACHE",
        {"mtime": None, "path": "", "phones": {}, "revoked": {}, "meta": {}},
    )
    monkeypatch.setattr(pp, "_CACHE", {"path": None, "sig": None, "phones": {}})
    monkeypatch.setattr(mp, "_IDENT_CACHE", {"dir": None, "ident": None, "tls": None})
    monkeypatch.setattr(mp, "_RATE", collections.OrderedDict())
    monkeypatch.setattr(mp, "_RATE_TOTAL", {})
    monkeypatch.setattr(mp, "_ADDR_CACHE", {"at": None, "value": None})
    return tmp_path


@pytest.fixture(autouse=True)
def gate(monkeypatch):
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


@pytest.fixture(autouse=True)
def hooks(monkeypatch):
    calls = {"unregister": [], "word": []}
    monkeypatch.setattr(
        pp, "on_unregister", lambda rec: calls["unregister"].append(rec)
    )
    monkeypatch.setattr(pp, "on_word", lambda pid: calls["word"].append(pid))
    return calls


def _here() -> TestClient:
    c = TestClient(app, base_url=HERE, client=LOOPBACK)
    c.cookies.set("mf_auth", OWNER)
    return c


def _ticket(secret: bool = True):
    """A fresh ticket and the push secret the computer holds for it (None
    when ``secret`` is False: a code with no secret, row 2)."""
    for t in list(ma._TICKETS):  # never the one handed out again
        ma._TICKETS.pop(t)
    t = ma.mint_ticket()["ticket"]
    if not secret:
        ma._TICKETS[ma._digest(t)]["push_secret"] = None
    return t, ma.push_secret_for(t)


def _post(ticket, fields=None, **extra):
    return TestClient(app).post(
        "/api/mobile/pair",
        json={"ticket": ticket, "name": "Ethan's iPhone", **(fields or {}), **extra},
        headers={"user-agent": APP_UA},
    )


def _bearer(cred):
    return {"authorization": "Bearer " + cred}


def _phones():
    with ma._PHONES_LOCK:
        ma._PHONES_CACHE["mtime"] = None
        return dict(ma._load_phones())


def _pair_push(uid=None):
    """Row 9 with a reference phone: ``(answer json, phone result, uid)``."""
    uid = uid or ref.new_phone_uid()
    ticket, secret = _ticket()
    private, fields = ref.phone_request(secret, uid)
    r = _post(ticket, fields)
    assert r.status_code == 200, r.text
    phone = ref.phone_pair(secret, private, r.json(), r.status_code)
    return r, phone, uid


def _today(j: dict) -> bytes:
    """The pair answer as the code before T-151 built it, from its values."""
    about = ["computer", *mp._addresses_doc().keys(), "identity"]
    old = {
        "ok": True,
        "phone_id": j["phone_id"],
        "phone": j["phone"],
        "credential": j["credential"],
        "cookie": j["cookie"],
        **{k: j[k] for k in about},
        "can_type": j["can_type"],
    }
    return JSONResponse(old).body


# --- §2.7, every row, with a reference phone ------------------------------------


def test_row_9_pairs_with_push_and_both_ends_hold_the_same_keys():
    r, phone, uid = _pair_push()
    j = r.json()
    assert phone.outcome == ref.PUSH and phone.message is None
    assert {k: j[k] for k in j if k.startswith("push")}.keys() == {
        "push_public_key",
        "push_key_proof",
        "push_contract",
    }
    rec = pp.get(j["phone_id"])
    assert rec.push and rec.phone_uid == uid.hex()
    assert rec.aead_key == phone.keys.aead_key
    assert rec.sender_token == phone.keys.sender_token
    assert rec.unproven and rec.tried_at is None and rec.heard_at
    assert rec.computer_public().hex() == j["push_public_key"]
    assert r.headers[HEADER] == "off"
    assert r.headers["cache-control"] == "no-store"
    # the store is 0600 and holds no secret of the QR
    path = Path(pp.path())
    assert oct(path.stat().st_mode & 0o777) == "0o600"


@pytest.mark.parametrize("fields", ["none", "uid_only"])
def test_rows_1_and_3_no_push_field_answer_exactly_as_before(fields):
    """Row 1 (typed code: the reference phone sends only its uid) and row 3
    (no new field at all): today's answer, byte for byte, no push record."""
    uid = ref.new_phone_uid()
    ticket, _secret = _ticket()
    if fields == "uid_only":
        private, extra = ref.phone_request(None, uid)
        assert private is None and extra == {"phone_uid": uid.hex()}
    else:
        extra = {}
    r = _post(ticket, extra)
    assert r.status_code == 200, r.text
    assert r.content == _today(r.json())
    assert not [k for k in r.json() if k.startswith("push")]
    assert ref.phone_pair(None, None, r.json()).outcome == ref.NO_PUSH_SET_UP
    assert pp.all() == {}


def test_row_2_no_secret_for_the_code_answers_no_push_and_the_phone_says_pair_again():
    uid = ref.new_phone_uid()
    ticket, held = _ticket(secret=False)
    assert held is None
    scanned = ref.new_push_secret()  # what the phone read from its QR
    private, fields = ref.phone_request(scanned, uid)
    r = _post(ticket, fields)
    assert r.status_code == 200
    j = r.json()
    assert {k: j[k] for k in j if k.startswith("push")} == {
        "push_contract": 3,
        "push": "none",
    }
    phone = ref.phone_pair(scanned, private, j, r.status_code)
    assert (phone.outcome, phone.message, phone.tell_computer) == (
        ref.NO_PUSH_SET_UP,
        ref.MSG_NOT_SET_UP,
        False,
    )
    assert pp.all() == {}
    assert j["phone_id"] in _phones()


@pytest.mark.parametrize("version", ["missing", 2, "3", 4])
def test_rows_4_and_6_another_version_pairs_without_push_and_notes_the_message(version):
    uid = ref.new_phone_uid()
    ticket, secret = _ticket()
    private, fields = ref.phone_request(secret, uid)
    if version == "missing":
        del fields["push_contract"]
    else:
        fields["push_contract"] = version
    r = _post(ticket, fields)
    assert r.status_code == 200
    j = r.json()
    assert {k: j[k] for k in j if k.startswith("push")} == {
        "push_contract": 3,
        "push": "none",
    }
    phone = ref.phone_pair(secret, private, j, r.status_code)
    assert phone.outcome == ref.NO_PUSH_SET_UP and not phone.tell_computer
    rec = pp.get(j["phone_id"])
    assert rec.version_message is True and not rec.push


def test_row_5_the_phone_sees_another_version_and_tells_the_computer_no_push():
    r, _phone, uid = _pair_push()
    j = r.json()
    ticket, secret = _ticket()
    private, fields = ref.phone_request(secret, uid)
    r = _post(ticket, fields)
    j = r.json()
    stripped = {k: v for k, v in j.items() if k != "push_contract"}
    phone = ref.phone_pair(secret, private, stripped, 200)
    assert phone.outcome == ref.NO_PUSH_SET_UP and phone.tell_computer is True
    told = TestClient(app).post(
        "/api/mobile/push/none",
        json={"reason": "version"},
        headers=_bearer(j["credential"]),
    )
    assert told.status_code == 200 and told.json() == {"ok": True}
    rec = pp.get(j["phone_id"])
    assert rec.version_message and not rec.push and rec.sender_token == ""
    still = TestClient(app).get("/api/mobile/phones", headers=_bearer(j["credential"]))
    assert still.status_code == 200  # the pairing itself stays


def _row7_variants(secret, uid):
    _p, full = ref.phone_request(secret, uid)
    return {
        "bad_proof": dict(full, push_key_proof="00" * 32),
        "proof_for_another_uid": dict(full, phone_uid=ref.new_phone_uid().hex()),
        "no_proof": {k: v for k, v in full.items() if k != "push_key_proof"},
        "no_key": {k: v for k, v in full.items() if k != "push_public_key"},
        "no_uid": {k: v for k, v in full.items() if k != "phone_uid"},
        "upper_hex_uid": dict(full, phone_uid=uid.hex().upper()),
        "short_key": dict(full, push_public_key="ab" * 31),
        "key_not_text": dict(full, push_public_key=7),
        "low_order_key": dict(
            full,
            push_public_key="00" * 32,
            push_key_proof=ref.phone_key_proof(secret, bytes(32), uid).hex(),
        ),
        "push_none_with_bad_fields": {"push": "none", "push_contract": 3},
    }


@pytest.mark.parametrize(
    "case",
    list(_row7_variants(b"s" * 32, b"u" * 16)),
)
def test_row_7_a_refused_proof_leaves_nothing_but_a_spent_ticket(case, hooks):
    uid = ref.new_phone_uid()
    ticket, secret = _ticket()
    fields = _row7_variants(secret, uid)[case]
    before_phones = _phones()
    r = _post(ticket, fields)
    assert r.status_code == 403
    assert r.content == REFUSED_BODY
    assert "set-cookie" not in r.headers
    assert HEADER not in r.headers
    assert _phones() == before_phones  # no credential, no phone
    assert pp.all() == {} and not Path(pp.path()).exists()  # no key
    phone = ref.phone_pair(secret, None, r.json(), r.status_code)
    assert (phone.outcome, phone.message) == (ref.REFUSE, ref.MSG_REFUSED)
    # The code is spent: a right proof now gets the spent answer, not a pairing.
    _priv, good = ref.phone_request(secret, uid)
    again = _post(ticket, good)
    assert again.status_code == 410 and again.json()["spent"] is True
    assert _phones() == before_phones
    assert hooks["unregister"] == []


def test_row_8_a_changed_computer_proof_is_refused_by_the_reference_phone():
    """The computer never sends a bad proof; a changed one on the way is
    caught by the phone (the computer may list it: §2.7 row 8)."""
    uid = ref.new_phone_uid()
    ticket, secret = _ticket()
    private, fields = ref.phone_request(secret, uid)
    j = _post(ticket, fields).json()
    phone = ref.phone_pair(secret, private, dict(j, push_key_proof="00" * 32))
    assert (phone.outcome, phone.message) == (ref.REFUSE, ref.MSG_REFUSED_PHONE)


def test_a_browser_pairing_ignores_push_fields_and_stores_none():
    uid = ref.new_phone_uid()
    ticket, secret = _ticket()
    _private, fields = ref.phone_request(secret, uid)
    r = _post(ticket, dict(fields, push_key_proof="00" * 32), mode="cookie")
    assert r.status_code == 200 and r.json()["next"] == "/m"
    assert HEADER not in r.headers and pp.all() == {}


def test_two_calls_with_one_ticket_pair_one_phone():
    uid = ref.new_phone_uid()
    ticket, secret = _ticket()
    results = []
    barrier = threading.Barrier(2)

    def call():
        _private, fields = ref.phone_request(secret, uid)
        client = TestClient(app)
        barrier.wait()
        r = client.post(
            "/api/mobile/pair",
            json={"ticket": ticket, **fields},
            headers={"user-agent": APP_UA},
        )
        results.append(r.status_code)

    threads = [threading.Thread(target=call) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert sorted(results) == [200, 410]
    assert len(_phones()) == 1 and len(pp.all()) == 1


# --- §2.9: only row 9 replaces --------------------------------------------------


def test_row_9_with_a_held_uid_replaces_the_old_pairing(hooks):
    first, _p, uid = _pair_push()
    old = first.json()
    old_rec = pp.get(old["phone_id"])
    second, _p2, _ = _pair_push(uid)
    new = second.json()
    assert set(pp.all()) == {new["phone_id"]}
    assert old["phone_id"] not in _phones() and new["phone_id"] in _phones()
    assert [r.sender_token for r in hooks["unregister"]] == [old_rec.sender_token]
    r = TestClient(app).get("/api/mobile/phones", headers=_bearer(old["credential"]))
    assert r.status_code == 401 and r.json().get("signed_out") is True
    assert HEADER not in r.headers  # no longer a paired phone
    r = TestClient(app).get("/api/mobile/phones", headers=_bearer(new["credential"]))
    assert r.status_code == 200


@pytest.mark.parametrize("row", ["row1", "row2", "row4", "row7"])
def test_no_other_row_replaces_a_pairing(row, hooks):
    first, _p, uid = _pair_push()
    old = first.json()
    if row == "row1":
        ticket, _s = _ticket()
        r = _post(ticket, {"phone_uid": uid.hex()})
    elif row == "row2":
        ticket, _s = _ticket(secret=False)
        r = _post(ticket, ref.phone_request(ref.new_push_secret(), uid)[1])
    elif row == "row4":
        ticket, secret = _ticket()
        fields = ref.phone_request(secret, uid)[1]
        del fields["push_contract"]
        r = _post(ticket, fields)
    else:
        ticket, secret = _ticket()
        r = _post(
            ticket, dict(ref.phone_request(secret, uid)[1], push_key_proof="11" * 32)
        )
    assert r.status_code in (200, 403)
    assert pp.get(old["phone_id"]).push
    assert old["phone_id"] in _phones()
    assert hooks["unregister"] == []
    ok = TestClient(app).get("/api/mobile/phones", headers=_bearer(old["credential"]))
    assert ok.status_code == 200


# --- D: signing out deletes the push record after the hook, once ---------------


def test_signing_out_from_settings_deletes_the_record_after_the_hook(hooks):
    r, _phone, _uid = _pair_push()
    j = r.json()
    rec = pp.get(j["phone_id"])
    out = _here().post("/api/mobile/phones/%s/revoke" % j["phone_id"], headers=BROWSER)
    assert out.status_code == 200, out.text
    assert pp.get(j["phone_id"]) is None
    assert [x.sender_token for x in hooks["unregister"]] == [rec.sender_token]


def test_a_phone_signing_itself_out_deletes_its_record(hooks):
    r, _phone, _uid = _pair_push()
    j = r.json()
    out = TestClient(app).post(
        "/api/mobile/phones/%s/revoke" % j["phone_id"], headers=_bearer(j["credential"])
    )
    assert out.status_code == 200, out.text
    assert out.headers[HEADER] == "off"
    assert pp.get(j["phone_id"]) is None and len(hooks["unregister"]) == 1


def test_a_phone_forgotten_when_the_list_is_full_loses_its_record(monkeypatch, hooks):
    r, _phone, _uid = _pair_push()
    old = r.json()["phone_id"]
    monkeypatch.setattr(ma, "MAX_PHONES", 1)
    ticket, _s = _ticket()
    assert _post(ticket).status_code == 200
    assert old not in _phones() and pp.get(old) is None
    assert len(hooks["unregister"]) == 1


# --- E: the two push routes -----------------------------------------------------


def test_registered_updates_the_proving_state_and_calls_the_word_hook(hooks):
    r, _phone, _uid = _pair_push()
    j = r.json()
    pid, cred = j["phone_id"], j["credential"]
    pp.update(
        pid,
        lambda rec: setattr(rec, "gone", True)
        or setattr(rec, "unproven", False)
        or setattr(rec, "tried_at", 1.0)
        or setattr(rec, "retry_in", 82800.0),
    )
    c = TestClient(app)
    got = c.post(
        "/api/mobile/push/registered", json={"proven": True}, headers=_bearer(cred)
    )
    assert got.status_code == 200 and got.json() == {"ok": True}
    assert got.headers[HEADER] == "off"
    rec = pp.get(pid)
    assert rec.gone is False and rec.unproven is False and rec.tried_at == 1.0
    got = c.post(
        "/api/mobile/push/registered", json={"proven": False}, headers=_bearer(cred)
    )
    assert got.status_code == 200
    rec = pp.get(pid)
    assert rec.unproven is True and rec.tried_at is None
    assert hooks["word"] == [pid, pid]
    # safe to repeat
    again = c.post(
        "/api/mobile/push/registered", json={"proven": False}, headers=_bearer(cred)
    )
    assert again.status_code == 200


def test_registered_without_keys_is_409_no_push():
    ticket, _s = _ticket()
    cred = _post(ticket).json()["credential"]
    got = TestClient(app).post(
        "/api/mobile/push/registered", json={"proven": True}, headers=_bearer(cred)
    )
    assert got.status_code == 409 and got.json()["code"] == "no_push"
    assert got.headers[HEADER] == "off"


@pytest.mark.parametrize("body", [{}, {"proven": "yes"}, {"proven": 1}, [True]])
def test_registered_refuses_a_malformed_body(body):
    r, _p, _u = _pair_push()
    got = TestClient(app).post(
        "/api/mobile/push/registered",
        json=body,
        headers=_bearer(r.json()["credential"]),
    )
    assert got.status_code == 400


@pytest.mark.parametrize("route", ["registered", "none"])
def test_only_a_paired_phone_may_call_the_push_routes(route):
    body = {"proven": True} if route == "registered" else {"reason": "no_key"}
    path = "/api/mobile/push/" + route
    owner = _here().post(path, json=body, headers=BROWSER)
    assert owner.status_code == 403 and HEADER not in owner.headers
    nobody = TestClient(app).post(path, json=body)
    assert nobody.status_code == 401


def test_push_none_deletes_keys_keeps_the_pairing_and_is_ok_without_keys(hooks):
    r, _p, _u = _pair_push()
    j = r.json()
    c = TestClient(app)
    got = c.post(
        "/api/mobile/push/none",
        json={"reason": "no_key"},
        headers=_bearer(j["credential"]),
    )
    assert got.status_code == 200 and got.json() == {"ok": True}
    assert pp.get(j["phone_id"]) is None
    assert hooks["unregister"] == []  # the phone never registered
    again = c.post(
        "/api/mobile/push/none",
        json={"reason": "no_key"},
        headers=_bearer(j["credential"]),
    )
    assert again.status_code == 200
    bad = c.post(
        "/api/mobile/push/none",
        json={"reason": "other"},
        headers=_bearer(j["credential"]),
    )
    assert bad.status_code == 400
    assert (
        c.get("/api/mobile/phones", headers=_bearer(j["credential"])).status_code == 200
    )


def test_one_phones_word_never_touches_another_phones_record():
    a, _p, _u = _pair_push()
    b, _p2, _u2 = _pair_push()
    before = pp.get(b.json()["phone_id"])
    TestClient(app).post(
        "/api/mobile/push/none",
        json={"reason": "no_key"},
        headers=_bearer(a.json()["credential"]),
    )
    assert pp.get(b.json()["phone_id"]) == before


@pytest.mark.xfail(
    strict=True,
    reason="phone_gate.ANSWER_ONLY_ALLOWED needs the two push routes (outside T-151's fence)",
)
def test_an_answer_only_phone_may_call_the_push_routes():
    r, _p, _u = _pair_push()
    j = r.json()
    ma.set_can_type(j["phone_id"], False)
    got = TestClient(app).post(
        "/api/mobile/push/registered",
        json={"proven": True},
        headers=_bearer(j["credential"]),
    )
    assert got.status_code == 200


# --- F: X-MindFlock-Push --------------------------------------------------------


def test_every_answer_to_an_app_phone_carries_the_switch(monkeypatch):
    r, _p, _u = _pair_push()
    j = r.json()
    c = TestClient(app)
    ok = c.get("/api/mobile/phones", headers=_bearer(j["credential"]))
    assert ok.status_code == 200 and ok.headers[HEADER] == "off"
    missing = c.get("/api/no-such-route-here", headers=_bearer(j["credential"]))
    assert missing.status_code == 404 and missing.headers[HEADER] == "off"
    refused = c.get("/api/settings/auth-token", headers=_bearer(j["credential"]))
    assert refused.status_code == 403 and refused.headers[HEADER] == "off"
    monkeypatch.setattr(pp, "switch_on", lambda: True)  # read at each answer
    assert (
        c.get("/api/mobile/phones", headers=_bearer(j["credential"])).headers[HEADER]
        == "on"
    )
    assert [v for k, v in ok.headers.items() if k == HEADER] == ["off"]


def test_an_answer_only_refusal_carries_it_too():
    r, _p, _u = _pair_push()
    j = r.json()
    ma.set_can_type(j["phone_id"], False)
    got = TestClient(app).post(
        "/api/instances", json={}, headers=_bearer(j["credential"])
    )
    assert got.status_code == 403 and got.headers[HEADER] == "off"


def test_nobody_else_gets_the_header():
    ticket, _s = _ticket()
    browser = TestClient(app)
    r = browser.post(
        "/api/mobile/pair", json={"ticket": ticket, "mode": "cookie"}, headers=BROWSER
    )
    assert r.status_code == 200 and HEADER not in r.headers
    got = browser.get("/api/mobile/phones", headers=BROWSER)
    assert got.status_code == 200 and HEADER not in got.headers
    owner = _here().get("/api/mobile/phones", headers=BROWSER)
    assert owner.status_code == 200 and HEADER not in owner.headers
    stranger = TestClient(app).get("/api/mobile/phones")
    assert stranger.status_code == 401 and HEADER not in stranger.headers


def test_never_on_a_websocket_or_a_browser_phone():
    async def send(message):
        return None

    assert auth._with_push_switch({"type": "websocket"}, {"kind": "app"}, send) is send
    assert auth._with_push_switch({"type": "http"}, {"kind": "browser"}, send) is send
    assert auth._with_push_switch({"type": "http"}, {"kind": "app"}, send) is not send


def test_a_streamed_answer_gets_it_once_in_its_head():
    r, _p, _u = _pair_push()
    cred = r.json()["credential"]

    async def streaming(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [
                    (b"content-type", b"text/plain"),
                    (b"x-mindflock-push", b"on"),
                ],
            }
        )
        for part in (b"a", b"b", b"c"):
            await send({"type": "http.response.body", "body": part, "more_body": True})
        await send({"type": "http.response.body", "body": b""})

    got = TestClient(auth.AuthMiddleware(streaming)).get(
        "/stream", headers=_bearer(cred)
    )
    assert got.status_code == 200 and got.text == "abc"
    assert got.headers.get_list(HEADER) == ["off"]


def test_the_switch_costs_no_file_read_per_answer(monkeypatch):
    r, _p, _u = _pair_push()
    cred = r.json()["credential"]

    def no(*a, **k):
        raise AssertionError("read the push store on an answer")

    monkeypatch.setattr(pp, "_read", no)
    monkeypatch.setattr(pp, "path", no)
    got = TestClient(app).get("/api/mobile/phones", headers=_bearer(cred))
    assert got.status_code == 200 and got.headers[HEADER] == "off"


# --- nothing secret anywhere ----------------------------------------------------


def test_no_key_token_uid_or_secret_in_settings_answers_or_logs(store, caplog):
    import logging

    from backend.config.settings import settings_path

    caplog.set_level(logging.DEBUG)
    r, phone, uid = _pair_push()
    j = r.json()
    rec = pp.get(j["phone_id"])
    secrets = [rec.sender_token, rec.aead_key.hex(), rec.private_key.hex()]
    listing = _here().get("/api/mobile/phones", headers=BROWSER).text
    pairing = _here().get("/api/mobile/pairing", headers=BROWSER).text
    settings = (
        Path(settings_path()).read_text() if Path(settings_path()).exists() else ""
    )
    logged = caplog.text
    for s in secrets:
        assert s not in r.text and s not in listing and s not in pairing
        assert s not in settings and s not in logged
    assert uid.hex() not in listing and uid.hex() not in settings
    assert uid.hex() not in logged


def test_the_version_is_checked_before_the_proof():
    """§2.7: another version with a bad proof is "pair without push", never
    a refusal (the version field is outside the proof)."""
    uid = ref.new_phone_uid()
    ticket, secret = _ticket()
    _private, fields = ref.phone_request(secret, uid)
    r = _post(ticket, dict(fields, push_contract=2, push_key_proof="00" * 32))
    assert r.status_code == 200
    assert r.json()["push"] == "none" and pp.get(r.json()["phone_id"]).version_message
