"""Another of your devices, driven from this one: Flock mode on its sessions,
and its own Memory / Usage numbers in the sidebar.

* ``POST /api/instances/<device>::<title>/flock`` rides the namespaced-title
  proxy (core.remote) like any per-session write; the target's route takes a
  relayed request, and the proxy re-reads that device's rows before the
  answer lands so the next listing carries the new ``flock`` flag.
* ``GET /api/devices/<device>/fwd/api/{usage,memory,memory/history,
  system/memory}`` reach the target (``_FWD_ALLOWED_GAUGES``) — GET only, no
  neighbours; a relayed ``/api/memory`` answers without command lines.
"""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import flock_mode, memory_watch, remote
from backend.web.routes import flock as flock_routes


@pytest.fixture(autouse=True)
def _clean_remote_state(monkeypatch, tmp_path):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    monkeypatch.setenv("MINDFLOCK_VOICE_FLAG_DIR", str(tmp_path / "flags"))
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(remote, "_DEVICES", {})
    monkeypatch.setattr(remote, "_SELF", {})
    monkeypatch.setattr(remote, "_TOKENS", {})
    monkeypatch.setattr(remote, "_persist_tokens", lambda: None)
    yield


def _fake_device(**over) -> dict:
    dev = {
        "key": "otherbox",
        "host": "OtherBox",
        "os": "linux",
        "ip": "100.1.2.3",
        "base_url": "http://100.1.2.3:8765",
        "reachable": True,
        "remote_control": True,
        "auth": False,
        "version": "0.14.38",
        "last_seen": 0.0,
        "instances": [],
        "instances_ok": True,
        "error": "",
    }
    dev.update(over)
    return dev


@pytest.fixture
def proxied(monkeypatch):
    """Record what the proxy would send (no socket), answer 200."""
    seen: list = []

    async def fake_http(self, scope, receive, send, dev, url, timeout=None, lend=False):
        seen.append((scope["method"], dev["key"], url))
        await remote.JSONResponse({"ok": True})(scope, receive, send)

    fetched: list = []

    async def fake_fetch(dev):
        fetched.append(dev["key"])

    monkeypatch.setattr(remote.RemoteProxyMiddleware, "_proxy_http", fake_http)
    monkeypatch.setattr(remote, "_fetch_instances", fake_fetch)
    monkeypatch.setattr(remote, "aiohttp", object())
    remote._DEVICES["otherbox"] = _fake_device()
    seen_fetch = fetched
    return seen, seen_fetch


# --------------------------------------------------------------------------- #
# The allow-list: the gauge GETs, and nothing beside them
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "path",
    ["/api/usage", "/api/memory", "/api/memory/history", "/api/system/memory"],
)
def test_the_gauge_reads_are_forwarded(path):
    assert remote._fwd_target("GET", path) == path


@pytest.mark.parametrize(
    "method,path",
    [
        # The same routes written to, or reached another way.
        ("POST", "/api/usage"),
        ("POST", "/api/memory"),
        ("DELETE", "/api/memory/history"),
        ("WS", "/api/memory"),
        # Neighbours that are not the gauges.
        ("GET", "/api/memory/capacity"),
        ("GET", "/api/usage/recent"),
        ("GET", "/api/system/slots"),
        ("GET", "/api/usage/../settings"),
        ("GET", "/api/memory/x"),
        # A per-session write never rides fwd/: it rides the namespaced title.
        ("POST", "/api/instances/x/flock"),
        ("POST", "/api/instances/x/voice"),
        ("POST", "/api/instances/x/send"),
        ("GET", "/api/instances/x/flock"),
    ],
)
def test_neighbours_of_the_gauges_stay_refused(method, path):
    assert remote._fwd_target(method, path) is None


def test_the_relay_passes_the_query_string_for_history(proxied):
    seen, _ = proxied
    c = TestClient(server.app)
    r = c.get("/api/devices/otherbox/fwd/api/memory/history?minutes=60")
    assert r.status_code == 200
    assert seen == [
        ("GET", "otherbox", "http://100.1.2.3:8765/api/memory/history?minutes=60")
    ]


def test_a_gauge_write_through_the_relay_is_404(proxied):
    seen, _ = proxied
    c = TestClient(server.app)
    assert c.post("/api/devices/otherbox/fwd/api/usage", json={}).status_code == 404
    assert c.get("/api/devices/otherbox/fwd/api/memory/capacity").status_code == 404
    assert seen == []


