"""Follows under restarts, failures and slow lanes (T-153 I; relay/CONTRACT.md §4.4).

The review's findings, one test each: a follow never ends on a partial row
list; failed updates and ends are spaced by tries and tried again by the
timer; a change during the start never loses the follow; a start the lane
could not take in time never goes later; a follow past the activity's
eight hours starts anew; an event never waits on the store. No network.
"""

from __future__ import annotations

import json
import threading
import time

from backend.web.core import phone_follow as PF
from backend.web.core import push_e2e as pe
from backend.web.core import push_pairs as pp
from tests.unit.test_decisions import _row
from tests.unit.test_phone_follow import Rig, scratch  # noqa: F401 - fixture
from tests._timing import returns_within


def _events(rig):
    return [(s["event"], s["seq"]) for _, s, _ in rig.sent()]


def _followed(rig, title="api"):
    aid = rig.follows.follow("p1", title, True)[1]["activity_id"]
    rig.sent()
    return aid


# --- B5: a partial row list -------------------------------------------------------------------


def test_one_row_published_after_a_restart_ends_nothing():
    rig = Rig()
    aid = _followed(rig)
    rig.follows = rig.new()  # restarted
    rig.published = False  # the first tick has not run
    rig.rows = [_row("web", activity="idle")]  # one row a reply published
    rig.look()
    assert rig.sent() == [] and aid in pp.get("p1").follows
    rig.published = True
    rig.rows = [_row("api", activity="working"), _row("web", activity="idle")]
    rig.look()
    assert rig.sent() == [] and aid in pp.get("p1").follows


def test_the_real_completeness_is_the_server_tick(monkeypatch):
    import sys
    import types

    fake = types.SimpleNamespace(_SNAPSHOT_AT=0.0)
    monkeypatch.setitem(sys.modules, "backend.web.server", fake)
    assert PF._published() is False
    fake._SNAPSHOT_AT = 1.0
    assert PF._published() is True


# --- S1/S2: spacing by tries, and a later try ---------------------------------------------


def test_a_failing_relay_gets_one_update_try_per_spacing():
    rig = Rig()
    _followed(rig)
    rig.row("api", activity="idle")
    rig.mono.t += 20
    rig.script.answers = [503] * 99
    for _ in range(20):  # twenty session events in four seconds
        rig.look()
        rig.mono.t += 0.2
    assert _events(rig) == [("update", 1)]
    rig.mono.t += PF.UPDATE_EVERY
    rig.look()
    assert _events(rig) == [("update", 2)]


def test_a_failed_update_is_tried_again_without_another_event():
    rig = Rig()
    _followed(rig)
    rig.row("api", activity="idle")
    rig.mono.t += 20
    rig.script.answers = [503]
    rig.look()
    assert _events(rig) == [("update", 1)]
    assert rig.follows._wake_at <= rig.mono.t + PF.UPDATE_EVERY
    rig.mono.t += PF.UPDATE_EVERY
    rig.follows._run()  # what the timer does when the time comes
    assert rig.sender.wait_idle()
    assert _events(rig) == [("update", 2)]


def test_an_event_before_its_row_is_published_is_caught_by_the_timer():
    rig = Rig()
    _followed(rig)
    rig.mono.t += 60
    rig.follows.on_event({"event": "session.activity_changed", "session": "api"})
    assert rig.sender.wait_idle()
    assert rig.sent() == []  # the row did not say it yet
    rig.row("api", activity="idle")
    assert rig.follows._wake_at <= rig.mono.t + PF.FOLLOW_EVERY
    rig.mono.t += PF.FOLLOW_EVERY
    rig.follows._run()
    assert rig.sender.wait_idle()
    assert [e for e, _ in _events(rig)] == ["update"]


def test_the_timer_looks_while_anything_is_followed(monkeypatch):
    rig = Rig()
    _followed(rig)
    rig.look()
    looks = []
    rig.follows.poke = lambda: looks.append(1)
    rig.mono.t += PF.FOLLOW_EVERY
    rig.follows.start(0.01)
    try:
        end = time.time() + 2
        while not looks and time.time() < end:
            time.sleep(0.01)
    finally:
        rig.follows.stop()
    assert looks


