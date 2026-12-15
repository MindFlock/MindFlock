"""Moving a session's route on by its title (core.session_route), here and on
another of the person's devices through the device proxy: every verb, the
stale-stop guard, an offline device, an older server, and a peer's shared
session refused. The "other device" is a fake peer: the proxy's hop is
replaced by a call into a second in-process app on its own store — never a
real device, never the network."""

from __future__ import annotations

import time
import types

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import flights as F
from backend.web.core import remote
from backend.web.core import session_route as SR


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    monkeypatch.setattr(remote, "_DEVICES", {})
    monkeypatch.setattr(remote, "_SELF", {})
    monkeypatch.setattr(remote, "_TOKENS", {})
    monkeypatch.setattr(remote, "_persist_tokens", lambda: None)
    from backend.web.core import flight_driver as D

    monkeypatch.setattr(D, "wake", lambda: None)
    yield


def _plan(halt=False):
    return F.save_plan(
        {
            "name": "Weekly blog post",
            "steps": [
                {
                    "kind": "agent",
                    "title": "Write this week's post",
                    "config": {"prompt": "x"},
                },
                {
                    "kind": "you",
                    "title": "Read it",
                    "config": {"text": "Read it"},
                    **({"halt": True} if halt else {}),
                },
                {"kind": "command", "title": "Publish", "config": {"command": "true"}},
            ],
        }
    )


def _fly(session="s", **kw):
    return F.take_off(_plan(**kw), session=session, by="schedule")


def _set(fid, **state):
    def fn(f):
        cur = state.pop("cursor", f["cursor"])
        f["cursor"] = cur
        sid = f["steps"][cur]["id"]
        st = state.pop("step", None)
        if st:
            f["step_states"][sid]["state"] = st
            f["step_states"][sid]["since"] = time.time()
        f.update(state)

    return F.mutate(fid, fn)


def _halted(session="s"):
    f = _fly(session)
    return _set(f["id"], state="halted", step="failed", reason="it failed")


# --------------------------------------------------------------------------- #
# The core, on the device the route runs on
# --------------------------------------------------------------------------- #
def test_retry_acts_on_the_failed_stop():
    f = _halted()
    status, body = SR.act("s", "retry", "s1")
    assert status == 200 and body["ok"]
    g = F.get(f["id"])
    assert g["state"] == "running"
    assert body["flight"]["id"] == f["id"]


def test_skip_moves_past_the_failed_stop():
    f = _halted()
    status, _ = SR.act("s", "skip", "s1")
    assert status == 200
    assert F.get(f["id"])["step_states"]["s1"]["state"] == "skipped"


def test_done_ticks_off_your_step():
    f = _fly()
    _set(f["id"], cursor=1, state="waiting_you", step="waiting_you")
    status, _ = SR.act("s", "done", "s2", "read it")
    assert status == 200
    assert F.get(f["id"])["step_states"]["s2"]["state"] == "done"


def test_resume_carries_a_paused_route_on():
    f = _fly()
    _set(f["id"], state="paused", reason="paused by you")
    status, _ = SR.act("s", "resume", "s1")
    assert status == 200
    assert F.get(f["id"])["state"] != "paused"


def test_skip_paused_skips_the_stop_and_carries_on():
    f = _fly()
    _set(f["id"], state="paused", reason="paused by you")
    status, _ = SR.act("s", "skip_paused", "s1")
    assert status == 200
    g = F.get(f["id"])
    assert g["step_states"]["s1"]["state"] == "skipped"
    assert g["state"] != "paused"


def test_a_stop_that_moved_on_is_409_and_nothing_happens():
    f = _halted()
    status, body = SR.act("s", "retry", "s3")
    assert status == 409 and body["error"] == "moved_on"
    assert body["step"] == "s1"
    assert F.get(f["id"])["state"] == "halted"


def test_no_route_not_now_and_a_bad_verb():
    assert SR.act("nobody", "retry", "s1")[0] == 404
    _fly()
    status, body = SR.act("s", "retry", "s1")
    assert status == 409 and body["error"] == "not_now"
    assert SR.act("s", "jump", "s1")[0] == 400


def test_the_stale_stop_guard_is_required():
    """Review #10: an action that doesn't say which stop it saw is refused
    (400 needs_step) — it can never move a route that moved on."""
    _halted()
    status, body = SR.act("s", "retry")
    assert status == 400 and body["error"] == "needs_step"
    assert F.for_session("s")["state"] == "halted"  # nothing moved
    r = TestClient(server.app).post("/api/instances/s/route/retry", json={})
    assert r.status_code == 400 and r.json()["error"] == "needs_step"


# --------------------------------------------------------------------------- #
# Over HTTP, here and through the device proxy
# --------------------------------------------------------------------------- #
def test_the_local_route_answers_for_a_local_session():
    _halted()
    r = TestClient(server.app).post("/api/instances/s/route/retry", json={"step": "s1"})
    assert r.status_code == 200 and r.json()["flight"]["state"] == "running"


def _fake_device(**over):
    dev = {
        "key": "ethans-mac-mini",
        "host": "ethans-mac-mini",
        "base_url": "http://100.1.2.3:8765",
        "reachable": True,
        "remote_control": True,
        "auth": False,
        "instances": [],
        "instances_ok": True,
        "error": "",
    }
    dev.update(over)
    return dev


