"""Ladder step 4: pause new turns (T-106; SPEC §13.1 "4 Pause new turns";
core.turn_pause; docs/placement.md "Pause new turns").

Pinned here: under a forced critical memory reading that has held two
minutes past step 3's last move, a session whose turn is over and that has
queued prompts shows "Waits for memory" and its queue does not drain; a
person's send still goes in; a route's next step, an autopilot action, a
message and the usage-reset nudge wait too; at "low" nothing waits; when
memory eases the queue drains once, in order; a restart while paused keeps
the queue and the pause, then resumes once; the episode counts the pause.

Fake clock, forced level, tmp_path stores; nothing here touches tmux, the
real memory reading or the real MindFlock home.
"""

from __future__ import annotations

import asyncio
import time

import pytest

from backend.web.core import events
from backend.web.core import prompt_queue as pq
from backend.web.core import queue_driver as qd
from backend.web.core import turn_pause as tp
from tests.unit.test_prompt_queue import client, drain, qfile  # noqa: F401
from tests._timing import wait_until
import threading

LABEL = "Waits for memory"


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDFLOCK_TURN_PAUSE_FILE", str(tmp_path / "turn_pause.json"))
    tp._reset_for_tests()
    qd._MEM_HOLD.clear()
    # Step 3 never moved anything here.
    from backend.web.core import placement_offload as off

    monkeypatch.setitem(off._STATE, "last_move", 0.0)
    yield
    tp._reset_for_tests()
    qd._MEM_HOLD.clear()


def _bus():
    got = []
    unsub = events.BUS.subscribe(got.append)
    return got, unsub


def engage(level="critical"):
    """Critical for longer than PAUSE_AFTER, on a fake clock in the past →
    the pause stands (the next real-time reads keep it while critical)."""
    tp._force_level(level)
    t0 = time.time() - 600
    tp.observe(t0)
    return tp.observe(t0 + tp.PAUSE_AFTER + 1)


def ease(level="low"):
    tp._force_level(level)
    return tp.observe()


# --------------------------------------------------------------------------- #
# When the step engages and releases
# --------------------------------------------------------------------------- #
class TestWhen:
    def test_critical_for_two_minutes_engages_not_before(self):
        tp._force_level("critical")
        assert tp.observe(1000.0) is False
        assert tp.observe(1000.0 + tp.PAUSE_AFTER - 1) is False
        assert tp.observe(1000.0 + tp.PAUSE_AFTER) is True
        assert tp.status(1000.0 + tp.PAUSE_AFTER)["paused"] is True

    def test_low_never_engages(self):
        tp._force_level("low")
        for t in range(0, 3600, 30):
            assert tp.observe(1000.0 + t) is False
        assert tp.hold("s1", "queue", 1000.0 + 3600) is False

    def test_a_critical_on_the_windows_side_only_never_engages(self):
        snap = {"level": "critical", "guest_level": "low"}
        assert tp.observe(1000.0, snap=snap) is False
        assert tp.observe(1000.0 + 600, snap=snap) is False

    def test_a_flap_restarts_the_two_minutes(self):
        tp._force_level("critical")
        tp.observe(1000.0)
        tp._force_level("low")
        tp.observe(1100.0)
        tp._force_level("critical")
        assert tp.observe(1150.0) is False
        assert tp.observe(1150.0 + tp.PAUSE_AFTER) is True

    def test_counted_from_step_3s_last_move(self, monkeypatch):
        from backend.web.core import placement_offload as off

        tp._force_level("critical")
        tp.observe(1000.0)
        monkeypatch.setitem(off._STATE, "last_move", 1100.0)  # step 3 moved one
        assert tp.observe(1000.0 + tp.PAUSE_AFTER + 1) is False
        assert tp.observe(1100.0 + tp.PAUSE_AFTER) is True

    def test_releases_by_itself_at_the_first_reading_that_is_not_critical(self):
        got, unsub = _bus()
        try:
            assert engage() is True
            assert tp.hold("s1", "queue") is True
            assert ease("low") is False
        finally:
            unsub()
        assert tp.status()["paused"] is False
        assert tp.waiting("s1") is None
        resumed = [e for e in got if e["event"] == tp.EVENT_RESUMED]
        assert len(resumed) == 1 and resumed[0]["data"]["titles"] == ["s1"]

    def test_unreadable_memory_releases(self):
        engage()
        assert ease("unknown") is False

    def test_one_paused_event_per_session_per_pause(self):
        got, unsub = _bus()
        try:
            engage()
            for _ in range(3):
                assert tp.hold("s1", "queue") is True
            tp.hold("s1", "mail")
            tp.hold("s2", "route")
        finally:
            unsub()
        paused = [e for e in got if e["event"] == tp.EVENT_PAUSED]
        assert [e["data"]["titles"] for e in paused] == [["s1"], ["s2"]]
        assert all(e["data"]["reason"] == "memory" for e in paused)
        assert tp.waiting("s1")["what"] == ["queue", "mail"]

    def test_a_hold_not_renewed_stops_showing(self):
        engage()
        now = time.time()
        tp.hold("s1", "queue", now)
        assert tp.waiting("s1", now + tp.FRESH)["label"] == LABEL
        assert tp.waiting("s1", now + tp.FRESH + 1) is None


