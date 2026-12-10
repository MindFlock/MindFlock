"""Schedule precheck and spread, wired (core.schedules + core.template_schedule).

Pinned:

* a schedule keeps the person's ``precheck`` and ``spread``; a bad precheck
  is a 400 on the templates route, like any schedule problem;
* a scheduled template / route whose precheck exits non-zero is SKIPPED,
  visibly (history ``skipped`` + ``reason: skipped_precheck``, ``last_skip``,
  a ``template.run_skipped`` / ``flight.changed`` event); exit 0 fires; Run
  now never runs it;
* ``spread: true`` holds a slot until its offset (not spent meanwhile), the
  status row says ``starting_at`` inside the window and ``next_at`` is the real
  start; without it nothing moves;
* save_flight_plan (MCP) refuses an agent's precheck and keeps the person's.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import time

import pytest
from fastapi.testclient import TestClient

from backend.mcp.protocol import ToolError
from backend.web import server
from backend.web.core import flights as F
from backend.web.core import schedules
from backend.web.core import template_schedule as ts

client = TestClient(server.app)


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    monkeypatch.setenv("MINDFLOCK_TEMPLATES_FILE", str(tmp_path / "tpl.json"))
    monkeypatch.setenv("MINDFLOCK_TEMPLATE_RUNS_FILE", str(tmp_path / "runs.json"))
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(server.ENGINE, "instances", {})
    monkeypatch.setattr(ts, "_FIRE_LOCK", None)
    from backend.web.addons import templates as _tpl_addon

    monkeypatch.setattr(_tpl_addon, "_agent_installed", lambda program: True)
    monkeypatch.setattr(_tpl_addon, "_github_connected", lambda: True)
    made: list = []

    async def create(payload):
        made.append(payload)
        return 202, {"title": payload["title"]}

    monkeypatch.setattr(ts, "_default_create", create)
    monkeypatch.setattr(ts, "_title_taken", lambda t: False)
    monkeypatch.setattr(ts, "automation_here", lambda: True)
    monkeypatch.setattr(ts, "automation_elsewhere", lambda: "")
    events: list = []
    monkeypatch.setattr(
        server._events.BUS, "emit", lambda ev, **kw: events.append((ev, kw))
    )
    yield {"made": made, "events": events, "tmp": tmp_path}
    monkeypatch.undo()
    time.tzset()


def at(day: int, h: int, mi: int = 0, s: int = 0) -> float:
    return time.mktime(dt.datetime(2026, 10, day, h, mi, s).timetuple())


def _tpl(repo, **sched):
    return {
        "name": "nightly",
        "repo_path": str(repo),
        "prompt": "do the thing",
        "schedule": {"at": "21:00", "days": "daily", **sched},
    }


def _tick(now):
    return asyncio.run(ts.tick(now=now, here=True))


# --------------------------------------------------------------------------- #
# shape
# --------------------------------------------------------------------------- #
def test_the_schedule_keeps_precheck_and_spread():
    got = ts.normalize_schedule(
        {"at": "09:00", "days": "daily", "precheck": "git fetch -q", "spread": True}
    )
    assert got == {
        "at": "09:00",
        "days": "daily",
        "precheck": {"command": "git fetch -q"},
        "spread": True,
    }
    # Left out stays left out (older devices' exact shape), and a one-off is
    # never spread.
    assert ts.normalize_schedule({"at": "09:00"}) == {"at": "09:00", "days": "daily"}
    assert "spread" not in ts.normalize_schedule(
        {"once": "2027-01-01T09:00", "spread": True}
    )
    with pytest.raises(ValueError, match="one line"):
        ts.normalize_schedule({"at": "09:00", "precheck": "a\nb"})


def test_a_bad_precheck_is_a_400(_isolated):
    body = _tpl(_isolated["tmp"], precheck={"command": "x", "timeout_s": 9999})
    r = client.post("/api/templates", json=body)
    assert r.status_code == 400 and "timeout_s" in r.json()["error"]


# --------------------------------------------------------------------------- #
# precheck
# --------------------------------------------------------------------------- #
def test_a_failing_precheck_skips_the_run_visibly(_isolated):
    from backend.web.addons import templates

    repo = _isolated["tmp"]
    templates.save_template(_tpl(repo, precheck="echo queue empty; exit 1"))
    _tick(at(12, 12))  # arm
    assert _tick(at(13, 21, 0, 20)) == []
    assert _isolated["made"] == []
    rec = ts.load_runs()["nightly"]
    (entry,) = rec["history"]
    assert entry["reason"] == schedules.SKIPPED_PRECHECK
    assert entry["skipped"] == "its precheck said no (precheck exited 1: queue empty)"
    assert rec["last_skip"] == entry["skipped"]
    assert [e for e, _ in _isolated["events"]] == ["template.run_skipped"]
    # The card says so.
    row = ts.status_for(templates.list_templates(), now=at(13, 21, 5))["runs"][
        "nightly"
    ]
    assert row["last_skip"].startswith("its precheck said no")
    # Same slot: never re-tried.
    assert _tick(at(13, 21, 2)) == []


def test_a_passing_precheck_runs_in_the_template_folder(_isolated):
    from backend.web.addons import templates

    repo = _isolated["tmp"] / "repo"
    repo.mkdir()
    (repo / "NEW").write_text("1")
    templates.save_template(_tpl(repo, precheck="test -f NEW"))
    _tick(at(12, 12))
    assert _tick(at(13, 21, 0, 20)) == ["nightly"]
    assert len(_isolated["made"]) == 1


def test_run_now_never_runs_the_precheck(_isolated):
    from backend.web.addons import templates

    templates.save_template(_tpl(_isolated["tmp"], precheck="exit 1"))
    r = client.post("/api/templates/nightly/run")
    assert r.status_code in (200, 202), r.text
    assert len(_isolated["made"]) == 1


def test_a_route_precheck_skips_its_flight(_isolated):
    repo = _isolated["tmp"]
    p = F.save_plan(
        {
            "name": "Nightly",
            "trigger": {
                "kind": "schedule",
                "schedule": {"at": "09:00", "days": "daily", "precheck": "exit 3"},
            },
            "session": {"repo_path": str(repo)},
            "steps": [{"kind": "agent", "config": {"prompt": "Tidy"}}],
        }
    )
    assert p["trigger"]["schedule"]["precheck"] == {"command": "exit 3"}
    calls: list = []

    async def start(body):
        calls.append(body)
        return {"id": "f_x", "session": "s"}

    asyncio.run(ts.tick_flights(now=at(29, 8), here=True, start=start))
    assert asyncio.run(ts.tick_flights(now=at(29, 9, 1), here=True, start=start)) == []
    assert calls == []
    rec = ts.load_runs(ts.flight_runs_path())[p["id"]]
    assert rec["history"][0]["reason"] == schedules.SKIPPED_PRECHECK
    assert "exited 3" in rec["last_skip"]
    assert any(
        e == "flight.changed" and "precheck" in kw["data"].get("skipped", "")
        for e, kw in _isolated["events"]
    )


def test_a_missing_folder_fails_the_precheck():
    res = schedules.run_precheck({"command": "true"}, "/no/such/folder/xyz")
    assert not res["ok"] and "missing" in res["detail"]


# --------------------------------------------------------------------------- #
# spread
# --------------------------------------------------------------------------- #
def test_spread_holds_the_slot_until_its_offset(_isolated):
    from backend.web.addons import templates

    sched = {"at": "21:00", "days": "daily", "spread": True}
    off = schedules.spread_offset("nightly", sched)
    assert 0 < off < schedules.SPREAD_MAX_S  # this name's offset (stable)
    templates.save_template(_tpl(_isolated["tmp"], spread=True))
    _tick(at(12, 12))
    slot = at(13, 21)
    assert _tick(slot + off - 1) == []
    # Not spent while it waits: the status says starting, not overdue.
    assert "last_slot" not in ts.load_runs()["nightly"]
    row = ts.status_for(templates.list_templates(), now=slot + 1)["runs"]["nightly"]
    assert row["starting_at"] == slot + off
    assert row["next_at"] == at(14, 21) + off
    assert _tick(slot + off) == ["nightly"]
    row = ts.status_for(templates.list_templates(), now=slot + off + 1)["runs"][
        "nightly"
    ]
    assert "starting_at" not in row


def test_without_spread_nothing_moves():
    sched = {"at": "21:00", "days": "daily"}
    assert schedules.spread_offset("nightly", sched) == 0
    assert schedules.due_after_spread(100.0, "nightly", sched, 100.0)
    assert not schedules.within_spread(100.0, "nightly", sched, 100.0)
    # Offsets differ across names: ten schedules at 09:00 don't start together.
    on = dict(sched, spread=True)
    assert len({schedules.spread_offset("t%d" % i, on) for i in range(20)}) > 10


# --------------------------------------------------------------------------- #
# MCP: the person's only
# --------------------------------------------------------------------------- #
def test_save_flight_plan_keeps_the_persons_precheck_and_refuses_an_agents():
    from backend.mcp.flights import _keep_person_precheck

    old = {
        "trigger": {
            "kind": "schedule",
            "schedule": {"at": "09:00", "days": "daily", "precheck": {"command": "a"}},
        }
    }
    # An agent's edit that leaves it out keeps it.
    got = _keep_person_precheck(
        {"kind": "schedule", "schedule": {"at": "10:00", "days": "daily"}}, old
    )
    assert got["schedule"] == {
        "at": "10:00",
        "days": "daily",
        "precheck": {"command": "a"},
    }
    # Sending back the stored one is fine; any other is refused.
    _keep_person_precheck(dict(old["trigger"]), old)
    with pytest.raises(ToolError, match="the person's to set"):
        _keep_person_precheck(
            {"kind": "schedule", "schedule": {"at": "09:00", "precheck": "rm -rf ~"}},
            old,
        )
    with pytest.raises(ToolError, match="the person's to set"):
        _keep_person_precheck(
            {"kind": "schedule", "schedule": {"at": "09:00", "precheck": "x"}}, None
        )


# --------------------------------------------------------------------------- #
# HTTP: an agent's request can't set a precheck (core.schedules.calling_session)
# --------------------------------------------------------------------------- #
_CONNECT = r"""
import socket, sys, time
s = socket.create_connection(("127.0.0.1", int(sys.argv[1])))
print("up", flush=True)
time.sleep(30)
"""


def _connected_child(env=None):
    """A ``sh`` whose python child connects to a fresh loopback listener →
    (shell Popen, scope of that connection as the server sees it)."""
    import socket as _socket
    import subprocess
    import sys

    srv = _socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    port = srv.getsockname()[1]
    proc = subprocess.Popen(
        ["sh", "-c", '"$0" -c "$1" "$2"; :', sys.executable, _CONNECT, str(port)],
        stdout=subprocess.PIPE,
        text=True,
        env=env,
    )
    conn, peer = srv.accept()
    assert proc.stdout.readline().strip() == "up"
    scope = {"client": ("127.0.0.1", peer[1]), "server": ("127.0.0.1", port)}
    return proc, scope, (srv, conn)


def _stop(proc, socks):
    import subprocess

    subprocess.run(["pkill", "-P", str(proc.pid)], check=False)
    proc.kill()
    proc.wait(timeout=5)
    for s in socks:
        s.close()


needs_proc = pytest.mark.skipif(
    not __import__("os").path.exists("/proc/net/tcp"), reason="needs Linux /proc"
)


@needs_proc
def test_a_request_from_under_a_session_pane_is_that_sessions():
    proc, scope, socks = _connected_child()
    try:
        assert schedules.calling_session(scope, panes={"w1": [proc.pid]}) == "w1"
    finally:
        _stop(proc, socks)


@needs_proc
def test_a_request_carrying_a_sessions_environment_is_an_agents(monkeypatch):
    import os

    env = dict(os.environ, MINDFLOCK_SESSION_TITLE="w9")
    proc, scope, socks = _connected_child(env)
    try:
        assert schedules.calling_session(scope, panes={}) == "an agent session"
        # Nothing marks it (another marker name): the person's.
        monkeypatch.setattr(schedules, "_SESSION_ENV", (b"MF_TEST_NO_SUCH_VAR=",))
        assert schedules.calling_session(scope, panes={}) == ""
    finally:
        _stop(proc, socks)


def test_an_unknown_connection_is_the_persons():
    assert (
        schedules.calling_session(
            {"client": ("127.0.0.1", 1), "server": ("127.0.0.1", 2)}
        )
        == ""
    )
    assert schedules.calling_session({}) == ""


def test_guard_precheck_rules():
    old = {"at": "09:00", "days": "daily", "precheck": {"command": "a"}}
    # The person: as sent (leaving it out removes it).
    assert schedules.guard_precheck({"at": "09:00"}, old, "") == {"at": "09:00"}
    # An agent: kept when left out; the same one is fine; another is refused.
    assert schedules.guard_precheck({"at": "10:00"}, old, "w1") == {
        "at": "10:00",
        "precheck": {"command": "a"},
    }
    assert schedules.guard_precheck({"at": "09:00", "precheck": "a"}, old, "w1")[
        "precheck"
    ] == {"command": "a"}
    with pytest.raises(schedules.PrecheckRefused):
        schedules.guard_precheck({"at": "09:00", "precheck": "b"}, old, "w1")
    with pytest.raises(schedules.PrecheckRefused):
        schedules.guard_precheck({"at": "09:00", "precheck": "b"}, None, "w1")


BROWSER = {"sec-fetch-site": "same-origin"}  # what the app's own fetch carries


def test_the_templates_route_refuses_an_agents_precheck(_isolated, monkeypatch):
    from backend.web.addons import templates

    who = {"v": "w1"}
    monkeypatch.setattr(schedules, "calling_session", lambda scope, **kw: who["v"])
    body = _tpl(_isolated["tmp"], precheck="./has-work.sh")
    r = client.post("/api/templates", json=body, headers=BROWSER)
    assert r.status_code == 403 and r.json()["reason"] == "precheck_person_only"
    assert templates.list_templates() == []
    # The person sets it.
    who["v"] = ""
    assert client.post("/api/templates", json=body, headers=BROWSER).status_code == 200
    # An agent's edit that leaves it out keeps it.
    who["v"] = "w1"
    r = client.post(
        "/api/templates", json=_tpl(_isolated["tmp"], spread=True), headers=BROWSER
    )
    assert r.status_code == 200, r.text
    (saved,) = templates.list_templates()
    assert saved["schedule"]["precheck"] == {"command": "./has-work.sh"}
    assert saved["schedule"]["spread"] is True


def test_the_plans_route_refuses_an_agents_precheck(_isolated, monkeypatch):
    who = {"v": "w1"}
    monkeypatch.setattr(schedules, "calling_session", lambda scope, **kw: who["v"])
    plan = {
        "name": "Nightly",
        "trigger": {
            "kind": "schedule",
            "schedule": {"at": "09:00", "days": "daily", "precheck": "x"},
        },
        "session": {"repo_path": str(_isolated["tmp"])},
        "steps": [{"kind": "agent", "config": {"prompt": "Tidy"}}],
    }
    r = client.post("/api/flights/plans", json=plan, headers=BROWSER)
    assert r.status_code == 403 and r.json()["reason"] == "precheck_person_only"
    who["v"] = ""
    saved = client.post("/api/flights/plans", json=plan, headers=BROWSER).json()["plan"]
    who["v"] = "w1"
    edit = dict(
        plan,
        id=saved["id"],
        trigger={"kind": "schedule", "schedule": {"at": "10:00", "days": "daily"}},
    )
    again = client.post("/api/flights/plans", json=edit, headers=BROWSER).json()["plan"]
    assert again["trigger"]["schedule"] == {
        "at": "10:00",
        "days": "daily",
        "precheck": {"command": "x"},
    }


@pytest.mark.parametrize(
    "headers",
    [
        {},  # a script: no browser fetch header
        {"sec-fetch-site": "cross-site"},  # another site's page
        {"sec-fetch-site": "same-origin", "authorization": "Bearer t"},  # CLI / MCP
        {"sec-fetch-site": "same-origin", "x-mindflock-remote": "1"},  # relayed
    ],
)
def test_only_a_browser_sets_a_precheck(_isolated, monkeypatch, headers):
    """A precheck is a command the server runs unattended. Where the calling
    process cannot be named (macOS, a remote caller: calling_session == ""),
    it is still refused unless the request is the person's own browser."""
    from backend.web.addons import templates

    relayed = "x-mindflock-remote" in headers
    monkeypatch.setattr(schedules, "calling_session", lambda scope, **kw: "")
    body = _tpl(_isolated["tmp"], precheck="./has-work.sh")
    r = client.post("/api/templates", json=body, headers=headers)
    # (A relayed request is refused earlier, by the relay's own gate.)
    assert r.status_code == 403
    assert relayed or r.json()["reason"] == "precheck_person_only"
    assert templates.list_templates() == []
    plan = {
        "name": "Nightly",
        "trigger": {
            "kind": "schedule",
            "schedule": {"at": "09:00", "days": "daily", "precheck": "x"},
        },
        "session": {"repo_path": str(_isolated["tmp"])},
        "steps": [{"kind": "agent", "config": {"prompt": "Tidy"}}],
    }
    r = client.post("/api/flights/plans", json=plan, headers=headers)
    assert r.status_code == 403
    assert relayed or r.json()["reason"] == "precheck_person_only"
    if relayed:
        return
    # The same caller saving a schedule with no precheck is unaffected.
    assert (
        client.post(
            "/api/templates", json=_tpl(_isolated["tmp"]), headers=headers
        ).status_code
        == 200
    )
