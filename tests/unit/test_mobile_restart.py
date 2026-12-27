"""Restart from the phone (/m): an offline session, a sleeping one, and one on
ANOTHER of your devices.

Backend, through the real routes (only tmux and the provider are faked):

- offline: ``POST /api/instances/<t>/revive`` relaunches the dead agent
  (resuming after a crash) and releases a hold left by that crash;
- asleep: ``/revive`` and ``/wake`` both relaunch it in its own conversation
  and end the sleep;
- another device: ``POST /api/instances/<device>::<t>/revive`` (and ``/wake``)
  is forwarded to that device as ``/api/instances/<t>/revive`` with its body
  (``start_anyway`` after a memory ask); an unreachable device is a 502 the
  phone words plainly; on the target, a forwarded Restart runs while Allow
  remote control is on and is refused (403) while it is off.

Phone (mobile.js, under node): which rows offer Restart / Start / Wake, the
plain words for each refusal, the outcome read from the next polls, and the
header's line under the name (state, device, purpose).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.session.storage import Status
from backend.web import server
from backend.web.core import held, remote, sleep

STATIC = Path(__file__).resolve().parents[2] / "backend" / "web" / "static"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


# --------------------------------------------------------------------------- #
# fakes
# --------------------------------------------------------------------------- #
class _Inst:
    def __init__(self, wt: str):
        self.Status = Status.Ready
        self.PeerShare = ""
        self.InPlace = False
        self.Program = "claude"
        self.LaunchArgs = ()
        self._wt = wt

    def Started(self):
        return True

    def GetWorktreePath(self):
        return self._wt


class _FakeProc:
    def __init__(self, returncode=0):
        self.returncode = returncode
        self.stderr = b""
        self.stdout = b""


class _Prov:
    """The provider seam: records the launch it was asked to build."""

    name = "claude"

    def __init__(self):
        self.ctx = None

    def is_natural_exit(self, code):
        return code in (0, 130)

    def build_launch_command(self, ctx):
        self.ctx = ctx
        return "claude --continue"

    def install_activity_hooks(self, wt, name):
        pass


@pytest.fixture
def world(monkeypatch, tmp_path):
    """A registry of our own and a launch that never reaches tmux: the real
    revive route, ``revive.relaunch`` and ``_ensure_agent_session`` run; the
    tmux calls are recorded (no agent session is alive until one is made)."""
    from backend.providers import thread_markers
    from backend.web.core import agent_sessions, proc

    monkeypatch.setattr(server.ENGINE, "instances", {})
    calls = []

    def run(args, **kw):
        calls.append(list(args))
        return _FakeProc(1 if len(args) > 1 and args[1] == "has-session" else 0)

    prov = _Prov()
    marker = {"code": 137}  # the agent was killed: an unnatural death
    monkeypatch.setattr(proc, "run_capped", run)
    monkeypatch.setattr(agent_sessions.providers, "resolve", lambda prog: prov)
    monkeypatch.setattr(
        agent_sessions, "_read_exit_marker", lambda name: marker["code"]
    )
    monkeypatch.setattr(agent_sessions, "_clear_exit_marker", lambda name: None)
    monkeypatch.setattr(agent_sessions, "_wrap_launch_cmd", lambda cmd, name: cmd)
    monkeypatch.setattr(agent_sessions, "apply_scroll_speed", lambda: None)
    monkeypatch.setattr(thread_markers, "clear", lambda name: None)

    async def no_memory_ask(payload=None):
        return None

    monkeypatch.setattr(server, "_person_memory_refusal", no_memory_ask)

    def add(title):
        inst = _Inst(str(tmp_path))
        server.ENGINE.instances[title] = inst
        return inst

    class W:
        pass

    w = W()
    w.calls, w.prov, w.marker, w.add = calls, prov, marker, add
    w.client = TestClient(server.app)
    w.launched = lambda: [c for c in calls if len(c) > 1 and c[1] == "new-session"]
    yield w
    for t in ("rs-off", "rs-held", "rs-zz", "rs-zz2"):
        held.release(t)
        sleep.drop(t)


# --------------------------------------------------------------------------- #
# offline
# --------------------------------------------------------------------------- #
def test_restart_brings_an_offline_session_back_in_its_conversation(world):
    world.add("rs-off")
    r = world.client.post("/api/instances/rs-off/revive", json={})
    assert r.status_code == 200, r.text
    assert r.json()["revived"] is True
    assert len(world.launched()) == 1
    # Killed, not quit: it resumes its conversation.
    assert world.prov.ctx.resume is True


def test_start_releases_a_session_held_offline_after_a_crash(world):
    world.add("rs-held")
    held.hold("rs-held", "the agent crashed")
    assert held.is_held("rs-held")
    r = world.client.post("/api/instances/rs-held/revive", json={})
    assert r.status_code == 200, r.text
    assert not held.is_held("rs-held")
    assert len(world.launched()) == 1


def test_a_restart_that_cannot_launch_says_why(world, tmp_path):
    inst = world.add("rs-off")
    inst._wt = str(tmp_path / "gone")
    r = world.client.post("/api/instances/rs-off/revive", json={})
    assert r.status_code == 409
    assert r.json()["error"] == "workspace no longer exists"
    assert world.launched() == []


# --------------------------------------------------------------------------- #
# asleep
# --------------------------------------------------------------------------- #
def test_restart_wakes_a_sleeping_session_and_ends_the_sleep(world):
    world.add("rs-zz")
    world.marker["code"] = 0  # the hangup left a "clean" exit behind
    sleep.mark("rs-zz", sleep.REASON_MEMORY)
    r = world.client.post("/api/instances/rs-zz/revive", json={})
    assert r.status_code == 200, r.text
    assert not sleep.is_sleeping("rs-zz")
    assert len(world.launched()) == 1
    # A sleeper always comes back in its own conversation.
    assert world.prov.ctx.resume is True


def test_wake_relaunches_a_sleeping_session(world):
    world.add("rs-zz2")
    sleep.mark("rs-zz2", sleep.REASON_IDLE)
    r = world.client.post("/api/instances/rs-zz2/wake", json={})
    assert r.status_code == 200, r.text
    assert r.json() == {"title": "rs-zz2", "woke": True}
    assert not sleep.is_sleeping("rs-zz2")
    assert len(world.launched()) == 1


# --------------------------------------------------------------------------- #
# another device
# --------------------------------------------------------------------------- #
def _device(**over):
    dev = {
        "key": "otherbox",
        "host": "OtherBox",
        "os": "linux",
        "ip": "100.1.2.3",
        "base_url": "http://100.1.2.3:8765",
        "reachable": True,
        "remote_control": True,
        "auth": False,
        "version": "0.17.2",
        "last_seen": 0.0,
        "instances": [],
        "instances_ok": False,
        "error": "",
    }
    dev.update(over)
    return dev


@pytest.fixture
def devices(monkeypatch):
    """No real devices, tokens or tailscale; the proxy records what it would
    send (method, url, body) and answers as the target would."""
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    monkeypatch.setattr(remote, "_DEVICES", {})
    monkeypatch.setattr(remote, "_SELF", {})
    monkeypatch.setattr(remote, "_TOKENS", {})
    monkeypatch.setattr(remote, "_persist_tokens", lambda: None)
    sent = []

    async def fake_http(self, scope, receive, send, dev, url, timeout=None, lend=False):
        body = b""
        while True:
            msg = await receive()
            body += msg.get("body", b"")
            if not msg.get("more_body"):
                break
        sent.append((scope["method"], dev["key"], url, json.loads(body or b"{}")))
        await remote.JSONResponse({"title": "nightly", "revived": True})(
            scope, receive, send
        )

    monkeypatch.setattr(remote.RemoteProxyMiddleware, "_proxy_http", fake_http)
    monkeypatch.setattr(remote, "aiohttp", object())
    return sent


def test_restart_on_another_device_is_forwarded_there(devices):
    remote._DEVICES["otherbox"] = _device()
    c = TestClient(server.app)
    # The phone's call: encodeURIComponent("otherbox::nightly").
    r = c.post("/api/instances/otherbox%3A%3Anightly/revive", json={})
    assert r.status_code == 200
    r = c.post(
        "/api/instances/otherbox%3A%3Anightly/revive", json={"start_anyway": True}
    )
    assert r.status_code == 200
    r = c.post("/api/instances/otherbox%3A%3Aperf/wake", json={})
    assert r.status_code == 200
    assert devices == [
        ("POST", "otherbox", "http://100.1.2.3:8765/api/instances/nightly/revive", {}),
        (
            "POST",
            "otherbox",
            "http://100.1.2.3:8765/api/instances/nightly/revive",
            {"start_anyway": True},
        ),
        ("POST", "otherbox", "http://100.1.2.3:8765/api/instances/perf/wake", {}),
    ]


def test_restart_on_a_device_that_is_not_connected_says_so(devices):
    c = TestClient(server.app)
    r = c.post("/api/instances/otherbox%3A%3Anightly/revive", json={})
    assert r.status_code == 502
    assert r.json() == {"error": "computer 'otherbox' is not connected"}
    remote._DEVICES["otherbox"] = _device(reachable=False, last_seen=0.0)
    r = c.post("/api/instances/otherbox%3A%3Anightly/revive", json={})
    assert r.status_code == 502
    assert devices == []


def test_the_target_runs_a_forwarded_restart_only_with_remote_control_on(
    world, monkeypatch
):
    """The other half of the hop: the target sees the remote marker. Allow
    remote control off → 403 with the reason the phone words; on → the
    Restart runs there."""
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    world.add("rs-off")
    marked = {remote.REMOTE_HEADER: "phonebox"}
    monkeypatch.setattr(remote, "remote_control_enabled", lambda: False)
    r = world.client.post("/api/instances/rs-off/revive", json={}, headers=marked)
    assert r.status_code == 403
    assert "remote control is disabled" in r.json()["error"]
    assert world.launched() == []
    monkeypatch.setattr(remote, "remote_control_enabled", lambda: True)
    r = world.client.post("/api/instances/rs-off/revive", json={}, headers=marked)
    assert r.status_code == 200, r.text
    assert len(world.launched()) == 1


# --------------------------------------------------------------------------- #
# the phone (mobile.js under node)
# --------------------------------------------------------------------------- #
def _whole(js: str, name: str) -> str:
    start = js.index("  function " + name + "(")
    end = js.index("\n  }\n", start) + len("\n  }\n")
    return js[start:end]


def _node(script: str):
    res = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def _phone(expr: str):
    js = (STATIC / "mobile.js").read_text()
    script = (
        'var UNREACHABLE = "Couldn\'t reach MindFlock. Is it still running?";\n'
        "var RESTART_WATCH_MS = 45000; var restarting = {};\n"
        "function rowName(i) { return i.name || i.display_title || i.title; }\n"
        "function isPeerRow(i) { return !!(i && i.remote_peer); }\n"
        "function peerWho(i) { return i.device_label || i.device || 'them'; }\n"
        # The rail's state, as far as Restart reads it (the real one is pinned below).
        "function sessionState(i) { return i.activity === 'offline' ? {state: 'offline', restartable: !isPeerRow(i)}"
        " : {state: 'idle', restartable: false}; }\n"
        # The waiting words (the table's "Waits · memory"), as the page has them.
        + js[js.index("  var WAIT_CHIP = {") : js.index("  function waitChip(")]
        + "".join(
            _whole(js, n)
            for n in (
                "waitChip",
                "restartOffer",
                "restartWords",
                "restartWhy",
                "restartVerdict",
                "pickerLine",
            )
        )
        + "process.stdout.write(JSON.stringify("
        + expr
        + "));"
    )
    return _node(script)


@needs_node
def test_restart_is_offered_on_this_device_and_on_your_other_devices():
    js = (STATIC / "mobile.js").read_text()
    # The rail's state: an offline row is restartable unless it is a peer's.
    state = _whole(js, "sessionState")
    assert "restartable: !inst.remote_peer" in state  # isPeerRow, inlined
    assert "restartable: !inst.device" not in state
    out = _phone(
        "[restartOffer({title: 'a', activity: 'offline'}),"
        " restartOffer({title: 'b::x', device: 'b', activity: 'offline'}),"
        " restartOffer({title: 'c', activity: 'offline', held_offline: true}),"
        " restartOffer({title: 'd', activity: 'idle', sleeping: {reason: 'memory'}}),"
        " restartOffer({title: 'b::y', device: 'b', activity: 'idle', sleeping: {reason: 'idle'}}),"
        " restartOffer({title: 'p::z', device: 'p', remote_peer: true, activity: 'offline'}),"
        " restartOffer({title: 'e', activity: 'offline', status: 'paused'}),"
        " restartOffer({title: 'f', activity: 'idle'})]"
    )
    assert out == [
        {"how": "revive", "label": "Restart"},
        {"how": "revive", "label": "Restart"},
        {"how": "revive", "label": "Start"},
        {"how": "wake", "label": "Wake"},
        {"how": "wake", "label": "Wake"},
        None,
        None,
        None,
    ]


@needs_node
def test_a_restart_under_way_shows_as_its_progress():
    out = _phone(
        "(restarting['a'] = {how: 'revive', phase: 'sending'},"
        " restarting['z'] = {how: 'wake', phase: 'waiting'},"
        " [restartOffer({title: 'a', activity: 'offline'}), restartOffer({title: 'z', activity: 'idle', sleeping: {}})])"
    )
    assert out == [
        {"how": "revive", "label": "Restarting…", "busy": True},
        {"how": "wake", "label": "Waking…", "busy": True},
    ]


@needs_node
def test_refusals_in_plain_words():
    out = _phone(
        "[restartWhy(\"device 'otherbox' is not connected\", 502, 'OtherBox'),"
        " restartWhy(\"computer 'otherbox' is not connected\", 502, 'OtherBox'),"
        " restartWhy(\"device 'otherbox' unreachable: no answer within 60s\", 502, 'OtherBox'),"
        " restartWhy('remote control is disabled on this device', 403, 'OtherBox'),"
        " restartWhy('this device did not accept the sender\\'s credential — pair the two again', 401, 'OtherBox'),"
        " restartWhy('instance not found: nightly', 404, 'OtherBox'),"
        " restartWhy('instance not found: x', 404, ''),"
        " restartWhy('session is paused — resume it instead', 409, ''),"
        " restartWhy('workspace no longer exists', 409, ''),"
        " restartWhy('Claude Code isn\\'t installed on this computer. Install it in Settings → Agents, then press Start.', 409, ''),"
        " restartWhy('', 0, '')]"
    )
    assert out == [
        "OtherBox can't be reached right now. Is it on and online?",
        "OtherBox can't be reached right now. Is it on and online?",
        "OtherBox can't be reached right now. Is it on and online?",
        "OtherBox doesn't take control from your other computers. Turn on Allow remote control there "
        "(Settings → Your computers → Advanced).",
        "OtherBox no longer knows this one. Pair them again in Settings → Your computers.",
        "It is no longer open on OtherBox.",
        "It is no longer open.",
        "It is paused. Resume it from ⋯.",
        "Its folder is gone. Delete it from ⋯.",
        "Claude Code isn't installed on this computer. Install it in Settings → Agents, then press Start.",
        "Couldn't reach MindFlock. Is it still running?",
    ]


@needs_node
def test_the_outcome_is_read_from_the_next_polls():
    out = _phone(
        "(function () { var t0 = 1000000;"
        " var r = {how: 'revive', at: t0, sent: t0, name: 'api'};"
        " return ["
        # Still down a moment later: keep watching.
        "  restartVerdict(r, {title: 'api', activity: 'offline'}, t0 + 3000),"
        # Back, and at work.
        "  restartVerdict(r, {title: 'api', activity: 'working'}, t0 + 6000),"
        # Back, carrying on where it left off, with the memory warning.
        "  restartVerdict({how: 'revive', at: t0, sent: t0, continued: true, warning: 'memory is low'},"
        "                 {title: 'api', activity: 'idle'}, t0 + 6000),"
        "  restartVerdict({how: 'wake', at: t0, sent: t0}, {title: 'zz', activity: 'idle'}, t0 + 2000),"
        # Still asleep / still down past the watch: why not.
        "  restartVerdict({how: 'wake', at: t0, sent: t0}, {title: 'zz', activity: 'idle', sleeping: {}}, t0 + 46000),"
        "  restartVerdict(r, {title: 'b::api', name: 'api', device: 'b', device_label: 'OtherBox', activity: 'offline'}, t0 + 46000),"
        # Gone from the list.
        "  restartVerdict(r, null, t0 + 2000),"
        # Queued behind memory: it starts by itself.
        "  restartVerdict(r, {title: 'api', activity: 'offline', waiting_for_memory: {reason: 'low'}}, t0 + 2000)"
        " ]; })()"
    )
    assert out[0] is None
    assert out[1] == {"ok": True, "msg": "Restarted api. It is back and working."}
    assert out[2] == {
        "ok": True,
        "msg": "Restarted api. It is back. It carries on where it left off (memory is low).",
    }
    assert out[3] == {"ok": True, "msg": "Woke zz. It is awake."}
    assert out[4]["ok"] is False and "It is still asleep." in out[4]["msg"]
    assert out[5] == {
        "ok": False,
        "msg": "Couldn't restart api: it didn't come back within 45 seconds. Its terminal closed again. "
        "Try once more, or look at it on OtherBox.",
    }
    assert out[6] == {"ok": False, "msg": "Couldn't restart api: it is no longer open."}
    assert out[7]["ok"] is True and out[7]["msg"].startswith("Waits · memory: api")
    # No outcome line starts with the session's name (the toast capitalises
    # its first letter).
    assert not any(o and o["msg"].startswith(("api", "zz")) for o in out)


@needs_node
def test_the_header_line_under_the_name():
    out = _phone(
        "[pickerLine({title: 'a'}),"
        " pickerLine({title: 'a', purpose: '  Fix the\\nlogin loop ', purpose_source: 'model'}),"
        " pickerLine({title: 'b::x', device: 'b', device_label: 'OtherBox', purpose: 'Back up nightly'}),"
        " pickerLine({title: 'p::x', device: 'p', device_label: 'Sam', remote_peer: true}),"
        " pickerLine({title: 'c', purpose: 42}),"
        " pickerLine(null)]"
    )
    assert out == [
        {"where": "", "purpose": ""},
        {"where": "", "purpose": "Fix the login loop"},
        {"where": "on OtherBox", "purpose": "Back up nightly"},
        {"where": "Sam's session", "purpose": ""},
        {"where": "", "purpose": ""},
        {"where": "", "purpose": ""},
    ]


def test_every_restart_button_goes_through_one_path():
    js = (STATIC / "mobile.js").read_text()
    # The ⋯ sheet's rows and the header button: restartSession, never the
    # old fire-and-forget sessionCall(…, "revive" | "wake").
    assert 'sessionCall(title, "revive"' not in js
    assert 'sessionCall(title, "wake"' not in js
    sheet = _whole(js, "renderActSheet")
    assert sheet.count("restartRow(title, inst") == 3  # focused, Restart, Wake
    assert "restartSession(title, ro.how);" in _whole(js, "restartRow")
    ship = _whole(js, "flockShipSync")
    assert "restartOffer(inst)" in ship and '"restart:" + ro.how' in ship
    run = _whole(js, "flockShipRun")
    assert 'act.indexOf("restart:") === 0' in run
    # Each poll reads how a restart under way stands.
    assert "restartOnPoll();" in _whole(js, "poll")
    html = (STATIC / "mobile.html").read_text()
    for el in ('id="picker-line"', 'id="picker-where"', 'id="picker-purpose"'):
        assert el in html


@needs_node
def test_a_cards_restart_pill_says_the_headers_word():
    """Home's card and the session's header name one action one way: a
    session held offline after a crash is **Start** on both (the desktop's
    word, lib/decisions.ts), a plain closed agent **Restart** (sweep
    2026-12-14: the card said Restart while the header said Start)."""
    js = (STATIC / "mobile.js").read_text()
    flock = (STATIC / "mobile-flock.js").as_posix()
    out = _phone(
        "(function () { var FL = require(" + json.dumps(flock) + ");"
        " var FLOCK_NEEDS_WORDS = {}; function nextAct() { return ''; }"
        " function flockToCheck() { return {}; }"
        + _whole(js, "routeUnread")
        + _whole(js, "flockWordsOf")
        + _whole(js, "flockVerb")
        + " function v(i) { return flockVerb(i, '', sessionState(i)); }"
        " return [v({title: 'a', activity: 'offline'}),"
        " v({title: 'c', activity: 'offline', held_offline: true}),"
        " (restarting['c'] = {how: 'revive', phase: 'sending'}, v({title: 'c', activity: 'offline', held_offline: true}))]; })()"
    )
    assert out == ["Restart", "Start", "Starting…"]