def test_an_unconnected_device_is_502_never_this_devices_numbers():
    c = TestClient(server.app)
    r = c.get("/api/devices/ghost/fwd/api/usage")
    assert r.status_code == 502
    assert "error" in r.json()


# --------------------------------------------------------------------------- #
# Flock mode on another device's session
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "method,path,want",
    [
        ("POST", "/api/instances/t/flock", True),
        ("GET", "/api/instances/t/flock", False),
        ("POST", "/api/instances/t/flock/x", False),
        ("POST", "/api/instances/t/voice", False),
        ("POST", "/api/instances/t/send", False),
        ("POST", "/api/instances/t", False),
        ("POST", "/api/instances//flock", False),
    ],
)
def test_only_the_flock_post_is_a_flock_toggle(method, path, want):
    assert remote._is_flock_toggle({"type": "http", "method": method}, path) is want


def test_flock_on_another_device_is_relayed_and_rows_reread(proxied):
    seen, fetched = proxied
    c = TestClient(server.app)
    r = c.post("/api/instances/otherbox::fix%20login/flock", json={"on": True})
    assert r.status_code == 200
    assert seen == [
        ("POST", "otherbox", "http://100.1.2.3:8765/api/instances/fix%20login/flock")
    ]
    # The device's rows are re-read before the answer: the next listing
    # carries its new flag.
    assert fetched == ["otherbox"]


def test_other_per_session_writes_do_not_reread_rows(proxied):
    _, fetched = proxied
    c = TestClient(server.app)
    c.post("/api/instances/otherbox::t/voice", json={"on": True})
    assert fetched == []


class _Inst:
    Title = "w"
    Program = "claude"

    def GetWorktreePath(self):  # noqa: N802
        return ""


class _Req:
    def __init__(self, headers):
        self.headers = headers

    async def json(self):
        return {"on": True}


def test_the_target_takes_a_relayed_flock_toggle(monkeypatch):
    """The device that runs the session writes its own flag when another of
    the person's devices relays the toggle (the gate already decided)."""
    monkeypatch.setattr(server.ENGINE, "instances", {"w": _Inst()})
    r = asyncio.run(flock_routes.flock_set("w", _Req({remote.REMOTE_HEADER: "laptop"})))
    assert r.status_code == 200
    assert flock_mode.is_on("mindflock_w")


def test_an_unrelayed_namespaced_title_is_still_409(monkeypatch):
    monkeypatch.setattr(server.ENGINE, "instances", {})
    r = asyncio.run(flock_routes.flock_set("dev::far", _Req({})))
    assert r.status_code == 409


# --------------------------------------------------------------------------- #
# A relayed memory read: no command lines
# --------------------------------------------------------------------------- #
_SNAP = {
    "system": {"total_mb": 16000, "available_mb": 8000, "level": "ok"},
    "sessions": [{"title": "t", "mb": 900}],
    "others": [{"pid": 7, "name": "node", "cmd": "node x --token=s3cret", "mb": 400}],
    "at": 1.0,
}


@pytest.fixture
def memory(monkeypatch):
    monkeypatch.setattr(memory_watch, "snapshot", lambda srv: dict(_SNAP))
    monkeypatch.setattr(
        memory_watch,
        "history",
        lambda mins: [
            {"at": 1.0, "system": {}, "sessions": {}, "others": list(_SNAP["others"])}
        ],
    )


def test_a_relayed_memory_read_drops_command_lines(memory, monkeypatch):
    # This device lets your other devices drive it (else the gate 403s).
    monkeypatch.setattr(remote, "remote_control_enabled", lambda: True)
    c = TestClient(server.app)
    hdr = {remote.REMOTE_HEADER: "laptop"}
    body = c.get("/api/memory", headers=hdr).json()
    assert body["others"] == [{"pid": 7, "name": "node", "mb": 400}]
    assert body["sessions"] == _SNAP["sessions"]
    hist = c.get("/api/memory/history?minutes=5", headers=hdr).json()
    assert "s3cret" not in str(hist)
    assert hist["samples"][0]["others"][0]["name"] == "node"


def test_this_devices_own_memory_read_keeps_them(memory):
    c = TestClient(server.app)
    body = c.get("/api/memory").json()
    assert body["others"][0]["cmd"] == "node x --token=s3cret"