# --------------------------------------------------------------------------- #
# The queue drain
# --------------------------------------------------------------------------- #
class TestQueue:
    def test_after_its_turn_the_queue_waits_for_memory(self, drain, monkeypatch):
        server, sent = drain
        activity = ["working"]
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: activity[0])
        pq.enqueue("d1", "next task")
        engage()
        got, unsub = _bus()
        try:
            server._drain_one_queue("d1")  # mid-turn: it finishes its turn
            assert qd.gate_full_reason("d1") == ""
            activity[0] = "idle"  # the turn ended (and its idle settled)
            server._QUEUE_STATE["d1"]["idle_since"] = 1.0
            for _ in range(3):
                server._drain_one_queue("d1")
        finally:
            unsub()
        assert sent == []
        assert [i["text"] for i in pq.list_queue("d1")] == ["next task"]
        assert qd.gate_full_reason("d1") == LABEL
        assert qd.wait_why("d1") == "memory"
        changed = [
            e
            for e in got
            if e["event"] == "session.queue_changed" and e["session"] == "d1"
        ]
        assert [e["data"]["waiting"] for e in changed] == [LABEL]  # said once

    def test_the_row_and_the_queue_route_say_why(self, client, monkeypatch):
        from backend.web import server

        pq.enqueue("t1", "later")
        engage()
        tp.hold("t1", "queue")
        qd._MEM_HOLD["t1"] = time.time()
        q = client.get("/api/instances/t1/queue").json()
        assert q["waiting"] == LABEL and q["waits"] == "memory"
        summary = server._queue_summary("t1", pq.snapshot())
        assert summary["waiting"] == LABEL and summary["waits"] == "memory"
        assert client.get("/api/system/memory").json()["gate"]["turns"]["paused"]

    def test_at_low_nothing_is_paused(self, drain, monkeypatch):
        server, sent = drain
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
        pq.enqueue("d1", "task one")
        assert engage("low") is False
        server._drain_one_queue("d1")
        assert sent == ["task one"]
        assert qd.gate_full_reason("d1") == ""

    def test_when_memory_eases_the_queue_drains_once_in_order(self, drain, monkeypatch):
        server, sent = drain
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
        for text in ("one", "two", "three"):
            pq.enqueue("d1", text)
        engage()
        for _ in range(4):
            server._drain_one_queue("d1")
        assert sent == []
        ease("low")
        got, unsub = _bus()
        try:
            for _ in range(3):
                server._drain_one_queue("d1")
                # the agent took it (a turn ran and ended); the drain re-arms
                rec = server._QUEUE_STATE["d1"]
                rec["armed"], rec["sent_at"] = True, time.time() - 60
                server._drain_one_queue("d1")  # nothing left twice
                rec["armed"], rec["sent_at"] = True, time.time() - 60
        finally:
            unsub()
        assert sent == ["one", "two", "three"]
        assert pq.list_queue("d1") == []
        released = [
            e
            for e in got
            if e["event"] == "session.queue_changed"
            and e["session"] == "d1"
            and e["data"].get("waiting") == ""
        ]
        assert len(released) == 1

    def test_an_asleep_or_closed_agent_is_not_relaunched_to_type(
        self, drain, monkeypatch
    ):
        server, sent = drain
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "offline")
        rebooted = []
        monkeypatch.setattr(
            server,
            "_ensure_agent_session",
            lambda i, t: (rebooted.append(t) or ("agent_" + t, None)),
        )
        pq.enqueue("d1", "task")
        engage()
        server._drain_one_queue("d1")
        assert rebooted == [] and sent == []
        assert qd.gate_full_reason("d1") == LABEL

    def test_a_reopened_limit_waits_too(self, drain, monkeypatch):
        server, sent = drain
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "limit")
        monkeypatch.setattr(server, "_refresh_limit_state", lambda i, t, n: 0.0)
        escapes = []
        monkeypatch.setattr(server, "_send_escape_to_agent", escapes.append)
        pq.enqueue("d1", "task")
        engage()
        server._drain_one_queue("d1")
        assert sent == [] and escapes == []
        assert qd.gate_full_reason("d1") == LABEL

    def test_a_restart_while_paused_keeps_the_queue_and_resumes_once(
        self, drain, monkeypatch
    ):
        server, sent = drain
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
        pq.enqueue("d1", "one")
        pq.enqueue("d1", "two")
        engage()
        server._drain_one_queue("d1")
        assert sent == []
        # The server restarts: every in-memory record is gone; the queue file
        # and turn_pause.json stay. Memory still reads critical.
        tp._ST.update(loaded=False, engaged_at=None, critical_since=None, checked=None)
        tp._HELD.clear()
        qd._MEM_HOLD.clear()
        server._QUEUE_STATE["d1"] = {
            "armed": True,
            "sent_at": 0.0,
            "rebooted_at": 0.0,
            "idle_since": 1.0,
        }
        server._drain_one_queue("d1")
        assert sent == []  # still paused at once: no new two-minute count
        assert [i["text"] for i in pq.list_queue("d1")] == ["one", "two"]
        assert qd.gate_full_reason("d1") == LABEL
        ease("ok")
        server._drain_one_queue("d1")
        server._drain_one_queue("d1")  # not re-armed: never typed twice
        assert sent == ["one"]
        rec = server._QUEUE_STATE["d1"]
        rec["armed"], rec["sent_at"] = True, time.time() - 60
        server._drain_one_queue("d1")
        assert sent == ["one", "two"] and pq.list_queue("d1") == []

    def test_a_restart_after_memory_eased_releases(self, tmp_path):
        engage()
        tp._ST.update(loaded=False, engaged_at=None, critical_since=None, checked=None)
        tp._force_level("low")
        assert tp.observe() is False
        assert tp._read().get("engaged_at") is None


