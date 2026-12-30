"""CPU joins the ladder (T-146; SPEC §13.1 "CPU uses the same ladder";
OWNER-DECISIONS 63; core.cpu_level; docs/placement.md "CPU: the same
ladder").

Pinned here: the busy rule (PSI some avg60 ≥ 40 %, else load above the core
count for 60 s; unknown where neither is read) and that a short spike does
nothing; under a forced busy level with memory ok, automatic starts wait
with "Waits for CPU" and a person's start does not; the movable session
using the most CPU is the one proposed for the opted-in device, never-move
rules still apply, and nothing is proposed without a device that takes it;
a CPU-only episode never puts a session to sleep; new turns pause for CPU
after 5 min (never a person's send) and release by themselves once; both
causes at once (memory wins); the episode carries its cause and its
sentence says which, singular and plural.

Review fixes (findings 2 and 11): a CPU candidate must be measured at half
a core or more; steps 3 and 4 act for CPU only while MindFlock's own
sessions use at least 1 core and a quarter of the cores in use; no second
CPU proposal in an episode after a no; a CPU pause lasts at most 10 min per
busy stretch; a memory proposal goes once memory eases while the CPU stays
busy; the documented numbers are the code's.

Fake clock, forced levels, tmp_path stores; nothing here reads the real
load, touches tmux or the real MindFlock home.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend import cpu_pressure, memory_pressure
from backend.web.core import cpu_level as C
from backend.web.core import events
from backend.web.core import launch_gate as gate
from backend.web.core import memory_episode as ME
from backend.web.core import placement_handoff as Hd
from backend.web.core import placement_offload as O
from backend.web.core import turn_pause as tp

GiB = 1024**3


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDFLOCK_TURN_PAUSE_FILE", str(tmp_path / "turn_pause.json"))
    C._reset_for_tests()
    tp._reset_for_tests()
    O._reset_for_tests()
    monkeypatch.setitem(O._STATE, "last_move", 0.0)
    yield
    C._reset_for_tests()
    tp._reset_for_tests()
    O._reset_for_tests()


def _psi(v):
    return {"psi": {"some_avg60": v}, "load": [1.0, 1.0, 1.0], "cores": 8}


def _load(load1, cores=8):
    return {"psi": None, "load": [load1, load1, load1], "cores": cores}


def _bus():
    got = []
    unsub = events.BUS.subscribe(got.append)
    return got, unsub


# --------------------------------------------------------------------------- #
# The level
# --------------------------------------------------------------------------- #
class TestLevel:
    def test_psi_at_40_is_busy_and_clears_under_25(self):
        assert C.observe(1000.0, snap=_psi(39.9))["level"] == "ok"
        r = C.observe(1005.0, snap=_psi(40.0))
        assert r["level"] == "busy" and r["since"] == 1005.0 and r["source"] == "psi"
        assert "waited for a CPU 40%" in r["why"]
        # Hysteresis: under 40 but over 25 stays busy, since unchanged.
        assert C.observe(1010.0, snap=_psi(30.0))["since"] == 1005.0
        assert C.observe(1015.0, snap=_psi(24.9))["level"] == "ok"

    def test_load_over_the_cores_for_60_s_is_busy(self):
        assert C.observe(1000.0, snap=_load(9.0))["level"] == "ok"  # over, 0 s
        assert C.observe(1059.0, snap=_load(9.0))["level"] == "ok"  # 59 s
        r = C.observe(1060.0, snap=_load(9.0))
        assert r["level"] == "busy" and r["source"] == "load"
        assert "9.0 jobs want a CPU on 8 cores" in r["why"]
        # Clears only at or under 0.8 per core.
        assert C.observe(1070.0, snap=_load(7.0))["level"] == "busy"
        assert C.observe(1080.0, snap=_load(6.4))["level"] == "ok"

    def test_a_short_spike_does_nothing(self):
        """A build burst: load over the cores for 50 s, then a dip, then
        over again — the 60 s count starts over at the dip."""
        assert C.observe(1000.0, snap=_load(12.0))["level"] == "ok"
        assert C.observe(1050.0, snap=_load(12.0))["level"] == "ok"
        assert C.observe(1055.0, snap=_load(6.0))["level"] == "ok"  # the dip
        assert C.observe(1100.0, snap=_load(12.0))["level"] == "ok"
        assert C.observe(1159.0, snap=_load(12.0))["level"] == "ok"
        assert C.observe(1160.0, snap=_load(12.0))["level"] == "busy"

    def test_with_psi_the_load_is_not_used(self):
        """Linux load counts tasks blocked on I/O (a find over WSL's 9p): PSI
        decides where it is reported."""
        snap = {"psi": {"some_avg60": 5.0}, "load": [40.0, 40.0, 40.0], "cores": 8}
        for t in (1000.0, 1100.0, 1300.0):
            assert C.observe(t, snap=snap)["level"] == "ok"

    def test_nothing_to_read_is_unknown_and_behaves_as_ok(self):
        """Native Windows: no PSI, no load average."""
        r = C.observe(1000.0, snap={"psi": None, "load": None, "cores": 8})
        assert r["level"] == "unknown"
        assert C.starts_wait(1000.0) == "" and C.busy_for(1000.0) == 0.0

    def test_under_pytest_the_real_machine_is_never_read(self, monkeypatch):
        monkeypatch.setattr(
            cpu_pressure,
            "snapshot",
            lambda **kw: pytest.fail("the real CPU was read"),
        )
        assert C.level(1000.0) == "unknown"

    def test_busy_and_its_end_are_announced_once_each(self):
        got, unsub = _bus()
        try:
            C.observe(1000.0, snap=_psi(50.0))
            C.observe(1010.0, snap=_psi(45.0))
            C.observe(1020.0, snap=_psi(10.0))
            C.observe(1030.0, snap=_psi(10.0))
        finally:
            unsub()
        seen = [(e["old"], e["new"]) for e in got if e["event"] == C.EVENT]
        assert seen == [("unknown", "busy"), ("busy", "ok")]

    def test_published_next_to_memory(self):
        from backend.web.core import placement_headroom as H

        C._force("busy", since=900.0)
        st = gate.status()
        assert st["cpu"]["level"] == "busy" and st["cpu"]["label"] == "Waits for CPU"
        assert H.headroom()["cpu"]["ladder"] == "busy"
        # A peer's report: kept when well-formed, unknown otherwise.
        assert H.normalize({"cpu": {"ladder": "busy"}})["cpu"]["ladder"] == "busy"
        assert H.normalize({"cpu": {"ladder": "hot"}})["cpu"]["ladder"] == "unknown"
        assert H.normalize({})["cpu"]["ladder"] == "unknown"


# --------------------------------------------------------------------------- #
# Step 1: automatic starts wait for CPU
# --------------------------------------------------------------------------- #
@pytest.fixture
def gate_world(monkeypatch):
    gate._reset_for_tests()
    monkeypatch.setattr(gate, "AUTO_DRAIN", False)
    for k in (
        "MINDFLOCK_AGENT_WARMUP_MB",
        "MINDFLOCK_MAX_LIVE_AGENTS",
        "MINDFLOCK_AUTO_LAUNCH_SPACING",
        "MINDFLOCK_AUTO_SPACING_FAST",
    ):
        monkeypatch.delenv(k, raising=False)
    gate.set_probe(lambda: [])
    monkeypatch.setattr(
        cpu_pressure,
        "snapshot",
        lambda fresh=False, proc_root=None: {"level": "ok", "psi": {"some_avg60": 30}},
    )

    def memory(level="ok", available=10 * GiB):
        snap = {
            "level": level,
            "available": available,
            "total": 20 * GiB,
            "available_pct": round(available * 100.0 / (20 * GiB), 1),
            "psi": None,
        }
        monkeypatch.setattr(memory_pressure, "snapshot", lambda fresh=False: dict(snap))
        monkeypatch.setattr(
            memory_pressure,
            "thresholds",
            lambda: {
                "low": (0.15, 2 * GiB, 20.0, 5.0),
                "critical": (0.07, 1 * GiB, 40.0, 15.0),
            },
        )

    memory("ok")
    yield SimpleNamespace(memory=memory)
    gate.set_probe(None)
    gate._reset_for_tests()


class TestStartsWait:
    def test_busy_with_memory_ok_holds_automatic_starts_for_cpu(self, gate_world):
        # One clock: gate_auto and status read the real one. (A fake 5000 here
        # and real time below read as 56 years of busy CPU, which no longer
        # holds a start: starts wait at most PAUSE_MAX per busy stretch.)
        import time

        now = time.time()
        C._force("busy", since=now - 60)
        v = gate.decide("auto", now=now)
        assert v["decision"] == "wait" and v["why"] == "cpu"
        assert v["reason"].startswith("Waits for CPU: the CPU has been busy for 60s")
        # The queued record a row shows carries the words.
        pub = gate.gate_auto("t1", lambda: None, kind="agent", creates=False)
        assert pub["why"] == "cpu" and pub["label"] == "Waits for CPU"
        assert gate.status()["why"] == "cpu"

    def test_a_person_starting_one_never_waits_for_cpu(self, gate_world):
        C._force("busy", since=0.0)
        assert gate.decide("person", now=5000.0)["decision"] == "go"
        assert gate.gate_auto("me", lambda: None, kind="agent", intent="person") is None

    def test_busy_for_less_than_30_s_holds_nothing(self, gate_world):
        C._force("busy", since=5000.0 - C.STARTS_WAIT_AFTER + 1)
        assert gate.decide("auto", now=5000.0)["why"] != "cpu"

    def test_unknown_cpu_holds_nothing(self, gate_world):
        C._force("unknown")
        assert gate.decide("auto", now=5000.0)["why"] != "cpu"

    def test_memory_wins_when_both_are_short(self, gate_world):
        gate_world.memory("low", available=int(2.5 * GiB))
        C._force("busy", since=0.0)
        v = gate.decide("auto", now=5000.0)
        assert v["decision"] == "wait" and v["why"] == "memory"

    def test_starts_stop_waiting_for_cpu_after_10_minutes(self, gate_world):
        C._force("busy", since=0.0)
        first = C.STARTS_WAIT_AFTER  # the first start the CPU holds
        assert gate.decide("auto", now=first)["why"] == "cpu"
        assert gate.decide("auto", now=first + C.PAUSE_MAX - 1)["why"] == "cpu"
        st = C.status(first + C.PAUSE_MAX - 1)["starts"]
        assert st["since"] == first and st["spent"] is False
        assert gate.decide("auto", now=first + C.PAUSE_MAX)["why"] != "cpu"
        assert C.status(first + C.PAUSE_MAX)["starts"]["spent"] is True
        # The same busy stretch never holds a start again.
        for t in range(int(C.PAUSE_MAX), 7200, 300):
            assert gate.decide("auto", now=first + t)["why"] != "cpu"
        # Once it has read not busy for NOT_BUSY_CLEAR, a new busy stretch
        # holds starts again.
        C._force("ok")
        assert gate.decide("auto", now=9000.0)["why"] != "cpu"
        assert gate.decide("auto", now=9000.0 + C.NOT_BUSY_CLEAR)["why"] != "cpu"
        b = 9010.0 + C.NOT_BUSY_CLEAR
        C._force("busy", since=b)
        assert gate.decide("auto", now=b + C.STARTS_WAIT_AFTER)["why"] == "cpu"

    def test_after_the_10_minutes_spacing_and_memory_still_hold(self, gate_world):
        C._force("busy", since=0.0)
        gate.decide("auto", now=100.0)
        end = 100.0 + C.PAUSE_MAX
        assert gate.decide("auto", now=end)["decision"] == "go"
        # The next start keeps its distance from the last one: a release does
        # not launch everything at once.
        gate._LAST_AUTO["at"] = end
        v = gate.decide("auto", now=end + 1)
        assert v["decision"] == "wait" and v["why"] == "spacing"
        # A start held for memory is not affected.
        gate_world.memory("low", available=int(2.5 * GiB))
        v = gate.decide("auto", now=end + 600)
        assert v["decision"] == "wait" and v["why"] == "memory"

    def test_the_10_minutes_count_across_a_restart(self, gate_world):
        C._force("busy", since=0.0)
        assert gate.decide("auto", now=100.0)["why"] == "cpu"
        tp._reset_for_tests()  # a new process reads turn_pause.json
        C._force("busy", since=400.0)  # still busy, counted anew by cpu_level
        assert gate.decide("auto", now=100.0 + C.PAUSE_MAX - 1)["why"] == "cpu"
        assert gate.decide("auto", now=100.0 + C.PAUSE_MAX)["why"] != "cpu"
        # Spent survives a restart while the CPU stays busy...
        tp._reset_for_tests()
        C._force("busy", since=2000.0)
        assert gate.decide("auto", now=2100.0)["why"] != "cpu"
        # ...and only not busy for NOT_BUSY_CLEAR ends it (third read of
        # #584: a first "ok" alone does not; see TestTheLimitAcrossARestart).
        tp._reset_for_tests()
        C._force("ok")
        gate.decide("auto", now=2200.0)
        gate.decide("auto", now=2200.0 + C.NOT_BUSY_CLEAR)
        b = 2300.0 + C.NOT_BUSY_CLEAR
        C._force("busy", since=b)
        assert gate.decide("auto", now=b + C.STARTS_WAIT_AFTER)["why"] == "cpu"

    def test_the_agent_facing_words(self):
        from backend.mcp import waiting

        assert waiting.QUEUED_STATUS["cpu"].startswith("queued: waiting for CPU")


# --------------------------------------------------------------------------- #
# Step 2 is skipped for CPU
# --------------------------------------------------------------------------- #
class TestNoSleepForCpu:
    def test_a_cpu_only_episode_never_puts_a_session_to_sleep(
        self, monkeypatch, tmp_path
    ):
        from backend.web.core import memory_shield as shield

        snap = {"level": "ok", "available": 10 * GiB, "total": 20 * GiB, "why": []}
        cands = [
            {"title": "idle1", "mb": 1200, "idle_s": 3000, "inst": object()},
            {"title": "idle2", "mb": 900, "idle_s": 2000, "inst": object()},
        ]
        monkeypatch.setattr(shield, "_candidates", lambda srv, now: (cands, {}))
        slept = []
        ep = ME.Episodes(
            store=str(tmp_path / "ep.json"),
            emit=lambda *a, **kw: None,
            here=lambda: "laptop",
        )
        C._force("busy", since=0.0)
        for t in range(0, 3600, 10):
            out = shield.tick(
                SimpleNamespace(),
                snap,
                1000.0 + t,
                sleeper=lambda inst, title, idle: slept.append(title),
                episodes=ep,
            )
            assert out["shed"] == []
        assert slept == []
        assert ep.open is not None and ME.causes_of(ep.open) == ["cpu"]
        assert ep.open["slept"] == []

    def test_the_sleep_sweep_keeps_its_everyday_wait_while_the_cpu_is_busy(
        self, monkeypatch
    ):
        from backend.web.core import sleep

        monkeypatch.setattr(sleep, "idle_minutes", lambda: 60)
        monkeypatch.setattr(sleep, "memory_sleep_minutes", lambda: 5)
        monkeypatch.setattr(memory_pressure, "level", lambda fresh=False: "ok")
        C._force("busy", since=0.0)
        assert sleep.threshold_seconds() == 3600.0  # not the low-memory 5 min
        assert sleep.threshold_seconds("low") == 300.0


# --------------------------------------------------------------------------- #
# Step 3: the session using the most CPU is proposed
# --------------------------------------------------------------------------- #
@pytest.fixture
def move_world(monkeypatch):
    from backend.web.core import placement as P

    rows = [
        {"title": "light", "activity": "idle", "path": "/r", "program": "claude"},
        {"title": "hot", "activity": "idle", "path": "/r", "program": "claude"},
        {"title": "warm", "activity": "idle", "path": "/r", "program": "claude"},
        {"title": "typing", "activity": "working", "path": "/r", "program": "claude"},
    ]
    monkeypatch.setattr(O, "_rows", lambda: [dict(r) for r in rows])
    monkeypatch.setattr(O, "_session_gone", lambda title: False)
    C.set_session_cpu_source(
        lambda: {"light": 0.1, "hot": 3.4, "warm": 1.2, "typing": 6.0}
    )
    target = {
        "advice": {
            "device": "mini",
            "label": "mac-mini",
            "here": False,
            "blocked": False,
            "reason": "Auto → mac-mini: 10 free cores",
        }
    }
    monkeypatch.setattr(P, "advise", lambda task: dict(target["advice"]))
    moved, emitted = [], []
    monkeypatch.setattr(
        Hd,
        "start_background",
        lambda t, d, **kw: moved.append((t, d, kw)) or {"state": "running"},
    )
    monkeypatch.setattr(events.BUS, "emit", lambda ev, **kw: emitted.append((ev, kw)))
    never = {}
    monkeypatch.setattr(Hd, "stays", lambda title: never.get(title, ""))
    ok = {"level": "ok"}
    yield SimpleNamespace(
        rows=rows, moved=moved, emitted=emitted, never=never, target=target, ok=ok
    )


class TestMove:
    def test_the_movable_session_using_the_most_cpu_is_proposed(self, move_world):
        C._force("busy", since=1000.0)
        made = O.tick(now=1000.0 + O.SUSTAIN, snap=move_world.ok)
        assert [m["title"] for m in made] == ["hot"]  # "typing" is mid-turn
        assert made[0]["mode"] == "ask" and move_world.moved == []
        assert made[0]["reason"].startswith(O.CPU_CAUSE)
        assert O.cpu_status()["step"] == 3

    def test_never_move_rules_still_apply(self, move_world):
        move_world.never["hot"] = "serves :5173"
        C._force("busy", since=1000.0)
        made = O.tick(now=1000.0 + O.SUSTAIN, snap=move_world.ok)
        assert [m["title"] for m in made] == ["warm"]

    def test_busy_for_less_than_three_minutes_proposes_nothing(self, move_world):
        C._force("busy", since=1000.0)
        for t in (0.0, 60.0, O.SUSTAIN - 1):
            assert O.tick(now=1000.0 + t, snap=move_world.ok) == []
        assert O.proposals() == []

    def test_one_device_only_proposes_nothing(self, move_world):
        """No device of yours takes sessions: placement keeps it here."""
        move_world.target["advice"] = {
            "device": "",
            "here": True,
            "blocked": False,
            "reason": "Auto → this device: no other device takes sessions",
        }
        C._force("busy", since=0.0)
        for t in (O.SUSTAIN, O.SUSTAIN * 2, O.SUSTAIN * 10):
            assert O.tick(now=t, snap=move_world.ok) == []
        assert O.proposals() == [] and move_world.moved == []

    def test_on_moves_one_at_a_time(self, move_world, monkeypatch):
        from backend.web.core import placement_store as S

        monkeypatch.setattr(S, "load", lambda: {"auto_move": "on"})
        C._force("busy", since=1000.0)
        made = O.tick(now=1000.0 + O.SUSTAIN, snap=move_world.ok)
        assert made[0]["mode"] == "on" and move_world.moved[0][:2] == ("hot", "mini")
        assert move_world.moved[0][2]["auto"] is True
        # Paced: nothing else moves within 5 min.
        assert O.tick(now=1000.0 + O.SUSTAIN + 60, snap=move_world.ok) == []

    def test_memory_goes_first_in_one_look(self, move_world):
        snap = {"level": "critical", "available": GiB, "total": 20 * GiB, "why": []}
        C._force("busy", since=0.0)
        made = O.tick(now=O.SUSTAIN + 1, snap=snap, sleepable_mb=lambda: 0)
        assert made and made[0]["reason"].startswith("this computer is short on memory")

    def test_the_ranking_falls_back_to_fair_shares_rate(self, move_world, monkeypatch):
        C.set_session_cpu_source(lambda: {})
        monkeypatch.setattr(O, "_fair_share_handles_cpu", lambda: True)
        from backend.web.core import placement_headroom as H

        heavy = [{"title": "warm", "cores": 2.5, "background": True, "turn_idle": True}]
        monkeypatch.setattr(H, "headroom", lambda: {"heavy": heavy})
        C._force("busy", since=1000.0)
        made = O.tick(now=1000.0 + O.SUSTAIN, snap=move_world.ok)
        assert [m["title"] for m in made] == ["warm"]


# --------------------------------------------------------------------------- #
# Step 4: new turns pause for CPU
# --------------------------------------------------------------------------- #
class TestPause:
    @pytest.fixture(autouse=True)
    def _ours(self):
        """MindFlock's own sessions make the load here (3 of 8 cores):
        pausing their turns can ease it (see TestOutsideLoad for the rest)."""
        C.set_session_cpu_source(lambda: {"w1": 3.0})

    def test_busy_for_5_min_pauses_new_turns_with_cpu_words(self):
        got, unsub = _bus()
        try:
            C._force("busy", since=1000.0)
            assert tp.observe(1000.0 + C.PAUSE_AFTER - 1) is False
            assert tp.observe(1000.0 + C.PAUSE_AFTER) is True
            now = 1000.0 + C.PAUSE_AFTER
            assert tp.hold("s1", "queue", now) is True
            w = tp.waiting("s1", now)
            assert w["why"] == "cpu" and w["label"] == "Waits for CPU"
            st = tp.status(now)
            assert st["cause"] == "cpu" and st["label"] == "Waits for CPU"
        finally:
            unsub()
        paused = [e for e in got if e["event"] == tp.EVENT_PAUSED]
        assert paused and paused[0]["data"]["reason"] == "cpu"

    def test_counted_from_step_3s_last_move(self, monkeypatch):
        monkeypatch.setitem(O._STATE, "last_move", 1000.0 + C.PAUSE_AFTER - 30)
        C._force("busy", since=1000.0)
        assert tp.observe(1000.0 + C.PAUSE_AFTER) is False
        assert tp.observe(1000.0 + C.PAUSE_AFTER - 30 + tp.PAUSE_AFTER) is True

    def test_a_short_spike_pauses_nothing(self):
        C._force("busy", since=1000.0)
        assert tp.observe(1100.0) is False
        C._force("ok")
        assert tp.observe(1150.0) is False
        C._force("busy", since=1200.0)
        assert tp.observe(1000.0 + C.PAUSE_AFTER + 1) is False  # counted anew
        assert tp.hold("s1", "queue", 1000.0 + C.PAUSE_AFTER + 1) is False

    def test_unknown_never_pauses(self):
        C._force("unknown")
        for t in range(0, 7200, 300):
            assert tp.observe(1000.0 + t) is False

    def test_a_persons_queued_send_never_waits(self, monkeypatch):
        from backend.web.core import prompt_queue as pq
        from backend.web.core import queue_driver as qd

        import time

        now = time.time()  # the row's words read the real clock
        C._force("busy", since=now - C.PAUSE_AFTER - 1)
        assert tp.observe(now) is True
        monkeypatch.setattr(pq, "peek_next", lambda title: {"person": True})
        assert qd._memory_waits("s1", now) is False
        monkeypatch.setattr(pq, "peek_next", lambda title: {"text": "auto"})
        monkeypatch.setattr(qd, "_announce_waiting", lambda *a: None)
        assert qd._memory_waits("s1", now) is True
        assert qd.gate_full_reason("s1") == "Waits for CPU"
        assert qd.wait_why("s1") == "cpu"
        qd._MEM_HOLD.clear()

    def test_easing_releases_by_itself_once(self):
        got, unsub = _bus()
        try:
            C._force("busy", since=0.0)
            assert tp.observe(C.PAUSE_AFTER + 1) is True
            tp.hold("s1", "queue", C.PAUSE_AFTER + 1)
            C._force("ok")
            assert tp.observe(C.PAUSE_AFTER + 10) is False
            assert tp.observe(C.PAUSE_AFTER + 20) is False
        finally:
            unsub()
        resumed = [e for e in got if e["event"] == tp.EVENT_RESUMED]
        assert len(resumed) == 1
        assert resumed[0]["data"]["reason"] == "cpu"
        assert resumed[0]["data"]["titles"] == ["s1"]
        assert tp.waiting("s1", C.PAUSE_AFTER + 20) is None

    def test_both_causes_memory_wins_then_the_cpu_holds_alone(self):
        C._force("busy", since=0.0)
        tp._force_level("critical")
        tp.observe(1000.0)
        assert tp.observe(1000.0 + tp.PAUSE_AFTER) is True
        assert tp.status()["causes"] == ["memory", "cpu"]
        assert tp.status()["cause"] == "memory"
        tp.hold("s1", "queue", 1000.0 + tp.PAUSE_AFTER)
        assert tp.waiting("s1", 1000.0 + tp.PAUSE_AFTER)["label"] == "Waits for memory"
        # Memory eases; the CPU still holds the pause on its own rule.
        tp._force_level("ok")
        assert tp.observe(1000.0 + tp.PAUSE_AFTER + 5) is True
        assert tp.status()["cause"] == "cpu"
        assert tp.waiting("s1", 1000.0 + tp.PAUSE_AFTER + 5)["why"] == "cpu"
        C._force("ok")
        assert tp.observe(1000.0 + tp.PAUSE_AFTER + 10) is False

    def test_memory_easing_does_not_hand_a_young_busy_cpu_the_pause(self):
        tp._force_level("critical")
        tp.observe(1000.0)
        assert tp.observe(1000.0 + tp.PAUSE_AFTER) is True
        C._force("busy", since=1000.0 + tp.PAUSE_AFTER - 10)  # busy for 10 s
        tp._force_level("low")
        assert tp.observe(1000.0 + tp.PAUSE_AFTER + 1) is False

    def test_a_restart_keeps_a_cpu_pause_while_still_busy(self):
        C._force("busy", since=0.0)
        assert tp.observe(C.PAUSE_AFTER + 1) is True
        tp._reset_for_tests()  # a new process reads turn_pause.json
        # Busy again at once, a fresh count (within the pause's 10 min).
        C._force("busy", since=C.PAUSE_AFTER + 60)
        assert tp.observe(C.PAUSE_AFTER + 61) is True
        assert tp.status()["cause"] == "cpu"
        tp._reset_for_tests()
        C._force("ok")
        assert tp.observe(C.PAUSE_AFTER + 120) is False


# --------------------------------------------------------------------------- #
# The episode carries its cause
# --------------------------------------------------------------------------- #
def _episodes(tmp_path):
    sent = []
    ep = ME.Episodes(
        store=str(tmp_path / "episodes.json"),
        emit=lambda ev, **kw: sent.append((ev, kw)),
        here=lambda: "studio-laptop",
    )
    return ep, sent


def _env(event, data, ts, session=""):
    return {"event": event, "data": data, "ts": ts, "session": session}


class TestEpisode:
    def test_a_cpu_episode_says_cpu_singular(self, tmp_path):
        ep, sent = _episodes(tmp_path)
        ep.observe("busy", 1000.0, cause="cpu")
        ep.on_event(
            _env(
                "system.memory_changed",
                {
                    "cause": "launch_gate",
                    "gate": {"queued": [{"title": "n1", "why": "cpu"}]},
                },
                1010.0,
            )
        )
        ep.on_event(
            _env("system.turns_paused", {"reason": "cpu", "titles": ["s1"]}, 1020.0)
        )
        assert ep.status()["sentence"] == (
            "CPU is busy: kept 1 new start waiting and paused new turns in 1 "
            "session so far."
        )
        ep.observe("ok", 1030.0)  # memory reads fine: the CPU still holds it
        ep.observe("ok", 1200.0)
        assert ep.open is not None and sent == []
        ep.observe("ok", 1300.0, cause="cpu")
        ep.observe("ok", 1300.0 + 59, cause="cpu")
        assert sent == []
        done = ep.observe("ok", 1300.0 + 60, cause="cpu")
        assert done is not None
        ((ev, kw),) = sent  # once
        assert ev == ME.EVENT
        assert kw["data"]["cause"] == "cpu" and kw["data"]["causes"] == ["cpu"]
        assert kw["data"]["peak"] == "busy"
        assert kw["data"]["detail"] == (
            "CPU was busy: kept 1 new start waiting and paused new turns in 1 session"
        )
        ep.observe("ok", 2000.0, cause="cpu")
        assert len(sent) == 1

    def test_plural_and_unknown_counts_as_fine(self, tmp_path):
        ep, sent = _episodes(tmp_path)
        ep.observe("busy", 1000.0, cause="cpu")
        for t in ("a", "b"):
            ep.on_event(
                _env("system.turns_paused", {"reason": "cpu", "titles": [t]}, 1010.0)
            )
        ep.observe("unknown", 1100.0, cause="cpu")
        ep.observe("unknown", 1160.0, cause="cpu")
        assert (
            sent[0][1]["data"]["detail"]
            == "CPU was busy: paused new turns in 2 sessions"
        )

    def test_eased_by_itself(self, tmp_path):
        ep, sent = _episodes(tmp_path)
        ep.observe("busy", 1000.0, cause="cpu")
        ep.observe("ok", 1100.0, cause="cpu")
        ep.observe("ok", 1160.0, cause="cpu")
        data = sent[0][1]["data"]
        assert data["detail"] == "CPU was busy and eased by itself"
        assert data["bell"] is False

    def test_both_causes_one_episode_memory_first(self, tmp_path):
        ep, sent = _episodes(tmp_path)
        ep.observe("low", 1000.0)
        ep.observe("busy", 1005.0, cause="cpu")
        ep.on_event(
            _env(
                "system.sessions_slept",
                {"reason": "memory", "titles": ["i1", "i2"]},
                1010.0,
            )
        )
        ep.on_event(
            _env("system.turns_paused", {"reason": "cpu", "titles": ["w1"]}, 1020.0)
        )
        assert ep.status()["open"]["cause"] == "memory"
        ep.observe("ok", 1100.0)
        ep.observe("ok", 1200.0)
        assert sent == []  # the CPU is still busy
        ep.observe("ok", 1300.0, cause="cpu")
        ep.observe("ok", 1360.0, cause="cpu")
        data = sent[0][1]["data"]
        assert data["cause"] == "memory" and data["causes"] == ["memory", "cpu"]
        assert data["detail"] == (
            "Memory was tight and CPU was busy: put 2 idle sessions to sleep and "
            "paused new turns in 1 session"
        )

    def test_both_eased_by_themselves(self, tmp_path):
        ep, sent = _episodes(tmp_path)
        ep.observe("busy", 1000.0, cause="cpu")
        ep.observe("critical", 1001.0)
        ep.observe("ok", 1100.0)
        ep.observe("ok", 1100.0, cause="cpu")
        ep.observe("ok", 1160.0, cause="cpu")
        data = sent[0][1]["data"]
        assert data["peak"] == "critical"
        assert data["detail"] == (
            "Memory was tight and CPU was busy, and both eased by themselves"
        )

    def test_a_move_for_cpu_says_so_in_its_pane_line(self, tmp_path):
        ep, sent = _episodes(tmp_path)
        ep.observe("busy", 1000.0, cause="cpu")
        reason = O.CPU_CAUSE + "; Auto → mac-mini: 10 free cores"
        ep.on_event(
            _env(
                "placement.moved",
                {
                    "title": "hot",
                    "device": "mini",
                    "label": "mac-mini",
                    "id": "m1",
                    "auto": True,
                    "reason": reason,
                    "branch": "feat/x",
                },
                1010.0,
                "hot",
            )
        )
        ep.observe("ok", 1100.0, cause="cpu")
        ep.observe("ok", 1160.0, cause="cpu")
        data = sent[0][1]["data"]
        assert data["detail"] == "CPU was busy: moved hot to mac-mini"
        assert data["lines"]["hot"] == (
            "Moved to mac-mini to ease the CPU on studio-laptop, with feat/x."
        )

    def test_the_card_and_the_closing_cover_cpu_proposals(self, tmp_path, monkeypatch):
        ep, sent = _episodes(tmp_path)
        ep.observe("busy", 1000.0, cause="cpu")
        prop = {
            "id": "p1",
            "title": "hot",
            "device": "mini",
            "label": "mac-mini",
            "reason": O.CPU_CAUSE + "; Auto → mac-mini",
            "at": 1010.0,
        }
        ep.on_event(_env("placement.move_proposed", dict(prop), 1010.0, "hot"))
        cards = ep.cards([prop], "ask", now=1020.0)
        assert (
            cards and cards[0]["headline"] == "CPU is busy. hot can move to mac-mini."
        )
        assert O._for_shortage(prop["reason"])
        dropped = []
        monkeypatch.setattr(O, "episode_closed", lambda ids, ended: dropped.append(ids))
        ep.observe("ok", 1100.0, cause="cpu")
        ep.observe("ok", 1160.0, cause="cpu")
        assert dropped == [["p1"]]

    def test_an_old_file_reads_as_memory(self, tmp_path):
        import json

        p = tmp_path / "episodes.json"
        p.write_text(
            json.dumps(
                {"open": {"id": "e1", "started": 1.0, "slept": ["a"]}, "closed": []}
            ),
            encoding="utf-8",
        )
        ep, sent = _episodes(tmp_path)
        ep.observe("ok", 100.0)
        ep.observe("ok", 160.0)
        assert (
            sent[0][1]["data"]["detail"]
            == "Memory was tight: put 1 idle session to sleep"
        )


def test_routes_and_autopilot_say_cpu_while_the_cpu_holds_them():
    from backend.web.core import autopilot_driver as ap
    from backend.web.core import flight_driver as fd

    assert fd._pause_note("cpu").startswith("Waits for CPU:")
    assert fd._pause_note("memory") == fd.MEMORY_PAUSE_NOTE
    assert ap._pause_wait("cpu").startswith("Waits for CPU:")
    assert ap._pause_wait("memory") == ap._MEMORY_WAIT


# --------------------------------------------------------------------------- #
# Review fixes (SECOND-READ-LANE2 findings 2 and 11): the CPU ladder never
# acts on load MindFlock did not make and cannot ease. The situation: the
# owner's laptop runs a full-core build in its own terminal, CPU pressure
# well over 40 % for many minutes, while MindFlock's sessions sit between
# turns.
# --------------------------------------------------------------------------- #
class TestOnlyMindFlocksLoadMoves:
    def test_a_session_using_almost_no_cpu_is_never_proposed(self, move_world):
        """MindFlock is busy ("typing" works mid-turn, 6 cores), but every
        session between turns uses under half a core: nothing to move."""
        C.set_session_cpu_source(lambda: {"typing": 6.0, "light": 0.1, "hot": 0.3})
        C._force("busy", since=0.0)
        for t in range(int(O.SUSTAIN), 3600, 300):
            assert O.tick(now=float(t), snap=move_world.ok) == []
        assert O.proposals() == [] and move_world.moved == []

    def test_an_unmeasured_session_is_never_proposed(self, move_world):
        C.set_session_cpu_source(lambda: {"typing": 6.0})  # the rest unmeasured
        C._force("busy", since=0.0)
        for t in range(int(O.SUSTAIN), 3600, 300):
            assert O.tick(now=float(t), snap=move_world.ok) == []
        assert O.proposals() == []
        assert O._cpu_candidates([]) == []

    def test_a_session_at_half_a_core_is_a_candidate(self, move_world):
        C.set_session_cpu_source(lambda: {"typing": 6.0, "warm": 0.5, "light": 0.49})
        C._force("busy", since=0.0)
        made = O.tick(now=O.SUSTAIN, snap=move_world.ok)
        assert [m["title"] for m in made] == ["warm"]

    def test_load_from_outside_mindflock_proposes_nothing(self, move_world):
        """A person's build fills 16 cores; MindFlock's sessions use 2.5 of
        them (under a quarter): moving one would not ease it. Every 5 min
        for an hour: no card, no move, and one log line, not one per look."""
        from backend import log as L

        lines = []
        monkey = SimpleNamespace(Printf=lambda fmt, *a: lines.append(fmt % a))
        old = L.InfoLog
        L.InfoLog = monkey
        try:
            C.set_session_cpu_source(lambda: {"hot": 1.5, "warm": 1.0})
            C._force("busy", since=0.0, cores=16, util=100)
            for t in range(int(O.SUSTAIN), 3600, 300):
                assert O.tick(now=float(t), snap=move_world.ok) == []
        finally:
            L.InfoLog = old
        assert O.proposals() == [] and move_world.moved == []
        assert O.cpu_status()["kind"] == "outside"
        said = [x for x in lines if "not MindFlock's to ease" in x]
        assert len(said) == 1 and "2.5 of 16.0 cores in use" in said[0]

    def test_the_same_sessions_move_when_they_are_most_of_the_load(self, move_world):
        """The same 2.5 cores on a machine using 20 % of 16 (3.2 cores):
        MindFlock's sessions are most of it, so step 3 proposes."""
        C.set_session_cpu_source(lambda: {"hot": 1.5, "warm": 1.0})
        C._force("busy", since=0.0, cores=16, util=20)
        made = O.tick(now=O.SUSTAIN, snap=move_world.ok)
        assert [m["title"] for m in made] == ["hot"]
        got = C.ours(O.SUSTAIN)
        assert got["meaningful"] and got["share"] == 0.78 and got["in_use"] == 3.2

    def test_under_one_core_in_all_is_never_meaningful(self):
        C.set_session_cpu_source(lambda: {"a": 0.6, "b": 0.3})
        C._force("busy", since=0.0, cores=2, util=100)  # 45 % of 2 cores
        got = C.ours(10.0)
        assert got["share"] == 0.45 and got["meaningful"] is False

    def test_nothing_measured_is_never_meaningful(self):
        C._force("busy", since=0.0)
        got = C.ours(10.0)
        assert got["measured"] == 0 and got["meaningful"] is False

    def test_no_second_proposal_after_you_said_no(self, move_world):
        C._force("busy", since=0.0)
        made = O.tick(now=O.SUSTAIN, snap=move_world.ok)
        assert [m["title"] for m in made] == ["hot"]
        assert O.dismiss(made[0]["id"]) is True
        # Neither "warm" next, nor "hot" again once its 30 min cooldown ends.
        for t in (30.0, 300.0, O.COOLDOWN + 60, O.COOLDOWN * 2):
            assert O.tick(now=O.SUSTAIN + t, snap=move_world.ok) == []
        assert O.proposals() == []
        assert O.cpu_status()["kind"] == "declined"
        # A new busy stretch (no episode open to span it) may propose again.
        C._force("ok")
        O.tick(now=O.COOLDOWN * 3, snap=move_world.ok)
        C._force("busy", since=O.COOLDOWN * 3 + 10)
        made = O.tick(now=O.COOLDOWN * 3 + 10 + O.SUSTAIN, snap=move_world.ok)
        # (consider() keeps each session's cooldown on the real clock, so
        # "hot" is still inside its own; the next one is proposed.)
        assert [m["title"] for m in made] == ["warm"]

    def test_said_no_holds_for_the_whole_episode(
        self, move_world, monkeypatch, tmp_path
    ):
        """A CPU that flaps ok → busy inside one episode (it eases only after
        a minute of ok) gets no new proposal."""
        ep, _sent = _episodes(tmp_path)
        monkeypatch.setattr(ME, "EPISODES", ep)
        ep.observe("busy", 0.0, cause="cpu")
        C._force("busy", since=0.0)
        made = O.tick(now=O.SUSTAIN, snap=move_world.ok)
        assert O.dismiss(made[0]["id"]) is True
        ep.observe("ok", O.SUSTAIN + 10, cause="cpu")
        C._force("busy", since=O.SUSTAIN + 30)  # back within the minute
        ep.observe("busy", O.SUSTAIN + 30, cause="cpu")
        assert O.tick(now=O.SUSTAIN * 2 + 60, snap=move_world.ok) == []
        assert O.proposals() == []

    def test_a_memory_dismissal_does_not_block_cpu(self, move_world):
        C._force("busy", since=0.0)
        O._PROPOSALS["m1"] = {
            "id": "m1",
            "title": "light",
            "device": "mini",
            "label": "mac-mini",
            "reason": "this computer is short on memory; Auto → mac-mini",
            "at": 10.0,
        }
        assert O.dismiss("m1")  # a no to a memory proposal
        made = O.tick(now=O.SUSTAIN, snap=move_world.ok)
        assert [m["title"] for m in made] == ["hot"]


class TestOutsideLoadNeverPauses:
    def test_load_from_outside_mindflock_never_pauses_turns(self):
        """A person's build on 16 cores, MindFlock's sessions at 1.5: an hour
        busy pauses nothing and says nothing."""
        got, unsub = _bus()
        try:
            C.set_session_cpu_source(lambda: {"w1": 1.5})
            C._force("busy", since=0.0, cores=16, util=100)
            for t in range(int(C.PAUSE_AFTER), 3600, 30):
                assert tp.observe(float(t)) is False
                assert tp.hold("s1", "queue", float(t)) is False
        finally:
            unsub()
        assert [e for e in got if e["event"].startswith("system.turns_")] == []

    def test_unmeasured_never_pauses(self):
        C._force("busy", since=0.0)
        for t in range(int(C.PAUSE_AFTER), 3600, 60):
            assert tp.observe(float(t)) is False

    def test_mindflocks_own_load_pauses_once_it_measures(self):
        """The share is read at each look: outside load first, then
        MindFlock's sessions take most of it."""
        use = {"w1": 1.0}
        C.set_session_cpu_source(lambda: dict(use))
        C._force("busy", since=0.0, cores=16, util=100)
        assert tp.observe(C.PAUSE_AFTER + 1) is False
        use.update(w1=6.0, w2=2.0)
        assert tp.observe(C.PAUSE_AFTER + C.SAMPLE_EVERY + 1) is True
        assert tp.status()["cause"] == "cpu"


class TestCpuPauseMaximum:
    @pytest.fixture(autouse=True)
    def _ours(self):
        C.set_session_cpu_source(lambda: {"w1": 3.0})

    def test_a_cpu_pause_lasts_at_most_10_minutes(self):
        got, unsub = _bus()
        start = C.PAUSE_AFTER
        try:
            C._force("busy", since=0.0)
            assert tp.observe(start) is True
            tp.hold("s1", "queue", start)
            assert tp.observe(start + C.PAUSE_MAX - 1) is True
            assert tp.observe(start + C.PAUSE_MAX) is False
            assert tp.hold("s1", "queue", start + C.PAUSE_MAX) is False
            # The same busy stretch never pauses again.
            for t in range(int(C.PAUSE_MAX), 7200, 60):
                assert tp.observe(start + t) is False
        finally:
            unsub()
        resumed = [e for e in got if e["event"] == tp.EVENT_RESUMED]
        assert len(resumed) == 1 and resumed[0]["data"]["reason"] == "cpu"
        assert resumed[0]["data"]["titles"] == ["s1"]
        # Once it has read not busy for NOT_BUSY_CLEAR, a new busy stretch
        # may pause again.
        C._force("ok")
        assert tp.observe(9000.0) is False
        assert tp.observe(9000.0 + C.NOT_BUSY_CLEAR) is False
        b = 9010.0 + C.NOT_BUSY_CLEAR
        C._force("busy", since=b)
        assert tp.observe(b + C.PAUSE_AFTER - 1) is False
        assert tp.observe(b + C.PAUSE_AFTER) is True

    def test_the_maximum_counts_across_a_restart(self):
        C._force("busy", since=0.0)
        assert tp.observe(C.PAUSE_AFTER) is True
        tp._reset_for_tests()  # a new process reads turn_pause.json
        C._force("busy", since=5000.0)  # still busy, counted anew
        assert tp.observe(C.PAUSE_AFTER + 60) is True  # restored at once
        assert tp.observe(C.PAUSE_AFTER + C.PAUSE_MAX) is False

    def test_the_cpu_maximum_never_ends_a_memory_pause(self):
        C._force("busy", since=0.0)
        tp._force_level("critical")
        tp.observe(1000.0)
        assert tp.observe(1000.0 + tp.PAUSE_AFTER) is True
        assert tp.status()["causes"] == ["memory", "cpu"]
        end = 1000.0 + tp.PAUSE_AFTER + C.PAUSE_MAX
        assert tp.observe(end) is True
        assert tp.status()["causes"] == ["memory"]
        assert tp.status()["cause"] == "memory"

    def test_a_persons_send_is_never_held_by_a_cpu_pause(self, monkeypatch):
        from backend.web.core import prompt_queue as pq
        from backend.web.core import queue_driver as qd

        import time

        now = time.time()
        C._force("busy", since=now - C.PAUSE_AFTER - 1)
        assert tp.observe(now) is True
        monkeypatch.setattr(pq, "peek_next", lambda title: {"person": True})
        assert qd._memory_waits("s1", now) is False


class TestMemoryProposalGoesWhenMemoryEases:
    def _two_proposals(self, ep):
        mem = {
            "id": "pm",
            "title": "big",
            "device": "mini",
            "label": "mac-mini",
            "reason": "this computer is short on memory; Auto → mac-mini",
            "at": 1010.0,
        }
        cpu = {
            "id": "pc",
            "title": "hot",
            "device": "mini",
            "label": "mac-mini",
            # The target's words may name memory: still the CPU's.
            "reason": O.CPU_CAUSE + "; Auto → mac-mini: more memory free",
            "at": 1020.0,
        }
        ep.on_event(_env("placement.move_proposed", dict(mem), 1010.0, "big"))
        ep.on_event(_env("placement.move_proposed", dict(cpu), 1020.0, "hot"))
        return mem, cpu

    def test_memory_eases_while_the_cpu_stays_busy(self, tmp_path, monkeypatch):
        ep, sent = _episodes(tmp_path)
        ep.observe("low", 1000.0)
        ep.observe("busy", 1000.0, cause="cpu")
        self._two_proposals(ep)
        assert ep.open["proposed"]["hot"]["cause"] == "cpu"
        eased, closed = [], []
        monkeypatch.setattr(O, "memory_eased", lambda ids, t: eased.append(ids))
        monkeypatch.setattr(O, "episode_closed", lambda ids, t: closed.append(ids))
        # A flap: ok for 30 s, then low again, keeps the card.
        ep.observe("ok", 1100.0)
        ep.observe("busy", 1100.0, cause="cpu")
        ep.observe("low", 1130.0)
        ep.observe("ok", 1140.0)
        ep.observe("ok", 1180.0)
        assert eased == []
        # A full minute of ok: the memory proposal goes, the CPU's stays.
        ep.observe("ok", 1200.0)
        assert eased == [["pm"]]
        assert list(ep.open["proposed"]) == ["hot"]
        ep.observe("ok", 1300.0)
        assert eased == [["pm"]]  # once
        assert closed == [] and ep.open is not None and sent == []

    def test_only_memorys_proposals_are_dropped(self):
        O._PROPOSALS.update(
            {
                "pm": {
                    "id": "pm",
                    "title": "big",
                    "device": "mini",
                    "reason": "this computer is short on memory; Auto → mini",
                    "at": 10.0,
                },
                "pc": {
                    "id": "pc",
                    "title": "hot",
                    "device": "mini",
                    "reason": O.CPU_CAUSE + "; Auto → mini: more memory free",
                    "at": 20.0,
                },
            }
        )
        assert O.memory_eased([], 100.0) == 1
        assert list(O._PROPOSALS) == ["pc"]


def test_the_documented_numbers_are_the_code_s():
    """docs/placement.md "CPU: the same ladder" and "Pause new turns" say
    the same thresholds and hysteresis the code uses."""
    from pathlib import Path

    doc = (Path(__file__).resolve().parents[2] / "docs" / "placement.md").read_text(
        encoding="utf-8"
    )
    assert (C.PSI_BUSY, C.PSI_CLEAR) == (40.0, 25.0)
    assert "`some avg60` ≥ 40 %" in doc and "`some avg60` < 25 %" in doc
    assert (C.LOAD_BUSY_PER_CORE, C.LOAD_CLEAR_PER_CORE, C.LOAD_SUSTAIN) == (
        1.0,
        0.8,
        60.0,
    )
    assert "above the core count without a break for 60 s" in doc
    assert "at or under 0.8 × the cores" in doc
    assert (C.STARTS_WAIT_AFTER, O.SUSTAIN, C.PAUSE_AFTER, C.PAUSE_MAX) == (
        30.0,
        180.0,
        300.0,
        600.0,
    )
    assert tp.PAUSE_AFTER == 120.0
    assert "busy for 30 s" in doc and "busy for 3 min" in doc
    assert "busy for 5 min, 2 min after step 3" in doc
    assert "A CPU pause lasts at most\n  10 minutes" in doc
    assert C.CANDIDATE_MIN_CORES == 0.5 and "half a core or more" in doc
    assert (C.OURS_MIN_CORES, C.OURS_MIN_SHARE) == (1.0, 0.25)
    assert "at least 1 core and at least a quarter" in doc


# --------------------------------------------------------------------------- #
# Third read of #584, finding 10: the 10-minute limit survives a restart.
# An "unknown" reading changes nothing; only not busy for NOT_BUSY_CLEAR
# without a break ends a stretch (a machine that measures the load reads
# "ok" for its first minute after a restart however busy it is).
# --------------------------------------------------------------------------- #
FIRST_READINGS = ["unknown", "ok_then_busy", "busy", "load_machine"]


def _restart_and_first_readings(first, t, monkeypatch, ask):
    """A new process (turn_pause reads its file; cpu_level counts busy
    anew), its first readings, then busy again → when busy began again."""
    tp._reset_for_tests()
    if first == "unknown":
        C._force("unknown")
        ask(t)
        ask(t + 30)
        t += 60
    elif first == "ok_then_busy":
        C._force("ok")
        ask(t)
        ask(t + 30)
        t += 60
    elif first == "load_machine":
        # No forced level: cpu_level's own rule on a load-average machine,
        # 16 jobs on 8 cores, which reads "ok" for its first LOAD_SUSTAIN s.
        C._force(None)
        C._reset_for_tests()
        C.set_session_cpu_source(lambda: {"w1": 3.0})
        monkeypatch.setattr(C, "_snapshot", lambda: {"load": [16.0], "cores": 8})
        for k in range(0, int(C.LOAD_SUSTAIN), 10):
            ask(t + k)
        assert C.read(t + C.LOAD_SUSTAIN - 10)["level"] == "ok"
        t += C.LOAD_SUSTAIN
        ask(t)
        assert C.read(t)["level"] == "busy"
        return t
    C._force("busy", since=t)  # busy, counted anew by cpu_level
    return t


class TestTheLimitAcrossARestart:
    @pytest.fixture(autouse=True)
    def _ours(self):
        C.set_session_cpu_source(lambda: {"w1": 3.0})

    @pytest.mark.parametrize("first", FIRST_READINGS)
    def test_a_spent_starts_stretch_stays_spent(self, gate_world, first, monkeypatch):
        C._force("busy", since=0.0)
        hold = C.STARTS_WAIT_AFTER
        assert gate.decide("auto", now=hold)["why"] == "cpu"
        assert gate.decide("auto", now=hold + C.PAUSE_MAX)["why"] != "cpu"
        assert tp.starts_status()["spent"] is True
        t = _restart_and_first_readings(
            first, 2000.0, monkeypatch, lambda n: gate.decide("auto", now=n)
        )
        for k in range(0, 1800, 30):
            assert gate.decide("auto", now=t + k)["why"] != "cpu", k
        assert tp.starts_status()["spent"] is True

    @pytest.mark.parametrize("first", FIRST_READINGS)
    def test_the_starts_clock_keeps_counting(self, gate_world, first, monkeypatch):
        C._force("busy", since=0.0)
        hold = C.STARTS_WAIT_AFTER  # the first start it held: the clock's start
        assert gate.decide("auto", now=hold)["why"] == "cpu"
        t = _restart_and_first_readings(
            first, 300.0, monkeypatch, lambda n: gate.decide("auto", now=n)
        )
        assert gate.decide("auto", now=t + C.STARTS_WAIT_AFTER)["why"] == "cpu"
        # Ends 10 minutes after the first hold, not after a new one.
        assert gate.decide("auto", now=hold + C.PAUSE_MAX)["why"] != "cpu"
        assert tp.starts_status()["spent"] is True

    @pytest.mark.parametrize("first", FIRST_READINGS)
    def test_a_spent_cpu_pause_stays_spent(self, first, monkeypatch):
        C._force("busy", since=0.0)
        start = C.PAUSE_AFTER
        assert tp.observe(start) is True
        assert tp.observe(start + C.PAUSE_MAX) is False  # spent
        t = _restart_and_first_readings(first, 5000.0, monkeypatch, tp.observe)
        if first != "load_machine":
            # Long enough busy for the pause's own rule to want it again.
            C._force("busy", since=t - C.PAUSE_AFTER - 1)
        for k in range(0, 1800, 30):
            assert tp.observe(t + C.PAUSE_AFTER + k) is False, k

    @pytest.mark.parametrize("first", ["unknown", "ok_then_busy"])
    def test_the_cpu_pause_clock_keeps_counting(self, first, monkeypatch):
        C._force("busy", since=0.0)
        start = C.PAUSE_AFTER
        assert tp.observe(start) is True
        t = _restart_and_first_readings(first, start + 60, monkeypatch, tp.observe)
        # That first reading ended the pause (it is not busy); busy again,
        # the pause is back and ends 10 minutes after it first began.
        C._force("busy", since=t - C.PAUSE_AFTER - 1)
        assert tp.observe(t) is True
        assert tp.observe(start + C.PAUSE_MAX - 1) is True
        assert tp.observe(start + C.PAUSE_MAX) is False

    def test_not_busy_for_two_minutes_ends_the_stretch(self, gate_world):
        C._force("busy", since=0.0)
        hold = C.STARTS_WAIT_AFTER
        gate.decide("auto", now=hold)
        gate.decide("auto", now=hold + C.PAUSE_MAX)  # spent
        tp._reset_for_tests()
        C._force("ok")
        gate.decide("auto", now=2000.0)
        gate.decide("auto", now=2000.0 + C.NOT_BUSY_CLEAR - 5)
        C._force("busy", since=2200.0)  # a dip: the same stretch
        assert gate.decide("auto", now=2200.0 + C.STARTS_WAIT_AFTER)["why"] != "cpu"
        C._force("ok")
        gate.decide("auto", now=3000.0)
        gate.decide("auto", now=3000.0 + C.NOT_BUSY_CLEAR)  # sustained
        assert tp.starts_status()["spent"] is False
        C._force("busy", since=3200.0)  # a new stretch
        assert gate.decide("auto", now=3200.0 + C.STARTS_WAIT_AFTER)["why"] == "cpu"
