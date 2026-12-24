"""Every session's listening ports at once: ``GET /api/ports``
(routes/ports.py, ``core.session_ports.fleet``) and the macOS (``lsof``) and
Windows (``netstat -ano``) readers beside Linux's ``/proc/net/tcp``.

Parsers and the scan run on canned tool output, so they run on every OS; one
end-to-end test runs the real ``lsof`` where it is this system's reader
(macOS). The real-``/proc`` tests live in test_session_ports.py.
"""

from __future__ import annotations

import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import guests
from backend.web.core import memory_watch
from backend.web.core import session_ports as sp
from backend.web.core.memory_watch import Proc


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    sp._reset_for_tests()
    monkeypatch.setattr(sp, "ENABLED", True)
    yield
    sp._reset_for_tests()


# --------------------------------------------------------------------------- #
# parsers
# --------------------------------------------------------------------------- #
LSOF = """p100
f12
n127.0.0.1:5173
f13
n[::1]:5173
p200
f4
n*:8000
f5
n127.0.0.1:8000->127.0.0.1:50000
p300
f7
n[fe80::1%en0]:9229
pnope
n127.0.0.1:1
"""


def test_parse_lsof():
    assert sp.parse_lsof(LSOF) == {
        100: [("127.0.0.1", 5173, True), ("::1", 5173, True)],
        200: [("*", 8000, False)],
        300: [("fe80::1%en0", 9229, False)],
    }
    assert sp.parse_lsof("") == {}


NETSTAT = """
Active Connections

  Proto  Local Address          Foreign Address        State           PID
  TCP    0.0.0.0:135            0.0.0.0:0              LISTENING       1144
  TCP    127.0.0.1:5173         0.0.0.0:0              ABHÖREN         4321
  TCP    127.0.0.1:5173         127.0.0.1:61000        ESTABLISHED     4321
  TCP    192.168.1.5:8000       0.0.0.0:0              LISTENING       4400
  TCP    [::]:135               [::]:0                 LISTENING       1144
  TCP    [::1]:5173             [::]:0                 LISTENING       4321
  UDP    0.0.0.0:5353           *:*                                    2222
  TCP    0.0.0.0:445            0.0.0.0:0              LISTENING       4
"""


def test_parse_netstat_reads_listeners_not_the_state_word():
    assert sp.parse_netstat(NETSTAT) == {
        1144: [("0.0.0.0", 135, False), ("::", 135, False)],
        4321: [("127.0.0.1", 5173, True), ("::1", 5173, True)],
        4400: [("192.168.1.5", 8000, False)],
        4: [("0.0.0.0", 445, False)],
    }


@pytest.mark.parametrize(
    "host,loop",
    [
        ("127.0.0.1", True),
        ("127.3.2.1", True),
        ("::1", True),
        ("::ffff:127.0.0.1", True),
        ("localhost", True),
        ("*", False),
        ("0.0.0.0", False),
        ("::", False),
        ("192.168.1.5", False),
        ("fe80::1%en0", False),
    ],
)
def test_text_loopback(host, loop):
    assert sp._text_addr_is_loopback(host) is loop


# --------------------------------------------------------------------------- #
# the scan on the lsof and netstat readers
# --------------------------------------------------------------------------- #
def _table(*rows):
    return {
        pid: Proc(pid=pid, ppid=ppid, start=0, comm=comm, rss_kb=0)
        for pid, ppid, comm in rows
    }


# s1: shell 10 -> node 100 (5173 on v4 + v6 loopback)
# s2: shell 20 -> python 200 (*:8000), shared 400 also under s1's shell
# 300 (9229) is in no session; 500 is "the server"
TABLE = _table(
    (10, 1, "zsh"),
    (100, 10, "node"),
    (20, 1, "zsh"),
    (200, 20, "python3"),
    (300, 1, "node"),
    (400, 10, "sleeper"),
    (401, 20, "sleeper"),
    (500, 1, "python"),
)
LSOF_FLEET = """p100
n127.0.0.1:5173
n[::1]:5173
p200
n*:8000
n127.0.0.1:8000
p300
n127.0.0.1:9229
p400
n127.0.0.1:7000
p401
n127.0.0.1:7000
p500
n127.0.0.1:9000
"""