# --- S3: the start ----------------------------------------------------------------------------


def test_a_change_during_the_start_never_loses_the_follow():
    rig = Rig()
    inside, go = threading.Event(), threading.Event()
    seen = []

    def post(url, headers, body):
        event = json.loads(body).get("event")
        seen.append(event)
        if event == "start":
            inside.set()
            go.wait(5)
            return 202, {}, b"{}"
        return 404, {}, b'{"error":"no_activity"}'  # the phone has not said yet

    rig.sender._post = post
    out = []
    t = threading.Thread(target=lambda: out.append(rig.follows.follow("p1", "api", 1)))
    t.start()
    inside.wait(5)
    rig.row("api", activity="idle")
    rig.follows.look()  # the start is not answered: nothing updates it yet
    go.set()
    t.join()
    assert rig.sender.wait_idle()
    assert seen == ["start"] and out[0][0] == 200
    aid = out[0][1]["activity_id"]
    rig.mono.t += PF.UPDATE_EVERY
    rig.look()  # the first update; the phone has not sent its address yet
    assert seen == ["start", "update"] and aid in pp.get("p1").follows
    rig.sender.clock.advance(PF.START_GRACE)
    rig.mono.t += PF.UPDATE_EVERY
    rig.row("api", activity="clarify")
    rig.look()  # long after the start: no_activity is the end of it (§4)
    assert seen[-1] == "update" and pp.get("p1").follows == {}


def test_a_look_before_the_start_is_handed_over_sends_nothing_ahead_of_it():
    rig = Rig()
    rig.row("api", activity="working")
    real = rig.sender.submit
    looked = []

    def submit(lane, job):
        if lane == "p1" and not looked:
            looked.append(1)
            rig.row("api", activity="idle")  # a change, seen before the start goes
            rig.follows.look()
        return real(lane, job)

    rig.sender.submit = submit
    assert rig.follows.follow("p1", "api", True)[0] == 200
    assert rig.sender.wait_idle()
    assert [e for e, _ in _events(rig)] == ["start"]


def test_a_start_the_lane_could_not_take_in_time_never_goes(monkeypatch):
    monkeypatch.setattr(PF, "START_WAIT", 0.2)
    rig = Rig()
    go = threading.Event()
    rig.sender.submit("p1", lambda: go.wait(5))  # the phone's lane is busy
    status, body, _ = rig.follows.follow("p1", "api", True)
    assert (status, body["code"]) == (502, "relay")
    go.set()
    assert rig.sender.wait_idle()
    assert rig.sent() == [] and pp.get("p1").follows == {}


# --- S4: following again after eight hours ---------------------------------------------------


def test_following_again_after_the_activity_expired_starts_a_new_one():
    rig = Rig()
    old = _followed(rig)
    rig.sender.clock.advance(pe.ACTIVITY_TTL + 60)
    status, body, _ = rig.follows.follow("p1", "api", True)
    assert status == 200 and body["activity_id"] != old
    assert [e for e, _ in _events(rig)] == ["start"]
    assert list(pp.get("p1").follows) == [body["activity_id"]]


def test_an_expired_follow_frees_its_place():
    rig = Rig()
    rig.rows = [_row("s%d" % i) for i in range(PF.MAX_FOLLOWS + 1)]
    for i in range(PF.MAX_FOLLOWS):
        assert rig.follows.follow("p1", "s%d" % i, True)[0] == 200
    assert rig.follows.follow("p1", "s8", True)[0] == 409
    rig.sender.clock.advance(pe.ACTIVITY_TTL)
    assert rig.follows.follow("p1", "s8", True)[0] == 200
    assert len(pp.get("p1").follows) == 1


# --- S5: the end ----------------------------------------------------------------------------------


