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
