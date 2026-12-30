"""Free disk space in this computer's headroom report (core/disk_space.py).

A computer ran completely full (swap files took the last 2 GB) and nobody
saw it coming; the bottom bar now shows each computer's free disk space.
These pin the reading on macOS, Linux and WSL (where ``/`` is a virtual disk
that says 1 TB free while the Windows drive holding it is nearly full), a
hung or unreadable path, the levels and their slack, and a peer's report
(untrusted, or from an older computer with no disk at all).
"""

from __future__ import annotations

import collections
import threading
import time

import pytest

from backend.web.core import disk_space as D
from backend.web.core import placement_exchange as ex
from backend.web.core import placement_headroom as H

GB = 1024  # MB

Vfs = collections.namedtuple("Vfs", "f_frsize f_bsize f_bavail f_blocks")


def _vfs(free_mb, total_mb):
    # 1 MB blocks keep the arithmetic exact.
    return Vfs(1024 * 1024, 1024 * 1024, int(free_mb), int(total_mb))


class _Stat:
    def __init__(self, dev):
        self.st_dev = dev


@pytest.fixture(autouse=True)
def _fresh():
    D._reset_for_tests()
    yield
    D._reset_for_tests()


def _fake_fs(monkeypatch, disks, *, hang=(), fail=()):
    """``disks``: path -> (free MB, total MB, device id)."""
    gate = threading.Event()

    def statvfs(path):
        if path in hang:
            gate.wait(60)  # a wait for it is a minute: far past any bound
            raise OSError("gave up")
        if path in fail or path not in disks:
            raise PermissionError(path)
        free, total, _ = disks[path]
        return _vfs(free, total)

    def stat(path):
        return _Stat(disks[path][2])

    monkeypatch.setattr(D, "_sys_statvfs", statvfs)
    monkeypatch.setattr(D, "_sys_stat", stat)
    monkeypatch.setattr(D, "_isdir", lambda p: p in disks or p in hang or p in fail)
    return gate


# ---- reading ------------------------------------------------------------------


def test_macos_one_volume_for_work_and_home(monkeypatch):
    _fake_fs(
        monkeypatch,
        {
            "/Users/me/wt": (35 * GB, 228 * GB, 1),
            "/Users/me/.mf": (35 * GB, 228 * GB, 1),
        },
    )
    got = D.read_now(["/Users/me/wt", "/Users/me/.mf"], wsl=False)
    assert got == {
        "free_mb": 35 * GB,
        "total_mb": 228 * GB,
        "level": "ok",
        "where": "this disk",
        "held_mb": None,
    }


def test_linux_two_volumes_reports_the_tighter(monkeypatch):
    _fake_fs(
        monkeypatch,
        {"/srv/wt": (8 * GB, 500 * GB, 1), "/home/me/.mf": (90 * GB, 200 * GB, 2)},
    )
    got = D.read_now(["/srv/wt", "/home/me/.mf"], wsl=False)
    assert got["free_mb"] == 8 * GB
    assert got["total_mb"] == 500 * GB
    assert got["level"] == "low"
    assert got["where"] == "this disk"


def test_wsl_full_windows_drive_wins_over_a_roomy_virtual_disk(monkeypatch):
    _fake_fs(
        monkeypatch,
        {
            "/home/me/wt": (1000 * GB, 1007 * GB, 1),
            "/mnt/c": (int(1.4 * GB), 476 * GB, 9),
        },
    )
    got = D.read_now(["/home/me/wt"], wsl=True)
    assert got["free_mb"] == int(1.4 * GB)
    assert got["total_mb"] == 476 * GB
    assert got["level"] == "critical"
    assert got["where"] == "Windows drive C:"


def test_wsl_roomy_windows_drive_leaves_the_linux_number(monkeypatch):
    _fake_fs(
        monkeypatch,
        {"/home/me/wt": (40 * GB, 250 * GB, 1), "/mnt/c": (300 * GB, 476 * GB, 9)},
    )
    got = D.read_now(["/home/me/wt"], wsl=True)
    assert (got["free_mb"], got["where"]) == (40 * GB, "this disk")


def test_wsl_without_mnt_c_is_the_linux_number_alone(monkeypatch):
    _fake_fs(monkeypatch, {"/home/me/wt": (40 * GB, 250 * GB, 1)})
    got = D.read_now(["/home/me/wt"], wsl=True)
    assert (got["free_mb"], got["where"]) == (40 * GB, "this disk")


