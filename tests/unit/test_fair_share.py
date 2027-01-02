"""Fair share of the CPU (backend.web.core.fair_share): the decision, its
hysteresis, restoring, the never-touch list and the crash cleanup — against
a fake cgroup tree and a fake ``systemctl``."""

from __future__ import annotations

import os
from typing import Dict, List

import pytest

from backend.web.core import fair_share as fs

#: Long enough for the smoothed rate to cross the line and hold it HEAVY_AFTER_S.
RAMP = fs.HEAVY_AFTER_S + 45


# --------------------------------------------------------------------------- #
# a fake slice
# --------------------------------------------------------------------------- #
class Box:
    """A fake ``app-mindflock.slice`` directory, a fake clock and a fake
    ``systemctl`` that does what systemd would: write ``cpu.weight``."""

    def __init__(self, tmp_path, *, systemctl_ok: bool = True):
        self.root = tmp_path / "slice"
        self.root.mkdir()
        self.now = 1_800_000_000.0
        self.calls: List[List[str]] = []
        self.systemctl_ok = systemctl_ok
        self.store = str(tmp_path / "fair_share.json")
        self.own = str(tmp_path / "elsewhere" / "server.service")
        self.logged: List[tuple] = []

    def scope(
        self, safe: str, *, age_s: float = 3600.0, split: bool = True, weight: int = 100
    ) -> str:
        ms = int((self.now - age_s) * 1000)
        name = "mindflock-%s-%d.scope" % (safe, ms)
        d = self.root / name
        d.mkdir()
        (d / "cgroup.controllers").write_text("cpu memory pids\n")
        (d / "cgroup.subtree_control").write_text("memory\n" if split else "\n")
        (d / "cpu.weight").write_text("%d\n" % weight)
        (d / "cpu.stat").write_text("usage_usec 0\n")
        (d / "memory.high").write_text("max\n")
        (d / "memory.current").write_text("0\n")
        (d / "memory.stat").write_text("active_file 0\ninactive_file 0\n")
        if split:
            for g in ("agent", "jobs"):
                (d / g).mkdir()
                (d / g / "cpu.weight").write_text("100\n")
        return name

    def use(self, name: str, cores: float, seconds: float) -> None:
        f = self.root / name / "cpu.stat"
        cur = int(f.read_text().split()[1])
        f.write_text("usage_usec %d\n" % (cur + int(cores * seconds * 1e6)))

    def weight(self, name: str, sub: str = "") -> int:
        return int((self.root / name / sub / "cpu.weight").read_text().strip())

    def run(self, argv: List[str]) -> int:
        self.calls.append(list(argv))
        if not self.systemctl_ok:
            return 1
        assert argv[:4] == ["systemctl", "--user", "set-property", "--runtime"]
        unit = argv[4]
        for prop in argv[5:]:
            k, _, v = prop.partition("=")
            if k == "CPUWeight":
                (self.root / unit / "cpu.weight").write_text(v + "\n")
            if k == "MemoryHigh":
                (self.root / unit / "memory.high").write_text(
                    ("max" if v == "infinity" else v) + "\n"
                )
        return 0

    def sched(self) -> fs.Scheduler:
        return fs.Scheduler(
            slice_dir=lambda: str(self.root),
            run=self.run,
            clock=lambda: self.now,
            own_cgroup=self.own,
            store=lambda: self.store,
            logger=lambda *a, **kw: self.logged.append((a, kw)),
        )

    def hold(self, name: str, mb: int) -> None:
        (self.root / name / "memory.current").write_text("%d\n" % (mb << 20))

    def mem_high(self, name: str) -> str:
        return (self.root / name / "memory.high").read_text().strip()

    def actions(self) -> List[tuple]:
        return [(a[1], a[2]) for a, _ in self.logged]

    def drive(
        self,
        s: fs.Scheduler,
        titles: Dict[str, str],
        seconds: float,
        *,
        level: str,
        burn: Dict[str, float] = None,
        **kw,
    ) -> dict:
        """Tick every 5 s for ``seconds``, the scopes in ``burn`` using that
        many cores meanwhile."""
        out = {}
        t = 0.0
        while t < seconds:
            for name, cores in (burn or {}).items():
                self.use(name, cores, 5.0)
            self.now += 5.0
            t += 5.0
            out = s.tick(titles, level=level, **kw)
        return out


# --------------------------------------------------------------------------- #
# heavy: hysteresis
# --------------------------------------------------------------------------- #
def _unit(**kw) -> fs.Unit:
    base = dict(name="u.scope", path="/x", title="t", born=0.0)
    base.update(kw)
    return fs.Unit(**base)


