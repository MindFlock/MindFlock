"""macOS memory and CPU readings, with fakes (this suite runs on Linux).

macOS has no ``/proc``: memory_pressure reads psutil for the numbers and the
kernel's own pressure level (``kern.memorystatus_vm_pressure_level``) for the
level; cpu_pressure's use percentage comes from psutil's CPU times. The
platform check, psutil and the sysctl reader are all replaced here.

The thing these pin hardest: a healthy Mac — little "free" memory by design,
the kernel at normal — reads ``ok`` with real numbers, and the launch gate
finds room on it. A false low holds automatic starts and steers placement.
"""

from __future__ import annotations

import sys
from collections import namedtuple

import pytest

from backend import cpu_pressure as cp
from backend import memory_pressure as mp
from backend.web.core import launch_gate as lg
from backend.web.core import placement_headroom as H

GiB = 1024**3
MiB = 1024**2

VM = namedtuple("svmem", "total available percent used free active inactive wired")
SW = namedtuple("sswap", "total used free percent sin sout")


class FakePsutil:
    """``virtual_memory`` / ``swap_memory`` / ``cpu_times`` from fixed values;
    ``boom`` makes every call raise."""

    def __init__(self, total, available, swap_total=4 * GiB, swap_free=1 * GiB):
        self.total, self.available = total, available
        self.swap_total, self.swap_free = swap_total, swap_free
        self.boom = False
        self.times = []

    def virtual_memory(self):
        if self.boom:
            raise OSError("host_statistics failed")
        return VM(self.total, self.available, 0, 0, self.available // 4, 0, 0, 0)

    def swap_memory(self):
        if self.boom:
            raise OSError("vm.swapusage failed")
        used = self.swap_total - self.swap_free
        return SW(self.swap_total, used, self.swap_free, 0, 0, 0)

    def cpu_times(self):
        if self.boom:
            raise OSError("no cpu times")
        return self.times.pop(0)


@pytest.fixture
def mac(monkeypatch):
    """A Mac: ``mac(total, available, pressure=1, level_pct=None)`` sets the
    psutil numbers and the two sysctls (None = unreadable, "raise" = the
    reader raises) and returns the fresh snapshot."""
    monkeypatch.setenv("MINDFLOCK_MEMORY_GUARD", "1")
    monkeypatch.setattr(mp, "SUSTAIN_SECONDS", 0.0)
    monkeypatch.setattr(mp, "_platform", lambda: "darwin")
    # Never this Linux box's /proc readings or a WSL host on the Mac path.
    monkeypatch.setattr(mp, "_read_psi", lambda: pytest.fail("PSI read on macOS"))
    monkeypatch.setattr(mp, "_read_vmstat", lambda: pytest.fail("vmstat read on macOS"))
    monkeypatch.setattr(mp, "_host", lambda *a: pytest.fail("host read on macOS"))
    mp._reset_for_tests()
    state = {}

    def set_(total, available, pressure=1, level_pct=None, **kw):
        ps = FakePsutil(total, available, **kw)
        state["ps"] = ps
        monkeypatch.setitem(sys.modules, "psutil", ps)

        def sysctl(name):
            val = {
                b"kern.memorystatus_vm_pressure_level": pressure,
                b"kern.memorystatus_level": level_pct,
            }[name]
            if val == "raise":
                raise OSError("sysctl failed")
            return val

        monkeypatch.setattr(mp, "_mac_sysctl_int", sysctl)
        return mp.snapshot(fresh=True)

    set_.state = state
    yield set_
    mp._reset_for_tests()


# --------------------------------------------------------------------------- #
# memory: the level
# --------------------------------------------------------------------------- #
def test_a_healthy_mac_reads_ok_with_real_numbers(mac):
    """16 GB, 1.2 GB free + inactive (psutil's "available"), 3 GB of swap in
    use, the kernel at normal and counting 62% available: ok, with numbers.
    On Linux 1.2 GB of 16 would read low (under the 1.5 GB floor); here the
    kernel's word stands."""
    s = mac(16 * GiB, int(1.2 * GiB), pressure=1, level_pct=62)
    assert s["level"] == "ok"
    assert s["total"] == 16 * GiB
    assert s["available"] == int(16 * GiB * 62 / 100)
    assert s["available_source"] == "kernel"
    assert s["kernel_pressure"] == 1
    assert s["available_pct"] == 62.0
    assert s["swap_total"] == 4 * GiB and s["swap_free"] == 1 * GiB
    assert s["psi"] is None and s["host"] is None and s["swap_in_mb_s"] is None
    assert s["why"] == [] and s["pending"] is None


def test_without_the_kernels_estimate_available_is_psutils_and_still_ok(mac):
    s = mac(16 * GiB, int(1.2 * GiB), pressure=1, level_pct=None)
    assert s["level"] == "ok"
    assert s["available"] == int(1.2 * GiB)
    assert s["available_source"] == "psutil"


def test_the_kernel_estimate_never_lowers_psutils_number(mac):
    s = mac(16 * GiB, 8 * GiB, pressure=1, level_pct=10)
    assert s["available"] == 8 * GiB
    assert s["available_source"] == "psutil"


@pytest.mark.parametrize(
    "pressure, want, words",
    [
        (1, "ok", None),
        (2, "ok", None),  # warn with plenty available: routine on a Mac
        (4, "critical", "macOS reports critical memory pressure"),
    ],
)
def test_the_kernels_pressure_level_is_the_level(mac, pressure, want, words):
    # Plenty "available" by psutil: the kernel's word wins either way.
    s = mac(16 * GiB, 9 * GiB, pressure=pressure, level_pct=50)
    assert s["level"] == want
    assert s["guest_level"] == want
    if words:
        assert s["why"] and s["why"][0].startswith(words)
        assert mp.describe(s).startswith("memory is %s: macOS reports" % want)
        assert mp.is_low()
    else:
        assert s["why"] == [] and s["pending"] is None
        assert not mp.is_low()


def test_issue_560_warn_with_41_percent_free_reads_ok(mac):
    """The report: 24 GB, the kernel at warn, 41% free by its own estimate,
    swap 86% used. Activity Monitor calls that yellow: memory still
    available, compression in use. No banner, nothing held."""
    s = mac(
        24 * GiB,
        3 * GiB,
        pressure=2,
        level_pct=41,
        swap_total=7 * GiB,
        swap_free=1 * GiB,
    )
    assert s["level"] == "ok" and s["why"] == [] and s["pending"] is None
    assert lg.budget(s, COST, reserve=2 * GiB)["penalty_mb"] == 0


def test_warn_with_little_available_reads_low_and_holds_until_recovery(mac):
    """Warn plus the kernel's own estimate under the guest's low floor
    (max(8% of RAM, 1.5 GB) = 1.92 GB of 24): low, held until available
    clears the recovery floor (10% = 2.4 GB)."""
    s = mac(24 * GiB, 1 * GiB, pressure=2, level_pct=7)
    assert s["level"] == "low"
    assert s["why"][0].startswith(
        "macOS reports memory pressure with only 1.7 GB of 24.0 GB"
    )
    s = mac(24 * GiB, 1 * GiB, pressure=2, level_pct=9)  # 2.16 GB: past entry
    assert s["level"] == "low"
    assert mac(24 * GiB, 1 * GiB, pressure=2, level_pct=11)["level"] == "ok"


def test_warn_without_the_kernels_estimate_uses_the_low_mac_floor(mac):
    """psutil's free + inactive alone is understated: the 512 MB floor."""
    assert mac(16 * GiB, int(1.2 * GiB), pressure=2, level_pct=None)["level"] == "ok"
    assert mac(16 * GiB, 400 * MiB, pressure=2, level_pct=None)["level"] == "low"


def test_the_kernels_level_also_waits_for_the_sustain(mac, monkeypatch):
    """One critical sample moves nothing: the sustain applies as on Linux."""
    monkeypatch.setattr(mp, "SUSTAIN_SECONDS", 30.0)
    clock = [1000.0]
    monkeypatch.setattr(mp, "_clock", lambda: clock[0])
    s = mac(16 * GiB, 9 * GiB, pressure=4)
    assert s["level"] == "ok" and s["pending"] == "critical"
    clock[0] += 31.0
    assert mp.snapshot(fresh=True)["level"] == "critical"


@pytest.mark.parametrize("unreadable", [None, "raise", 3])
@pytest.mark.parametrize(
    "avail, want",
    [
        (int(1.2 * GiB), "ok"),  # Linux's 1.5 GB floor would say low
        (600 * MiB, "ok"),
        (512 * MiB, "low"),
        (300 * MiB, "low"),
        (256 * MiB, "critical"),
        (100 * MiB, "critical"),
    ],
)
def test_without_the_pressure_level_a_low_floor_stands_in(mac, unreadable, avail, want):
    """sysctl missing, raising, or an undocumented value (3): the level falls
    back to the deliberately low macOS floor (512 / 256 MB), no share."""
    pct = None if unreadable == 3 else unreadable
    s = mac(16 * GiB, avail, pressure=unreadable, level_pct=pct)
    assert s["level"] == want
    assert s["kernel_pressure"] is None
    assert s["available"] == avail


def test_the_fallback_floor_has_hysteresis(mac):
    assert mac(16 * GiB, 500 * MiB, pressure=None)["level"] == "low"
    mac.state["ps"].available = 700 * MiB  # past entry, not past recovery
    assert mp.snapshot(fresh=True)["level"] == "low"
    mac.state["ps"].available = 800 * MiB
    assert mp.snapshot(fresh=True)["level"] == "ok"


def test_psutil_failing_is_unknown_never_an_exception(mac):
    mac(16 * GiB, 8 * GiB)
    mac.state["ps"].boom = True
    s = mp.snapshot(fresh=True)
    assert s["level"] == "unknown"
    assert "total" not in s and "available" not in s
    assert not mp.is_low()


def test_the_real_sysctl_reader_is_none_off_macos():
    """On this Linux box glibc has no ``sysctlbyname``: None, no exception —
    the same path a Mac takes when the symbol or the name is missing."""
    mp._LIBC.clear()
    assert mp._mac_sysctl_int(b"kern.memorystatus_vm_pressure_level") is None
    assert mp._mac_pressure_level() is None
    assert mp._mac_available_pct() is None


def test_other_platforms_never_take_the_mac_path(monkeypatch, tmp_path):
    monkeypatch.setattr(mp, "_platform", lambda: "linux")
    monkeypatch.setattr(mp, "_read_meminfo_mac", lambda: pytest.fail("mac path"))
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal: 16384 kB\nMemAvailable: 8192 kB\nMemFree: 1024 kB\n")
    assert mp._read_meminfo(str(meminfo))["total"] == 16384 * 1024
    # And a Linux reading has no macOS keys in its snapshot.
    monkeypatch.setenv("MINDFLOCK_MEMORY_GUARD", "1")
    monkeypatch.setattr(mp, "SUSTAIN_SECONDS", 0.0)
    monkeypatch.setattr(mp, "_read_psi", lambda: None)
    monkeypatch.setattr(mp, "_read_vmstat", lambda: None)
    monkeypatch.setattr(mp, "_host", lambda *a: None)
    monkeypatch.setattr(
        mp, "_read_meminfo", lambda: {"total": 16 * GiB, "available": 8 * GiB}
    )
    mp._reset_for_tests()
    s = mp.snapshot(fresh=True)
    assert s["level"] == "ok"
    assert "kernel_pressure" not in s and "available_source" not in s
    mp._reset_for_tests()


# --------------------------------------------------------------------------- #
# memory: what the launch gate makes of a Mac
# --------------------------------------------------------------------------- #
COST = {"session_mb": 700, "peak_mb": 900, "source": "measured", "samples": 5}


def test_a_healthy_mac_has_room_in_the_launch_gate(mac):
    """Before, a Mac had no numbers and nothing was held for memory. With
    numbers, its swap in use (routine on macOS) must not cost the room while
    the kernel reads normal."""
    s = mac(16 * GiB, int(1.2 * GiB), pressure=1, level_pct=62)
    b = lg.budget(s, COST, reserve=2 * GiB)
    assert b["penalty_mb"] == 0
    # 9.9 GB available - 2 GB reserve = ~7.9 GB → 11 sessions of 700 MB.
    assert b["room"] == 11
    assert b["level"] == "ok"


def test_swap_still_counts_where_the_mac_kernel_level_is_unread(mac):
    s = mac(16 * GiB, 8 * GiB, pressure=None)
    b = lg.budget(s, COST, reserve=2 * GiB)
    assert b["penalty_mb"] == 1638  # min(3 GB used, 10% of 16 GB)


def test_critical_pressure_on_a_mac_holds_automatic_starts(mac):
    s = mac(16 * GiB, 2 * GiB, pressure=4, level_pct=12)
    assert lg.budget(s, COST, reserve=2 * GiB)["room"] == 0


# --------------------------------------------------------------------------- #
# CPU use off /proc
# --------------------------------------------------------------------------- #
CT = namedtuple("scputimes", "user nice system idle")  # macOS's fields


@pytest.fixture
def cpu(monkeypatch):
    cp._reset_for_tests()
    ps = FakePsutil(0, 0)
    monkeypatch.setitem(sys.modules, "psutil", ps)
    monkeypatch.setattr(cp, "_read_stat", lambda root: None)  # no /proc/stat
    yield ps
    cp._reset_for_tests()


def test_cpu_use_from_two_psutil_samples(cpu):
    """busy 15 of 100 s, then busy 55 of 200 s: 40 of the 100 s between = 40%.
    The first reading only primes, without a sleep."""
    cpu.times = [CT(10.0, 0.0, 5.0, 85.0), CT(40.0, 0.0, 15.0, 145.0)]
    slept = []
    assert cp.read_util("/proc", sleep=slept.append) is None
    assert cp.read_util("/proc", sleep=slept.append) == 40
    assert slept == []


def test_cpu_use_counts_iowait_as_idle_where_psutil_has_it(cpu):
    LT = namedtuple("scputimes", "user nice system idle iowait")
    cpu.times = [LT(0.0, 0.0, 0.0, 50.0, 50.0), LT(25.0, 0.0, 0.0, 100.0, 75.0)]
    cp.read_util("/proc")
    assert cp.read_util("/proc") == 25  # 25 busy of 100


def test_cpu_use_clamps_and_survives_psutil_failing(cpu):
    cpu.times = [CT(0.0, 0.0, 0.0, 100.0), CT(0.0, 0.0, 0.0, 100.0)]
    cp.read_util("/proc")
    assert cp.read_util("/proc") is None  # no time passed
    cpu.boom = True
    assert cp.read_util("/proc") is None


def test_a_fake_proc_root_never_reads_psutil(cpu, tmp_path):
    cpu.boom = True  # would raise if asked; read_util must not ask
    assert cp.read_util(str(tmp_path / "nowhere")) is None


def test_the_snapshot_carries_the_psutil_use(cpu, monkeypatch):
    monkeypatch.setattr(cp, "read_psi", lambda root: None)
    monkeypatch.setattr(cp, "read_loadavg", lambda root: (1.0, 1.0, 1.0))
    monkeypatch.setattr(cp, "cores", lambda: 8)
    cpu.times = [CT(10.0, 0.0, 5.0, 85.0), CT(40.0, 0.0, 15.0, 145.0)]
    assert cp.snapshot(fresh=True)["util"] is None
    s = cp.snapshot(fresh=True)
    assert s["util"] == 40 and s["level"] == "ok" and s["source"] == "load"


# --------------------------------------------------------------------------- #
# the placement report carries them
# --------------------------------------------------------------------------- #
def test_the_headroom_carries_cpu_use_and_memory_numbers():
    h = H.normalize(
        {
            "cpu": {"level": "busy", "free_cores": 2, "util_pct": 73},
            "memory": {
                "free_mb": 6000,
                "reserve_mb": 2048,
                "available_mb": 9300,
                "level": "low",
            },
        }
    )
    assert h["cpu"] == {"level": "busy", "free_cores": 2.0, "util_pct": 73.0}
    assert h["memory"]["available_mb"] == 9300.0
    assert h["memory"]["level"] == "low"


def test_an_older_report_reads_none_and_unknown():
    h = H.normalize({"cpu": {"level": "ok", "free_cores": 4}, "memory": {"free_mb": 1}})
    assert h["cpu"]["util_pct"] is None
    assert h["memory"]["available_mb"] is None
    assert h["memory"]["level"] == "unknown"


def test_a_peers_odd_values_are_bounded():
    h = H.normalize(
        {
            "cpu": {"util_pct": 250},
            "memory": {"available_mb": "lots", "level": "<b>dire</b>"},
        }
    )
    assert h["cpu"]["util_pct"] == 100.0
    assert h["memory"]["available_mb"] is None
    assert h["memory"]["level"] == "unknown"


def test_the_gauge_fallback_fills_the_new_fields(monkeypatch):
    monkeypatch.setattr(
        cp,
        "snapshot",
        lambda: {"level": "ok", "cores": 8, "load": [1.0, 1, 1], "util": 25},
    )
    monkeypatch.setattr(
        mp,
        "snapshot",
        lambda: {"level": "ok", "available": 9 * GiB, "total": 16 * GiB, "host": None},
    )
    from backend.web.core import launch_gate

    monkeypatch.setattr(launch_gate, "capacity", lambda: {"room": 3})
    h = H._from_gauges()
    assert h["cpu"]["util_pct"] == 25.0
    assert h["cpu"]["free_cores"] == 6.0
    assert h["memory"]["available_mb"] == 9216.0
    assert h["memory"]["level"] == "ok"
