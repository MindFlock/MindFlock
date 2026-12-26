"""The push sender end to end, in memory (T-153; relay/CONTRACT.md §4.1, §6).

This computer's real routes and sender, the real relay app
(``relay/mindflock_relay/app.py`` with its fake Apple, on an event loop of
its own) and the reference phone (``PhoneClient``, ``PhoneInbox``): pair
through ``POST /api/mobile/pair``, register, the phone's word, a card that
arrives and opens; a ``410`` and the phone's word; off and on again; sign
out; and a restart of the computer in each state. No network, no Apple, no
real settings or MindFlock home.
"""

from __future__ import annotations

import asyncio
import collections
import json
import sys
import threading
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.config import settings as settings_store
from backend.web import server
from backend.web.core import auth
from backend.web.core import mobile_access as ma
from backend.web.core import mobile_pair as mp
from backend.web.core import push_pairs as pp
from backend.web.core import push_sender as ps
from backend.web.server import app

from . import push_sender_kit as kit

RELAY_DIR = Path(__file__).resolve().parents[2] / "relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))

from mindflock_relay import e2e as ref  # noqa: E402
from mindflock_relay.apns import ApnsResult, FakeApns  # noqa: E402
from mindflock_relay.app import create_app  # noqa: E402
from mindflock_relay.client import PhoneClient  # noqa: E402
from mindflock_relay.config import Config  # noqa: E402
from mindflock_relay.store import Store  # noqa: E402

BASE = "https://relay.test"
BROWSER = {"sec-fetch-site": "same-origin", "sec-fetch-mode": "cors"}
APP_UA = "MindFlock/1.0 CFNetwork/3826 Darwin/25.0.0"
OWNER = "OWNER-TOKEN-0123456789"
HEADER = "x-mindflock-push"
DEVICE = "a1" * 32
DEVICE_2 = "b2" * 32


# --- this computer, as tests/unit/test_push_pairing.py sets it up ------------------


@pytest.fixture(autouse=True)
def computer(tmp_path, monkeypatch):
    from backend.web.core import tailnet_trust

    monkeypatch.setenv("MINDFLOCK_PHONES_FILE", str(tmp_path / "phones.json"))
    monkeypatch.delenv("MINDFLOCK_PHONE_PUSH_FILE", raising=False)
    monkeypatch.delenv(ps.ENV_RELAY, raising=False)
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
    settings_store.invalidate()
    ps.SWITCH.forget()
    settings_store.update_settings(
        general={"phone_pairing": True}, notifications={"app_push_relay": BASE}
    )
    assert ma.pairing_live() is True and ps.switch_on() is True


# --- the relay, in memory, on a loop of its own ------------------------------------


class Relay:
    def __init__(self, clock):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.apple = FakeApns()
        cfg = Config(db_path=":memory:", topic="ai.mindflock.test", fake_apple=True)
        self.app = create_app(
            cfg,
            self.apple,
            store=Store(":memory:"),
            clock=clock,
            monotonic=clock,
            maintain_every=None,
        )
        self.computer_http = self.run(self._client("203.0.113.7"))
        self.phone_http = self.run(self._client("198.51.100.9"))
        self.computer_calls = []

    async def _client(self, ip):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app, client=(ip, 50000))
        )

    def run(self, coro, timeout=20):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    def computer_post(self, url, headers, body):
        """The sender's transport: a sync call from its worker threads."""
        self.computer_calls.append(url)
        r = self.run(self.computer_http.post(url, headers=headers, content=body))
        return r.status_code, dict(r.headers), r.content

    async def phone_post(self, url, headers, body):
        r = await self.phone_http.post(url, headers=headers, content=body)
        return r.status_code, r.headers, r.content

    def notes(self):
        """Every notification Apple was given: ``(push type, k, c)``."""
        out = []
        for push in self.apple.sent:
            p = json.loads(push.payload)
            out.append((push.push_type, p.get("k"), p.get("c")))
        return out

    def close(self):
        self.run(self.computer_http.aclose())
        self.run(self.phone_http.aclose())
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)


@pytest.fixture
def clock():
    import time

    return kit.Clock(time.time())


@pytest.fixture
def relay(clock):
    r = Relay(clock)
    yield r
    r.close()


@pytest.fixture
def sender(relay, clock):
    s = ps.Sender(relay.computer_post, clock=clock)
    old = ps.set_sender(s)
    yield s
    s.stop()
    ps.set_sender(old)


def restart(relay, clock) -> ps.Sender:
    """The computer restarts: a new sender, every cache read again."""
    old = ps.set_sender(None)
    if old is not None:
        old.wait_idle()
        old.stop()
    pp._CACHE.update(path=None, sig=None, phones={})
    settings_store.invalidate()
    ps.SWITCH.forget()
    s = ps.Sender(relay.computer_post, clock=clock)
    ps.set_sender(s)
    return s


# --- the phone -------------------------------------------------------------------------