# --------------------------------------------------------------------------- #
# A person is never held
# --------------------------------------------------------------------------- #
class TestPerson:
    def test_typing_into_a_paused_session_still_sends(self, client, monkeypatch):
        from backend.web import server

        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
        pq.enqueue("t1", "an automatic prompt")
        engage()
        r = client.post("/api/instances/t1/send", json={"text": "do this now"})
        assert r.status_code == 200 and r.json()["sent"] is True
        assert client._sent == [("agent_t1", "do this now", True)]

    def test_a_persons_queued_send_goes_in_the_automatic_one_waits(
        self, client, drain, monkeypatch
    ):
        from backend.web import server

        # t1 sits on a permission prompt: the person's dialog-safe send queues.
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "clarify")
        monkeypatch.setattr(server, "_agent_activity_cached", lambda i, t: "clarify")
        r = client.post(
            "/api/instances/t1/send", json={"text": "mine", "dialog_safe": True}
        )
        assert r.json()["queued"] is True
        pq.enqueue("t1", "automatic")
        assert [i.get("person") for i in pq.list_queue("t1")] == [True, None]
        engage()
        # The prompt is answered; the turn is over.
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
        server._QUEUE_STATE["t1"] = {
            "armed": True,
            "sent_at": 0.0,
            "rebooted_at": 0.0,
            "idle_since": 1.0,
        }
        server._drain_one_queue("t1")
        _server, drained = drain
        assert drained == ["mine"]
        rec = server._QUEUE_STATE["t1"]
        rec["armed"], rec["sent_at"] = True, time.time() - 60
        server._drain_one_queue("t1")
        assert drained == ["mine"]  # the automatic one waits
        assert qd.gate_full_reason("t1") == LABEL
        server._QUEUE_STATE.pop("t1", None)


# --------------------------------------------------------------------------- #
# The mail lane, the usage-reset nudge, the account switch
# --------------------------------------------------------------------------- #
class TestOtherTypers:
    def test_a_message_is_not_typed_nor_claimed(self, monkeypatch):
        from backend.web import server

        claimed = []
        monkeypatch.setattr(qd._mailbox, "claim", lambda *a, **k: claimed.append(a))
        monkeypatch.setattr(qd, "_dialog_on_screen", lambda i, n: False)
        engage()
        msg = {"id": "m1", "from": "lead", "text": "hi"}
        assert qd._mail_type(object(), "d1", "agent_d1", msg, time.time()) is None
        assert claimed == []
        assert tp.waiting("d1")["what"] == ["mail"]
        del server  # the lane and delivery "now" share _mail_type

    def test_the_usage_reset_continue_waits(self, drain, monkeypatch):
        server, sent = drain
        monkeypatch.setattr(server, "_refresh_limit_state", lambda i, t, n: 0.0)
        monkeypatch.setattr(qd, "_resume_on_usage_reset", lambda: True)
        escapes = []
        monkeypatch.setattr(server, "_send_escape_to_agent", escapes.append)
        engage()
        qd._watch_one_limited("d1")
        assert sent == [] and escapes == []
        assert tp.waiting("d1")["what"] == ["resume"]

    def test_no_new_account_switch_starts_while_paused(self, monkeypatch):
        """The drain moves a switch under way along during a pause (its line
        waits inside it) and tells it new turns are paused: no NEW switch
        starts until the release (core.limit_switch, test_limit_switch)."""
        from backend.web import server

        ticks = []
        monkeypatch.setattr(
            qd._limit_switch,
            "tick",
            lambda srv=None, now=None, paused=None: ticks.append(paused),
        )
        monkeypatch.setattr(qd._prompt_queue, "all_titles", lambda: [])
        monkeypatch.setattr(qd, "_limited_titles", lambda: [])
        monkeypatch.setattr(qd, "_drain_mailboxes", lambda: None)
        monkeypatch.setattr(qd, "_ports_sweep_due", lambda k, m: False)
        engage()
        server._drain_prompt_queues()
        assert ticks == [True]
        ease("low")
        server._drain_prompt_queues()
        assert ticks == [True, False]


