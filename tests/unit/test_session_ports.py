"""Detected listening ports per session (core.session_ports,
routes/session_ports.py).

The scans run against this system's REAL reader (``/proc`` on Linux,
``lsof`` on macOS) with real listening sockets held by child processes this
test starts (a shell whose child python binds, so the
pane tree has depth). Nothing reads tmux: pane pids are passed in, or the
``pane_pids`` seam is stubbed.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import memory_watch
from backend.web.core import session_ports as sp

pytestmark = pytest.mark.skipif(
    not sp.supported(), reason="needs a port reader: /proc/net/tcp or lsof"
)

_BIND = r"""
import socket, sys, time
host = sys.argv[1]
fam = socket.AF_INET6 if ":" in host else socket.AF_INET
s = socket.socket(fam, socket.SOCK_STREAM)
s.bind((host, 0))
s.listen()
print(s.getsockname()[1], flush=True)
time.sleep(60)
"""


@pytest.fixture
def listener():
    """Start ``sh -c 'python bind.py HOST'`` and return (shell pid, port)."""
    procs = []

    def start(host="127.0.0.1"):
        p = subprocess.Popen(
            ["sh", "-c", '"$0" -c "$1" "$2"; :', sys.executable, _BIND, host],
            stdout=subprocess.PIPE,
            text=True,
        )
        procs.append(p)
        port = int(p.stdout.readline().strip())
        return p.pid, port

    yield start
    for p in procs:
        try:
            subprocess.run(["pkill", "-P", str(p.pid)], check=False)
        except OSError:
            pass
        p.kill()
        p.wait(timeout=5)


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    sp._reset_for_tests()
    monkeypatch.setattr(sp, "ENABLED", True)
    yield
    sp._reset_for_tests()


def test_a_listening_grandchild_is_found_on_its_session(listener):
    pid, port = listener("127.0.0.1")
    got = sp.scan({"s1": [pid], "s2": []})
    assert got["s2"] == []
    assert [p["port"] for p in got["s1"]] == [port]
    assert got["s1"][0]["loopback"] is True
    assert got["s1"][0]["proc"].startswith("python")


def test_wildcard_and_ipv6_listeners(listener):
    pid4, any4 = listener("0.0.0.0")
    if not socket.has_ipv6:
        pytest.skip("no IPv6")
    try:
        pid6, lo6 = listener("::1")
    except ValueError:
        pytest.skip("IPv6 loopback not bindable here")
    got = sp.scan({"a": [pid4], "b": [pid6]})
    assert got["a"] == [{"port": any4, "loopback": False, "proc": got["a"][0]["proc"]}]
    assert [(p["port"], p["loopback"]) for p in got["b"]] == [(lo6, True)]


def test_server_port_and_server_pid_are_never_listed(listener):
    pid, port = listener()
    assert sp.scan({"s": [pid]}, exclude_ports=[port])["s"] == []
    # The process itself holds a listener: excluded by pid even when the
    # pane tree contains it (a server started inside a session).
    me = socket.socket()
    me.bind(("127.0.0.1", 0))
    me.listen()
    try:
        mine = me.getsockname()[1]
        got = sp.scan({"s": [os.getpid()]}, exclude_pids=[os.getpid()])
        assert mine not in [p["port"] for p in got["s"]]
        got = sp.scan({"s": [os.getpid()]})
        assert mine in [p["port"] for p in got["s"]]
    finally:
        me.close()


def test_a_socket_in_two_sessions_trees_belongs_to_neither(listener):
    pid, port = listener()
    got = sp.scan({"a": [pid], "b": [pid]})
    assert got == {"a": [], "b": []}


def test_nothing_listening_and_gone_pids():
    assert sp.scan({"s": [2**22 + 12345]}) == {"s": []}
    assert sp.scan({}) == {}


@pytest.mark.parametrize(
    "addr,loop",
    [
        ("0100007F", True),  # 127.0.0.1
        ("00000000", False),  # 0.0.0.0
        ("0101A8C0", False),  # 192.168.1.1
        ("00000000000000000000000001000000", True),  # ::1
        ("00000000000000000000000000000000", False),  # ::
        ("0000000000000000FFFF00000100007F", True),  # ::ffff:127.0.0.1
    ],
)
def test_loopback_parsing(addr, loop):
    assert sp._hex_addr_is_loopback(addr) is loop


def test_fake_proc_tables(tmp_path):
    net = tmp_path / "net"
    net.mkdir()
    head = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
    (net / "tcp").write_text(
        head
        + "   0: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000        0 111 1\n"
        + "   1: 0100007F:1F91 0100007F:9C40 01 00000000:00000000 00:00000000 00000000  1000        0 222 1\n"
    )
    assert sp.listening_sockets(str(tmp_path)) == {111: (8080, True)}


def test_watch_row_and_ttl(listener, monkeypatch):
    pid, port = listener()
    monkeypatch.setattr(memory_watch, "pane_pids", lambda: {"mindflock_w": [pid]})
    assert sp.row("w") is None  # nobody showing it: nothing read
    assert sp.watch(["w"]) == 1
    deadline = time.time() + 10
    while sp.row("w") is None and time.time() < deadline:
        time.sleep(0.05)
    assert [p["port"] for p in sp.row("w")] == [port]
    # Unwatched after WANTED_SECONDS: the row goes quiet again.
    assert sp.row("w", now=time.time() + sp.WANTED_SECONDS + 1) is None


def test_disabled_reads_nothing(monkeypatch):
    monkeypatch.setattr(sp, "ENABLED", False)
    assert sp.watch(["w"]) == 0 and sp.row("w") is None


def test_off_under_pytest_by_default(monkeypatch):
    monkeypatch.setattr(sp, "ENABLED", None)
    assert sp.enabled() is False
    monkeypatch.setattr(sp, "ENABLED", True)
    monkeypatch.setenv("MINDFLOCK_DETECT_PORTS", "0")
    monkeypatch.setattr(sp, "ENABLED", None)
    assert sp.enabled() is False


def test_unsupported_system_shows_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(sp, "PROC_ROOT", str(tmp_path / "no-proc"))
    assert sp.supported() is False
    assert sp.watch(["w"]) == 0


# --------------------------------------------------------------------------- #
# the route and the row field
# --------------------------------------------------------------------------- #
class _Inst:
    def __init__(self, title):
        self.Title = title


def test_visible_route_watches_only_own_sessions(monkeypatch):
    calls = []
    monkeypatch.setattr(server.ENGINE, "instances", {"w": _Inst("w")})
    monkeypatch.setattr(
        sp, "watch", lambda titles, now=None: calls.append(list(titles)) or len(titles)
    )
    client = TestClient(server.app)
    r = client.post(
        "/api/session-ports/visible", json={"titles": ["w", "dev::other", "ghost"]}
    )
    assert r.status_code == 200
    assert r.json() == {"supported": True, "watching": 1}
    assert calls == [["w"]]


def test_row_field_is_a_cached_lookup(monkeypatch):
    seen = []
    monkeypatch.setattr(
        sp,
        "row",
        lambda title, now=None: seen.append(title)
        or [{"port": 5173, "loopback": True, "proc": "node"}],
    )
    src = open(server.__file__, encoding="utf-8").read()
    assert src.count('d["listening"] = _session_ports.row(i.Title)') == 2
    assert server._session_ports.row("w") == [
        {"port": 5173, "loopback": True, "proc": "node"}
    ]
    assert seen == ["w"]