def test_wsl_unmounted_mnt_c_is_not_taken_for_the_windows_drive(monkeypatch):
    # /mnt/c as a plain folder on the Linux disk: the same device.
    _fake_fs(
        monkeypatch,
        {"/home/me/wt": (900 * GB, 1007 * GB, 1), "/mnt/c": (900 * GB, 1007 * GB, 1)},
    )
    got = D.read_now(["/home/me/wt"], wsl=True)
    assert (got["free_mb"], got["where"]) == (900 * GB, "this disk")


def test_wsl_windows_drive_that_hangs_is_skipped_quickly(monkeypatch):
    gate = _fake_fs(
        monkeypatch, {"/home/me/wt": (40 * GB, 250 * GB, 1)}, hang=("/mnt/c",)
    )
    t0 = time.monotonic()
    got = D.read_now(["/home/me/wt"], wsl=True, timeout=0.2)
    took = time.monotonic() - t0
    gate.set()
    assert (got["free_mb"], got["where"]) == (40 * GB, "this disk")
    assert took < 10  # the 0.2 s timeout, not the hung drive's minute


def test_a_hung_read_is_not_started_again_while_it_hangs(monkeypatch):
    gate = _fake_fs(monkeypatch, {}, hang=("/net/share",))
    calls = []
    real = D._sys_statvfs

    def counting(path):
        calls.append(path)
        return real(path)

    monkeypatch.setattr(D, "_sys_statvfs", counting)
    assert D.read_path("/net/share", timeout=0.1) is None
    assert D.read_path("/net/share", timeout=0.1) is None
    assert calls == ["/net/share"]
    gate.set()


def test_an_unreadable_path_is_unknown_and_never_raises(monkeypatch):
    _fake_fs(monkeypatch, {}, fail=("/locked",))
    assert D.read_now(["/locked"], wsl=False) == D.unknown()
    assert D.read_now([], wsl=False)["level"] == "unknown"


def test_a_missing_worktrees_root_reads_its_nearest_parent(monkeypatch):
    _fake_fs(monkeypatch, {"/home/me": (50 * GB, 100 * GB, 1)})
    got = D.read_now(["/home/me/MindFlock/worktrees"], wsl=False)
    assert got["free_mb"] == 50 * GB


def test_reading_never_blocks_on_a_hung_disk(monkeypatch):
    gate = threading.Event()

    def slow(**_kw):
        gate.wait(60)
        return {"free_mb": 1, "total_mb": 2, "level": "critical", "where": "this disk"}

    monkeypatch.setattr(D, "read_now", slow)
    t0 = time.monotonic()
    first = D.reading(wait=0.1)
    again = D.reading(wait=0.1)
    assert time.monotonic() - t0 < 10  # two 0.1 s waits, not the minute
    assert first == again == D.unknown()
    gate.set()


def test_reading_is_cached_then_refreshed(monkeypatch):
    n = []

    def count(**_kw):
        n.append(1)
        return {
            "free_mb": 100 * GB,
            "total_mb": 200 * GB,
            "level": "ok",
            "where": "this disk",
        }

    monkeypatch.setattr(D, "read_now", count)
    assert D.reading(wait=1)["free_mb"] == 100 * GB
    D.reading(wait=1)
    D.reading(wait=1)
    assert len(n) == 1
    D._cache["at"] -= D.CACHE_TTL + 1
    D.reading(wait=1)
    for _ in range(50):
        if len(n) == 2:
            break
        time.sleep(0.02)
    assert len(n) == 2


def test_the_real_reading_on_this_computer():
    got = D.read_now()
    assert got["level"] in D.DISK_LEVELS
    if got["free_mb"] is not None:
        assert 0 <= got["free_mb"] <= got["total_mb"]


def test_headroom_carries_disk(monkeypatch):
    monkeypatch.setattr(
        D,
        "reading",
        lambda **_kw: {
            "free_mb": 5000,
            "total_mb": 9000,
            "level": "low",
            "where": "this disk",
        },
    )
    assert H.headroom()["disk"]["free_mb"] == 5000


# ---- levels ------------------------------------------------------------------------


def test_levels_at_their_lines():
    assert D.classify(None) == "unknown"
    assert D.classify(50 * GB) == "ok"
    assert D.classify(10 * GB) == "ok"
    assert D.classify(10 * GB - 1) == "low"
    assert D.classify(2 * GB) == "low"
    assert D.classify(2 * GB - 1) == "critical"
    assert D.classify(0) == "critical"


