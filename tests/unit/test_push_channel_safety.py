"""The app channel under restarts, failures, a second server and a shutdown (T-153 H).

The review's findings, one test each: a restart neither clears nor rings
again (the list's completeness, the same question under a new id); a card
is pushed at most once to a phone whatever the answer; switching on sends
only new cards; a phone list that can't be read loses no clear; two servers
on one home push once; more waiting cards than a phone holds settle; a
shutdown stops a batch between calls and skips cards answered meanwhile; an
event never waits on the store; the timer costs nothing while off. No
network, no real settings, no real home.
"""

from __future__ import annotations

import threading
import time

import pytest

from backend.web.addons import notify_app as NA
from backend.web.core import card_answer as CA
from backend.web.core import decisions as D
from backend.web.core import outbox
from backend.web.core import push_pairs as pp
from backend.web.core import push_sender as ps
from tests.unit.test_decisions import NOW, _row
from tests.unit.test_push_channel import Rig, card, scratch  # noqa: F401 - fixture

from . import push_sender_kit as kit
from tests._timing import returns_within


def _closed_cards(since):
    """The real card list for one session whose agent closed at ``since``:
    its card id (and answer id) come from ``since``, which a restart stamps
    anew, as ask numbers are."""
    rows = [_row("api", activity="offline", activity_since=since, started=True)]
    waiting = outbox.build(rows, [], {}, now=NOW, today_start=NOW - 3600)
    return D.build(rows, waiting["groups"]["waiting"], now=NOW)


def _restart(rig):
    pp._CACHE.update({"path": None, "sig": None, "phones": {}})
    rig.channel = rig.new_channel()


# --- B1: a restart -------------------------------------------------------------------------


def test_the_real_list_is_incomplete_until_the_rows_are_published(monkeypatch):
    import sys
    import types

    from backend.web.core import events as EV

    fake = types.SimpleNamespace(_SNAPSHOT_AT=0.0)  # started, no tick yet
    monkeypatch.setitem(sys.modules, "backend.web.server", fake)
    monkeypatch.setattr(EV, "_SESSIONS_SNAPSHOT", [])
    cards, gaps = NA._live_cards()
    assert "sessions" in gaps
    fake._SNAPSHOT_AT = 1.0
    cards, gaps = NA._live_cards()
    assert "sessions" not in gaps


def test_the_same_question_under_new_ids_after_a_restart_replaces_it_quietly():
    rig = Rig(phones=("p1",))
    before = _closed_cards(NOW - 1000)
    rig.cards = before
    rig.look()
    (first,) = [m for _, m in rig.sent()]
    assert "quiet" not in first
    _restart(rig)
    after = _closed_cards(NOW - 10)  # the same agent, its time stamped anew
    assert after[0]["id"] != before[0]["id"]
    rig.cards = after
    rig.look()
    got = [(m["kind"], m["card"]["id"], m.get("quiet")) for _, m in rig.sent()]
    assert got == [
        ("clear", CA.answer_id(before[0]), None),
        ("k-failed", CA.answer_id(after[0]), True),
    ]
    rig.mono.t += 60
    rig.look(settle=False)
    assert rig.sent() == []


def test_the_same_question_asked_again_in_one_process_rings_again():
    rig = Rig(phones=("p1",))
    rig.cards = _closed_cards(NOW - 1000)
    rig.look()
    rig.sent()
    rig.mono.t += NA.LOUD_EVERY
    again = _closed_cards(NOW - 10)  # it closed again: a new moment
    rig.cards = again
    rig.look()
    got = [(m["kind"], m.get("quiet")) for _, m in rig.sent()]
    assert got == [("clear", None), ("k-failed", None)]


# --- B2: once per phone ----------------------------------------------------------------------


def test_a_card_is_recorded_before_its_call():
    rig = Rig(phones=("p1",))
    seen = []

    def post(url, headers, body):
        seen.append(dict(pp.get("p1").cards))
        return 202, {}, b"{}"

    rig.sender._post = post
    rig.cards = [card(1)]
    rig.look()
    assert seen == [{card(1)["id"]: CA.answer_id(card(1))}]


# --- B3: switching on --------------------------------------------------------------------------


def test_cards_listed_while_off_stay_unpushed_after_a_restart_that_renumbers_them():
    rig = Rig(phones=("p1",))
    rig.switch.on = False
    old = card(1, headline="Allow rm?")
    rig.cards = [old]
    rig.look()
    assert CA.answer_id(old) in pp.get("p1").backlog
    _restart(rig)
    rig.sender = kit.sender(rig.script, switch=rig.switch)  # its memory gone too
    rig.channel = rig.new_channel()
    rig.switch.on = True
    again = card(7, headline="Allow rm?")  # the same question, a new id
    rig.cards = [again]
    rig.look()
    assert rig.sent() == []
    assert pp.get("p1").backlog == {CA.answer_id(again): NA.question(again)}


