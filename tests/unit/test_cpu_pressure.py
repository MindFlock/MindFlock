"""CPU distress for the gauge (backend.cpu_pressure): PSI and load-average
parsing from a fake /proc, the levels and their hysteresis, the fallback
where PSI is missing, the words, the route, and the launch gate's stagger.

The incident numbers (2026-12-14): 8 cores, load average 34, CPU PSI
``some`` ~79%."""

from __future__ import annotations

import os

import pytest

from backend import cpu_pressure as cp


def _proc(tmp_path, *, psi=None, loadavg=None):
    root = tmp_path / "proc"
    (root / "pressure").mkdir(parents=True)
    if psi is not None:
        (root / "pressure" / "cpu").write_text(psi)
    if loadavg is not None:
        (root / "loadavg").write_text(loadavg)
    return str(root)


INCIDENT_PSI = (
    "some avg10=81.20 avg60=79.04 avg300=61.33 total=9876543210\n"
    "full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n"
)
INCIDENT_LOAD = "34.21 30.02 22.80 41/1984 3114148\n"


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    cp._reset_for_tests()
    monkeypatch.setattr(cp, "cores", lambda: 8)
    yield
    cp._reset_for_tests()


def test_read_psi_takes_the_some_line_only(tmp_path):
    root = _proc(tmp_path, psi=INCIDENT_PSI)
    assert cp.read_psi(root) == {
        "some_avg10": 81.2,
        "some_avg60": 79.04,
        "some_avg300": 61.33,
    }


@pytest.mark.parametrize("text", [None, "", "garbage\n", "some avg10=x avg60=y\n"])
def test_read_psi_missing_or_malformed_is_none(tmp_path, text):
    assert cp.read_psi(_proc(tmp_path, psi=text)) is None


def test_read_loadavg_from_a_fake_root(tmp_path):
    assert cp.read_loadavg(_proc(tmp_path, loadavg=INCIDENT_LOAD)) == (
        34.21,
        30.02,
        22.8,
    )


def test_a_fake_root_without_loadavg_never_reads_the_real_machine(tmp_path):
    assert cp.read_loadavg(_proc(tmp_path)) is None


def test_the_incident_reads_overloaded_with_its_words(tmp_path):
    root = _proc(tmp_path, psi=INCIDENT_PSI, loadavg=INCIDENT_LOAD)
    snap = cp.snapshot(proc_root=root)
    assert snap["level"] == "overloaded"
    assert snap["source"] == "psi"
    assert snap["words"] == "CPU overloaded: 34 jobs on 8 cores"
    assert snap["why"] == ["processes waited for a CPU 79% of the last minute"]
    assert cp.describe(snap) == (
        "CPU is overloaded: processes waited for a CPU 79% of the last minute"
    )


def test_a_calm_machine_is_quiet(tmp_path):
    root = _proc(
        tmp_path,
        psi="some avg10=1.33 avg60=8.59 avg300=4.0 total=1\n",
        loadavg="2.10 2.00 1.90 3/900 1\n",
    )
    snap = cp.snapshot(proc_root=root)
    assert snap["level"] == "ok"
    assert snap["words"] == "CPU 2.1 jobs on 8 cores"
    assert snap["why"] == []
    assert cp.describe(snap) == ""


def test_load_alone_does_not_raise_the_level_when_psi_is_there(tmp_path):
    """A ``find`` stuck on 9p raises the load (tasks in D state count) but
    nothing waits for a CPU: PSI, not the load, sets the level."""
    root = _proc(
        tmp_path,
        psi="some avg10=3.0 avg60=4.0 avg300=4.0 total=1\n",
        loadavg="34.00 30.00 20.00 3/900 1\n",
    )
    assert cp.snapshot(proc_root=root)["level"] == "ok"


@pytest.mark.parametrize(
    "avg60,level", [(39.9, "ok"), (40.0, "busy"), (69.9, "busy"), (70.0, "overloaded")]
)
def test_psi_lines(avg60, level):
    lvl, src, _why = cp.classify("ok", {"some_avg60": avg60}, (1.0, 1.0, 1.0), 8)
    assert (lvl, src) == (level, "psi")


def test_psi_steps_down_only_past_the_recovery_lines():
    psi = lambda v: {"some_avg60": v}  # noqa: E731
    assert cp.classify("overloaded", psi(60.0), None, 8)[0] == "overloaded"
    assert cp.classify("overloaded", psi(54.0), None, 8)[0] == "busy"
    assert cp.classify("busy", psi(30.0), None, 8)[0] == "busy"
    assert cp.classify("busy", psi(24.0), None, 8)[0] == "ok"