@pytest.fixture
def lsof_system(monkeypatch):
    monkeypatch.setattr(sp, "source", lambda root=None: "lsof")
    monkeypatch.setattr(sp, "_lsof_text", lambda: LSOF_FLEET)
    monkeypatch.setattr(memory_watch, "scan", lambda root=None: (TABLE, "ps"))


def test_lsof_scan_finds_each_sessions_ports(lsof_system):
    got = sp.scan({"s1": [10], "s2": [20], "s3": []})
    assert got["s1"] == [{"port": 5173, "loopback": True, "proc": "node"}]
    # a wildcard AND loopback listener on one port: reachable from afar
    assert got["s2"] == [{"port": 8000, "loopback": False, "proc": "python3"}]
    assert got["s3"] == []


def test_lsof_scan_leaves_out_the_server_and_shared_sockets(lsof_system):
    got = sp.scan(
        {"s1": [10], "s2": [20], "srv": [500]},
        exclude_ports=[8000],
        exclude_pids=[500],
    )
    # 7000 is held in both s1's and s2's trees: it belongs to neither
    assert got == {
        "s1": [{"port": 5173, "loopback": True, "proc": "node"}],
        "s2": [],
        "srv": [],
    }
    # seen from s2 alone the same socket is s2's
    got = sp.scan({"s2": [20]}, exclude_ports=[8000])
    assert got["s2"] == [{"port": 7000, "loopback": True, "proc": "sleeper"}]


def test_netstat_scan(monkeypatch):
    monkeypatch.setattr(sp, "source", lambda root=None: "netstat")
    monkeypatch.setattr(sp, "_netstat_text", lambda: NETSTAT)
    table = _table((40, 1, "pwsh.exe"), (4321, 40, "node.exe"), (1144, 1, "svchost"))
    monkeypatch.setattr(memory_watch, "scan", lambda root=None: (table, "psutil"))
    got = sp.scan({"w": [40]})
    assert got["w"] == [{"port": 5173, "loopback": True, "proc": "node.exe"}]


def test_no_listeners_reads_no_process_table(monkeypatch):
    monkeypatch.setattr(sp, "source", lambda root=None: "lsof")
    monkeypatch.setattr(sp, "_lsof_text", lambda: "")
    monkeypatch.setattr(
        memory_watch, "scan", lambda root=None: pytest.fail("table read")
    )
    assert sp.scan({"s1": [10]}) == {"s1": []}


def test_source_picks_the_reader(monkeypatch, tmp_path):
    assert sp.source(str(tmp_path)) == ""  # a fake root without net/tcp
    (tmp_path / "net").mkdir()
    (tmp_path / "net" / "tcp").write_text("")
    assert sp.source(str(tmp_path)) == "proc"
    monkeypatch.setattr(sp, "PROC_ROOT", "/proc")
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sp.shutil, "which", lambda n: "/usr/sbin/" + n)
    assert sp.source() == "lsof"
    monkeypatch.setattr(sys, "platform", "win32")
    assert sp.source() == "netstat"
    monkeypatch.setattr(sp.shutil, "which", lambda n: None)
    assert sp.source() == "" and sp.supported() is False


# --------------------------------------------------------------------------- #
# the fleet cache
# --------------------------------------------------------------------------- #
@pytest.fixture
def counted(monkeypatch):
    calls = []

    def fake_refresh(titles):
        calls.append(list(titles))
        return {
            t: ([{"port": 5173, "loopback": True, "proc": "node"}] if t == "a" else [])
            for t in titles
        }

    monkeypatch.setattr(sp, "source", lambda root=None: "lsof")
    monkeypatch.setattr(sp, "refresh", fake_refresh)
    return calls


def test_fleet_scans_once_per_30_seconds(counted):
    got = sp.fleet(["a", "b"], now=1000.0)
    assert got == {
        "supported": True,
        "source": "lsof",
        "at": 1000.0,
        "ttl": 30.0,
        "sessions": {"a": [{"port": 5173, "loopback": True, "proc": "node"}]},
    }
    assert counted == [["a", "b"]]
    assert sp.fleet(["a", "b"], now=1029.0)["at"] == 1000.0
    assert sp.fleet(["b"], now=1029.0)["sessions"] == {}  # filtered to the titles asked
    assert len(counted) == 1
    assert sp.fleet(["a", "b"], now=1030.0)["at"] == 1030.0
    assert len(counted) == 2