def test_backlog_is_what_was_listed_while_off_whatever_its_since():
    rig = Rig(phones=("p1",))
    rig.switch.on = False
    old = card(1, since=rig.sender.clock() + 9e6)  # a since in the future
    rig.cards = [old]
    rig.look()
    rig.switch.on = True
    new = card(2, since=1.0)  # since long ago: idle overnight, opened now
    rig.cards, rig.gaps = [old, new], ["waiting"]
    rig.look()
    assert [m["card"]["id"] for _, m in rig.sent()] == [CA.answer_id(new)]


def test_nobody_looking_while_off_means_new():
    rig = Rig(phones=("p1",))
    rig.switch.on = False  # off, but no look while off (the server was down)
    rig.sender.reconcile()
    rig.switch.on = True
    c = card(1, since=None)
    rig.cards = [c]
    rig.look()
    assert [m["card"]["id"] for _, m in rig.sent()] == [CA.answer_id(c)]


# --- the phone list can't be read ----------------------------------------------------------


def test_a_phone_list_unreadable_for_a_moment_loses_no_clear():
    rig = Rig(phones=("p1",))
    c = card(1)
    rig.cards = [c]
    rig.look()
    rig.sent()
    rig.cards = []
    real = rig.sender._paired
    rig.sender._paired = lambda: None
    rig.look()
    # No request left: no try spent (F3), tried again at the next recheck.
    assert rig.sent() == [] and pp.get("p1").clears == {CA.answer_id(c): 0}
    rig.sender._paired = real
    rig.mono.t += NA.RECHECK_S
    rig.look(settle=False)
    assert [m["card"] for _, m in rig.sent()] == [{"id": CA.answer_id(c)}]


# --- B4: two servers on one home -----------------------------------------------------------


def _second(rig, cards):
    """Another server on the same home: its own lease, its own channel."""
    lease = ps.Lease()
    other = kit.sender(rig.script, switch=rig.switch, lease=lease.held)
    ch = NA.AppChannel(
        other,
        cards=cards,
        quiet=rig.quiet,
        computer=lambda: "x",
        answer_only=lambda pid: False,
        monotonic=rig.mono,
    )
    return other, ch, lease


def test_two_servers_on_one_home_push_once_and_never_clear_each_other():
    rig = Rig(phones=("p1",))
    rig.cards = [card(1)]
    other, ch, lease = _second(rig, lambda: [card(2)])  # its ids differ
    try:
        for _ in range(12):
            rig.channel.look()
            ch.look()
            assert rig.sender.wait_idle() and other.wait_idle()
            rig.mono.t += 60
        got = [(m["kind"], m["card"]["id"]) for _, m in rig.sent()]
        assert got == [("k-permission", CA.answer_id(card(1)))]
        assert other.status()["elsewhere"] == ps.ELSEWHERE
        assert rig.sender.status()["elsewhere"] == ""
    finally:
        lease.release()


def test_the_other_server_takes_over_when_the_holder_ends(monkeypatch):
    monkeypatch.setattr(ps, "LEASE_RETRY", 0.0)
    rig = Rig(phones=("p1",))
    first = ps.Lease()
    rig.sender._lease = first.held
    rig.cards = [card(1)]
    rig.look()
    assert len(rig.sent()) == 1
    other, ch, lease = _second(rig, lambda: list(rig.cards))
    try:
        assert not other.is_on()
        first.release()  # the holder's process ended
        assert other.is_on() and not rig.sender.is_on()
        rig.cards = [card(1), card(2)]
        ch.look()
        rig.mono.t += NA.SETTLE_S
        ch.look()
        assert other.wait_idle()
        # card(1) is on the phone already (the store says so): only card(2).
        got = [m["card"]["id"] for _, m in rig.sent()]
        assert got == [CA.answer_id(card(2))]
    finally:
        lease.release()


# --- S6: more cards than a phone is sent at once ------------------------------------------------


