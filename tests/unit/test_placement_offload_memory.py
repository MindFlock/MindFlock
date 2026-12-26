"""Step 3 of the ladder for memory: the trigger in ``placement_offload.tick``.

Before 1.0 the memory check stood down whenever ``fair_share`` imported
(always), and the tests hid that behind a stub. These tests import the real
``fair_share`` module and never stub the gate; memory is read from a fake
snapshot or the preview's fake ``/proc`` (``memory-tight``), never this
machine's.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.web.core import fair_share as FS  # the real module, imported
from backend.web.core import placement_handoff as Hd
from backend.web.core import placement_offload as O

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from mfpreview import scenarios  # noqa: E402

GiB = 1024**3


def _snap(level="low", guest=None, available=5 * GiB, why=("stalled 24%",)):
    s = {
        "level": level,
        "total": 25 * GiB,
        "available": available,
        "why": list(why),
        "psi": {"some_avg60": 24.0, "full_avg10": 0.0, "full_avg60": 1.0},
    }
    if guest is not None:
        s["guest_level"] = guest
    return s


class _Log:
    def __init__(self):
        self.lines = []

    def Printf(self, fmt, *args):
        self.lines.append(fmt % args if args else fmt)

    def text(self):
        return "\n".join(self.lines)


@pytest.fixture
def world(monkeypatch):
    from backend import log as _log
    from backend.web.core import events
    from backend.web.core import placement as P

    O._reset_for_tests()
    rows = [
        {"title": "small", "activity": "idle", "path": "/r", "program": "claude"},
        {"title": "big", "activity": "idle", "path": "/r", "program": "claude"},
        {"title": "busy", "activity": "working", "path": "/r", "program": "claude"},
    ]
    monkeypatch.setattr(O, "_rows", lambda: [dict(r) for r in rows])
    from backend.web.core import launch_gate as G

    monkeypatch.setattr(
        G, "session_sizes", lambda: ({"small": 300, "big": 1800, "busy": 4000}, {})
    )
    monkeypatch.setattr(
        P,
        "advise",
        lambda task: {
            "device": "mini",
            "label": "mac-mini",
            "here": False,
            "blocked": False,
            "reason": "Auto → mac-mini: 9.8 GB free",
        },
    )
    moved, emitted = [], []
    monkeypatch.setattr(
        Hd,
        "start_background",
        lambda t, d, **kw: moved.append((t, d, kw)) or {"state": "running"},
    )
    monkeypatch.setattr(events.BUS, "emit", lambda ev, **kw: emitted.append((ev, kw)))
    # T-101: the ladder proposes only what may move by itself; here they may.
    monkeypatch.setattr(Hd, "stays", lambda title: "")
    # The CPU side reads calm, so whatever moves moved for memory.
    from backend.web.core import placement_headroom as H

    monkeypatch.setattr(H, "headroom", lambda: {"cpu": {"level": "ok"}})
    log = _Log()
    monkeypatch.setattr(_log, "InfoLog", log)
    yield SimpleNamespace(rows=rows, moved=moved, emitted=emitted, log=log)
    O._reset_for_tests()


# --------------------------------------------------------------------------- #
# memory_due (pure)
# --------------------------------------------------------------------------- #
def _due(state, snap, now, free=0):
    return O.memory_due(state, snap, now, lambda: free)


def test_low_waits_two_minutes_then_moves_when_sleep_cannot_cover():
    st = {"low_since": None}
    snap = _snap("low", available=1 * GiB)  # under the low line: bytes to free
    assert _due(st, snap, 1000.0)[2] == "waiting"
    assert _due(st, snap, 1000.0 + O.LOW_SUSTAIN - 1)[0] is False
    due, why, kind = _due(st, snap, 1000.0 + O.LOW_SUSTAIN, free=100)
    assert due and kind == "low"
    assert "frees only ~100 MB" in why


def test_low_that_sleep_can_cover_is_left_to_step_2():
    st = {"low_since": None}
    snap = _snap("low", available=1 * GiB)
    need = O.guest_need_mb(snap)
    assert need > 0
    _due(st, snap, 0.0)
    due, why, kind = _due(st, snap, O.LOW_SUSTAIN + 5, free=need)
    assert not due and kind == "covered" and "step 2 covers it" in why


def test_a_low_with_nothing_to_free_in_bytes_moves_after_two_minutes():
    """A stall (the memory-tight preview: 3 GB free, 24% stalled) has no byte
    target sleep could meet: two minutes of it is step 3."""
    st = {"low_since": None}
    snap = _snap("low", available=5 * GiB)
    assert O.guest_need_mb(snap) == 0
    _due(st, snap, 0.0)
    due, why, kind = _due(st, snap, O.LOW_SUSTAIN, free=10_000)
    assert due and kind == "low" and "nothing step 2 frees ends it" in why


def test_critical_is_due_at_once():
    st = {"low_since": None}
    due, why, kind = _due(st, _snap("critical", why=("OOM kill",)), 50.0)
    assert due and kind == "critical" and "OOM kill" in why


def test_a_windows_host_only_critical_never_moves_and_says_why():
    st = {"low_since": None}
    snap = _snap("critical", guest="ok", why=("Windows commit 98%",))
    for t in (0.0, 600.0, 6000.0):
        due, why, kind = _due(st, snap, t)
        assert not due and kind == "host_only"
    assert "Windows' side only" in why and "Windows commit 98%" in why
    assert st["low_since"] is None


def test_a_host_critical_over_a_low_guest_is_judged_as_the_guest_low():
    st = {"low_since": None}
    snap = _snap("critical", guest="low", available=1 * GiB)
    assert _due(st, snap, 0.0)[2] == "waiting"  # not "critical": not the guest's
    due, why, kind = _due(st, snap, O.LOW_SUSTAIN)
    assert due and kind == "low" and "moving does not fix" in why


def test_ok_resets_the_low_clock():
    st = {"low_since": None}
    _due(st, _snap("low"), 0.0)
    assert _due(st, {"level": "ok"}, 60.0) == (False, "memory is ok", "ok")
    assert _due(st, _snap("low"), 100.0)[2] == "waiting"
    assert not _due(st, _snap("low"), 100.0 + O.LOW_SUSTAIN - 1)[0]


def test_need_ignores_the_windows_hosts_shortfall():
    snap = _snap("low", available=5 * GiB)
    snap["host"] = {"total": 32 * GiB, "available": 0, "guest_reusable": 0}
    assert O.guest_need_mb(snap) == 0


# --------------------------------------------------------------------------- #
# tick, with the real fair_share module
# --------------------------------------------------------------------------- #
def test_memory_fires_even_while_fair_share_runs_and_handles_cpu(world, monkeypatch):
    """The 0.x bug: with fair_share importable the memory watch stood down.
    Here fair-share reports itself running (its real module, its own two
    functions), yet memory still reaches step 3."""
    monkeypatch.setattr(FS, "enabled", lambda: True)
    monkeypatch.setattr(FS, "setting_on", lambda: True)
    assert O._fair_share_handles_cpu() is True  # the real gate, not a stub
    snap = _snap("low", available=1 * GiB)
    assert O.tick(now=1000.0, snap=snap, sleepable_mb=lambda: 0) == []
    assert O.tick(now=1000.0 + O.LOW_SUSTAIN - 1, snap=snap) == []
    made = O.tick(now=1000.0 + O.LOW_SUSTAIN, snap=snap, sleepable_mb=lambda: 0)
    assert made and made[0]["title"] == "big"  # the biggest movable first
    assert made[0]["mode"] == "ask" and world.moved == []
    assert made[0]["reason"].startswith("this computer is short on memory")
    assert O.memory_status()["step"] == 3
    assert "step 3 (move sessions to another computer)" in world.log.text()
    assert "proposed moving big to mac-mini" in world.log.text()


def test_the_cpu_step_follows_the_busy_level_whether_or_not_fair_share_runs(
    world, monkeypatch
):
    """T-146 replaced the stand-down: step 3 for CPU acts on the ladder's CPU
    level (core.cpu_level busy for SUSTAIN), on every OS. A gauge reading
    "overloaded" alone moves nothing, and a session fair-share already
    offered (placement.offer_offload) is never offered a second time."""
    from backend.web.core import cpu_level as C
    from backend.web.core import placement_headroom as H

    C._reset_for_tests()
    hot = {"cpu": {"level": "overloaded"}, "heavy": []}
    monkeypatch.setattr(H, "headroom", lambda: hot)
    monkeypatch.setattr(FS, "enabled", lambda: True)
    monkeypatch.setattr(FS, "setting_on", lambda: True)
    monkeypatch.setattr(O, "_session_gone", lambda title: False)
    ok = {"level": "ok"}
    try:
        for t in (0.0, O.SUSTAIN + 1, O.SUSTAIN * 3):
            assert O.tick(now=1000.0 + t, snap=ok) == []  # level unknown: nothing
        # fair-share offers "big" itself (its own overload trigger).
        from backend.web.core import placement as P

        assert P.offer_offload(
            [{"title": "big", "background": True, "turn_idle": True}]
        )
        C._force("busy", since=5000.0)
        # Both measured over half a core, MindFlock's share meaningful (a
        # CPU candidate must be measured: cpu_level.CANDIDATE_MIN_CORES).
        C.set_session_cpu_source(lambda: {"small": 1.0, "big": 2.0})
        made = O.tick(now=5000.0 + O.SUSTAIN + 1, snap=ok)
        assert made and made[0]["title"] == "small"  # not "big" again
        assert [p["title"] for p in O.proposals()].count("big") == 1
    finally:
        C._reset_for_tests()


def test_fair_share_off_this_os_means_the_cpu_watch_runs(world):
    """Off Linux (and under pytest) fair-share's loop never starts: the real
    gate reads False with no patching at all."""
    assert FS.enabled() is False
    assert O._fair_share_handles_cpu() is False


def test_a_windows_host_only_critical_never_reaches_step_3(world):
    snap = _snap("critical", guest="ok", why=("Windows commit 98%",))
    for t in (0.0, 300.0, 3000.0):
        assert O.tick(now=t, snap=snap, sleepable_mb=lambda: 0) == []
    assert world.moved == [] and O.proposals() == []
    assert O.memory_status()["step"] is None
    text = world.log.text()
    assert "step 3" not in text
    assert "critical on Windows' side only" in text
    assert text.count("Windows' side only") == 1  # logged once, not per tick


def test_moving_off_turns_the_memory_watch_off(world, monkeypatch):
    from backend.web.core import placement_store as S

    monkeypatch.setattr(S, "load", lambda: {"auto_move": "off"})
    snap = _snap("critical")
    assert O.tick(now=0.0, snap=snap) == []
    assert O.tick(now=600.0, snap=snap) == []
    assert world.moved == [] and O.proposals() == []


def test_on_moves_one_session_at_once(world, monkeypatch):
    from backend.web.core import placement_store as S

    monkeypatch.setattr(S, "load", lambda: {"auto_move": "on"})
    made = O.tick(now=0.0, snap=_snap("critical"), sleepable_mb=lambda: 0)
    assert [m["title"] for m in made] == ["big"]
    assert world.moved[0][:2] == ("big", "mini") and world.moved[0][2]["auto"]
    assert "moving big to mac-mini" in world.log.text()


# --------------------------------------------------------------------------- #
# what step 2 can still free
# --------------------------------------------------------------------------- #
def test_sleepable_counts_what_the_sleep_sweep_would_take(monkeypatch):
    import threading

    from backend.web.core import events
    from backend.web.core import launch_gate as G
    from backend.web.core import sleep as Sl

    rows = [{"title": t} for t in ("a", "b", "c", "remote")]
    rows[3]["device"] = "mini"
    monkeypatch.setattr(events, "sessions_snapshot", lambda: rows)
    monkeypatch.setattr(G, "session_sizes", lambda: ({"a": 700}, {}))
    monkeypatch.setattr(
        G, "learned_cost", lambda mb, peak: {"session_mb": 400, "peak_mb": 900}
    )
    monkeypatch.setattr(Sl, "threshold_seconds", lambda level=None: 300.0)
    seen = []

    def veto(srv, inst, title, row, now, idle_s, rows=()):
        seen.append((title, idle_s))
        return "open in a terminal" if title == "c" else None

    monkeypatch.setattr(Sl, "veto", veto)
    srv = SimpleNamespace(
        ENGINE=SimpleNamespace(
            lock=threading.Lock(),
            instances={"a": object(), "b": object(), "c": object(), "remote": 1},
        )
    )
    assert O._sleepable_mb(0.0, srv) == 700 + 400  # a measured, b learned
    assert ("a", 300.0) in seen and all(t != "remote" for t, _ in seen)
    # sleeping for memory switched off: step 2 frees nothing
    monkeypatch.setattr(Sl, "threshold_seconds", lambda level=None: None)
    assert O._sleepable_mb(0.0, srv) == 0


# --------------------------------------------------------------------------- #
# end to end on the preview's fake /proc (memory-tight)
# --------------------------------------------------------------------------- #
def test_the_memory_tight_reading_reaches_step_3_after_two_minutes(
    world, tmp_path, monkeypatch
):
    from backend import memory_pressure as mp

    root = tmp_path / "proc"
    (root / "pressure").mkdir(parents=True)
    (root / "meminfo").write_text(
        "".join("%s: %d kB\n" % kv for kv in scenarios.FAKE_MEMINFO_KB.items())
    )
    (root / "pressure" / "memory").write_text(scenarios.FAKE_PSI)
    (root / "vmstat").write_text("pswpin 1000\npswpout 2000\noom_kill 0\n")
    monkeypatch.setenv("MINDFLOCK_MEMORY_GUARD", "1")
    monkeypatch.setenv("MINDFLOCK_MEMORY_PROC_ROOT", str(root))
    monkeypatch.setattr(mp, "_platform", lambda: "darwin")  # any OS
    now = [1000.0]
    monkeypatch.setattr(mp, "_clock", lambda: now[0])
    # the gauge caches by wall time; this test moves its clock instead
    monkeypatch.setattr(O, "_memory_snapshot", lambda: mp.snapshot(fresh=True))
    mp._reset_for_tests()
    try:
        made = []
        steps = 0
        while not made and steps < 20:
            made = O.tick(now=now[0], sleepable_mb=lambda: 0)
            now[0] += O.TICK
            steps += 1
        # the gauge's own 30 s, then two minutes of low
        assert made, world.log.text()
        elapsed = (steps - 1) * O.TICK
        assert mp.SUSTAIN_SECONDS + O.LOW_SUSTAIN <= elapsed + O.TICK
        assert elapsed <= mp.SUSTAIN_SECONDS + O.LOW_SUSTAIN + 2 * O.TICK
        text = world.log.text()
        assert "memory is low for" in text  # the wait, logged once
        assert "step 3 (move sessions to another computer)" in text
    finally:
        mp._reset_for_tests()