def test_heavy_needs_sustained_use():
    u = _unit()
    assert not fs.update_heavy(u, 1.5, False, 0.0)
    assert not fs.update_heavy(u, 1.5, False, fs.HEAVY_AFTER_S - 1)
    assert fs.update_heavy(u, 1.5, False, fs.HEAVY_AFTER_S)


def test_heavy_does_not_flap_between_the_lines():
    """A rate bouncing between CALM and HEAVY never builds up to heavy, and
    once heavy it holds through a dip that does not clear CALM_AFTER_S."""
    u = _unit()
    t = 0.0
    for i in range(100):
        fs.update_heavy(u, 1.2 if i % 2 else 0.7, False, t)
        t += 5.0
    assert not u.heavy
    u = _unit()
    fs.update_heavy(u, 2.0, False, 0.0)
    fs.update_heavy(u, 2.0, False, fs.HEAVY_AFTER_S)
    assert u.heavy
    t = fs.HEAVY_AFTER_S
    for _ in range(int(fs.CALM_AFTER_S // 5) - 1):
        t += 5.0
        assert fs.update_heavy(u, 0.1, False, t)  # calm, not long enough yet
    fs.update_heavy(u, 0.8, False, t + 5)  # between the lines: the calm clock resets
    assert u.heavy and u.calm_since is None
    for _ in range(int(fs.CALM_AFTER_S // 5) + 1):
        t += 5.0
        fs.update_heavy(u, 0.1, False, t + 5)
    assert not u.heavy


def test_cpu_bound_long_command_is_heavy_at_once():
    u = _unit()
    assert fs.update_heavy(u, 0.6, True, 0.0)


# --------------------------------------------------------------------------- #
# the plan
# --------------------------------------------------------------------------- #
def test_plan_inactive_is_all_default():
    us = [_unit(name="a", heavy=True), _unit(name="b", born=1e9)]
    assert fs.plan(us, active=False, level="ok", now=1e9) == {
        "a": (100, ""),
        "b": (100, ""),
    }


def test_plan_first_come_first_served_among_heavy_and_new_get_room():
    now = 10_000.0
    old = _unit(
        name="old", title="old", born=100.0, heavy=True, heavy_since=now - 60, rate=3.0
    )
    later = _unit(
        name="later",
        title="later",
        born=200.0,
        heavy=True,
        heavy_since=now - 60,
        rate=3.0,
    )
    new = _unit(name="new", title="new", born=now - 30)
    calm = _unit(name="calm", title="calm", born=300.0)
    got = fs.plan([later, new, old, calm], active=True, level="overloaded", now=now)
    assert got["old"][0] == fs.FIRST_HEAVY_WEIGHT
    assert got["later"][0] == fs.HEAVY_WEIGHT
    assert got["new"] == (fs.BOOST_WEIGHT, "")
    assert got["calm"] == (fs.DEFAULT_WEIGHT, "")
    assert "Slowed to make room" in got["old"][1] and "overloaded" in got["old"][1]
    assert "Nothing was stopped" in got["later"][1]
    assert "started after another heavy session" in got["later"][1]


def test_plan_pinned_touched_and_full_speed_are_never_slowed():
    now = 10_000.0
    a = _unit(name="a", title="pinned", born=1.0, heavy=True)
    b = _unit(name="b", title="typed", born=2.0, heavy=True)
    c = _unit(name="c", title="fast", born=3.0, heavy=True, full_speed=True)
    d = _unit(name="d", title="slow", born=4.0, heavy=True)
    got = fs.plan(
        [a, b, c, d],
        active=True,
        level="busy",
        now=now,
        pinned=["pinned"],
        touched={"typed": now - 10},
    )
    assert got["a"] == got["b"] == got["c"] == (100, "")
    # the only heavy one left goes first among the heavy
    assert got["d"][0] == fs.FIRST_HEAVY_WEIGHT


# --------------------------------------------------------------------------- #
# the scheduler against a fake slice
# --------------------------------------------------------------------------- #
def test_demotes_heavy_boosts_new_and_restores_when_pressure_passes(tmp_path):
    box = Box(tmp_path)
    heavy = box.scope("mindflock_heavy", age_s=3600)
    small = box.scope("mindflock_small", age_s=3600)
    titles = {"mindflock_heavy": "heavy", "mindflock_small": "small"}
    s = box.sched()
    box.drive(s, titles, 60, level="busy", burn={heavy: 4.0, small: 0.05})
    assert box.weight(heavy) == 100  # not yet: heavy needs HEAVY_AFTER_S
    box.drive(
        s, titles, fs.HEAVY_AFTER_S + 60, level="busy", burn={heavy: 4.0, small: 0.05}
    )
    assert box.weight(heavy) == fs.FIRST_HEAVY_WEIGHT
    assert box.weight(small) == 100
    row = s.for_session("heavy")
    assert row and row["slowed"] and "Slowed to make room" in row["why"]
    assert s.for_session("small") is None
    # a new session arrives: it gets room
    new = box.scope("mindflock_new", age_s=0)
    titles["mindflock_new"] = "new"
    box.drive(s, titles, 10, level="busy", burn={heavy: 4.0})
    assert box.weight(new) == fs.BOOST_WEIGHT
    # pressure passes: weights come back only after RESTORE_AFTER_S of ok
    box.drive(s, titles, fs.RESTORE_AFTER_S - 10, level="ok", burn={heavy: 4.0})
    assert box.weight(heavy) == fs.FIRST_HEAVY_WEIGHT
    box.drive(s, titles, 15, level="ok", burn={heavy: 4.0})
    assert box.weight(heavy) == 100 and box.weight(new) == 100
    assert s.for_session("heavy") is None
    # every change went through systemctl set-property --runtime
    assert all(
        c[:4] == ["systemctl", "--user", "set-property", "--runtime"] for c in box.calls
    )


def test_a_busy_blip_does_not_restore(tmp_path):
    """busy → ok for less than RESTORE_AFTER_S → busy: no restore and re-demote."""
    box = Box(tmp_path)
    heavy = box.scope("h")
    s = box.sched()
    box.drive(s, {"h": "h"}, RAMP, level="overloaded", burn={heavy: 3.0})
    assert box.weight(heavy) == fs.FIRST_HEAVY_WEIGHT
    n = len(box.calls)
    for lvl in ("ok", "busy", "ok", "busy", "ok"):
        box.drive(s, {"h": "h"}, 20, level=lvl, burn={heavy: 3.0})
    assert box.weight(heavy) == fs.FIRST_HEAVY_WEIGHT
    assert len(box.calls) == n  # no set-property churn


def test_cpu_bound_long_command_demotes_without_waiting(tmp_path):
    box = Box(tmp_path)
    h = box.scope("h")
    s = box.sched()
    rows = {"h": [{"pid": 4242, "cpu_pct": 97.0}]}
    box.drive(s, {"h": "h"}, 30, level="busy", burn={h: 1.0}, long_rows=rows)
    assert box.weight(h) == fs.FIRST_HEAVY_WEIGHT
    assert "a long command" in s.for_session("h")["why"]


def test_never_touches_unknown_scopes_the_server_or_non_agent_units(tmp_path):
    box = Box(tmp_path)
    stranger = box.scope("someone_else")  # not a session of this server
    mine = box.scope("me")
    box.own = str(box.root / mine / "agent")  # the server runs inside it
    other = box.root / "user-terminal.scope"
    other.mkdir()
    (other / "cpu.weight").write_text("100\n")
    (other / "cpu.stat").write_text("usage_usec 0\n")
    s = box.sched()
    box.drive(
        s, {"me": "me"}, RAMP, level="overloaded", burn={stranger: 6.0, mine: 6.0}
    )
    assert box.weight(stranger) == 100 and box.weight(mine) == 100
    assert (other / "cpu.weight").read_text().strip() == "100"
    assert box.calls == []
    # and a crash cleanup leaves them alone too
    (box.root / stranger / "cpu.weight").write_text("100\n")
    assert s.reset_all() == 0 and box.calls == []


def test_startup_clears_what_a_crashed_server_left(tmp_path):
    box = Box(tmp_path)
    a = box.scope("a", weight=20)
    (box.root / a / "cgroup.subtree_control").write_text("cpu memory\n")
    b = box.scope("b", weight=100)
    s = box.sched()  # a fresh server: knows nothing of what it set before
    assert s.reset_all() == 1
    assert box.weight(a) == 100 and box.weight(b) == 100
    assert (box.root / a / "cgroup.subtree_control").read_text() == "-cpu"
    assert box.calls == [
        ["systemctl", "--user", "set-property", "--runtime", a, "CPUWeight=100"]
    ]


def test_falls_back_to_the_file_when_systemctl_fails(tmp_path):
    box = Box(tmp_path, systemctl_ok=False)
    a = box.scope("a", weight=50)
    assert box.sched().reset_all() == 1
    assert box.weight(a) == 100


def test_agent_first_inside_a_split_scope(tmp_path):
    box = Box(tmp_path)
    a = box.scope("a")
    flat = box.scope("flat", split=False)
    s = box.sched()
    box.drive(s, {"a": "a", "flat": "flat"}, 5, level="ok")
    assert (box.root / a / "cgroup.subtree_control").read_text() == "+cpu"
    assert box.weight(a, "agent") == fs.AGENT_WEIGHT
    assert box.weight(a, "jobs") == 100
    assert (box.root / flat / "cgroup.subtree_control").read_text() == "\n"


def test_setting_off_puts_everything_back(tmp_path):
    box = Box(tmp_path)
    h = box.scope("h")
    s = box.sched()
    box.drive(s, {"h": "h"}, RAMP, level="busy", burn={h: 3.0})
    assert box.weight(h) == fs.FIRST_HEAVY_WEIGHT
    out = s.tick({"h": "h"}, level="busy", on=False)
    assert out["mode"] == "off" and box.weight(h) == 100
    assert s.for_session("h") is None


def test_full_speed_and_pin(tmp_path):
    box = Box(tmp_path)
    h = box.scope("h", age_s=3600)
    g = box.scope("g", age_s=1800)  # started later
    s = box.sched()
    titles = {"h": "h", "g": "g"}
    box.drive(s, titles, RAMP, level="busy", burn={h: 3.0, g: 3.0})
    assert box.weight(h) == fs.FIRST_HEAVY_WEIGHT and box.weight(g) == fs.HEAVY_WEIGHT
    assert s.full_speed("h")
    assert box.weight(h) == 100
    box.drive(s, titles, 30, level="busy", burn={h: 3.0, g: 3.0})
    assert box.weight(h) == 100  # stays exempt for this launch
    assert s.for_session("h")["full_speed"] and not s.for_session("h")["slowed"]
    # pinning g restores it at once and survives a new scheduler (restart)
    s.set_pinned("g", True)
    assert box.weight(g) == 100
    s2 = box.sched()
    assert s2.pins() == ["g"]
    box.drive(s2, titles, RAMP, level="busy", burn={h: 3.0, g: 3.0})
    assert box.weight(g) == 100
    assert s2.for_session("g")["pinned"]
    s2.set_pinned("g", False)
    assert s2.pins() == []


def test_a_person_typing_lifts_it(tmp_path):
    box = Box(tmp_path)
    h = box.scope("h")
    s = box.sched()
    box.drive(s, {"h": "h"}, RAMP, level="busy", burn={h: 3.0})
    assert box.weight(h) == fs.FIRST_HEAVY_WEIGHT
    box.drive(s, {"h": "h"}, 5, level="busy", burn={h: 3.0}, touched={"h": box.now})
    assert box.weight(h) == 100


def test_io_weight_only_where_io_is_delegated(tmp_path):
    box = Box(tmp_path)
    a = box.scope("a")
    (box.root / a / "cgroup.controllers").write_text("cpu io memory pids\n")
    b = box.scope("b")
    s = box.sched()
    box.drive(s, {"a": "a", "b": "b"}, RAMP, level="busy", burn={a: 3.0, b: 3.0})
    props = {c[4]: c[5:] for c in box.calls}
    assert props[a] == [
        "CPUWeight=%d" % fs.FIRST_HEAVY_WEIGHT,
        "IOWeight=%d" % fs.FIRST_HEAVY_WEIGHT,
    ]
    assert props[b] == ["CPUWeight=%d" % fs.HEAVY_WEIGHT]


def test_no_slice_does_nothing(tmp_path):
    s = fs.Scheduler(
        slice_dir=lambda: None,
        run=lambda a: pytest.fail("ran %r" % a),
        clock=lambda: 1.0,
        own_cgroup="",
        store=lambda: str(tmp_path / "f.json"),
    )
    out = s.tick({"a": "a"}, level="overloaded")
    assert out["mode"] == "unavailable" and out["units"] == 0


def test_settings_roundtrip():
    from backend.config.settings import GeneralSettings

    assert GeneralSettings.from_dict({}).fair_share is None
    g = GeneralSettings.from_dict({"fair_share": False})
    assert g.fair_share is False and g.to_dict()["fair_share"] is False
    assert "fair_share" not in GeneralSettings.from_dict({}).to_dict()


def test_spacing_drops_to_zero_only_when_the_cpu_is_idle():
    from backend.web.core import launch_gate as gate

    roomy = {"budget": {"room": 5}, "level": "ok", "projected_level": "ok", "cpu": "ok"}
    assert gate.spacing_for(dict(roomy, cpu_idle=True)) == 0.0
    assert gate.spacing_for(dict(roomy, cpu_idle=False)) == gate.fast_spacing()
    assert gate.spacing_for(roomy) == gate.fast_spacing()
    tight = dict(roomy, budget={"room": 1}, cpu_idle=True)
    assert gate.spacing_for(tight) == gate.auto_spacing()


# --------------------------------------------------------------------------- #
# the routes
# --------------------------------------------------------------------------- #
def test_the_routes(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from backend.web import server
    from backend.web.server import app

    box = Box(tmp_path)
    h = box.scope("h")
    sched = box.sched()
    monkeypatch.setattr(fs, "SCHED", sched)
    c = TestClient(app)
    assert (
        c.post("/api/instances/no-such-session-xyz/fair-share/full-speed").status_code
        == 404
    )
    assert (
        c.post("/api/instances/no-such-session-xyz/fair-share/pin").status_code == 404
    )
    monkeypatch.setattr(server, "_inst_or_404", lambda t: (object(), None))
    assert c.post("/api/instances/h/fair-share/full-speed").status_code == 409
    box.drive(sched, {"h": "h"}, RAMP, level="busy", burn={h: 3.0})
    body = c.get("/api/fair-share").json()
    assert body["active"] and body["slowed"] == 1
    assert (
        body["sessions"][0]["title"] == "h"
        and body["sessions"][0]["weight"] == fs.FIRST_HEAVY_WEIGHT
    )
    assert c.post("/api/instances/h/fair-share/full-speed").json() == {
        "title": "h",
        "full_speed": True,
    }
    assert box.weight(h) == 100
    assert c.post("/api/instances/h/fair-share/pin", json={"pinned": True}).json() == {
        "title": "h",
        "pinned": True,
    }
    assert c.get("/api/fair-share").json()["pinned"] == ["h"]
    assert (
        c.post("/api/instances/h/fair-share/pin", json={"pinned": False}).json()[
            "pinned"
        ]
        is False
    )


# --------------------------------------------------------------------------- #
# memory soft caps
# --------------------------------------------------------------------------- #
def test_memory_caps_the_biggest_idle_or_slowed_and_lifts_them(tmp_path):
    box = Box(tmp_path)
    names = {t: box.scope(t) for t in ("big", "mid", "small", "busy", "flat")}
    flat = names["flat"]
    # 'flat' is not split: the launch's own MemoryHigh is on it, never touched
    import shutil as _sh

    _sh.rmtree(box.root / flat / "agent")
    _sh.rmtree(box.root / flat / "jobs")
    for t, mb in (
        ("big", 3000),
        ("mid", 1500),
        ("small", 300),
        ("busy", 4000),
        ("flat", 5000),
    ):
        box.hold(names[t], mb)
    titles = {t: t for t in names}
    s = box.sched()
    idle = lambda title: title != "busy"  # 'busy' is mid-turn and not slowed
    box.drive(s, titles, 10, level="ok", mem_level="low", idle=idle)
    assert box.mem_high(names["big"]) == str(int((3000 << 20) * fs.MEM_CAP_SHARE))
    assert box.mem_high(names["mid"]) == str(int((1500 << 20) * fs.MEM_CAP_SHARE))
    assert box.mem_high(names["small"]) == "max"  # under MEM_CAP_MIN_BYTES
    assert box.mem_high(names["busy"]) == "max"  # working, not slowed
    assert box.mem_high(names["flat"]) == "max"  # not split
    row = s.for_session("big")
    assert row["slowed"] and row["memory_cap_mb"] == int(3000 * fs.MEM_CAP_SHARE)
    assert "Nothing is killed" in row["why"]
    assert ("memory_cap", "big") in box.actions()
    # memory ok, but not long enough: caps stay; then lifted
    box.drive(
        s, titles, fs.MEM_RESTORE_AFTER_S - 10, level="ok", mem_level="ok", idle=idle
    )
    assert box.mem_high(names["big"]) != "max"
    box.drive(s, titles, 15, level="ok", mem_level="ok", idle=idle)
    assert box.mem_high(names["big"]) == "max" and box.mem_high(names["mid"]) == "max"
    assert ("memory_lift", "big") in box.actions()
    assert s.for_session("big") is None


def test_memory_caps_spare_pinned_and_typed_into(tmp_path):
    box = Box(tmp_path)
    a, b = box.scope("a"), box.scope("b")
    box.hold(a, 2000)
    box.hold(b, 2000)
    s = box.sched()
    s.set_pinned("a", True)
    box.drive(
        s,
        {"a": "a", "b": "b"},
        10,
        level="ok",
        mem_level="critical",
        idle=lambda t: True,
        touched={"b": box.now + 5},
    )
    assert box.mem_high(a) == "max" and box.mem_high(b) == "max"


def test_crash_cleanup_lifts_a_soft_cap_on_split_scopes_only(tmp_path):
    box = Box(tmp_path)
    split = box.scope("split")
    flat = box.scope("flat", split=False)
    (box.root / split / "memory.high").write_text("1073741824\n")
    (box.root / flat / "memory.high").write_text("8000000000\n")  # the launch's own
    assert box.sched().reset_all() == 1
    assert box.mem_high(split) == "max"
    assert box.mem_high(flat) == "8000000000"


# --------------------------------------------------------------------------- #
# offload candidates, the log, headroom, the placement hook
# --------------------------------------------------------------------------- #
def test_offload_candidates_need_sustained_overload_a_turn_boundary_and_nobody_typing(
    tmp_path,
):
    box = Box(tmp_path)
    h, g, k = (
        box.scope("h", age_s=3000),
        box.scope("g", age_s=2000),
        box.scope("k", age_s=1000),
    )
    titles = {"h": "h", "g": "g", "k": "k"}
    s = box.sched()
    idle = lambda t: t != "g"  # g is mid-turn
    burn = {h: 3.0, g: 3.0, k: 2.0}
    box.drive(s, titles, RAMP, level="overloaded", burn=burn, idle=idle)
    assert (
        s.offload_candidates() == []
        or box.now - s.overloaded_since >= fs.OFFLOAD_AFTER_S
    )
    box.drive(
        s,
        titles,
        fs.OFFLOAD_AFTER_S,
        level="overloaded",
        burn=burn,
        idle=idle,
        touched={"k": box.now + fs.OFFLOAD_AFTER_S},
    )
    got = s.offload_candidates()
    assert [r["title"] for r in got] == ["h"]  # g mid-turn, k typed into
    assert "between turns" in got[0]["why"]
    # busy (not overloaded) resets the clock: nothing to offload
    box.drive(s, titles, 5, level="busy", burn=burn, idle=idle)
    assert s.offload_candidates() == []


def test_decision_log_roundtrip_and_rotation(tmp_path, monkeypatch):
    path = tmp_path / "logs" / "scheduler.jsonl"
    monkeypatch.setenv("MINDFLOCK_SCHEDULER_LOG", str(path))
    fs.log_decision("fair_share", "demote", "a", "kept 4 cores busy", weight=50)
    fs.log_decision("placement", "move", "b", "the mac has room", device="mac")
    rows = fs.read_decisions()
    assert [(r["source"], r["action"], r["title"]) for r in rows] == [
        ("fair_share", "demote", "a"),
        ("placement", "move", "b"),
    ]
    assert rows[0]["weight"] == 50 and rows[1]["device"] == "mac"
    assert fs.read_decisions(1)[0]["title"] == "b"
    monkeypatch.setattr(fs, "LOG_MAX_BYTES", 10)
    fs.log_decision("fair_share", "restore", "a", "calm")
    assert (tmp_path / "logs" / "scheduler.jsonl.1").exists()
    assert [r["action"] for r in fs.read_decisions()] == ["demote", "move", "restore"]


def test_the_scheduler_logs_its_decisions_with_a_reason(tmp_path):
    box = Box(tmp_path)
    h = box.scope("h")
    s = box.sched()
    box.drive(s, {"h": "h"}, RAMP, level="busy", burn={h: 3.0})
    box.drive(s, {"h": "h"}, fs.RESTORE_AFTER_S + 5, level="ok", burn={h: 3.0})
    acts = box.actions()
    assert ("demote", "h") in acts and ("restore", "h") in acts
    for a, kw in box.logged:
        assert a[0] == "fair_share" and a[3]  # a source and a one-line reason


def test_headroom_has_the_contract_shape(monkeypatch):
    from backend import cpu_pressure
    from backend.web.core import launch_gate

    monkeypatch.setattr(
        cpu_pressure,
        "snapshot",
        lambda **kw: {
            "level": "busy",
            "cores": 8,
            "util": 75,
            "psi": {"some_avg60": 45.0},
        },
    )
    monkeypatch.setattr(
        launch_gate,
        "assess",
        lambda **kw: {
            "level": "ok",
            "budget": {
                "room": 4,
                "free_mb": 6000,
                "reserve_mb": 2048,
                "available_mb": 9000,
            },
            "cost": {"mb": 290},
        },
    )
    h = fs.headroom(fresh=True)
    assert h["cpu"] == {
        "level": "busy",
        "cores": 8,
        "free_cores": 2.0,
        "psi_some_avg60": 45.0,
        "util_pct": 75,
    }
    assert h["memory"] == {
        "level": "ok",
        "free_mb": 6000,
        "reserve_mb": 2048,
        "available_mb": 9000,
    }
    assert h["room_for"] == 4 and h["session_mb"] == 290
    assert h["room_words"] == ""  # room: nothing to explain
    assert set(h) == {
        "cpu",
        "memory",
        "room_for",
        "room_words",
        "session_mb",
        "heavy",
        "offload",
        "scheduler",
        "at",
    }


def test_headroom_never_raises(monkeypatch):
    from backend import cpu_pressure
    from backend.web.core import launch_gate

    def boom(**kw):
        raise RuntimeError("x")

    monkeypatch.setattr(cpu_pressure, "snapshot", boom)
    monkeypatch.setattr(launch_gate, "assess", boom)
    h = fs.headroom(fresh=True)
    assert h["cpu"]["level"] == "unknown" and h["room_for"] == 0


class _Placement:
    def __init__(self, answer=None, fail=False):
        self.asked: List[dict] = []
        self.answer, self.fail = answer, fail

    def __call__(self, task):
        self.asked.append(task)
        if self.fail:
            raise RuntimeError("peer down")
        return self.answer


@pytest.fixture
def gate(monkeypatch, tmp_path):
    from backend import cpu_pressure, memory_pressure
    from backend.web.core import launch_gate as g

    g._reset_for_tests()
    monkeypatch.setattr(g, "AUTO_DRAIN", False)
    monkeypatch.setenv("MINDFLOCK_SCHEDULER_LOG", str(tmp_path / "scheduler.jsonl"))
    monkeypatch.setattr(
        cpu_pressure,
        "snapshot",
        lambda **kw: {"level": "ok", "psi": {"some_avg60": 30.0}},
    )
    # memory critical: every automatic start would queue here
    monkeypatch.setattr(
        memory_pressure,
        "snapshot",
        lambda fresh=False: {
            "level": "critical",
            "available": 1 << 30,
            "total": 20 << 30,
            "available_pct": 5.0,
            "psi": None,
        },
    )
    g.set_probe(lambda: [])
    monkeypatch.setattr(fs, "headroom", lambda **kw: {"room_for": 0})
    yield g
    fs.set_placement_hook(None)
    g.set_probe(None)
    g._reset_for_tests()


def test_no_placement_hook_queues_here_as_before(gate):
    rec = gate.gate_auto("a", lambda: None, kind="spawn")
    assert rec is not None and rec["why"] == "memory" and rec["position"] == 1


def test_placement_takes_a_start_that_would_queue(gate):
    p = _Placement({"device": "mac-mini", "reason": "the mac mini has room for 6"})
    fs.set_placement_hook(p)
    rec = gate.gate_auto(
        "a",
        lambda: None,
        kind="ticket",
        source="agent",
        creates=True,
        args={"launch": {"title": "a", "ticket_id": "sc-1"}},
    )
    assert rec["why"] == "placed" and rec["device"] == "mac-mini"
    assert rec["reason"] == "the mac mini has room for 6"
    assert gate.items() == [] and gate.waiting("a") is None
    assert p.asked[0]["title"] == "a" and p.asked[0]["kind"] == "ticket"
    assert p.asked[0]["args"] == {
        "launch": {"title": "a", "ticket_id": "sc-1"}
    }  # the payload
    assert gate.last_outcome("a")["error"] == "placed"  # a waiting caller stands down
    assert p.asked[0]["headroom"] == {"room_for": 0}
    rows = fs.read_decisions()
    assert rows[-1]["action"] == "placed_ask" and rows[-1]["device"] == "mac-mini"


def test_placement_saying_here_or_failing_queues_here(gate):
    fs.set_placement_hook(_Placement(None))
    assert (
        gate.gate_auto("a", lambda: None, kind="spawn", creates=True)["why"] == "memory"
    )
    fs.set_placement_hook(_Placement(fail=True))
    rec = gate.gate_auto("b", lambda: None, kind="spawn", creates=True)
    assert rec["why"] != "placed" and rec["position"] == 2  # queued here, behind a
    assert "placement failed" in fs.read_decisions()[-1]["reason"]


def test_placement_is_never_asked_when_there_is_room_or_for_a_person(gate, monkeypatch):
    from backend import memory_pressure

    p = _Placement({"device": "mac"})
    fs.set_placement_hook(p)
    assert gate.gate_auto("p", lambda: None, kind="spawn", intent="person") is None
    monkeypatch.setattr(
        memory_pressure,
        "snapshot",
        lambda fresh=False: {
            "level": "ok",
            "available": 15 << 30,
            "total": 20 << 30,
            "available_pct": 75.0,
            "psi": None,
        },
    )
    assert gate.gate_auto("a", lambda: None, kind="spawn", creates=True) is None
    # an existing session's wake or turn is never offered, even with no room
    monkeypatch.setattr(
        memory_pressure,
        "snapshot",
        lambda fresh=False: {
            "level": "critical",
            "available": 1 << 30,
            "total": 20 << 30,
            "available_pct": 5.0,
            "psi": None,
        },
    )
    assert (
        gate.gate_auto("w", lambda: None, kind="wake", args={"why": "x"})["why"]
        != "placed"
    )
    assert p.asked == []


def test_offload_is_offered_to_placement_rate_limited_with_the_contract_shape(tmp_path):
    box = Box(tmp_path)
    h = box.scope("h")
    box.hold(h, 1200)
    offered: List[list] = []
    s = fs.Scheduler(
        slice_dir=lambda: str(box.root),
        run=box.run,
        clock=lambda: box.now,
        own_cgroup=box.own,
        store=lambda: box.store,
        logger=lambda *a, **kw: box.logged.append((a, kw)),
        offer=offered.append,
    )
    box.drive(s, {"h": "h"}, RAMP, level="busy", burn={h: 3.0}, idle=lambda t: True)
    assert offered == []  # busy, not overloaded: nothing to offer
    box.drive(
        s,
        {"h": "h"},
        fs.OFFLOAD_AFTER_S + 5,
        level="overloaded",
        burn={h: 3.0},
        idle=lambda t: True,
    )
    assert len(offered) == 1
    c = offered[0][0]
    assert {
        "title",
        "cpu_pct",
        "rss_mb",
        "background",
        "turn_idle",
        "cores",
        "weight",
        "since",
        "why",
    } <= set(c)
    assert (
        c["title"] == "h" and c["background"] and c["turn_idle"] and c["rss_mb"] == 1200
    )
    assert c["cpu_pct"] > 200
    box.drive(
        s,
        {"h": "h"},
        fs.OFFER_EVERY_S - 10,
        level="overloaded",
        burn={h: 3.0},
        idle=lambda t: True,
    )
    assert len(offered) == 1  # not again within OFFER_EVERY_S
    box.drive(s, {"h": "h"}, 15, level="overloaded", burn={h: 3.0}, idle=lambda t: True)
    assert len(offered) == 2
    assert ("offload_offer", "h") in box.actions()


# --------------------------------------------------------------------------- #
# admission follows the measured room (launch_gate.spacing_for, cpu_idle)
# --------------------------------------------------------------------------- #
def _burst(monkeypatch, psi60: float, available_gib: int = 10) -> list:
    from backend import cpu_pressure, memory_pressure
    from backend.web.core import launch_gate as g

    g._reset_for_tests()
    monkeypatch.setattr(g, "AUTO_DRAIN", False)
    for k in (
        "MINDFLOCK_AUTO_LAUNCH_SPACING",
        "MINDFLOCK_AUTO_SPACING_FAST",
        "MINDFLOCK_AGENT_WARMUP_MB",
        "MINDFLOCK_MAX_LIVE_AGENTS",
    ):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(
        cpu_pressure,
        "snapshot",
        lambda **kw: {"level": "ok", "psi": {"some_avg60": psi60}},
    )
    GiB = 1 << 30
    monkeypatch.setattr(
        memory_pressure,
        "snapshot",
        lambda fresh=False: {
            "level": "ok",
            "available": available_gib * GiB,
            "total": 20 * GiB,
            "available_pct": available_gib * 5.0,
            "psi": None,
        },
    )
    monkeypatch.setattr(
        memory_pressure,
        "thresholds",
        lambda: {
            "low": (0.15, 2 * GiB, 20.0, 5.0),
            "critical": (0.07, 1 * GiB, 40.0, 15.0),
        },
    )
    g.set_probe(lambda: [])
    out = [g.gate_auto("burst%d" % i, lambda: None, kind="spawn") for i in range(12)]
    g.set_probe(None)
    g._reset_for_tests()
    return out


def test_an_idle_cpu_admits_a_burst_up_to_the_measured_room(monkeypatch):
    """Before: the second of a burst of automatic starts waited 5 s behind
    the first, the third 10 s… even on an idle machine. Now, with the CPU
    idle and room measured for 3+ more sessions (each warming start counted
    at its expected size), they go at once — until the room runs short."""
    # a busy CPU: one start, then the 5 s stagger (as before this change)
    busy = _burst(monkeypatch, psi60=30.0)
    assert (
        busy[0] is None and busy[1] is not None and busy[1]["why"] == "spacing"
    ), busy[:2]
    idle = _burst(monkeypatch, psi60=2.0)
    went = sum(1 for r in idle if r is None)
    assert went >= 4, idle
    first_held = next(r for r in idle if r is not None)
    assert first_held["why"] in ("spacing", "memory", "warming")
    # and with little memory, the idle CPU admits nothing extra
    tight = _burst(monkeypatch, psi60=2.0, available_gib=4)
    assert sum(1 for r in tight if r is None) <= 2


def test_a_waiting_ticket_start_stands_down_when_placed(monkeypatch):
    import asyncio
    import threading

    from backend.web.core import launch_gate as g
    from backend.web.core import ticket_start as ts

    monkeypatch.setattr(g, "waiting", lambda title: None)
    monkeypatch.setattr(g, "last_outcome", lambda title: {"error": "placed"})
    with pytest.raises(RuntimeError, match="another computer"):
        asyncio.run(ts._await_turn("a", threading.Event()))
    assert ts._gate_cancelled("a")  # not kept as a failure here


def test_a_rename_moves_the_pin_and_the_scope(tmp_path):
    box = Box(tmp_path)
    h = box.scope("h")
    s = box.sched()
    box.drive(s, {"h": "old"}, 5, level="ok")
    s.set_pinned("old", True)
    s.rename("old", "new")
    assert s.pins() == ["new"] and box.sched().pins() == ["new"]
    assert s.units[h].title == "new"