class Phone:
    """A reference phone paired with this computer through its real route."""

    def __init__(self, relay, clock):
        uid = ref.new_phone_uid()
        for t in list(ma._TICKETS):
            ma._TICKETS.pop(t)
        ticket = ma.mint_ticket()["ticket"]
        secret = ma.push_secret_for(ticket)
        private, fields = ref.phone_request(secret, uid)
        r = TestClient(app).post(
            "/api/mobile/pair",
            json={"ticket": ticket, "name": "Test iPhone", **fields},
            headers={"user-agent": APP_UA},
        )
        assert r.status_code == 200, r.text
        self.pair_header = r.headers.get(HEADER)
        j = r.json()
        self.pid, self.cred = j["phone_id"], j["credential"]
        pairing = ref.phone_pair(secret, private, j, 200)
        assert pairing.outcome == ref.PUSH
        self.keys = pairing.keys
        self.relay = relay
        self.heard = []
        self.client = PhoneClient(BASE, self.keys, relay.phone_post, tell=self._tell)
        self.inbox = ref.PhoneInbox(self.keys, clock=clock)

    def _bearer(self):
        return {"authorization": "Bearer " + self.cred, "user-agent": APP_UA}

    async def _tell(self, proven):
        r = await asyncio.to_thread(
            lambda: TestClient(app).post(
                "/api/mobile/push/registered",
                json={"proven": proven},
                headers=self._bearer(),
            )
        )
        self.heard.append(r.headers.get(HEADER))
        return r.status_code == 200

    def register(self, device=DEVICE):
        return self.relay.run(self.client.register(device))

    def contact(self, device=DEVICE):
        """Any call to the computer: the phone acts on the switch it reports."""
        r = TestClient(app).get("/api/mobile/phones", headers=self._bearer())
        value = r.headers.get(HEADER)
        self.heard.append(value)
        return self.relay.run(self.client.heard_switch(value == "on", device))

    def open(self, kind, blob):
        return self.inbox.open_notify(kind, blob)


def settle(sender):
    assert sender.wait_idle(20)


def alerts(relay):
    return [(k, c) for t, k, c in relay.notes() if t == "alert"]


# --- the tests -----------------------------------------------------------------------------


def test_pair_register_prove_and_a_card_arrives_and_opens(relay, sender, clock):
    phone = Phone(relay, clock)
    assert phone.pair_header == "on"
    # Due at once since pairing; the relay holds no registration yet.
    assert sender.tick() == 1
    settle(sender)
    assert pp.get(phone.pid).last_problem == ""  # the proving clear's own 404
    assert pp.get(phone.pid).retry_in == ps.DAILY_TRY
    # The phone registers; its word (proven: false) sends the clear now.
    assert phone.register() == 200
    settle(sender)
    assert phone.heard == ["on"]
    rec = pp.get(phone.pid)
    assert not rec.unproven and rec.last_ok_at == clock()
    assert [t for t, _, _ in relay.notes()] == ["background"]
    _, k, c = relay.notes()[0]
    assert k == "clear" and phone.open(k, c)["card"] == {"id": ""}
    # A card opens, as the computer made it.
    card = {"id": "card-1", "session": "api", "headline": "Allow git push?"}
    assert sender.send_card("k-permission", card, badge=2, thread="api") == 1
    settle(sender)
    ((k, c),) = alerts(relay)
    msg = phone.open(k, c)
    assert k == "k-permission" and msg["card"] == card and msg["badge"] == 2
    assert "Allow git push" not in json.dumps(relay.notes()[1:]).replace(c, "")
    # Answered elsewhere: a background clear with only its id.
    sender.send_clear("card-1")
    settle(sender)
    t, k, c = relay.notes()[-1]
    assert t == "background" and phone.open(k, c)["card"] == {"id": "card-1"}


def test_410_holds_until_the_phones_word_then_cards_arrive_again(relay, sender, clock):
    phone = Phone(relay, clock)
    phone.register()
    settle(sender)
    relay.apple.answers[DEVICE] = ApnsResult(410, "Unregistered", int(clock() * 1000))
    clock.advance(5)
    sender.send_card("k-stop", {"id": "a"})
    settle(sender)
    assert pp.get(phone.pid).gone
    before = len(relay.apple.sent)
    sender.send_card("k-stop", {"id": "b"})  # held: the relay is not called
    settle(sender)
    assert len(relay.apple.sent) == before
    assert relay.computer_calls[-1].endswith("/v1/send")
    calls = len(relay.computer_calls)
    sender.send_card("k-stop", {"id": "c"})
    settle(sender)
    assert len(relay.computer_calls) == calls
    # Apple gives the phone a new address: it registers, its word ends the hold.
    clock.advance(5)
    assert phone.register(DEVICE_2) == 200
    settle(sender)
    rec = pp.get(phone.pid)
    assert not rec.gone and not rec.unproven
    sender.send_card("k-stop", {"id": "d"})
    settle(sender)
    k, c = alerts(relay)[-1]
    assert phone.open(k, c)["card"] == {"id": "d"}
    assert relay.apple.sent[-1].token == DEVICE_2