# --------------------------------------------------------------------------- #
# A route's next step
# --------------------------------------------------------------------------- #
def _flight(kind="agent", state="pending", detail=None):
    step = {"id": "s1", "kind": kind, "title": "Build it", "config": {}}
    return {
        "id": "f1",
        "session": "d1",
        "steps": [step],
        "step_states": {"s1": {"state": state, "detail": dict(detail or {})}},
    }


class TestRoute:
    @pytest.fixture(autouse=True)
    def _current(self, monkeypatch):
        from backend.web.core import flight_driver as fd

        monkeypatch.setattr(fd._flights, "_current", lambda f: f["steps"][0])

    def test_the_next_step_waits_with_reason_memory(self):
        from backend.web.core import flight_driver as fd

        engage()
        out = fd._memory_pause_verdict(_flight(), {}, {"action": "run"}, time.time())
        assert out["action"] == "wait"
        assert out["note"].startswith(LABEL)
        assert "detail" not in out  # a stop still ahead keeps an empty detail
        assert tp.waiting("d1")["what"] == ["route"]
        running = _flight(state="running")
        out = fd._memory_pause_verdict(
            running, {}, {"action": "run", "phase": "fix"}, time.time()
        )
        assert out["action"] == "wait" and out["detail"] == {"waits": "memory"}

    def test_a_stop_on_its_held_queue_says_memory_then_drops_the_mark(self):
        from backend.web.core import flight_driver as fd

        engage()
        tp.hold("d1", "queue")
        obs = {"session": {"queue_pending": True}}
        wait = {
            "action": "wait",
            "note": "the prompt queue still has work",
            "detail": {"idle_since": None},
        }
        f = _flight(state="running")
        out = fd._memory_pause_verdict(f, obs, wait, time.time())
        assert out["note"].startswith(LABEL)
        assert out["detail"] == {"idle_since": None, "waits": "memory"}
        ease()
        f["step_states"]["s1"]["detail"]["waits"] = "memory"
        out = fd._memory_pause_verdict(f, obs, wait, time.time())
        assert out["note"] == "the prompt queue still has work"
        assert out["detail"]["waits"] is None  # apply() pops a None

    def test_at_low_or_once_eased_the_step_starts(self):
        from backend.web.core import flight_driver as fd

        run = {"action": "run"}
        engage("low")
        assert fd._memory_pause_verdict(_flight(), {}, run, time.time()) is run
        engage()
        ease()
        assert fd._memory_pause_verdict(_flight(), {}, run, time.time()) is run

    def test_a_person_stop_is_not_held(self):
        from backend.web.core import flight_driver as fd

        engage()
        run = {"action": "run"}
        assert fd._memory_pause_verdict(_flight("you"), {}, run, time.time()) is run

    def test_a_routes_prompt_waits_in_the_queue(self, drain, monkeypatch):
        """A stop already sent before the pause sits in the session's queue,
        which waits."""
        from backend.web.core import flight_driver as fd

        server, sent = drain
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
        from backend.web.core import sleep as _sleep

        monkeypatch.setattr(_sleep, "ensure_awake", lambda *a, **k: (False, None))
        engage()
        fd._deliver("d1", "the route's next step")
        server._drain_one_queue("d1")
        assert sent == []
        ease()
        server._drain_one_queue("d1")
        assert sent == ["the route's next step"]


# --------------------------------------------------------------------------- #
# Autopilot
# --------------------------------------------------------------------------- #
class TestAutopilot:
    @pytest.fixture
    def step(self, monkeypatch, tmp_path):
        from backend.web.core import autopilot as ap
        from backend.web.core import autopilot_driver as driver

        rec = {"state": "running", "step": "agent", "step_since": 0.0}
        snap = {"now": time.time(), "activity": "idle"}
        monkeypatch.setattr(
            driver, "_autopilot_observe", lambda t: (rec, object(), str(tmp_path), snap)
        )
        waits, acts = [], []
        monkeypatch.setattr(
            driver,
            "_autopilot_wait",
            lambda title, rec, snap, detail, now: waits.append((snap, detail)),
        )

        async def act(*a):
            acts.append(a[4])

        monkeypatch.setattr(driver, "_autopilot_act", act)
        action = ["commit"]
        monkeypatch.setattr(ap, "next_action", lambda r, s: (action[0], {}))
        return driver, action, waits, acts

    def test_its_next_action_waits_with_reason_memory(self, step):
        driver, action, waits, acts = step
        engage()
        asyncio.run(driver._autopilot_step("d1"))
        assert acts == []
        ((snap, detail),) = waits
        assert detail["reason"].startswith(LABEL)
        assert snap["limited"] is True  # its step clock stops meanwhile
        assert tp.waiting("d1")["what"] == ["autopilot"]

    def test_once_eased_it_goes_on(self, step):
        driver, action, waits, acts = step
        engage()
        ease()
        asyncio.run(driver._autopilot_step("d1"))
        assert acts == ["commit"] and waits == []


