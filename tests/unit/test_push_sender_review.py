"""What an independent read of the push sender found, each as a test."""

from __future__ import annotations

import builtins
import json
import os

import pytest

from backend.config import settings as S
from backend.web.core import mobile_access as ma
from backend.web.core import push_pairs as pp
from backend.web.core import push_sender as ps
from tests.unit import push_sender_kit as kit


@pytest.fixture(autouse=True)
def _own_files(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PHONES_FILE", str(tmp_path / "phones.json"))
    monkeypatch.setenv(
        "MINDFLOCK_PHONE_PUSH_FILE", str(tmp_path / "p" / "phone_push.json")
    )
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.delenv("MINDFLOCK_PUSH_RELAY", raising=False)
    S.invalidate()
    ps.SWITCH.forget()
    yield
    S.invalidate()
    ps.SWITCH.forget()


def _saved_by_another_process(tmp_path, on: bool, pad: int) -> None:
    doc = {"notifications": {"app_push": on, "app_push_relay": kit.RELAY}}
    (tmp_path / "settings.json").write_text(json.dumps({**doc, "pad": "x" * pad}))


def test_off_saved_by_another_process_before_the_first_read(tmp_path):
    _saved_by_another_process(tmp_path, True, 1)
    S.load_settings()  # the server's cache, from its start
    _saved_by_another_process(tmp_path, False, 2)
    kit.pair("p1")
    post = kit.Script()
    s = ps.Sender(post, paired=kit.anyone)
    assert s.send_card("k-stop", {"id": "a", "headline": "h"}) == 0
    assert s.wait_idle() and not post.requests


def test_off_saved_by_another_process_after_a_reload_here(tmp_path):
    _saved_by_another_process(tmp_path, True, 1)
    assert ps.SWITCH.read(fresh=True)[0]
    S.invalidate()
    S.load_settings()
    _saved_by_another_process(tmp_path, False, 2)
    assert not ps.SWITCH.read(fresh=True)[0]


def _signed_out_with_a_full_disk(monkeypatch, clock):
    _cred, phone = ma.add_ticket_phone("iPhone", kind="app")
    kit.pair(phone["id"], now=clock())

    def full(_phones):
        raise OSError(28, "No space left")

    with monkeypatch.context() as m:
        m.setattr(pp, "_write", full)
        assert ma.revoke_phone(phone["id"])
    assert pp.get(phone["id"]).push  # the keys stayed behind
    return phone["id"]


def test_a_signed_out_phone_gets_no_card_and_its_keys_go(monkeypatch):
    clock, post, ended = kit.Clock(), kit.Script(), []
    monkeypatch.setattr(pp, "on_unregister", ended.append)
    pid = _signed_out_with_a_full_disk(monkeypatch, clock)
    s = kit.sender(post, clock=clock, paired=ma.paired_ids)
    s.send_card("k-stop", {"id": "a", "headline": "h"})
    assert s.wait_idle() and not post.requests
    s.tick()  # too young: it could be a pairing being made
    assert s.wait_idle() and pp.get(pid) is not None and not post.requests
    clock.advance(ps.ORPHAN_AFTER + 1)
    s.tick()
    assert s.wait_idle() and pp.get(pid) is None
    assert [r.phone_id for r in ended] == [pid]


@pytest.mark.parametrize("content", ["{not json", "[]"])
def test_an_unreadable_phone_list_sends_nothing_and_drops_nothing(content):
    clock, post = kit.Clock(), kit.Script()
    kit.pair("p1", now=clock())
    clock.advance(ps.ORPHAN_AFTER + 1)
    with open(os.environ["MINDFLOCK_PHONES_FILE"], "w") as f:
        f.write(content)
    s = kit.sender(post, clock=clock, paired=ma.paired_ids)
    s.tick()
    s.send_card("k-stop", {"id": "a", "headline": "h"})
    assert s.wait_idle() and not post.requests and pp.get("p1").push


def _one_failed_open(monkeypatch):
    real, failed = builtins.open, []

    def opener(p, *a, **k):
        if str(p) == pp.path() and not failed:
            failed.append(1)
            raise OSError(24, "Too many open files")
        return real(p, *a, **k)

    monkeypatch.setattr(builtins, "open", opener)
    return failed


def test_one_failed_read_is_not_kept(monkeypatch):
    kit.pair("p1")
    pp._CACHE["sig"] = None
    failed = _one_failed_open(monkeypatch)
    assert pp.get("p1") is None and failed
    assert pp.get("p1").push


def test_a_failed_read_never_becomes_an_empty_store(monkeypatch):
    kit.pair("p1")
    failed = _one_failed_open(monkeypatch)
    with pytest.raises(OSError):
        kit.pair("p2")
    assert failed and list(pp.all()) == ["p1"]


def test_a_word_during_a_call_still_owes_its_proof():
    clock = kit.Clock()
    kit.pair("p1", now=clock())

    def post(_url, _headers, _body):
        clock.advance(1)
        pp.registered("p1", False, now=clock())  # registered anew meanwhile
        clock.advance(1)
        return 202, {}, b"{}"

    s = kit.sender(post, clock=clock)
    s.card_now("p1", "k-stop", {"id": "a", "headline": "h"})
    rec = pp.get("p1")
    assert rec.unproven and ps.due(rec, clock())
    kit.sender(kit.Script(), clock=clock).prove_now("p1")
    assert not pp.get("p1").unproven


# --- the second review ------------------------------------------------------------------


def test_a_store_that_cant_be_looked_at_is_not_an_empty_one(monkeypatch):
    kit.pair("p1")
    kit.pair("p2")
    real = os.stat

    def stat(p, *a, **k):
        if str(p) == pp.path():
            raise OSError(5, "Input/output error")
        return real(p, *a, **k)

    with monkeypatch.context() as m:
        m.setattr(os, "stat", stat)
        pp._CACHE["sig"] = None
        assert pp.get("p1") is None and pp.all() == {}  # not known, not kept
        with pytest.raises(OSError):
            pp.read("p1")
        with pytest.raises(OSError):
            kit.pair("p3")  # a new pairing never replaces what can't be read
    pp._CACHE["sig"] = None
    assert sorted(pp.all()) == ["p1", "p2"]


def test_a_missing_phone_list_sends_nothing_and_deletes_nothing():
    clock, post = kit.Clock(), kit.Script()
    kit.pair("p1", now=clock())
    clock.advance(ps.ORPHAN_AFTER + 1)
    assert not os.path.exists(os.environ["MINDFLOCK_PHONES_FILE"])
    assert ma.paired_ids() is None
    s = kit.sender(post, clock=clock, paired=ma.paired_ids)
    s.tick()
    s.send_card("k-stop", {"id": "a", "headline": "h"})
    assert s.wait_idle() and not post.requests and pp.get("p1").push


def test_the_phone_list_unknown_is_a_failed_try_never_no_keys():
    kit.pair("p1")
    s = kit.sender(kit.Script(), paired=lambda: None)
    a = s.card_now("p1", "clear", {"id": "x"})
    assert a == ps.Result.FAILED and a.code == "paired_unknown"


def test_a_server_without_the_lease_makes_no_call_and_claims_no_proof(monkeypatch):
    monkeypatch.setattr(ps, "LEASE_RETRY", 0.0)
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    holder, other = ps.Lease(), ps.Lease()
    a_post, b_post = kit.Script(), kit.Script()
    a = kit.sender(a_post, clock=clock, lease=holder.held)
    b = kit.sender(b_post, clock=clock, lease=other.held)
    try:
        assert a.is_on() and not b.is_on() and b.switch_now()
        before = pp.get("p1")
        assert b.tick() == 0 and b.prove_now("p1") is None
        assert b.card_now("p1", "k-stop", {"id": "a"}) == ps.Result.OFF
        after = pp.get("p1")
        assert (after.tried_at, after.unproven) == (before.tried_at, True)
        assert b.status()["elsewhere"] == ps.ELSEWHERE
        assert a.status()["elsewhere"] == ""
        assert a.tick() == 1 and a.wait_idle() and len(a_post.requests) == 1
        assert b_post.requests == []
        holder.release()  # the holder's process ended: the other takes over
        assert b.is_on() and not a.is_on()
    finally:
        holder.release()
        other.release()


def test_nothing_takes_the_lease_with_no_address_or_nothing_to_mark():
    lease = ps.Lease()
    calls = []
    sw = kit.Switch(address="")
    s = kit.sender(
        kit.Script(), switch=sw, lease=lambda: calls.append(1) or lease.held()
    )
    s.tick()
    s.send_card("k-stop", {"id": "a"})
    assert s.status()["elsewhere"] == "" and calls == []
    sw.on = False  # off with no address, a phone with keys: still nothing
    kit.pair("p1")
    assert s.tick() == 0 and s.reconcile() == 0 and not s.records()
    assert calls == []
    sw.address = kit.RELAY  # off with an address, nothing to mark yet: no lease
    pp.update("p1", lambda r: setattr(r, "off_seen", True))
    s.reconcile()
    assert calls == [] and not os.path.exists(lease.path())


@pytest.mark.parametrize("off_first", [True, False])
def test_a_server_with_no_address_never_holds_the_lease(off_first):
    """F2: whichever starts first, a server with no address never takes or
    keeps the lease, so it never silences the one that has one."""
    a, b = ps.Lease(), ps.Lease()
    try:
        kit.pair("p1")
        blind_sw = kit.Switch(not off_first, "")
        blind = kit.sender(kit.Script(), switch=blind_sw, lease=a.held)
        sw = kit.Switch(not off_first)
        holder = kit.sender(kit.Script(), switch=sw, lease=b.held)
        for s in (blind, holder):
            s.tick()
            s.reconcile()
            s.records()
        assert not os.path.exists(a.path()) or b.held()
        blind_sw.on = sw.on = True
        assert holder.is_on() and not blind.is_on()
        assert holder.status()["elsewhere"] == ""
        # A holder whose address goes lets the lease go.
        sw.address = ""
        holder.tick()
        assert a.held() and not b._fh
    finally:
        a.release()
        b.release()


def test_off_keeps_the_lease_with_its_holder():
    """While off, asking whether this process sends (no) never lets the
    lease go: the other server with an address can't take it between two
    looks, so one holder notes the backlog."""
    a, b = ps.Lease(), ps.Lease()
    try:
        kit.pair("p1")
        sw = kit.Switch(on=False)
        one = kit.sender(kit.Script(), switch=sw, lease=a.held)
        two = kit.sender(kit.Script(), switch=sw, lease=b.held)
        assert one.records()
        assert not one.is_on() and not one.target()
        assert not two.records() and not two.is_on()
        assert a._fh and not b._fh
    finally:
        a.release()
        b.release()


def test_off_is_marked_once_by_the_holder_and_on_proves():
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    sw = kit.Switch(on=False)
    s = kit.sender(kit.Script(), clock=clock, switch=sw)
    assert s.records()
    assert s.reconcile() == 1 and pp.get("p1").off_seen is True
    clock.advance(3600)
    assert s.reconcile() == 0  # nothing new to write while off
    sw.on = True
    assert not s.records()
    assert s.reconcile() == 1
    rec = pp.get("p1")
    assert rec.off_seen is False
    assert rec.unproven is True  # switching on: proof due at once (§6)


def test_a_server_with_no_address_or_unparsable_settings_marks_nothing():
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    for sw in (
        kit.Switch(True, ""),
        kit.Switch(False, ""),
        lambda: (False, kit.RELAY, False),
    ):
        s = kit.sender(kit.Script(), clock=clock, switch=sw)
        assert s.reconcile() == 0 and s.tick() == 0 and not s.records()
        assert pp.get("p1").off_seen is False
    # Marked off by the holder earlier; a lone server with no address does
    # not count the switch as on (no proof).
    pp.update("p1", lambda r: setattr(r, "off_seen", True))
    for sw in (kit.Switch(True, ""), lambda: (True, kit.RELAY, False)):
        s = kit.sender(kit.Script(), clock=clock, switch=sw)
        assert s.reconcile() == 0
        assert pp.get("p1").off_seen is True


def test_the_real_switch_reads_unparsable_settings_as_no_address(tmp_path):
    from backend.config import settings as ST

    path = ST.settings_path()
    path.write_text(
        json.dumps({"notifications": {"app_push": True, "app_push_relay": kit.RELAY}})
    )
    ST.invalidate()
    ps.SWITCH.forget()
    on, address, problem = ps.SWITCH.read(fresh=True)
    assert on and address == kit.RELAY and problem == ""
    path.write_text("{")
    on, address, problem = ps.SWITCH.read(fresh=True)
    assert address == "" and problem == ps.UNREADABLE and ps.SWITCH.unreadable
    path.write_text(
        json.dumps({"notifications": {"app_push": True, "app_push_relay": kit.RELAY}})
    )
    on, address, problem = ps.SWITCH.read(fresh=True)
    assert on and address == kit.RELAY and not ps.SWITCH.unreadable
    ps.SWITCH.forget()
    ST.invalidate()
