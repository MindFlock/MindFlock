"""core.agent_cgroups: jobs out of the agent's group, the fleet cap on the
jobs, and the stalled-on-memory check (incident 2026-12-10: every terminal
frozen for minutes while 44 job processes held the machine).

Everything runs against a scratch directory shaped like the slice's cgroup
tree; nothing here touches the real one.
"""

from __future__ import annotations

import asyncio
import os

import pytest

from backend.web.core import agent_cgroups as ac

GB = 1 << 30
MB = 1 << 20


def _scope(sdir, name, *, split=True, agent=(), current=0, jobs_current=0, high="max"):
    scope = sdir / name
    scope.mkdir(parents=True)
    (scope / "memory.current").write_text("%d\n" % current)
    (scope / "memory.high").write_text("%s\n" % high)
    (scope / "memory.pressure").write_text(
        "some avg10=0.00 avg60=0.00 avg300=0.00 total=111\n"
        "full avg10=0.00 avg60=0.00 avg300=0.00 total=5\n"
    )
    if split:
        (scope / "cgroup.subtree_control").write_text("memory\n")
        for group, held in (("agent", current - jobs_current), ("jobs", jobs_current)):
            (scope / group).mkdir()
            (scope / group / "memory.current").write_text("%d\n" % held)
            (scope / group / "memory.high").write_text("%s\n" % high)
            (scope / group / "cgroup.procs").write_text("")
        (scope / "agent" / "cgroup.procs").write_text(
            "".join("%d\n" % p for p in agent)
        )
        (scope / "agent" / "memory.pressure").write_text(
            "some avg10=0.00 avg60=0.00 avg300=0.00 total=222\n"
        )
    else:
        (scope / "cgroup.subtree_control").write_text("")
    return scope


def _proc(root, pid, tty):
    d = root / str(pid)
    d.mkdir(parents=True)
    # comm may hold spaces and parentheses: the fields are read after the LAST ")".
    (d / "stat").write_text(
        "%d (a (b) c) S 1 %d %d %d -1 4194304\n" % (pid, pid, pid, tty)
    )


def _high(unit):
    return (unit / "memory.high").read_text().strip()


# --- the sweep ----------------------------------------------------------------


def test_sweep_moves_only_processes_without_a_terminal(tmp_path):
    proc = tmp_path / "proc"
    _proc(proc, 10, 34816)  # the launch shell, on the pane's pty
    _proc(proc, 11, 34816)  # the CLI
    _proc(proc, 12, 0)  # a command the CLI started in its own session
    scope = _scope(tmp_path / "slice", "mindflock-s-1.scope", agent=(10, 11, 12, 99))
    assert ac.sweep_scope(str(scope), str(proc)) == 1  # 99 is already gone
    assert (scope / "jobs" / "cgroup.procs").read_text() == "12"


def test_unsplit_scope_is_not_split(tmp_path):
    scope = _scope(tmp_path, "mindflock-s-1.scope", split=False)
    assert ac.is_split(str(scope)) is False
    (scope / "agent").mkdir()
    (scope / "jobs").mkdir()
    assert ac.is_split(str(scope)) is False  # the groups, but no controller
    (scope / "cgroup.subtree_control").write_text("memory pids\n")
    assert ac.is_split(str(scope)) is True


# --- the plan -----------------------------------------------------------------


def test_plan_leaves_the_per_agent_cap_with_room_to_spare():
    assert ac.plan({"a": 2 * GB, "b": GB}, 5 * GB, 16 * GB, 6 * GB) == {
        "a": 6 * GB,
        "b": 6 * GB,
    }


def test_plan_without_a_fleet_cap_or_groups():
    assert ac.plan({"a": 9 * GB}, 9 * GB, 0, 6 * GB) == {"a": 6 * GB}
    assert ac.plan({}, 9 * GB, 8 * GB, 6 * GB) == {}


def test_plan_cuts_the_big_groups_to_one_level_when_over():
    """20 GB held by the jobs, 2 GB by the agents, 16 GB allowed: the jobs'
    budget is 14 GB. The small group keeps its 3; the two big ones share
    the other 11."""
    got = ac.plan(
        {"big": 9 * GB, "bigger": 8 * GB, "small": 3 * GB}, 22 * GB, 16 * GB, 0
    )
    level = (14 * GB - 3 * GB) // 2
    assert got == {"big": level, "bigger": level, "small": level}
    assert 3 * GB < level < 8 * GB  # small untouched, both big ones narrowed