def test_leaving_a_level_takes_the_slack():
    # Just back over the low line: still low until it clears the slack.
    assert D.classify(10 * GB + 100, "low") == "low"
    assert D.classify(10 * GB + D.SLACK_MB["low"], "low") == "ok"
    # Out of critical the same way.
    assert D.classify(2 * GB + 100, "critical") == "critical"
    assert D.classify(2 * GB + D.SLACK_MB["critical"], "critical") == "low"
    # Going down never waits.
    assert D.classify(10 * GB - 1, "ok") == "low"


def test_read_now_uses_the_previous_level(monkeypatch):
    _fake_fs(monkeypatch, {"/w": (10 * GB + 200, 100 * GB, 1)})
    assert D.read_now(["/w"], wsl=False, prev="ok")["level"] == "ok"
    assert D.read_now(["/w"], wsl=False, prev="low")["level"] == "low"


# ---- a peer's report ------------------------------------------------------------------


def test_normalize_an_older_computer_has_no_disk():
    for raw in (None, {}, "", 0, [], {"disk": None}):
        assert D.normalize(raw) == D.unknown()
    # Through the headroom and the whole report: None ("doesn't say"),
    # never 0 or full.
    assert H.normalize({"cpu": {}, "memory": {}})["disk"] is None
    assert H.normalize({"disk": "full"})["disk"] is None
    rep = ex.sanitize(
        {"v": 1, "device": "rig", "headroom": {"memory": {"level": "ok"}}}
    )
    assert rep["headroom"]["disk"] is None
    # A newer computer that could not read its disk says so.
    rep = ex.sanitize(
        {"v": 1, "device": "rig", "headroom": {"disk": {"level": "unknown"}}}
    )
    assert rep["headroom"]["disk"] == D.unknown()
    # And a real one comes through.
    rep = ex.sanitize(
        {
            "headroom": {
                "disk": {
                    "free_mb": 35 * GB,
                    "total_mb": 228 * GB,
                    "level": "ok",
                    "where": "this disk",
                }
            }
        }
    )
    assert rep["headroom"]["disk"]["free_mb"] == 35 * GB


def test_normalize_junk():
    assert D.normalize({"free_mb": "lots", "total_mb": 10})["level"] == "unknown"
    assert D.normalize({"free_mb": True, "total_mb": 10})["free_mb"] is None
    assert D.normalize({"free_mb": -5, "total_mb": 10})["free_mb"] is None
    assert D.normalize({"free_mb": float("nan"), "total_mb": 10})["free_mb"] is None
    # Free above total is not a reading.
    assert D.normalize({"free_mb": 900, "total_mb": 100}) == D.unknown()
    # A level its number does not allow is replaced by the number's.
    assert (
        D.normalize({"free_mb": 1000, "total_mb": 9000, "level": "ok"})["level"]
        == "critical"
    )
    assert (
        D.normalize({"free_mb": 50 * GB, "total_mb": 90 * GB, "level": "critical"})[
            "level"
        ]
        == "ok"
    )
    assert D.normalize({"free_mb": 50 * GB, "level": "spooky"})["level"] == "ok"
    # Inside the slack band the peer's own level stands.
    assert (
        D.normalize({"free_mb": 10 * GB + 100, "total_mb": 90 * GB, "level": "low"})[
            "level"
        ]
        == "low"
    )


def test_normalize_where_is_one_line_from_a_fixed_set():
    ok = {"free_mb": 5 * GB, "total_mb": 90 * GB}
    assert D.normalize({**ok, "where": "this disk"})["where"] == "this disk"
    assert (
        D.normalize({**ok, "where": "Windows drive D:"})["where"] == "Windows drive D:"
    )
    for bad in (
        "Windows drive C:\nrm -rf",
        "<b>x</b>",
        "Windows drive CC:",
        42,
        "x" * 500,
    ):
        assert D.normalize({**ok, "where": bad})["where"] == ""


def test_normalize_a_huge_number():
    assert D.normalize({"free_mb": 1e30, "total_mb": 1e30}) == D.unknown()
    got = D.normalize({"free_mb": 3_000_000, "total_mb": 4_000_000, "level": "ok"})
    assert got == {
        "free_mb": 3_000_000,
        "total_mb": 4_000_000,
        "level": "ok",
        "where": "",
        "held_mb": None,
    }


def test_normalize_free_without_total_is_kept():
    got = D.normalize({"free_mb": 1500})
    assert got == {
        "free_mb": 1500,
        "total_mb": None,
        "level": "critical",
        "where": "",
        "held_mb": None,
    }


# ---- WSL's disk file only grows -----------------------------------------------------