@pytest.fixture
def peer(monkeypatch):
    """The Mac mini: the proxy's hop goes into an in-process app (the route
    lives in the flights store under its bare title there)."""
    seen = []
    other = TestClient(server.app)

    async def fake_http(self, scope, receive, send, dev, url, timeout=None, lend=False):
        body = b""
        while True:
            msg = await receive()
            body += msg.get("body", b"")
            if not msg.get("more_body"):
                break
        path = url[len(dev["base_url"]) :]
        seen.append((scope["method"], path))
        r = other.post(
            path,
            content=body,
            headers={"content-type": "application/json", remote.REMOTE_HEADER: "1"},
        )
        await remote.JSONResponse(r.json(), status_code=r.status_code)(
            scope, receive, send
        )

    refreshed = []

    async def fake_fetch(dev):
        refreshed.append(dev["key"])

    monkeypatch.setattr(remote.RemoteProxyMiddleware, "_proxy_http", fake_http)
    monkeypatch.setattr(remote, "_fetch_instances", fake_fetch)
    # The Mac mini allows remote control (what pairing turns on).
    monkeypatch.setattr(remote, "remote_control_enabled", lambda: True)
    monkeypatch.setattr(remote, "aiohttp", object())
    remote._DEVICES["ethans-mac-mini"] = _fake_device()
    return types.SimpleNamespace(seen=seen, refreshed=refreshed)


def test_retry_from_the_laptop_reaches_the_mac_mini_by_session(peer):
    f = _halted(session="are-drafting-week-s-post")
    c = TestClient(server.app)
    r = c.post(
        "/api/instances/ethans-mac-mini%3A%3Aare-drafting-week-s-post/route/retry",
        json={"step": "s1"},
    )
    assert r.status_code == 200, r.text
    # Addressed by the SESSION: no flight or stop id in the path.
    assert peer.seen == [
        ("POST", "/api/instances/are-drafting-week-s-post/route/retry")
    ]
    assert F.get(f["id"])["state"] == "running"
    # The device's rows are read again before the answer lands.
    assert peer.refreshed == ["ethans-mac-mini"]


@pytest.mark.parametrize("verb", ["skip", "done", "resume", "skip_paused"])
def test_every_card_verb_crosses(peer, verb):
    f = _fly(session="post")
    if verb == "done":
        _set(f["id"], cursor=1, state="waiting_you", step="waiting_you")
        step = "s2"
    elif verb == "skip":
        _set(f["id"], state="halted", step="failed", reason="x")
        step = "s1"
    else:
        _set(f["id"], state="paused", reason="paused")
        step = "s1"
    r = TestClient(server.app).post(
        "/api/instances/ethans-mac-mini%3A%3Apost/route/" + verb, json={"step": step}
    )
    assert r.status_code == 200, r.text
    assert peer.seen[-1] == ("POST", "/api/instances/post/route/" + verb)


def test_the_stale_stop_guard_crosses_too(peer):
    _halted(session="post")
    r = TestClient(server.app).post(
        "/api/instances/ethans-mac-mini%3A%3Apost/route/retry", json={"step": "s2"}
    )
    assert r.status_code == 409 and r.json()["error"] == "moved_on"
    assert peer.refreshed == []  # nothing changed: no refresh needed


def test_an_offline_device_answers_in_words_not_silence():
    remote._DEVICES["ethans-mac-mini"] = _fake_device(reachable=False)
    r = TestClient(server.app).post(
        "/api/instances/ethans-mac-mini%3A%3Apost/route/retry", json={"step": "s1"}
    )
    assert r.status_code == 502
    assert "ethans-mac-mini" in r.json()["error"]


def test_an_older_server_without_the_route_is_a_plain_404(monkeypatch):
    # What an older device answers (FastAPI's own 404, no "error" word):
    # the app turns it into "needs updating" (lib/routeRemote).
    async def old_http(self, scope, receive, send, dev, url, timeout=None, lend=False):
        await remote.JSONResponse({"detail": "Not Found"}, status_code=404)(
            scope, receive, send
        )

    monkeypatch.setattr(remote.RemoteProxyMiddleware, "_proxy_http", old_http)
    monkeypatch.setattr(remote, "aiohttp", object())
    remote._DEVICES["ethans-mac-mini"] = _fake_device()
    r = TestClient(server.app).post(
        "/api/instances/ethans-mac-mini%3A%3Apost/route/retry", json={"step": "s1"}
    )
    assert r.status_code == 404 and r.json() == {"detail": "Not Found"}


def test_a_relayed_route_action_is_never_relayed_again(peer):
    r = TestClient(server.app).post(
        "/api/instances/ethans-mac-mini%3A%3Apost/route/retry",
        json={"step": "s1"},
        headers={remote.REMOTE_HEADER: "1"},
    )
    assert r.status_code == 400
    assert peer.seen == []


def test_a_peers_shared_session_is_refused(monkeypatch):
    from backend.web.routes import peer_sessions

    svc = types.SimpleNamespace(
        row_prefixes=lambda: {"Bob": "L1"}, peer_name=lambda lid: "Bob"
    )
    monkeypatch.setattr(peer_sessions, "_service", lambda: svc)
    r = TestClient(server.app).post(
        "/api/instances/Bob%3A%3Apost/route/retry", json={"step": "s1"}
    )
    assert r.status_code == 409
    assert "Bob's machine" in r.json()["error"]