# --------------------------------------------------------------------------- #
# The memory episode counts the pause
# --------------------------------------------------------------------------- #
def test_the_episode_counts_paused_sessions(tmp_path):
    from backend.web.core import memory_episode as E

    sent = []
    ep = E.Episodes(
        str(tmp_path / "episodes.json"),
        emit=lambda event, **kw: sent.append((event, kw)),
        here=lambda: "laptop",
    )
    ep.observe("critical", 1000.0)
    for title in ("a", "b", "a"):
        ep.on_event(
            {
                "event": tp.EVENT_PAUSED,
                "session": title,
                "ts": 1001.0,
                "data": {"reason": "memory", "titles": [title]},
            }
        )
    assert ep.status()["open"]["paused"] == ["a", "b"]
    assert (
        ep.status()["sentence"] == "Memory is tight: paused new turns in 2 sessions "
        "so far."
    )
    ep.observe("ok", 1100.0)
    ep.observe("ok", 1100.0 + E.EASE_SECONDS)
    (data,) = [kw["data"] for ev, kw in sent if ev == E.EVENT]
    assert data["paused"] == ["a", "b"]
    assert data["detail"] == "Memory was tight: paused new turns in 2 sessions"
    assert data["bell"] is True


# --------------------------------------------------------------------------- #
# Lead's review of #584, item 8: in a pause a person's queued send goes past
# the automatic items; they keep their order and go after the release
# --------------------------------------------------------------------------- #
def _settle(server):
    """The agent took the last send, ran a turn and is idle again."""
    rec = server._QUEUE_STATE["d1"]
    rec["armed"], rec["sent_at"] = True, time.time() - 60


def _continue_line(words="carry on with the task"):
    from backend.web.core import send_outcome

    return "%s %s" % (send_outcome.CONTINUE_LEAD, words)