REG = r"""
HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Lxss
    DefaultDistribution    REG_SZ    {aaa}

HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Lxss\{aaa}
    State    REG_DWORD    0x1
    DistributionName    REG_SZ    Ubuntu
    BasePath    REG_SZ    C:\Users\me\AppData\Local\wsl\{aaa}

HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Lxss\{bbb}
    DistributionName    REG_SZ    Debian
    BasePath    REG_SZ    \\?\D:\wsl\debian
"""


def test_parse_lxss_and_the_disk_file_path():
    assert D.parse_lxss(REG) == {
        "Ubuntu": r"C:\Users\me\AppData\Local\wsl\{aaa}",
        "Debian": r"\\?\D:\wsl\debian",
    }
    assert (
        D.vhdx_path(REG, "Ubuntu")
        == "/mnt/c/Users/me/AppData/Local/wsl/{aaa}/ext4.vhdx"
    )
    assert D.vhdx_path(REG, "Debian") == "/mnt/d/wsl/debian/ext4.vhdx"
    assert D.vhdx_path(REG, "Arch") == ""  # two distributions, none named: none
    assert D.vhdx_path("", "Ubuntu") == ""
    assert D.drive_of("/mnt/d/wsl/debian/ext4.vhdx") == "/mnt/d"
    assert D.drive_of("") == ""


def test_held_space_over_20_gb_is_said(monkeypatch):
    class St:
        st_size = 844 * GB * 1024 * 1024

    monkeypatch.setattr(D, "_sys_stat", lambda p: St())
    # Linux uses 704 GB of a 1007 GB disk: the file holds 140 GB for nothing.
    used = collections.namedtuple("V", "f_frsize f_bsize f_blocks f_bfree")
    monkeypatch.setattr(
        D, "_sys_statvfs", lambda p: used(1024 * 1024, 1024 * 1024, 1007 * GB, 303 * GB)
    )
    assert D.held_now("/mnt/c/x/ext4.vhdx") == 140 * GB


def test_held_space_under_20_gb_or_unreadable_is_not_said(monkeypatch):
    used = collections.namedtuple("V", "f_frsize f_bsize f_blocks f_bfree")

    class St:
        st_size = 715 * GB * 1024 * 1024

    monkeypatch.setattr(D, "_sys_stat", lambda p: St())
    monkeypatch.setattr(
        D, "_sys_statvfs", lambda p: used(1024 * 1024, 1024 * 1024, 1007 * GB, 303 * GB)
    )
    assert D.held_now("/mnt/c/x/ext4.vhdx") is None  # 11 GB: not worth saying
    assert D.held_now("") is None

    def gone(p):
        raise FileNotFoundError(p)

    monkeypatch.setattr(D, "_sys_stat", gone)
    assert D.held_now("/mnt/c/x/ext4.vhdx") is None


def test_held_mb_is_measured_off_the_request_path_once_an_hour(monkeypatch):
    gate = threading.Event()
    calls = []

    def slow_path():
        calls.append(1)
        gate.wait(60)
        return "/mnt/d/wsl/x/ext4.vhdx"

    monkeypatch.setattr(D, "_is_wsl", lambda: True)
    monkeypatch.setattr(D, "vhdx_path", slow_path)
    monkeypatch.setattr(D, "held_now", lambda p: 140.0 * GB)
    t0 = time.monotonic()
    assert D.held_mb() is None  # nothing yet, and no waiting for it
    assert D.held_mb() is None  # a second call starts no second look
    assert time.monotonic() - t0 < 10  # a wait for the look is a minute
    gate.set()
    for _ in range(100):
        if D._vhdx["at"] is not None:
            break
        time.sleep(0.02)
    assert D.held_mb() == 140 * GB
    assert D._vhdx["drive"] == "/mnt/d"
    assert len(calls) == 1


def test_held_mb_outside_wsl_is_none(monkeypatch):
    monkeypatch.setattr(D, "_is_wsl", lambda: False)
    assert D.held_mb() is None


def test_normalize_held_mb():
    ok = {"free_mb": 50 * GB, "total_mb": 476 * GB}
    assert D.normalize({**ok, "held_mb": 140 * GB})["held_mb"] == 140 * GB
    assert D.normalize({**ok, "held_mb": 5 * GB})["held_mb"] is None
    assert D.normalize({**ok, "held_mb": "lots"})["held_mb"] is None
    assert D.normalize({**ok, "held_mb": 1e30})["held_mb"] is None
    assert D.normalize(ok)["held_mb"] is None