def test_off_and_on_again(relay, sender, clock):
    phone = Phone(relay, clock)
    phone.register()
    settle(sender)
    settings_store.update_settings(notifications={"app_push": False})
    assert phone.contact() == 200  # it heard "off" and unregistered
    assert phone.heard[-1] == "off" and phone.client.off
    calls = len(relay.computer_calls)
    assert sender.send_card("k-review", {"id": "x"}) == 0
    clock.advance(ps.DAILY_TRY)
    sender.tick()
    settle(sender)
    assert len(relay.computer_calls) == calls  # nothing while off
    assert pp.get(phone.pid).off_seen
    settings_store.update_settings(notifications={"app_push": True})
    assert ps.switch_on() is True  # due at once for every pairing
    settle(sender)
    assert pp.get(phone.pid).unproven or pp.get(phone.pid).last_ok_at
    assert phone.contact() == 200  # heard "on", registered again
    settle(sender)
    assert phone.heard[-2:] == ["on", "on"]  # the contact, then its word
    rec = pp.get(phone.pid)
    assert not rec.unproven and not rec.off_seen
    sender.send_card("k-review", {"id": "y"})
    settle(sender)
    k, c = alerts(relay)[-1]
    assert phone.open(k, c)["card"] == {"id": "y"}  # only the new card


def test_sign_out_unregisters_with_the_old_token(relay, sender, clock):
    phone = Phone(relay, clock)
    phone.register()
    settle(sender)
    here = TestClient(
        app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50123)
    )
    here.cookies.set("mf_auth", OWNER)
    out = here.post("/api/mobile/phones/%s/revoke" % phone.pid, headers=BROWSER)
    assert out.status_code == 200, out.text
    settle(sender)
    assert pp.get(phone.pid) is None
    assert relay.computer_calls[-1].endswith("/v1/unregister")
    # The relay holds nothing for the old token any more.
    status, _h, raw = relay.computer_post(
        BASE + "/v1/send",
        {"authorization": "Bearer " + phone.keys.sender_token},
        b'{"kind":"clear","c":"AA=="}',
    )
    assert status in (400, 404)
    gone = relay.run(phone.client.register(DEVICE))
    assert gone == 200  # a new registration: the old one was deleted


def test_sign_out_while_off_calls_nothing(relay, sender, clock):
    phone = Phone(relay, clock)
    phone.register()
    settle(sender)
    settings_store.update_settings(notifications={"app_push": False})
    calls = len(relay.computer_calls)
    here = TestClient(
        app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50123)
    )
    here.cookies.set("mf_auth", OWNER)
    assert (
        here.post(
            "/api/mobile/phones/%s/revoke" % phone.pid, headers=BROWSER
        ).status_code
        == 200
    )
    settle(sender)
    assert len(relay.computer_calls) == calls


# --- a restart in each state ------------------------------------------------------------------


def test_restart_with_a_proof_owed_neither_forgets_it_nor_starts_a_day(
    relay, sender, clock
):
    phone = Phone(relay, clock)
    sender.tick()  # 404: the next try a day later
    settle(sender)
    s2 = restart(relay, clock)
    calls = len(relay.computer_calls)
    clock.advance(3600)
    s2.tick()
    settle(s2)
    assert len(relay.computer_calls) == calls and pp.get(phone.pid).unproven
    phone.register()  # the word still proves it at once
    settle(s2)
    assert not pp.get(phone.pid).unproven


def test_restart_while_held_still_holds(relay, sender, clock):
    phone = Phone(relay, clock)
    phone.register()
    settle(sender)
    relay.apple.answers[DEVICE] = ApnsResult(410, "Unregistered", int(clock() * 1000))
    clock.advance(5)
    sender.send_card("k-stop", {"id": "a"})
    settle(sender)
    s2 = restart(relay, clock)
    calls = len(relay.computer_calls)
    s2.send_card("k-stop", {"id": "b"})
    settle(s2)
    assert len(relay.computer_calls) == calls and pp.get(phone.pid).gone


def test_restart_while_off_sends_nothing_and_on_proves_at_once(relay, sender, clock):
    phone = Phone(relay, clock)
    phone.register()
    settle(sender)
    settings_store.update_settings(notifications={"app_push": False})
    sender.tick()
    settle(sender)
    s2 = restart(relay, clock)
    calls = len(relay.computer_calls)
    s2.tick()
    s2.send_card("k-review", {})
    settle(s2)
    assert len(relay.computer_calls) == calls
    settings_store.update_settings(notifications={"app_push": True})
    s3 = restart(relay, clock)  # it went on while the computer was down
    s3.tick()
    settle(s3)
    assert relay.computer_calls[calls:] == [BASE + "/v1/send"]  # the proving clear


def test_restart_when_proven_sends_nothing_new(relay, sender, clock):
    phone = Phone(relay, clock)
    phone.register()
    settle(sender)
    s2 = restart(relay, clock)
    calls = len(relay.computer_calls)
    s2.tick()
    settle(s2)
    assert len(relay.computer_calls) == calls and not pp.get(phone.pid).unproven
    s2.send_card("k-review", {"id": "after"})
    settle(s2)
    k, c = alerts(relay)[-1]
    assert phone.open(k, c)["card"] == {"id": "after"}