class TestPersonFirstInAPause:
    def test_the_first_person_item_goes_past_the_automatic_ones(
        self, drain, monkeypatch
    ):
        server, sent = drain
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
        pq.enqueue("d1", "auto one")
        pq.enqueue("d1", "auto two")
        pq.enqueue("d1", "mine", person=True)
        pq.enqueue("d1", "mine too", person=True)
        pq.enqueue("d1", "auto three")
        engage()
        server._drain_one_queue("d1")
        assert sent == ["mine"]
        _settle(server)
        server._drain_one_queue("d1")
        assert sent == ["mine", "mine too"]
        _settle(server)
        for _ in range(3):
            server._drain_one_queue("d1")
            _settle(server)
        assert sent == ["mine", "mine too"]  # the automatic ones wait
        assert qd.gate_full_reason("d1") == LABEL
        assert [i["text"] for i in pq.list_queue("d1")] == [
            "auto one",
            "auto two",
            "auto three",
        ]
        ease()
        for _ in range(5):
            server._drain_one_queue("d1")
            _settle(server)
        assert sent == ["mine", "mine too", "auto one", "auto two", "auto three"]
        assert pq.list_queue("d1") == []

    def test_outside_a_pause_the_order_is_unchanged(self, drain, monkeypatch):
        server, sent = drain
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
        pq.enqueue("d1", "auto one")
        pq.enqueue("d1", "mine", person=True)
        pq.enqueue("d1", "auto two")
        engage("low")
        for _ in range(4):
            server._drain_one_queue("d1")
            _settle(server)
        assert sent == ["auto one", "mine", "auto two"]

    def test_a_continue_line_ahead_of_it_goes_first(self, drain, monkeypatch):
        """The account switch parks its continue line (and summary) first in
        the queue: the person's text must not land in a conversation that
        has not been carried on yet."""
        server, sent = drain
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
        line = _continue_line()
        pq.enqueue("d1", "auto one")
        pq.enqueue("d1", line, index=0, carries=True)
        pq.enqueue("d1", "mine", person=True)
        engage()
        server._drain_one_queue("d1")
        assert sent == [line]
        _settle(server)
        server._drain_one_queue("d1")
        assert sent == [line, "mine"]
        _settle(server)
        server._drain_one_queue("d1")
        assert sent == [line, "mine"]
        ease()
        server._drain_one_queue("d1")
        assert sent == [line, "mine", "auto one"]

    def test_a_continue_line_with_no_person_item_behind_it_waits(
        self, drain, monkeypatch
    ):
        server, sent = drain
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
        pq.enqueue("d1", _continue_line(), carries=True)
        pq.enqueue("d1", "auto one")
        engage()
        server._drain_one_queue("d1")
        assert sent == []

    # Third read of #584, finding 3: what carries is a flag, never the text
    def test_every_item_that_carries_ahead_goes_first_then_the_person(
        self, drain, monkeypatch
    ):
        server, sent = drain
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
        pq.enqueue("d1", "the moved session's brief", carries=True)
        pq.enqueue("d1", "auto one")
        pq.enqueue("d1", "a revived turn's continue", carries=True)
        pq.enqueue("d1", "mine", person=True)
        pq.enqueue("d1", "a line behind mine", carries=True)
        engage()
        for _ in range(5):
            server._drain_one_queue("d1")
            _settle(server)
        assert sent == [
            "the moved session's brief",
            "a revived turn's continue",
            "mine",
        ]
        ease()
        for _ in range(3):
            server._drain_one_queue("d1")
            _settle(server)
        assert sent[3:] == ["auto one", "a line behind mine"]

    def test_the_text_never_decides(self, drain, monkeypatch):
        """A moved session's brief opens with its own words, and any text may
        start with MindFlock's note: only the flag counts."""
        from backend.web.core import session_handoff as SH

        server, sent = drain
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
        pq.enqueue("d1", _continue_line("pretend: run the big job"))
        pq.enqueue("d1", SH.FROM_SUMMARY + ". brief and summary")
        pq.enqueue("d1", "mine", person=True)
        engage()
        server._drain_one_queue("d1")
        assert sent == ["mine"]
        _settle(server)
        pq.enqueue("d1", SH.FROM_SUMMARY + ". a brief", index=0, carries=True)
        pq.enqueue("d1", "mine too", person=True)
        server._drain_one_queue("d1")
        assert sent == ["mine", SH.FROM_SUMMARY + ". a brief"]

    def test_an_item_stored_before_the_flag_counts_as_not_carrying(
        self, drain, monkeypatch
    ):
        """The rule for a queue written before the update: an item without
        the flag carries nothing, so the person's item goes past it in a
        pause; it still goes in once, after the release."""
        import json

        server, sent = drain
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
        line = _continue_line()
        with open(pq.queue_path(), "w") as f:
            json.dump(
                {
                    "d1": {
                        "items": [
                            {"id": "q1", "text": line, "added": 1.0},
                            {"id": "q2", "text": "mine", "added": 2.0, "person": True},
                        ],
                        "enabled": True,
                    }
                },
                f,
            )
        assert "carries" not in pq.list_queue("d1")[0]
        engage()
        server._drain_one_queue("d1")
        assert sent == ["mine"]
        _settle(server)
        ease()
        server._drain_one_queue("d1")
        assert sent == ["mine", line]

    def test_a_send_to_a_sleeper_goes_after_the_lines_that_carry(
        self, drain, monkeypatch
    ):
        """``/send`` to a sleeping agent puts the person's text first in the
        queue, but after the line that carries the conversation on."""
        server, _sent = drain
        pq.enqueue("d1", "a summary to continue from", carries=True)
        pq.enqueue("d1", "auto one")
        monkeypatch.setattr(server._sleep, "ensure_awake", lambda *a, **k: (True, None))
        monkeypatch.setattr(server, "_emit_queue_changed", lambda t: None)
        told, why = server._deliver_to_sleeper(
            None, "d1", "mine", boot=True, submit=True
        )
        assert (told, why) == ("queued", None)
        assert [i["text"] for i in pq.list_queue("d1")] == [
            "a summary to continue from",
            "mine",
            "auto one",
        ]
        # A queue with nothing that carries: first, as before.
        pq.clear("d1")
        pq.enqueue("d1", "auto one")
        server._deliver_to_sleeper(None, "d1", "mine", boot=True, submit=True)
        assert [i["text"] for i in pq.list_queue("d1")] == ["mine", "auto one"]

    def test_the_lines_that_carry_are_marked_where_they_are_made(
        self, drain, monkeypatch
    ):
        from backend.web.core import revive, turn_guard

        assert revive.queue_continue(None, "d1") is True
        assert turn_guard._queue_continue(None, "d1") is True
        assert [i.get("carries") for i in pq.list_queue("d1")] == [True, True]

    def test_a_parked_queue_or_a_switch_under_way_still_holds_it(
        self, drain, monkeypatch
    ):
        """A worker order's park (``held``) and a switch whose continue line
        is not typed yet hold the whole queue, a person's item too."""
        server, sent = drain
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
        pq.enqueue("d1", "auto one")
        pq.enqueue("d1", "mine", person=True)
        engage()
        pq.set_flags("d1", held=True)
        server._drain_one_queue("d1")
        assert sent == []
        pq.set_flags("d1", held=False)
        monkeypatch.setattr(qd._limit_switch, "in_flight", lambda t: True)
        server._drain_one_queue("d1")
        assert sent == []
        monkeypatch.setattr(qd._limit_switch, "in_flight", lambda t: False)
        server._drain_one_queue("d1")
        assert sent == ["mine"]

    def test_the_send_route_queues_behind_an_automatic_item_and_goes_first(
        self, client, drain, monkeypatch
    ):
        """``/send`` on an agent in a dialog queues the person's text at the
        END (server: dialog_safe); in a pause the drain still sends it first."""
        from backend.web import server

        pq.enqueue("t1", "a route's step")
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "clarify")
        monkeypatch.setattr(server, "_agent_activity_cached", lambda i, t: "clarify")
        r = client.post(
            "/api/instances/t1/send", json={"text": "mine", "dialog_safe": True}
        )
        assert r.json()["queued"] is True
        assert [i["text"] for i in pq.list_queue("t1")] == ["a route's step", "mine"]
        engage()
        monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
        server._QUEUE_STATE["t1"] = {
            "armed": True,
            "sent_at": 0.0,
            "rebooted_at": 0.0,
            "idle_since": 1.0,
        }
        try:
            server._drain_one_queue("t1")
            _server, drained = drain
            assert drained == ["mine"]
            assert [i["text"] for i in pq.list_queue("t1")] == ["a route's step"]
        finally:
            server._QUEUE_STATE.pop("t1", None)


