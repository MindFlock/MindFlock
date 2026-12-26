"""Off means off, for the real sender (relay/CONTRACT.md §6; the equivalent of
``tests/unit/relay/test_off_switch.py`` the contract asks T-153 to carry).

The sender runs with its real transport (:func:`push_sender.https_post`) and
the real settings, behind a guard on ``socket.getaddrinfo``, ``connect`` and
``create_connection`` that fails the test on any use. From the moment the
setting is saved, nothing reaches the guard: no send, clear, proving clear,
unregister, test, not even a DNS lookup; the switch is read at every call,
before sealing; nothing sent while off is delivered later.
"""

from __future__ import annotations

import socket

import pytest
from fastapi.testclient import TestClient

from backend.config import settings as settings_store
from backend.web.core import push_e2e as pe
from backend.web.core import push_pairs as pp
from backend.web.core import push_sender as ps

from . import push_sender_kit as kit

RELAY = "https://relay.invalid"


@pytest.fixture(autouse=True)
def scratch(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PHONES_FILE", str(tmp_path / "phones.json"))
    monkeypatch.delenv("MINDFLOCK_PHONE_PUSH_FILE", raising=False)
    monkeypatch.delenv(ps.ENV_RELAY, raising=False)
    monkeypatch.setattr(pp, "_CACHE", {"path": None, "sig": None, "phones": {}})
    settings_store.invalidate()
    ps.SWITCH.forget()
    settings_store.update_settings(notifications={"app_push_relay": RELAY})
    old = ps.set_sender(None)
    yield
    cur = ps.set_sender(old)
    if cur is not None:
        cur.stop()
    ps.SWITCH.forget()


@pytest.fixture
def net(monkeypatch):
    """Every way to the network, failing the test on use (and counted)."""
    used = []

    def guard(name):
        def refuse(*a, **k):
            used.append(name)
            raise AssertionError("the network was used: " + name)

        return refuse

    monkeypatch.setattr(socket, "getaddrinfo", guard("getaddrinfo"))
    monkeypatch.setattr(socket, "gethostbyname", guard("gethostbyname"))
    monkeypatch.setattr(socket, "create_connection", guard("create_connection"))
    monkeypatch.setattr(socket.socket, "connect", guard("connect"))
    monkeypatch.setattr(socket.socket, "connect_ex", guard("connect_ex"))
    return used


@pytest.fixture
def sealed(monkeypatch):
    calls = []
    real = pe.seal

    def counting(*a, **k):
        calls.append(1)
        return real(*a, **k)

    monkeypatch.setattr(pe, "seal", counting)
    return calls


def _off():
    settings_store.update_settings(notifications={"app_push": False})


def test_the_guard_sees_the_real_transport(net):
    """With the switch on, the real transport reaches the guard: so the
    tests below would see a request if the sender made one."""
    kit.pair("p1")
    s = ps.Sender(paired=kit.anyone)
    a = s.prove_now("p1")
    assert a == ps.Result.FAILED and a.code == "network"
    assert net and net[0] in ("getaddrinfo", "create_connection", "connect")


def test_off_makes_no_request_of_any_kind(net, sealed):
    clock = kit.Clock()
    rec, _k = kit.pair("p1", now=clock())
    kit.pair("p2", now=clock())
    s = ps.Sender(clock=clock, paired=kit.anyone)
    ps.set_sender(s)
    _off()  # saved: from this moment nothing starts
    assert s.send_card("k-permission", {"headline": "h"}) == 0
    assert s.send_clear("c1") == 0
    assert s.card_now("p1", "k-review", {"id": "x"}) == ps.Result.OFF
    assert s.card_now("p1", "clear", {"id": "x"}) == ps.Result.OFF
    assert s.prove_now("p1") == ps.Result.OFF  # due at once since pairing: kept
    assert s.tick() >= 0
    pp.registered("p2", False, now=clock())
    pp.call_word("p2")  # the word's proving clear
    assert s.unregister_now(pp.get("p2")) == ps.Result.OFF
    pp.delete("p2")  # a sign-out's unregister
    assert s.test("p1") == ps.Result.OFF
    assert s.wait_idle()
    assert net == [] and sealed == []


def test_off_is_read_at_every_call_not_cached(net):
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    script = kit.Script()
    s = ps.Sender(script, clock=clock, paired=kit.anyone)
    pp.update("p1", lambda r: setattr(r, "unproven", False))
    assert s.card_now("p1", "k-review", {}) == ps.Result.SENT
    _off()
    assert s.card_now("p1", "k-review", {}) == ps.Result.OFF
    settings_store.update_settings(notifications={"app_push": True})
    assert s.card_now("p1", "k-review", {}) == ps.Result.SENT
    assert len(script.requests) == 2 and net == []


def test_the_switch_goes_off_between_sealing_and_the_request(net):
    """Read again just before the connection opens: a save that lands
    while a note is being sealed still stops the request."""
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    s = ps.Sender(clock=clock, paired=kit.anyone)
    real = pe.seal

    def seal_then_off(*a, **k):
        out = real(*a, **k)
        _off()
        return out

    pe_seal = pe.seal
    pe.seal = seal_then_off
    try:
        assert s.prove_now("p1") == ps.Result.OFF
    finally:
        pe.seal = pe_seal
    assert net == []


def test_nothing_sent_while_off_is_delivered_later(net):
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    pp.update("p1", lambda r: setattr(r, "unproven", False))
    script = kit.Script()
    s = ps.Sender(script, clock=clock, paired=kit.anyone)
    ps.set_sender(s)
    _off()
    for _ in range(3):
        s.send_card("k-question", {"headline": "while off"})
    s.tick()
    assert s.wait_idle() and script.requests == []
    settings_store.update_settings(notifications={"app_push": True})
    assert ps.switch_on() is True
    assert s.wait_idle()
    # Switching on makes the pairing need proving, due at once: that clear
    # goes, and nothing from the off time does.
    kinds = [kit.opened(pp.get("p1").keys(), b)["kind"] for _, _, b in script.requests]
    assert kinds == ["clear"]
    s.send_card("k-question", {"headline": "new"})
    assert s.wait_idle() and len(script.requests) == 2


def test_no_address_means_nothing_is_ever_called(net, sealed):
    settings_store.update_settings(notifications={"app_push_relay": ""})
    assert ps.switch_on() is False and ps.relay_address() == ""
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    s = ps.Sender(clock=clock, paired=kit.anyone)
    ps.set_sender(s)
    assert s.send_card("k-review", {}) == 0
    assert s.prove_now("p1") == ps.Result.OFF
    s.tick()
    pp.delete("p1")
    assert s.wait_idle() and net == [] and sealed == []


def test_the_settings_test_route_starts_nothing_while_off(net, monkeypatch):
    from backend.web.core import mobile_access as ma
    from backend.web.server import app

    monkeypatch.setattr(ma, "list_phones", lambda: [{"id": "p1", "name": "n"}])
    kit.pair("p1")
    _off()
    r = TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 5)).post(
        "/api/mobile/push/test",
        json={"phone_id": "p1"},
        headers={"sec-fetch-site": "same-origin"},
    )
    assert r.status_code == 409 and net == []