def test_without_psi_the_load_per_core_stands_in(tmp_path):
    """macOS / an old kernel: no /proc/pressure/cpu — the load per core."""
    root = _proc(tmp_path, loadavg=INCIDENT_LOAD)
    snap = cp.snapshot(proc_root=root)
    assert (snap["level"], snap["source"]) == ("overloaded", "load")
    assert snap["why"] == ["34 jobs want a CPU on 8 cores (4.3 per core)"]
    assert cp.classify("ok", None, (16.0, 0, 0), 8)[0] == "busy"
    assert cp.classify("ok", None, (15.9, 0, 0), 8)[0] == "ok"
    assert cp.classify("busy", None, (12.5, 0, 0), 8)[0] == "busy"  # recovery line 1.5


def test_nothing_to_read_is_unknown_and_has_no_words(tmp_path):
    snap = cp.snapshot(proc_root=_proc(tmp_path))
    assert snap["level"] == "unknown"
    assert snap["words"] == ""


def test_getloadavg_is_the_fallback_on_the_real_root(monkeypatch):
    """Where /proc/loadavg is missing (macOS) os.getloadavg answers; where
    that is missing too (native Windows) there is nothing."""
    real = os.path.join
    monkeypatch.setattr(
        os.path,
        "join",
        lambda a, *b: (
            "/nonexistent-proc/loadavg"
            if a == "/proc" and b == ("loadavg",)
            else real(a, *b)
        ),
    )
    monkeypatch.setattr(os, "getloadavg", lambda: (3.0, 2.0, 1.0), raising=False)
    assert cp.read_loadavg("/proc") == (3.0, 2.0, 1.0)
    monkeypatch.delattr(os, "getloadavg", raising=False)
    assert cp.read_loadavg("/proc") is None


def test_the_guard_can_be_turned_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_CPU_GUARD", "0")
    root = _proc(tmp_path, psi=INCIDENT_PSI, loadavg=INCIDENT_LOAD)
    assert cp.snapshot(proc_root=root)["level"] == "unknown"


def test_the_gauge_route_carries_cpu(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web.server import app

    monkeypatch.setattr(
        cp,
        "snapshot",
        lambda **_kw: {"level": "busy", "words": "CPU busy: 20 jobs on 8 cores"},
    )
    body = TestClient(app).get("/api/system/memory").json()
    assert body["cpu"]["words"] == "CPU busy: 20 jobs on 8 cores"
    assert body["long_commands"] == []


def test_an_overloaded_cpu_keeps_automatic_starts_at_the_full_stagger(monkeypatch):
    """CPU never holds a start; overloaded only takes away the short stagger."""
    from backend.web.core import launch_gate as gate

    monkeypatch.setenv("MINDFLOCK_AUTO_LAUNCH_SPACING", "20")  # conftest zeroes it
    monkeypatch.setenv("MINDFLOCK_AUTO_SPACING_FAST", "5")
    assert gate.fast_spacing() < gate.auto_spacing()

    roomy = {"budget": {"room": 10}, "level": "ok", "projected_level": "ok"}
    assert gate.spacing_for(dict(roomy, cpu="ok")) == gate.fast_spacing()
    assert gate.spacing_for(dict(roomy, cpu="busy")) == gate.fast_spacing()
    assert gate.spacing_for(dict(roomy, cpu="overloaded")) == gate.auto_spacing()


def test_cpu_use_is_the_busy_share_between_two_readings(tmp_path):
    # /proc/stat's first line: user nice system idle iowait irq softirq steal
    stat = tmp_path / "stat"
    stat.write_text("cpu  100 0 100 700 100 0 0 0\n")
    cp._STAT_PREV.clear()
    calls = []

    def later(_s):
        calls.append(_s)
        stat.write_text("cpu  250 0 250 750 150 0 0 0\n")  # +300 busy, +100 idle

    assert cp.read_util(str(tmp_path), sleep=later) == 75
    assert calls  # the first reading takes its own short sample
    stat.write_text("cpu  250 0 250 1150 150 0 0 0\n")  # +0 busy, +400 idle
    assert cp.read_util(str(tmp_path), sleep=later) == 0


def test_no_proc_stat_means_no_cpu_use(tmp_path):
    cp._STAT_PREV.clear()
    assert cp.read_util(str(tmp_path / "nowhere")) is None