def test_fleet_logs_each_scan(counted, monkeypatch):
    lines = []
    monkeypatch.setattr(sp, "_info", lambda fmt, *a: lines.append(fmt % a))
    sp.fleet(["a"], now=1000.0)
    sp.fleet(["a"], now=1001.0)
    assert len(lines) == 1 and lines[0].startswith(
        "session-ports: scanned 1 sessions with lsof"
    )


def test_fleet_off_or_unsupported_never_scans(counted, monkeypatch):
    monkeypatch.setattr(sp, "ENABLED", False)
    assert sp.fleet(["a"])["supported"] is False
    monkeypatch.setattr(sp, "ENABLED", True)
    monkeypatch.setattr(sp, "source", lambda root=None: "")
    got = sp.fleet(["a"])
    assert got["supported"] is False and got["sessions"] == {} and got["at"] is None
    assert counted == []


# --------------------------------------------------------------------------- #
# the route
# --------------------------------------------------------------------------- #
class _Inst:
    def __init__(self, title):
        self.Title = title


def test_get_ports_scans_own_sessions(monkeypatch):
    seen = []
    monkeypatch.setattr(server.ENGINE, "instances", {"w": _Inst("w"), "x": _Inst("x")})
    monkeypatch.setattr(
        sp,
        "fleet",
        lambda titles, now=None: seen.append(sorted(titles))
        or {
            "supported": True,
            "source": "lsof",
            "at": 1.0,
            "ttl": 30.0,
            "sessions": {"w": []},
        },
    )
    r = TestClient(server.app).get("/api/ports")
    assert r.status_code == 200
    assert r.json()["sessions"] == {"w": []}
    assert seen == [["w", "x"]]


def test_get_ports_is_not_on_a_guest_link():
    assert "/api/ports" not in guests.GLOBAL_GET_OK


# --------------------------------------------------------------------------- #
# end to end on a real system reader
# --------------------------------------------------------------------------- #
_BIND = r"""
import socket, time
s = socket.socket()
s.bind(("127.0.0.1", 0))
s.listen()
print(s.getsockname()[1], flush=True)
time.sleep(60)
"""


@pytest.mark.skipif(sp.source() != "lsof", reason="needs lsof as this system's reader")
def test_real_lsof_finds_a_listening_grandchild():
    p = subprocess.Popen(
        ["sh", "-c", '"$0" -c "$1"; :', sys.executable, _BIND],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        port = int(p.stdout.readline().strip())
        got = sp.scan({"s1": [p.pid], "s2": []})
        assert [x["port"] for x in got["s1"]] == [port]
        assert got["s1"][0]["loopback"] is True
        assert got["s2"] == []
    finally:
        subprocess.run(["pkill", "-P", str(p.pid)], check=False)
        p.kill()
        p.wait(timeout=5)


# --------------------------------------------------------------------------- #
# the row path keeps a tool reader's reading for 30 s
# --------------------------------------------------------------------------- #
def _kicks(monkeypatch, reader):
    started = []
    monkeypatch.setattr(sp, "source", lambda root=None: reader)
    monkeypatch.setattr(sp, "_refresh_wanted", lambda: started.append(1))

    class _T:
        def __init__(self, target, **kw):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(sp.threading, "Thread", _T)
    sp._WANTED["w"] = 1000.0
    sp._AT["at"] = 1000.0
    return started


@pytest.mark.parametrize("reader", ["lsof", "netstat"])
def test_a_tool_reader_rescans_rows_every_30_seconds(monkeypatch, reader):
    started = _kicks(monkeypatch, reader)
    sp._kick(1010.0)
    assert started == []
    sp._kick(1031.0)
    assert started == [1]


def test_proc_rescans_rows_every_5_seconds(monkeypatch):
    started = _kicks(monkeypatch, "proc")
    sp._kick(1006.0)
    assert started == [1]