def test_an_end_is_tried_a_few_times_spaced_then_dropped():
    rig = Rig()
    aid = _followed(rig)
    rig.rows = [r for r in rig.rows if r["title"] != "api"]
    rig.script.answers = [503] * 9
    tries = []
    for _ in range(40):  # ten minutes of looks, every 15 s
        rig.look()
        tries += [rig.mono.t for e, _ in _events(rig) if e == "end"]
        rig.mono.t += 15
    t0 = tries[0]
    assert [t - t0 for t in tries] == [0, PF.END_SPACING[0], 150]
    assert pp.get("p1").follows == {} and aid not in pp.get("p1").activities


def test_an_end_after_a_429_goes_when_the_pause_is_over():
    rig = Rig()
    _followed(rig)
    rig.rows = [r for r in rig.rows if r["title"] != "api"]
    rig.script.answers = [(429, b'{"error":"rate_limited"}', {"Retry-After": "60"})]
    rig.look()
    assert [e for e, _ in _events(rig)] == ["end"]
    rig.sender.clock.advance(61)
    rig.mono.t += PF.END_SPACING[0]
    rig.look()
    ((event, seq),) = _events(rig)
    assert event == "end" and seq == 1  # the same number: the first never landed
    assert pp.get("p1").follows == {}


def test_a_429_pause_longer_than_the_spacing_spends_no_end_try():
    rig = Rig()
    aid = _followed(rig)
    rig.rows = [r for r in rig.rows if r["title"] != "api"]
    rig.script.answers = [(429, b'{"error":"rate_limited"}', {"Retry-After": "600"})]
    rig.look()
    assert [e for e, _ in _events(rig)] == ["end"]
    for _ in range(4):  # the spacing passes again and again inside the pause
        rig.mono.t += PF.END_SPACING[1]
        rig.sender.clock.advance(PF.END_SPACING[1])
        rig.follows._run()
        assert rig.sender.wait_idle()
    assert pp.get("p1").follows[aid]["end"] == "1"  # no try spent
    rig.sender.clock.advance(600)
    rig.mono.t += 600
    rig.follows._run()
    assert rig.sender.wait_idle()
    assert _events(rig) == [("end", 1)] and pp.get("p1").follows == {}


def test_a_session_deleted_while_off_is_ended_when_on_again():
    rig = Rig()
    _followed(rig)
    rig.switch.on = False
    rig.rows = [r for r in rig.rows if r["title"] != "api"]
    rig.follows.on_event({"event": "session.deleted", "session": "api"})
    assert rig.sender.wait_idle() and _events(rig) == []
    rig.switch.on = True
    rig.published = False  # even before the server's first tick: it was deleted
    rig.look()
    assert _events(rig) == [("end", 1)] and pp.get("p1").follows == {}


def test_an_end_owed_survives_a_restart():
    rig = Rig()
    aid = _followed(rig)
    rig.rows = [r for r in rig.rows if r["title"] != "api"]
    rig.script.answers = [OSError("down")]
    rig.look()
    rig.sent()
    assert pp.get("p1").follows[aid]["end"] == "1"
    pp._CACHE.update({"path": None, "sig": None, "phones": {}})
    rig.follows = rig.new()
    rig.look()
    assert _events(rig) == [("end", 1)] and pp.get("p1").follows == {}


# --- S8: the event's own thread --------------------------------------------------------------


def test_the_event_never_waits_on_the_store_lock_or_writes():
    rig = Rig()
    _followed(rig)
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
        assert returns_within(
            lambda: rig.follows.on_event({"event": "session.deleted", "session": "api"})
        )
        assert t.is_alive()  # the lock was held the whole time
    finally:
        go.set()
        t.join()
    assert rig.sender.wait_idle()
    assert [e for e, _ in _events(rig)] == ["end"]


def test_nobody_following_makes_an_event_cost_nothing(monkeypatch):
    rig = Rig()
    rig.look()  # nothing followed: now known
    submitted = []
    monkeypatch.setattr(rig.sender, "submit", lambda *a: submitted.append(a))
    for _ in range(100):
        rig.follows.on_event({"event": "session.activity_changed", "session": "x"})
    assert submitted == []
