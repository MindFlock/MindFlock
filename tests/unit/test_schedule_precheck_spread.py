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