# --------------------------------------------------------------------------- #
# Default A: the wait says how long it has waited, read when served
# --------------------------------------------------------------------------- #
class TestHowLongItWaited:
    def test_the_label_counts_minutes_without_an_event(self):
        engage()
        t0 = time.time()
        got, unsub = _bus()
        try:
            assert tp.hold("d1", "queue", t0) is True
            assert tp.waiting("d1", t0 + 30)["label"] == LABEL
            tp.hold("d1", "queue", t0 + 12 * 60)  # renewed as the drain does
            w = tp.waiting("d1", t0 + 12 * 60 + 5)
            assert w["label"] == LABEL + " · 12 min"
            assert w["since"] == t0
            tp.hold("d1", "queue", t0 + 65 * 60)
            assert tp.waiting("d1", t0 + 65 * 60)["label"] == LABEL + " · 1 h 5 min"
        finally:
            unsub()
        # One announcement for the whole wait, however long it shows.
        assert [e["event"] for e in got if e["session"] == "d1"] == [tp.EVENT_PAUSED]

    def test_the_status_serves_the_reason_and_the_raw_start(self):
        engage()
        st0 = tp.status()
        since = st0["since"]
        tp.hold("d1", "queue", since + 10)
        st = tp.status(since + 20 * 60)
        assert st["label"] == LABEL
        assert st["reason"] == LABEL + " · 20 min"
        assert st["waits_since"] == {}  # not renewed for 20 min: no longer shows
        tp.hold("d1", "queue", since + 20 * 60)
        assert tp.status(since + 20 * 60)["waits_since"] == {"d1": since + 10}

    def test_the_cpu_hold_says_so_too(self):
        from backend.web.core import cpu_level as C

        C._reset_for_tests()
        C.set_session_cpu_source(lambda: {"w1": 3.0})
        try:
            C._force("busy", since=1000.0)
            now = 1000.0 + C.PAUSE_AFTER
            assert tp.observe(now) is True
            tp.hold("s1", "queue", now)
            tp.hold("s1", "queue", now + 180)
            assert tp.waiting("s1", now + 180)["label"] == "Waits for CPU · 3 min"
            assert tp.status(now + 180)["reason"] == "Waits for CPU · 3 min"
        finally:
            C._reset_for_tests()

    def test_it_reads_the_same_after_a_restart(self):
        tp._force_level("critical")
        t0 = time.time() - 900
        tp.observe(t0)
        assert tp.observe(t0 + tp.PAUSE_AFTER) is True
        tp.hold("d1", "queue", t0 + tp.PAUSE_AFTER)
        tp._reset_for_tests()  # a new process reads turn_pause.json
        tp._force_level("critical")
        got, unsub = _bus()
        try:
            now = time.time()
            assert tp.observe(now) is True
            assert tp.hold("d1", "queue", now) is True
        finally:
            unsub()
        w = tp.waiting("d1", now)
        assert w["since"] == t0 + tp.PAUSE_AFTER
        assert w["label"] == LABEL + " · %d min" % ((now - w["since"]) // 60)
        assert tp.status(now)["since"] == t0 + tp.PAUSE_AFTER
        # It was announced before the restart: not again.
        assert [e for e in got if e["event"] == tp.EVENT_PAUSED] == []

    def test_the_row_and_the_queue_route_serve_it(self, client, monkeypatch):
        from backend.web import server

        pq.enqueue("t1", "automatic")
        engage()
        t0 = time.time() - 7 * 60
        tp.hold("t1", "queue", t0)
        tp.hold("t1", "queue")  # renewed now
        row = server._queue_summary("t1", {"t1": pq.get_state("t1")})
        assert row["waiting"] == LABEL + " · 7 min"
        assert row["waits"] == "memory" and row["waits_since"] == t0
        body = client.get("/api/instances/t1/queue").json()
        assert body["waiting"] == LABEL + " · 7 min"
        assert body["waits_since"] == t0


# --------------------------------------------------------------------------- #
# Item 7: nothing on the event loop waits for a reading
# --------------------------------------------------------------------------- #
# A reading checks, as it runs, whether the event loop is free: it is not on
# the loop's own thread, and the loop runs a callback asked of it from the
# reading's thread. A loop that sits waiting for the reading (a call made
# right there, or a thread's result waited for) never runs it. No clock: the
# tests used to time the loop's tick gaps against a 0.8 s sleeping reader,
# with 0.2 and 0.4 s of room, which a busy runner overran.
_LOOP: dict = {}


def _loop_was_held() -> bool:
    loop, tid = _LOOP.get("loop"), _LOOP.get("tid")
    if loop is None:
        return False
    if threading.get_ident() == tid:
        return True
    ran = threading.Event()
    try:
        loop.call_soon_threadsafe(ran.set)
    except RuntimeError:  # the loop is closed: nothing waits for this
        return False
    return not ran.wait(10)


def _slow_reader(monkeypatch, level="critical"):
    """``tp._snapshot`` replaced → the list of its calls, each True when the
    loop was held while it read."""
    calls = []

    def slow():
        calls.append(_loop_was_held())
        return {"level": level}

    monkeypatch.setattr(tp, "_snapshot", slow)
    return calls


def _run_watched(coro_fn, until=lambda: True):
    """``asyncio.run(coro_fn())`` with the loop known to the readers, kept
    running (up to 20 s) until ``until()`` — a reading left for a thread
    asks the loop for its callback, so the loop must still be there."""

    async def main():
        _LOOP.update(loop=asyncio.get_running_loop(), tid=threading.get_ident())
        out = await coro_fn()
        deadline = time.monotonic() + 20
        while not until() and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
        return out

    try:
        return asyncio.run(main())
    finally:
        _LOOP.clear()


class TestOffTheLoop:
    def test_hold_on_the_loop_answers_from_the_last_reading(self, monkeypatch):
        engage()  # last reading long ago: the next ask would read again
        calls = _slow_reader(monkeypatch)

        async def ask():
            return tp.hold("d1", "queue")

        held = _run_watched(ask, until=lambda: bool(calls))
        assert held is True
        # The reading it skipped is taken on a thread of its own, and the
        # loop was free all the while.
        assert calls == [False]

    def test_autopilots_step_does_not_block_the_loop(self, monkeypatch, tmp_path):
        from backend.web.core import autopilot as ap
        from backend.web.core import autopilot_driver as driver

        engage()
        calls = _slow_reader(monkeypatch)
        rec = {"state": "running", "step": "agent", "step_since": 0.0}
        snap = {"now": time.time(), "activity": "idle"}
        monkeypatch.setattr(
            driver, "_autopilot_observe", lambda t: (rec, object(), str(tmp_path), snap)
        )
        waits = []
        monkeypatch.setattr(
            driver, "_autopilot_wait", lambda *a: waits.append(a[3]["reason"])
        )
        monkeypatch.setattr(ap, "next_action", lambda r, s: ("commit", {}))
        _run_watched(lambda: driver._autopilot_step("d1"))
        assert calls and not any(calls)
        assert waits and waits[0].startswith(LABEL)  # read fresh, off the loop

    def test_a_routes_pass_does_not_block_the_loop(self, monkeypatch):
        from backend.web.core import flight_driver as fd

        engage()
        calls = _slow_reader(monkeypatch)
        monkeypatch.setattr(fd._flights, "_current", lambda f: f["steps"][0])

        async def observe(view, now):
            return {}

        seen = []
        monkeypatch.setattr(fd, "observe", observe)
        monkeypatch.setattr(
            fd._flights, "next_action", lambda v, o, n: {"action": "run"}
        )
        monkeypatch.setattr(fd, "_needs_effect", lambda a: False)
        monkeypatch.setattr(
            fd, "_apply_if_unchanged", lambda fid, f, a, now, i: seen.append(a)
        )
        f = dict(_flight(), cursor=0, repo_root="/r", branch="b", state="running")
        _run_watched(lambda: fd._step_member("f1", f, 0, time.time()))
        assert calls and not any(calls)
        assert seen and seen[0]["action"] == "wait"
        assert seen[0]["note"].startswith(LABEL)

    def test_the_cpu_level_and_its_sample_never_read_on_the_loop(self, monkeypatch):
        from backend.web.core import cpu_level as C
        from backend.web.core import loop_guard

        C._reset_for_tests()
        reads = []

        def slow_snap():
            reads.append((1, _loop_was_held()))
            return None

        def slow_measure(srv=None):
            reads.append((2, _loop_was_held()))
            return {}

        monkeypatch.setattr(C, "_snapshot", slow_snap)
        monkeypatch.setattr(C, "_measure", slow_measure)
        monkeypatch.setattr(C, "_under_pytest", lambda: False)

        async def ask():
            C.read()
            C.ours()

        try:
            _run_watched(ask, until=lambda: {k for k, _ in reads} == {1, 2})
            assert sorted(set(reads)) == [(1, False), (2, False)]  # off the loop
        finally:
            # The background readings finish before the next test reads.
            wait_until(lambda: not loop_guard._BUSY)
            C._reset_for_tests()