def test_more_waiting_cards_than_a_phone_holds_settle_and_wait_their_turn():
    rig = Rig(phones=("p1",))
    rig.cards = [card(i, title="s%d" % i) for i in range(pp.MAX_CARDS + 2)]
    rig.look()
    assert len(rig.sent()) == pp.MAX_CARDS
    for _ in range(10):
        rig.mono.t += 60
        rig.look(settle=False)
    assert rig.sent() == []
    assert len(pp.get("p1").cards) == pp.MAX_CARDS
    # Two are answered: the two that waited go (rule 1), once each.
    rig.cards = rig.cards[2:]
    rig.look()
    got = sorted((m["kind"], m["card"]["id"]) for _, m in rig.sent())
    waited = sorted(CA.answer_id(c) for c in rig.cards[-2:])
    assert [a for k, a in got if k != "clear"] == waited
    assert len([k for k, _ in got if k == "clear"]) == 2
    rig.mono.t += 600
    rig.look()
    assert rig.sent() == []


# --- S7: a shutdown ------------------------------------------------------------------------------


def test_a_shutdown_stops_a_batch_between_calls():
    rig = Rig(phones=("p1",))
    rig.cards = [card(i, title="s%d" % i) for i in range(12)]
    calls = []

    def post(url, headers, body):
        calls.append(url)
        if len(calls) == 1:
            rig.sender.stop()  # the server ends while the first call is out
        return 202, {}, b"{}"

    rig.sender._post = post
    rig.look()
    assert len(calls) == 1


def test_a_card_answered_while_its_batch_runs_is_not_sent():
    rig = Rig(phones=("p1",))
    rig.cards = [card(i, title="s%d" % i) for i in range(12)]
    rig.channel.look()
    rig.mono.t += NA.SETTLE_S
    calls = []
    real = rig.script

    def post(url, headers, body):
        calls.append(url)
        if len(calls) == 1:
            rig.cards = []  # all answered at the desk meanwhile
            rig.channel.look(cards=[])  # the newest list (its own lane)
        return real(url, headers, body)

    rig.sender._post = post
    rig.channel.look()
    assert rig.sender.wait_idle()
    kinds = [m["kind"] for _, m in rig.sent()]
    assert kinds[0] == "k-permission" and kinds.count("k-permission") == 1


# --- S8: the event's own thread ------------------------------------------------------------------


def test_the_event_never_waits_on_the_store_lock():
    rig = Rig(phones=("p1",))
    rig.look()
    held, go = threading.Event(), threading.Event()

    def hold():
        with pp._LOCK:
            held.set()
            go.wait(60)

    t = threading.Thread(target=hold)
    t.start()
    assert held.wait(10)
    try:
        # Back while the lock is still held: a call that waited on it would
        # stay stuck until the holder lets go (a minute), not seconds. A
        # bound in ms measured the runner (no wait is ever that short on a
        # busy one).
        assert returns_within(lambda: rig.channel.on_event({"event": D.EVENT}))
        assert t.is_alive()  # the lock was held the whole time
    finally:
        go.set()
        t.join()
        rig.sender.wait_idle()


def test_no_phone_with_keys_makes_an_event_cost_nothing(monkeypatch):
    rig = Rig(phones=())
    rig.look()
    submitted = []
    monkeypatch.setattr(rig.sender, "submit", lambda *a: submitted.append(a))
    for _ in range(100):
        rig.channel.on_event({"event": D.EVENT})
    assert submitted == []
    rig.mono.t += NA.PHONES_RECHECK_S  # a phone may have paired since
    rig.channel.on_event({"event": D.EVENT})
    assert len(submitted) == 1


# --- the timer ----------------------------------------------------------------------------------


@pytest.mark.parametrize("why", ["off", "no_address"])
def test_the_timer_reads_nothing_while_off(monkeypatch, why):
    rig = Rig(phones=("p1",))
    if why == "off":
        rig.switch.on = False
    else:
        rig.switch.address = ""
    reads, pokes = [], []
    monkeypatch.setattr(pp, "all", lambda: reads.append(1) or {})
    rig.channel.poke = lambda: pokes.append(1)
    rig.channel._mono = time.monotonic
    rig.channel.start(0.01)
    try:
        time.sleep(0.5)
    finally:
        rig.channel.stop()
    # Off with an address: one heartbeat look a minute (rule 2 notes what is
    # listed); no address: none. No file read by the timer itself.
    assert pokes == ([1] if why == "off" else []) and reads == []


def test_a_held_card_is_looked_at_every_half_minute_not_every_five_seconds():
    rig = Rig(phones=("p1",))
    rig.cards = [card(1)]
    rig.quiet.desktop = True
    rig.look()
    rig.channel._wake_at = float("inf")
    rig.mono.t += 1
    rig.look(settle=False)
    assert rig.channel._wake_at == rig.mono.t + NA.HOLD_RECHECK_S