def test_plan_never_starves_a_group_and_never_exceeds_its_own_cap():
    # 1.1 GB of budget: tiny keeps its 100 MB, big is cut to the 1 GB left.
    got = ac.plan({"big": 15 * GB, "tiny": 100 * MB}, 30 * GB, 16 * GB, 4 * GB)
    assert got == {"big": GB, "tiny": GB}
    got = ac.plan({"big": 15 * GB, "tiny": 100 * MB}, 31 * GB, 16 * GB, 4 * GB)
    assert got == {"big": ac.MIN_UNIT_BYTES, "tiny": ac.MIN_UNIT_BYTES}
    # The agents alone are over the cap: nothing is left, the floor still holds.
    assert ac.plan({"j": GB}, 30 * GB, 16 * GB, 0) == {"j": ac.MIN_UNIT_BYTES}
    # The level is never above the per-agent cap.
    assert ac.plan({"a": 9 * GB, "b": GB}, 10 * GB, 10 * GB, 4 * GB) == {
        "a": 4 * GB,
        "b": 4 * GB,
    }


def test_plan_near_the_budget_shares_what_is_left():
    got = ac.plan({"a": 9 * GB, "b": 5 * GB}, 15 * GB, 16 * GB, 0)
    assert got == {"a": 9 * GB + GB // 2, "b": 9 * GB + GB // 2}


# --- the governor -------------------------------------------------------------


def test_govern_caps_the_jobs_and_leaves_the_agents_alone(tmp_path):
    sdir = tmp_path / "slice"
    a = _scope(sdir, "mindflock-a-1.scope", current=13 * GB, jobs_current=12 * GB)
    b = _scope(sdir, "mindflock-b-1.scope", current=1 * GB, jobs_current=0)
    old = _scope(sdir, "mindflock-old-1.scope", split=False, current=6 * GB)
    (sdir / "memory.current").write_text("%d\n" % (20 * GB))
    res = ac.govern(str(sdir), {"high": 0, "fleet_high": 16 * GB})
    assert res["units"] == 3 and res["narrowed"] == 3
    # Budget for the governed groups: 16 - (20 - 18) = 14 of the 18 they
    # hold (12 + 0 + 6): the 6 fits, so the level is the 8 GB left — only
    # a's jobs are over it.
    assert int(_high(a / "jobs")) == 8 * GB
    assert int(_high(old)) == 8 * GB  # governed whole, and under the level
    assert int(_high(b / "jobs")) == 8 * GB
    assert _high(a / "agent") == "max" and _high(b / "agent") == "max"
    assert _high(a) == "max"


def test_govern_widens_again_and_skips_small_changes(tmp_path):
    sdir = tmp_path / "slice"
    a = _scope(
        sdir, "mindflock-a-1.scope", current=3 * GB, jobs_current=2 * GB, high=str(GB)
    )
    (sdir / "memory.current").write_text("%d\n" % (3 * GB))
    limits = {"high": 6 * GB, "fleet_high": 16 * GB}
    assert ac.govern(str(sdir), limits)["wrote"] == 1
    assert int(_high(a / "jobs")) == 6 * GB
    assert ac.govern(str(sdir), limits)["wrote"] == 0  # already there
    (a / "jobs" / "memory.high").write_text("%d\n" % (6 * GB - 4096))  # page rounding
    assert ac.govern(str(sdir), limits)["wrote"] == 0


def test_release_puts_the_per_agent_cap_back(tmp_path):
    sdir = tmp_path / "slice"
    a = _scope(
        sdir, "mindflock-a-1.scope", jobs_current=GB, current=GB, high=str(300 * MB)
    )
    old = _scope(sdir, "mindflock-old-1.scope", split=False, high=str(300 * MB))
    assert ac.release(str(sdir), {"high": 0}) == 2
    assert _high(a / "jobs") == "max" and _high(old) == "max"


def test_tick_sweeps_then_governs_and_never_raises(tmp_path, monkeypatch):
    sdir = tmp_path / "slice"
    _scope(sdir, "mindflock-a-1.scope", current=GB, jobs_current=0)
    (sdir / "memory.current").write_text("%d\n" % GB)
    res = ac.tick(str(sdir), {"high": 0, "fleet_high": 16 * GB})
    assert res["units"] == 1 and res["moved"] == 0
    assert ac.tick(str(tmp_path / "missing"), {}).get("units", 0) == 0
    monkeypatch.setattr(ac, "scopes", lambda sdir: 1 / 0)
    assert ac.tick(str(sdir), {}) == {}


# --- stalled? -----------------------------------------------------------------


def test_session_group_is_the_newest_scope_of_exactly_that_session(tmp_path):
    sdir = tmp_path / "slice"
    _scope(sdir, "mindflock-mindflock_a-100.scope", split=False)
    new = _scope(sdir, "mindflock-mindflock_a-200.scope")
    other = _scope(sdir, "mindflock-mindflock_a-2-300.scope", split=False)
    assert ac.session_group("mindflock_a", str(sdir)) == str(new / "agent")
    assert ac.session_group("mindflock_a-2", str(sdir)) == str(other)
    assert ac.session_group("mindflock_none", str(sdir)) is None
    assert ac.stall_micros(str(new / "agent")) == 222
    assert ac.stall_micros(str(other)) == 111
    assert ac.stall_micros(None) is None
    assert ac.stall_micros(str(tmp_path)) is None  # no pressure file


def _watch(readings, frames, window=0.01):
    it = iter(readings)
    return ac.StallWatch("s", frames.append, read=lambda: next(it), window=window)


def test_stall_watch_says_stalled_then_clear():
    async def go():
        frames = []
        # Microseconds waited at each read; the window is 10 ms = 10_000 us.
        w = _watch([0, 9_000, 18_000, 18_100, 18_100, 18_100], frames)
        w.note_input()
        await asyncio.wait_for(w._task, 2)
        return frames

    frames = asyncio.run(go())
    assert frames == [
        {"type": "stalled", "stalled": True, "message": ac.STALL_MESSAGE},
        {"type": "stalled", "stalled": False},
    ]


def test_stall_watch_is_silent_for_a_healthy_agent_and_one_check_at_a_time():
    async def go():
        frames = []
        w = _watch([0, 100, 200, 300], frames)
        w.note_input()
        first = w._task
        w.note_input()
        assert w._task is first
        await asyncio.wait_for(first, 2)
        return frames

    assert asyncio.run(go()) == []


def test_stall_watch_without_a_cgroup_never_checks_again():
    async def go():
        frames = []
        w = _watch([None], frames)
        w.note_input()
        await asyncio.wait_for(w._task, 2)
        w.note_input()
        assert w._task.done()
        w.close()
        return frames

    assert asyncio.run(go()) == []


def test_off_under_pytest():
    assert ac.enabled() is False
    assert os.path.isabs(ac.PROC_ROOT)


# --------------------------------------------------------------------------- #
# the budget is judged on what a group cannot drop (2026-12-11)
# --------------------------------------------------------------------------- #
def _stat(cdir, active_file=0, inactive_file=0):
    (cdir / "memory.stat").write_text(
        "anon 1\nfile 2\nactive_file %d\ninactive_file %d\nshmem 3\n"
        % (active_file, inactive_file)
    )


def test_working_bytes_leaves_the_file_cache_out(tmp_path):
    (tmp_path / "memory.current").write_text("%d\n" % (10 * GB))
    assert ac.working_bytes(str(tmp_path)) == 10 * GB  # no stat file: as it reads
    _stat(tmp_path, active_file=3 * GB, inactive_file=4 * GB)
    assert ac.working_bytes(str(tmp_path)) == 3 * GB
    _stat(tmp_path, active_file=30 * GB)
    assert ac.working_bytes(str(tmp_path)) == 0  # never negative
    assert ac.working_bytes(str(tmp_path / "missing")) is None


def test_a_fleet_full_of_file_cache_is_not_narrowed(tmp_path):
    """16 of a 16.9 GB budget "held", 7 GB of it files the jobs had read:
    nothing is slowed (the morning of 2026-12-11 narrowed 64 times)."""
    sdir = tmp_path / "slice"
    a = _scope(sdir, "mindflock-a-1.scope", current=13 * GB, jobs_current=12 * GB)
    (sdir / "memory.current").write_text("%d\n" % (16 * GB))
    _stat(sdir, active_file=3 * GB, inactive_file=4 * GB)
    _stat(a / "jobs", active_file=3 * GB, inactive_file=4 * GB)
    res = ac.govern(str(sdir), {"high": 0, "fleet_high": 17 * GB})
    assert res["narrowed"] == 0 and res["current"] == 9 * GB
    assert _high(a / "jobs") == "max"


def test_narrowed_groups_are_widened_only_after_a_quiet_spell(tmp_path):
    sdir = tmp_path / "slice"
    a = _scope(sdir, "mindflock-a-1.scope", current=13 * GB, jobs_current=12 * GB)
    (sdir / "memory.current").write_text("%d\n" % (20 * GB))
    limits = {"high": 0, "fleet_high": 16 * GB}
    st: dict = {}
    assert ac.govern(str(sdir), limits, now=100.0, state=st)["narrowed"] == 1
    capped = _high(a / "jobs")
    assert capped != "max"
    # It drops well under the budget: the cap stays for WIDEN_AFTER_S...
    (a / "jobs" / "memory.current").write_text("%d\n" % (2 * GB))
    (sdir / "memory.current").write_text("%d\n" % (3 * GB))
    res = ac.govern(str(sdir), limits, now=100.0 + ac.WIDEN_AFTER_S - 1, state=st)
    assert res["wrote"] == 0 and res["narrowed"] == 1
    assert _high(a / "jobs") == capped
    # ... and then goes.
    res = ac.govern(str(sdir), limits, now=100.0 + ac.WIDEN_AFTER_S, state=st)
    assert res["narrowed"] == 0 and _high(a / "jobs") == "max"
    # Over again in between restarts the clock.
    (a / "jobs" / "memory.current").write_text("%d\n" % (12 * GB))
    (sdir / "memory.current").write_text("%d\n" % (20 * GB))
    assert ac.govern(str(sdir), limits, now=200.0, state=st)["narrowed"] == 1
